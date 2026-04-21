from __future__ import annotations

import json
import re
from ast import literal_eval
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from json import JSONDecodeError, JSONDecoder
from typing import TypeAlias, TypeVar

from pydantic import ValidationError

from codemesh.artifacts import CodingProfile
from codemesh.decision.models import (
    DecisionBundle,
    MissionBrief,
    OptionMemo,
    ProductDocument,
    PromptContract,
    PromptContractRole,
    StrategicIntent,
    StrategicPromptContract,
    StrategicPromptContractRole,
    StrategicRole,
    StrategicViewpointCard,
    ViewpointCard,
    ViewpointRole,
    coerce_prompt_contract_role,
    coerce_strategic_prompt_contract_role,
    coerce_strategic_role,
    coerce_viewpoint_role,
)
from codemesh.decision.service import (
    PROMPT_CONTRACTS,
    STRATEGIC_PROMPT_CONTRACTS,
    DecisionError,
    DecisionProgressCallback,
)
from codemesh.llm import LlmProvider

BRIEF_SCHEMA_FIELDS = (
    ("goal", "string"),
    ("in_scope", "array[string]"),
    ("out_of_scope", "array[string]"),
    ("risk_boundaries", "array[string]"),
    ("constraints", "array[string]"),
    ("deliverables", "array[string]"),
    ("acceptance_criteria", "array[string]"),
    ("coding_profile", "object"),
)
ModelT = TypeVar(
    "ModelT",
    MissionBrief,
    ViewpointCard,
    StrategicViewpointCard,
    StrategicIntent,
    OptionMemo,
)
DecisionStreamEvent: TypeAlias = dict[str, str]
DecisionStreamItem: TypeAlias = DecisionStreamEvent | DecisionBundle

_ARCHITECTURE_ONLY_PRODUCT_MODULE_FRAGMENTS = (
    "registry",
    "selector",
    "contract",
    "contracts",
    "verification",
    "test",
    "tests",
    "doc",
    "docs",
    "documentation",
    "sync",
    "mapping",
    "traceability",
    "checklist",
)


class LlmDecisionStrategy:
    """LLM-backed strategy that mirrors the existing decision chain."""

    def __init__(
        self,
        provider: LlmProvider,
        *,
        default_coding_profile: CodingProfile | None = None,
    ) -> None:
        self._provider = provider
        self._default_coding_profile = default_coding_profile or CodingProfile(
            language="python",
            runtime="3.11",
        )
        self._contracts = {contract.role: contract for contract in PROMPT_CONTRACTS}
        self._strategic_contracts = {
            contract.role: contract for contract in STRATEGIC_PROMPT_CONTRACTS
        }

    def build_brief(
        self,
        raw_request: str,
        coding_profile: CodingProfile | None = None,
        revision_comments: tuple[str, ...] = (),
        strategic_intent: StrategicIntent | None = None,
        progress_callback: DecisionProgressCallback | None = None,
    ) -> MissionBrief:
        normalized_request = raw_request.strip()
        if not normalized_request:
            raise DecisionError("raw_request must not be empty")

        baseline_profile = coding_profile or self._default_coding_profile
        revisions = self._normalize_revision_comments(revision_comments)
        contract = self._contracts[PromptContractRole.PRODUCT_STRATEGIST]
        self._emit_progress(
            progress_callback,
            role_id="mission_brief_compiler",
            role_name="Mission Brief Compiler",
            status="started",
        )
        payload = self._generate_payload(
            role_label="mission brief",
            prompt=self._build_brief_prompt(
                contract,
                raw_request=normalized_request,
                coding_profile=baseline_profile,
                revision_comments=revisions,
                strategic_intent=strategic_intent,
            ),
            system_prompt=self._build_system_prompt(
                contract,
                extra_instruction=(
                    "Produce JSON only for a MissionBrief. Do not emit markdown fences "
                    "or explanatory prose."
                ),
            ),
        )
        mission_payload = self._normalize_mission_brief_payload(
            payload,
            raw_request=normalized_request,
            baseline_profile=baseline_profile,
        )
        brief = self._validate_model(
            MissionBrief,
            mission_payload,
            context="mission brief validation failed",
        )
        self._emit_progress(
            progress_callback,
            role_id="mission_brief_compiler",
            role_name="Mission Brief Compiler",
            status="completed",
        )
        return brief

    def collect_viewpoints(
        self,
        brief: MissionBrief,
        strategic_intent: StrategicIntent | None = None,
        revision_comments: tuple[str, ...] = (),
        progress_callback: DecisionProgressCallback | None = None,
    ) -> tuple[ViewpointCard, ...]:
        revisions = self._normalize_revision_comments(revision_comments)
        cards: list[ViewpointCard] = []
        for role in (
            ViewpointRole.PRODUCT_STRATEGIST,
            ViewpointRole.JTBD_ANALYST,
            ViewpointRole.UX_FLOW_DESIGNER,
            ViewpointRole.BUSINESS_RISK_ANALYST,
        ):
            self._emit_progress(
                progress_callback,
                role_id=role.value,
                role_name=role.display_name,
                status="started",
            )
            contract = self._contracts[PromptContractRole(role.value)]
            payload = self._generate_payload(
                role_label=role.value,
                prompt=self._build_viewpoint_prompt(
                    contract,
                    brief=brief,
                    strategic_intent=strategic_intent,
                    revision_comments=revisions,
                    prior_cards=tuple(cards),
                ),
                system_prompt=self._build_system_prompt(
                    contract,
                    extra_instruction=(
                        "Return JSON only. Every array field must be a JSON array of strings."
                    ),
                ),
            )
            cards.append(self._build_viewpoint_card(role=role, payload=payload))
            self._emit_progress(
                progress_callback,
                role_id=role.value,
                role_name=role.display_name,
                status="completed",
            )
        return tuple(cards)

    def decide(
        self,
        brief: MissionBrief,
        cards: tuple[ViewpointCard, ...],
        revision_comments: tuple[str, ...] = (),
        progress_callback: DecisionProgressCallback | None = None,
    ) -> OptionMemo:
        if not cards:
            raise DecisionError("decision requires viewpoint cards")
        roles = {card.role for card in cards}
        required_roles = {
            ViewpointRole.PRODUCT_STRATEGIST,
            ViewpointRole.JTBD_ANALYST,
            ViewpointRole.UX_FLOW_DESIGNER,
            ViewpointRole.BUSINESS_RISK_ANALYST,
        }
        missing = sorted(role.value for role in required_roles - roles)
        if missing:
            raise DecisionError(f"decision requires viewpoint cards from: {', '.join(missing)}")
        if len(roles) != len(cards):
            raise DecisionError("decision requires at most one viewpoint card per role")

        revisions = self._normalize_revision_comments(revision_comments)
        contract = self._contracts[PromptContractRole.PRODUCT_INTEGRATOR]
        self._emit_progress(
            progress_callback,
            role_id=PromptContractRole.PRODUCT_INTEGRATOR.value,
            role_name=PromptContractRole.PRODUCT_INTEGRATOR.display_name,
            status="started",
        )
        payload = self._generate_payload(
            role_label=PromptContractRole.PRODUCT_INTEGRATOR.value,
            prompt=self._build_decider_prompt(
                contract,
                brief=brief,
                cards=cards,
                revision_comments=revisions,
            ),
            system_prompt=self._build_system_prompt(
                contract,
                extra_instruction=(
                    "Return JSON only. Do not emit prose outside the JSON object."
                ),
            ),
        )
        memo_payload = self._normalize_option_memo_payload(payload)
        memo = self._validate_model(
            OptionMemo,
            memo_payload,
            context="option memo validation failed",
        )
        self._emit_progress(
            progress_callback,
            role_id=PromptContractRole.PRODUCT_INTEGRATOR.value,
            role_name=PromptContractRole.PRODUCT_INTEGRATOR.display_name,
            status="completed",
        )
        return memo

    def build_bundle(
        self,
        raw_request: str,
        coding_profile: CodingProfile | None = None,
        revision_comments: tuple[str, ...] = (),
        progress_callback: DecisionProgressCallback | None = None,
    ) -> DecisionBundle:
        strategic_intent, strategic_cards = self.build_strategic_package(
            raw_request,
            coding_profile=coding_profile,
            revision_comments=revision_comments,
            progress_callback=progress_callback,
        )
        brief = self.build_brief(
            raw_request,
            coding_profile=coding_profile,
            revision_comments=revision_comments,
            strategic_intent=strategic_intent,
            progress_callback=progress_callback,
        )
        cards = self.collect_viewpoints(
            brief,
            strategic_intent=strategic_intent,
            revision_comments=revision_comments,
            progress_callback=progress_callback,
        )
        memo = self.decide(
            brief,
            cards,
            revision_comments=revision_comments,
            progress_callback=progress_callback,
        )
        product_document = ProductDocument.from_decision(
            brief,
            cards,
            memo,
            revision_comments=self._normalize_revision_comments(revision_comments),
        )
        return DecisionBundle(
            strategic_intent=strategic_intent,
            strategic_cards=strategic_cards,
            mission_brief=brief,
            cards=cards,
            option_memo=memo,
            product_document=product_document,
        )

    async def build_bundle_stream(
        self,
        raw_request: str,
        coding_profile: CodingProfile | None = None,
        revision_comments: tuple[str, ...] = (),
    ) -> AsyncIterator[DecisionStreamItem]:
        strategic_intent, strategic_cards = self.build_strategic_package(
            raw_request,
            coding_profile=coding_profile,
            revision_comments=revision_comments,
        )
        brief = self.build_brief(
            raw_request,
            coding_profile=coding_profile,
            revision_comments=revision_comments,
            strategic_intent=strategic_intent,
        )
        revisions = self._normalize_revision_comments(revision_comments)
        cards: list[ViewpointCard] = []

        for role in (
            ViewpointRole.PRODUCT_STRATEGIST,
            ViewpointRole.JTBD_ANALYST,
            ViewpointRole.UX_FLOW_DESIGNER,
            ViewpointRole.BUSINESS_RISK_ANALYST,
        ):
            contract = self._contracts[PromptContractRole(role.value)]
            prompt = self._build_viewpoint_prompt(
                contract,
                brief=brief,
                strategic_intent=strategic_intent,
                revision_comments=revisions,
                prior_cards=tuple(cards),
            )
            system_prompt = self._build_system_prompt(
                contract,
                extra_instruction=(
                    "Return JSON only. Every array field must be a JSON array of strings."
                ),
            )
            response_parts: list[str] = []
            async for event in self._stream_role_response(
                role_name=self._display_role(role.value),
                role_label=role.value,
                prompt=prompt,
                system_prompt=system_prompt,
                response_parts=response_parts,
            ):
                yield event
            payload = self._parse_payload_text("".join(response_parts), role_label=role.value)
            cards.append(self._build_viewpoint_card(role=role, payload=payload))

        decider_contract = self._contracts[PromptContractRole.PRODUCT_INTEGRATOR]
        decider_prompt = self._build_decider_prompt(
            decider_contract,
            brief=brief,
            cards=tuple(cards),
            revision_comments=revisions,
        )
        decider_system_prompt = self._build_system_prompt(
            decider_contract,
            extra_instruction=(
                "Return JSON only. Do not emit prose outside the JSON object."
            ),
        )
        memo_parts: list[str] = []
        async for event in self._stream_role_response(
            role_name=self._display_role(PromptContractRole.PRODUCT_INTEGRATOR.value),
            role_label=PromptContractRole.PRODUCT_INTEGRATOR.value,
            prompt=decider_prompt,
            system_prompt=decider_system_prompt,
            response_parts=memo_parts,
        ):
            yield event
        memo_payload = self._normalize_option_memo_payload(
            self._parse_payload_text(
                "".join(memo_parts),
                role_label=PromptContractRole.PRODUCT_INTEGRATOR.value,
            )
        )
        memo = self._validate_model(
            OptionMemo,
            memo_payload,
            context="option memo validation failed",
        )
        product_document = ProductDocument.from_decision(
            brief,
            tuple(cards),
            memo,
            revision_comments=revisions,
        )
        yield DecisionBundle(
            strategic_intent=strategic_intent,
            strategic_cards=strategic_cards,
            mission_brief=brief,
            cards=tuple(cards),
            option_memo=memo,
            product_document=product_document,
        )

    def build_strategic_package(
        self,
        raw_request: str,
        *,
        coding_profile: CodingProfile | None = None,
        revision_comments: tuple[str, ...] = (),
        progress_callback: DecisionProgressCallback | None = None,
    ) -> tuple[StrategicIntent, tuple[StrategicViewpointCard, ...]]:
        normalized_request = raw_request.strip()
        if not normalized_request:
            raise DecisionError("raw_request must not be empty")
        baseline_profile = coding_profile or self._default_coding_profile
        revisions = self._normalize_revision_comments(revision_comments)
        cards: list[StrategicViewpointCard] = []
        for role in (
            StrategicRole.STRATEGIC_OWNER,
            StrategicRole.USER_VALUE_INTERPRETER,
            StrategicRole.CONSTRAINT_ANALYST,
            StrategicRole.STRATEGY_SYNTHESIZER,
        ):
            self._emit_progress(
                progress_callback,
                role_id=role.value,
                role_name=role.display_name,
                status="started",
            )
            contract = self._strategic_contracts[StrategicPromptContractRole(role.value)]
            payload = self._generate_payload(
                role_label=role.value,
                prompt=self._build_strategic_prompt(
                    contract,
                    raw_request=normalized_request,
                    coding_profile=baseline_profile,
                    revision_comments=revisions,
                    prior_cards=tuple(cards),
                ),
                system_prompt=self._build_strategic_system_prompt(
                    contract,
                    extra_instruction=(
                        "Return JSON only. Every array field must be a JSON array of strings."
                    ),
                ),
            )
            cards.append(self._build_strategic_card(role=role, payload=payload))
            self._emit_progress(
                progress_callback,
                role_id=role.value,
                role_name=role.display_name,
                status="completed",
            )
            if role is StrategicRole.STRATEGY_SYNTHESIZER:
                strategic_intent = self._build_strategic_intent_payload(
                    payload,
                    raw_request=normalized_request,
                    baseline_profile=baseline_profile,
                    revision_comments=revisions,
                )
                return (
                    self._validate_model(
                        StrategicIntent,
                        strategic_intent,
                        context="strategic intent validation failed",
                    ),
                    tuple(cards),
                )
        raise DecisionError("strategic synthesizer did not produce a strategic intent")

    @staticmethod
    def _emit_progress(
        progress_callback: DecisionProgressCallback | None,
        *,
        role_id: str,
        role_name: str,
        status: str,
    ) -> None:
        if progress_callback is None:
            return
        progress_callback(
            {
                "role_id": role_id,
                "role_name": role_name,
                "status": status,
            }
        )

    def _build_brief_prompt(
        self,
        contract: PromptContract,
        *,
        raw_request: str,
        coding_profile: CodingProfile,
        revision_comments: tuple[str, ...],
        strategic_intent: StrategicIntent | None,
    ) -> str:
        return self._join_sections(
            f"Objective:\n{contract.objective}",
            f"Allowed inputs:\n{self._render_list(contract.allowed_inputs)}",
            f"Forbidden behaviors:\n{self._render_list(contract.forbidden_behaviors)}",
            "Required output JSON fields:\n" + self._render_schema_fields(BRIEF_SCHEMA_FIELDS),
            f"Raw request:\n{raw_request}",
            self._render_strategic_intent_section(strategic_intent),
            "Baseline coding profile:\n"
            + json.dumps(coding_profile.model_dump(mode="json"), indent=2),
            self._render_revision_section(revision_comments),
            (
                "Return one JSON object with `goal`, `constraints`, `deliverables`, "
                "`acceptance_criteria`, and `coding_profile`."
            ),
        )

    def _build_viewpoint_prompt(
        self,
        contract: PromptContract,
        *,
        brief: MissionBrief,
        strategic_intent: StrategicIntent | None,
        revision_comments: tuple[str, ...],
        prior_cards: tuple[ViewpointCard, ...],
    ) -> str:
        return self._join_sections(
            f"Objective:\n{contract.objective}",
            f"Allowed inputs:\n{self._render_list(contract.allowed_inputs)}",
            f"Forbidden behaviors:\n{self._render_list(contract.forbidden_behaviors)}",
            "Required output JSON fields:\n"
            + self._render_contract_schema(contract),
            self._render_strategic_intent_section(strategic_intent),
            "Mission brief:\n" + json.dumps(brief.model_dump(mode="json"), indent=2),
            self._render_revision_section(revision_comments),
            self._render_prior_cards(prior_cards),
            "Return one JSON object and do not wrap it in markdown fences.",
        )

    def _build_decider_prompt(
        self,
        contract: PromptContract,
        *,
        brief: MissionBrief,
        cards: tuple[ViewpointCard, ...],
        revision_comments: tuple[str, ...],
    ) -> str:
        return self._join_sections(
            f"Objective:\n{contract.objective}",
            f"Allowed inputs:\n{self._render_list(contract.allowed_inputs)}",
            f"Forbidden behaviors:\n{self._render_list(contract.forbidden_behaviors)}",
            "Required output JSON fields:\n"
            + self._render_contract_schema(contract),
            "Mission brief:\n" + json.dumps(brief.model_dump(mode="json"), indent=2),
            "Viewpoint cards:\n" + json.dumps(
                [card.model_dump(mode="json") for card in cards],
                indent=2,
            ),
            (
                "Module output contract:\n"
                "- Emit `modules` as stable `snake_case` identifiers only.\n"
                "- Prefer module names already grounded in the raw request, mission brief, or "
                "viewpoint evidence.\n"
                "- Keep product modules tied to named user-facing surfaces in the approved "
                "slice.\n"
                "- Do not elevate internal control or approval infrastructure such as "
                "`gates` or `governance` into product scope unless the request explicitly "
                "names them as deliverable surfaces.\n"
                "- If a scope naturally spans multiple concerns, output multiple adjacent "
                "modules instead of one omnibus label.\n"
                "- Do not invent speculative top-level package names that bundle several nouns "
                "into a new surface."
            ),
            self._render_revision_section(revision_comments),
            "Choose one winning option and return one JSON object only.",
        )

    def _build_strategic_prompt(
        self,
        contract: StrategicPromptContract,
        *,
        raw_request: str,
        coding_profile: CodingProfile,
        revision_comments: tuple[str, ...],
        prior_cards: tuple[StrategicViewpointCard, ...],
    ) -> str:
        return self._join_sections(
            f"Objective:\n{contract.objective}",
            f"Allowed inputs:\n{self._render_list(contract.allowed_inputs)}",
            f"Forbidden behaviors:\n{self._render_list(contract.forbidden_behaviors)}",
            "Required output JSON fields:\n"
            + self._render_strategic_contract_schema(contract),
            f"Raw request:\n{raw_request}",
            "Baseline coding profile:\n"
            + json.dumps(coding_profile.model_dump(mode="json"), indent=2),
            self._render_revision_section(revision_comments),
            self._render_prior_strategic_cards(prior_cards),
            "Return one JSON object and do not wrap it in markdown fences.",
        )

    def _build_system_prompt(
        self,
        contract: PromptContract,
        *,
        extra_instruction: str,
    ) -> str:
        return " ".join(
            (
                contract.system_prompt_template,
                (
                    "Output discipline: every scalar field must be one plain natural-language "
                    "string. Do not return Python list literals, JSON arrays inside strings, "
                    "pseudo-JSON prose, or double-escaped newline blobs. Only fields that are "
                    "explicitly defined as arrays may be arrays. `response_markdown` must be "
                    "one markdown string with real newlines, never an array of lines. Deduplicate "
                    "risks and keep only the highest-signal 3-5 items."
                ),
                extra_instruction,
            )
        )

    def _build_strategic_system_prompt(
        self,
        contract: StrategicPromptContract,
        *,
        extra_instruction: str,
    ) -> str:
        return " ".join(
            (
                contract.system_prompt_template,
                (
                    "Output discipline: every scalar field must be one plain natural-language "
                    "string. Do not return Python list literals, JSON arrays inside strings, "
                    "pseudo-JSON prose, or double-escaped newline blobs. Only fields that are "
                    "explicitly defined as arrays may be arrays. `response_markdown` must be "
                    "one markdown string with real newlines, never an array of lines. Deduplicate "
                    "risks and keep only the highest-signal 3-5 items."
                ),
                extra_instruction,
            )
        )

    def _generate_payload(
        self,
        *,
        role_label: str,
        prompt: str,
        system_prompt: str,
    ) -> Mapping[str, object]:
        try:
            response_text = self._provider.generate(prompt, system_prompt=system_prompt)
        except (JSONDecodeError, OSError, RuntimeError) as exc:
            raise DecisionError(f"{role_label} generation failed: {exc}") from exc
        return self._parse_payload_text(response_text, role_label=role_label)

    async def _stream_role_response(
        self,
        *,
        role_name: str,
        role_label: str,
        prompt: str,
        system_prompt: str,
        response_parts: list[str],
    ) -> AsyncIterator[DecisionStreamEvent]:
        yield {"role": role_name, "status": "starting"}
        remainder = ""
        try:
            async for chunk in self._provider.generate_stream(
                prompt,
                system_prompt=system_prompt,
            ):
                response_parts.append(chunk)
                remainder += chunk
                complete_lines, remainder = self._split_stream_lines(remainder)
                for line in complete_lines:
                    yield {"role": role_name, "content": line}
        except (JSONDecodeError, OSError, RuntimeError) as exc:
            raise DecisionError(f"{role_label} generation failed: {exc}") from exc
        for line in self._flush_stream_lines(remainder):
            yield {"role": role_name, "content": line}
        yield {"role": role_name, "status": "completed"}

    def _split_stream_lines(self, buffer: str) -> tuple[tuple[str, ...], str]:
        lines: list[str] = []
        segments = buffer.splitlines(keepends=True)
        remainder = ""
        for segment in segments:
            if segment.endswith(("\n", "\r")):
                line = self._optional_text(segment)
                if line is not None:
                    lines.append(line)
                continue
            remainder = segment
        return tuple(lines), remainder

    def _flush_stream_lines(self, remainder: str) -> tuple[str, ...]:
        tail = self._optional_text(remainder)
        if tail is None:
            return ()
        return (tail,)

    def _parse_payload_text(
        self,
        response_text: str,
        *,
        role_label: str,
    ) -> Mapping[str, object]:
        payload = self._extract_json_object(response_text, role_label=role_label)
        if not isinstance(payload, Mapping):
            raise DecisionError(f"{role_label} generation failed: response must be a JSON object")
        return payload

    def _extract_json_object(self, response_text: str, *, role_label: str) -> object:
        try:
            return json.loads(response_text)
        except JSONDecodeError:
            decoder = JSONDecoder()
            candidate: tuple[int, object] | None = None
            for index, char in enumerate(response_text):
                if char != "{":
                    continue
                try:
                    parsed, consumed = decoder.raw_decode(response_text[index:])
                except JSONDecodeError:
                    continue
                if candidate is None or consumed > candidate[0]:
                    candidate = (consumed, parsed)
            if candidate is None:
                preview = self._optional_text(response_text) or ""
                raise DecisionError(
                    f"{role_label} generation failed: response is not valid JSON: {preview[:200]}"
                ) from None
            return candidate[1]

    def _display_role(self, role_name: str) -> str:
        strategic_role = coerce_strategic_role(role_name)
        if isinstance(strategic_role, StrategicRole):
            return strategic_role.display_name
        viewpoint_role = coerce_viewpoint_role(role_name)
        if isinstance(viewpoint_role, ViewpointRole):
            return viewpoint_role.display_name
        prompt_role = coerce_prompt_contract_role(role_name)
        if isinstance(prompt_role, PromptContractRole):
            return prompt_role.display_name
        strategic_prompt_role = coerce_strategic_prompt_contract_role(role_name)
        if isinstance(strategic_prompt_role, StrategicPromptContractRole):
            return strategic_prompt_role.display_name
        normalized = role_name.replace("_", " ").strip()
        return normalized.title() if normalized else "Unknown"

    def _normalize_mission_brief_payload(
        self,
        payload: Mapping[str, object],
        *,
        raw_request: str,
        baseline_profile: CodingProfile,
    ) -> dict[str, object]:
        profile_payload = payload.get("coding_profile")
        if profile_payload is None and {"language", "runtime"} <= set(payload):
            profile_payload = {
                "language": payload.get("language"),
                "runtime": payload.get("runtime"),
                "framework": payload.get("framework"),
                "model_layer": payload.get("model_layer"),
                "test_framework": payload.get("test_framework"),
                "formatter": payload.get("formatter"),
                "linter": payload.get("linter"),
                "type_checker": payload.get("type_checker"),
                "module_structure": payload.get("module_structure"),
            }
        if profile_payload is None:
            profile_payload = baseline_profile.model_dump(mode="python")

        return {
            "goal": self._optional_text(payload.get("goal")) or raw_request,
            "in_scope": self._coerce_sequence(payload.get("in_scope")),
            "out_of_scope": self._coerce_sequence(payload.get("out_of_scope")),
            "risk_boundaries": self._coerce_sequence(payload.get("risk_boundaries")),
            "constraints": self._coerce_sequence(payload.get("constraints")),
            "deliverables": self._coerce_sequence(payload.get("deliverables")),
            "acceptance_criteria": self._coerce_sequence(
                payload.get("acceptance_criteria")
            ),
            "coding_profile": profile_payload,
        }

    def _build_viewpoint_card(
        self,
        *,
        role: ViewpointRole,
        payload: Mapping[str, object],
    ) -> ViewpointCard:
        summary = self._require_text(payload, "summary")
        recommendation = self._require_text(payload, "recommendation")
        position = self._optional_text(payload.get("position"))
        proposal = self._optional_text(payload.get("proposal"))
        implementation_path = self._coerce_sequence(payload.get("implementation_path"))
        critical_analysis = self._optional_text(payload.get("critical_analysis"))
        convergence_advice = self._optional_text(payload.get("convergence_advice"))
        response_markdown = self._coerce_markdown_text(payload.get("response_markdown"))
        evidence = self._coerce_sequence(payload.get("evidence"))
        risks = self._coerce_sequence(payload.get("risks"), limit=5)
        if response_markdown is None:
            response_markdown = self._render_viewpoint_markdown(
                role=role,
                summary=summary,
                position=position,
                proposal=proposal,
                implementation_path=implementation_path,
                critical_analysis=critical_analysis,
                convergence_advice=convergence_advice,
                recommendation=recommendation,
                evidence=evidence,
                risks=risks,
            )
        normalized = {
            "role": role,
            "summary": summary,
            "recommendation": recommendation,
            "position": position,
            "proposal": proposal,
            "implementation_path": implementation_path,
            "critical_analysis": critical_analysis,
            "convergence_advice": convergence_advice,
            "response_markdown": response_markdown,
            "evidence": evidence,
            "risks": risks,
        }
        return self._validate_model(
            ViewpointCard,
            normalized,
            context=f"{role.value} viewpoint validation failed",
        )

    def _build_strategic_card(
        self,
        *,
        role: StrategicRole,
        payload: Mapping[str, object],
    ) -> StrategicViewpointCard:
        summary = self._require_text(payload, "summary")
        recommendation = self._require_text(payload, "recommendation")
        position = self._optional_text(payload.get("position"))
        proposal = self._optional_text(payload.get("proposal"))
        implementation_path = self._coerce_sequence(payload.get("implementation_path"))
        critical_analysis = self._optional_text(payload.get("critical_analysis"))
        convergence_advice = self._optional_text(payload.get("convergence_advice"))
        response_markdown = self._coerce_markdown_text(payload.get("response_markdown"))
        evidence = self._coerce_sequence(payload.get("evidence"))
        risks = self._coerce_sequence(payload.get("risks"), limit=5)
        if response_markdown is None:
            response_markdown = self._render_strategic_markdown(
                role=role,
                summary=summary,
                position=position,
                proposal=proposal,
                implementation_path=implementation_path,
                critical_analysis=critical_analysis,
                convergence_advice=convergence_advice,
                recommendation=recommendation,
                evidence=evidence,
                risks=risks,
            )
        normalized = {
            "role": role,
            "summary": summary,
            "recommendation": recommendation,
            "position": position,
            "proposal": proposal,
            "implementation_path": implementation_path,
            "critical_analysis": critical_analysis,
            "convergence_advice": convergence_advice,
            "response_markdown": response_markdown,
            "evidence": evidence,
            "risks": risks,
        }
        return self._validate_model(
            StrategicViewpointCard,
            normalized,
            context=f"{role.value} strategic viewpoint validation failed",
        )

    def _build_strategic_intent_payload(
        self,
        payload: Mapping[str, object],
        *,
        raw_request: str,
        baseline_profile: CodingProfile,
        revision_comments: tuple[str, ...],
    ) -> dict[str, object]:
        lowered_request = raw_request.lower()
        target_users = self._coerce_sequence(
            payload.get("target_users")
        ) or self._infer_target_users(lowered_request)
        hard_constraints = self._coerce_sequence(payload.get("hard_constraints")) or tuple(
            dict.fromkeys(
                (
                    *self._build_constraints(baseline_profile, lowered_request, revision_comments),
                    "two_stage_human_approval",
                )
            )
        )
        return {
            "goal": self._optional_text(payload.get("goal")) or raw_request,
            "mission_intent": self._require_text(payload, "mission_intent"),
            "target_users": target_users,
            "user_value": self._require_text(payload, "user_value"),
            "success_criteria": self._coerce_sequence(payload.get("success_criteria")),
            "risk_budget": self._coerce_sequence(payload.get("risk_budget")),
            "non_goals": self._coerce_sequence(payload.get("non_goals")),
            "hard_constraints": hard_constraints,
            "revision_comments": revision_comments,
        }

    def _normalize_option_memo_payload(
        self,
        payload: Mapping[str, object],
    ) -> dict[str, object]:
        return {
            "recommended_option": self._require_text(payload, "recommended_option"),
            "rationale": self._require_text(payload, "rationale"),
            "risks": self._coerce_sequence(payload.get("risks"), limit=5),
            "modules": self._normalize_product_modules(
                self._coerce_sequence(payload.get("modules"))
            ),
            "rejected_options": self._coerce_sequence(payload.get("rejected_options")),
        }

    def _validate_model(
        self,
        model_type: type[ModelT],
        payload: Mapping[str, object],
        *,
        context: str,
    ) -> ModelT:
        try:
            return model_type.model_validate(payload)
        except ValidationError as exc:
            raise DecisionError(f"{context}: {exc}") from exc

    def _require_text(self, payload: Mapping[str, object], field: str) -> str:
        value = self._optional_text(payload.get(field))
        if value is None:
            raise DecisionError(f"missing required field `{field}` in LLM response")
        return value

    def _optional_text(self, value: object) -> str | None:
        if value is None:
            return None
        if isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray):
            sequence = self._normalize_sequence_items(value)
            if sequence:
                return "; ".join(sequence)
        if not isinstance(value, str):
            value = str(value)
        normalized = value.strip()
        parsed_sequence = self._parse_stringified_sequence(normalized)
        if parsed_sequence:
            return "; ".join(parsed_sequence)
        normalized = self._normalize_scalar_text(normalized)
        return normalized or None

    def _coerce_markdown_text(self, value: object) -> str | None:
        if value is None:
            return None
        if isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray):
            parts = self._normalize_sequence_items(value)
            return "\n".join(parts) if parts else None
        if not isinstance(value, str):
            value = str(value)
        normalized = value.strip()
        parsed_sequence = self._parse_stringified_sequence(normalized)
        if parsed_sequence:
            normalized = "\n".join(parsed_sequence)
        normalized = self._strip_markdown_fences(self._normalize_multiline_text(normalized))
        return normalized or None

    def _coerce_sequence(
        self,
        value: object,
        *,
        limit: int | None = None,
    ) -> tuple[str, ...]:
        if value is None:
            return ()
        if isinstance(value, str):
            parsed_sequence = self._parse_stringified_sequence(value)
            if parsed_sequence:
                return self._dedupe_items(parsed_sequence, limit=limit)
            lines = [item.strip(" -") for item in value.splitlines()]
            return self._dedupe_items(tuple(item for item in lines if item), limit=limit)
        if isinstance(value, Sequence) and not isinstance(value, bytes | bytearray):
            return self._dedupe_items(self._normalize_sequence_items(value), limit=limit)
        text = self._optional_text(value)
        return self._dedupe_items((text,) if text is not None else (), limit=limit)

    def _normalize_sequence_items(self, value: Sequence[object]) -> tuple[str, ...]:
        normalized: list[str] = []
        for item in value:
            if isinstance(item, Sequence) and not isinstance(item, str | bytes | bytearray):
                normalized.extend(self._normalize_sequence_items(item))
                continue
            if isinstance(item, str):
                parsed_sequence = self._parse_stringified_sequence(item)
                if parsed_sequence:
                    normalized.extend(parsed_sequence)
                    continue
            text = self._optional_text(item)
            if text is not None:
                normalized.append(text)
        return self._dedupe_items(tuple(normalized))

    def _parse_stringified_sequence(self, value: str) -> tuple[str, ...] | None:
        normalized = value.strip()
        if len(normalized) < 2:
            return None
        if normalized[0] not in "[(" or normalized[-1] not in "])":
            return None
        for parser in (json.loads, literal_eval):
            try:
                parsed = parser(normalized)
            except (JSONDecodeError, SyntaxError, ValueError, TypeError):
                continue
            if isinstance(parsed, Sequence) and not isinstance(parsed, str | bytes | bytearray):
                items = tuple(
                    text
                    for item in parsed
                    if (text := self._coerce_scalar_text(item)) is not None
                )
                if items:
                    return items
        return None

    def _coerce_scalar_text(self, value: object) -> str | None:
        if value is None:
            return None
        text = value if isinstance(value, str) else str(value)
        normalized = self._normalize_scalar_text(text.strip())
        return normalized or None

    def _normalize_scalar_text(self, value: str) -> str:
        if not value:
            return ""
        normalized = value.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", " ")
        if "\n" in normalized:
            normalized = " ".join(
                segment.strip() for segment in normalized.splitlines() if segment.strip()
            )
        return " ".join(normalized.split())

    def _normalize_multiline_text(self, value: str) -> str:
        if not value:
            return ""
        normalized = value.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", " ")
        lines = [line.rstrip() for line in normalized.splitlines()]
        return "\n".join(line for line in lines if line.strip()).strip()

    def _strip_markdown_fences(self, value: str) -> str:
        normalized = value.strip()
        if normalized.startswith("```") and normalized.endswith("```"):
            inner = normalized.split("\n", 1)
            if len(inner) == 2:
                normalized = inner[1]
            if normalized.endswith("```"):
                normalized = normalized[: -len("```")]
        return normalized.strip()

    def _dedupe_items(
        self,
        items: Sequence[str],
        *,
        limit: int | None = None,
    ) -> tuple[str, ...]:
        deduped = tuple(dict.fromkeys(item.strip() for item in items if item and item.strip()))
        if limit is None:
            return deduped
        return deduped[:limit]

    def _normalize_product_modules(
        self,
        modules: Sequence[str],
    ) -> tuple[str, ...]:
        normalized_modules = tuple(
            module_name
            for module in modules
            if (module_name := self._normalize_module_name(module)) is not None
        )
        filtered_modules = tuple(
            module_name
            for module_name in normalized_modules
            if not any(
                fragment in module_name
                for fragment in _ARCHITECTURE_ONLY_PRODUCT_MODULE_FRAGMENTS
            )
        )
        return filtered_modules or normalized_modules

    def _normalize_module_name(self, value: str) -> str | None:
        normalized = re.sub(r"[^a-z0-9_]+", "_", value.strip().lower().replace("-", "_"))
        normalized = re.sub(r"_+", "_", normalized).strip("_")
        return normalized or None

    def _normalize_revision_comments(self, revision_comments: tuple[str, ...]) -> tuple[str, ...]:
        stripped = tuple(comment.strip() for comment in revision_comments if comment.strip())
        if not stripped:
            return ()
        return (stripped[-1], *stripped[:-1])

    def _render_contract_schema(self, contract: PromptContract) -> str:
        return self._render_schema_fields(
            (field.field, field.description) for field in contract.required_output_schema
        )

    def _render_strategic_contract_schema(
        self,
        contract: StrategicPromptContract,
    ) -> str:
        return self._render_schema_fields(
            (field.field, field.description) for field in contract.required_output_schema
        )

    def _render_schema_fields(
        self,
        fields: Iterable[tuple[str, str]],
    ) -> str:
        return "\n".join(f"- {name}: {description}" for name, description in fields)

    def _render_prior_cards(self, prior_cards: tuple[ViewpointCard, ...]) -> str:
        if not prior_cards:
            return ""
        return "Prior viewpoint cards:\n" + json.dumps(
            [card.model_dump(mode="json") for card in prior_cards],
            indent=2,
        )

    def _render_prior_strategic_cards(
        self,
        prior_cards: tuple[StrategicViewpointCard, ...],
    ) -> str:
        if not prior_cards:
            return ""
        return "Prior strategic cards:\n" + json.dumps(
            [card.model_dump(mode="json") for card in prior_cards],
            indent=2,
        )

    def _render_strategic_intent_section(
        self,
        strategic_intent: StrategicIntent | None,
    ) -> str:
        if strategic_intent is None:
            return ""
        return "Strategic intent:\n" + json.dumps(
            strategic_intent.model_dump(mode="json"),
            indent=2,
        )

    def _render_revision_section(self, revision_comments: tuple[str, ...]) -> str:
        if not revision_comments:
            return "Revision comments:\n- none"
        return "Revision comments (latest first):\n" + self._render_list(revision_comments)

    def _render_list(self, items: Sequence[str]) -> str:
        return "\n".join(f"- {item}" for item in items)

    def _join_sections(self, *sections: str) -> str:
        return "\n\n".join(section for section in sections if section)

    def _render_viewpoint_markdown(
        self,
        *,
        role: ViewpointRole,
        summary: str,
        position: object,
        proposal: object,
        implementation_path: object,
        critical_analysis: object,
        convergence_advice: object,
        recommendation: str,
        evidence: object,
        risks: object,
    ) -> str:
        path_lines = self._markdown_list(self._coerce_sequence(implementation_path))
        evidence_lines = self._markdown_list(self._coerce_sequence(evidence))
        risk_lines = self._markdown_list(self._coerce_sequence(risks))
        return (
            f"# {role.display_name} View\n\n"
            f"## Summary\n{summary}\n\n"
            f"## Position\n{self._optional_text(position) or 'Not provided.'}\n\n"
            f"## Proposal\n{self._optional_text(proposal) or 'Not provided.'}\n\n"
            f"## Implementation Path\n{path_lines}\n\n"
            f"## Critical Analysis\n"
            f"{self._optional_text(critical_analysis) or 'Not provided.'}\n\n"
            f"## Convergence Advice\n"
            f"{self._optional_text(convergence_advice) or 'Not provided.'}\n\n"
            f"## Recommendation\n{recommendation}\n\n"
            f"## Evidence\n{evidence_lines}\n\n"
            f"## Risks\n{risk_lines}\n"
        )

    def _render_strategic_markdown(
        self,
        *,
        role: StrategicRole,
        summary: str,
        position: object,
        proposal: object,
        implementation_path: object,
        critical_analysis: object,
        convergence_advice: object,
        recommendation: str,
        evidence: object,
        risks: object,
    ) -> str:
        path_lines = self._markdown_list(self._coerce_sequence(implementation_path))
        evidence_lines = self._markdown_list(self._coerce_sequence(evidence))
        risk_lines = self._markdown_list(self._coerce_sequence(risks))
        return (
            f"# {role.display_name}\n\n"
            f"## Summary\n{summary}\n\n"
            f"## Position\n{self._optional_text(position) or 'Not provided.'}\n\n"
            f"## Proposal\n{self._optional_text(proposal) or 'Not provided.'}\n\n"
            f"## Implementation Path\n{path_lines}\n\n"
            f"## Critical Analysis\n"
            f"{self._optional_text(critical_analysis) or 'Not provided.'}\n\n"
            f"## Convergence Advice\n"
            f"{self._optional_text(convergence_advice) or 'Not provided.'}\n\n"
            f"## Recommendation\n{recommendation}\n\n"
            f"## Evidence\n{evidence_lines}\n\n"
            f"## Risks\n{risk_lines}\n"
        )

    def _build_constraints(
        self,
        profile: CodingProfile,
        lowered_request: str,
        revision_comments: tuple[str, ...],
    ) -> tuple[str, ...]:
        constraints = [
            "package_by_business",
            "human_in_the_loop",
            "tests_required",
            "process_doc_required",
            f"language={profile.language}",
            f"runtime={profile.runtime}",
            f"module_structure={profile.module_structure}",
        ]
        if profile.framework:
            constraints.append(f"framework={profile.framework}")
        if "api" in lowered_request or "service" in lowered_request:
            constraints.append("public_contracts_must_be_explicit")
        if revision_comments:
            constraints.append("human_revision_guidance_applied")
        return tuple(dict.fromkeys(constraints))

    def _infer_target_users(self, lowered_request: str) -> tuple[str, ...]:
        users: list[str] = ["founder or approving operator"]
        if "cli" in lowered_request or "tui" in lowered_request:
            users.append("single local operator")
        if "api" in lowered_request or "service" in lowered_request:
            users.append("integrating developer or system consumer")
        return tuple(dict.fromkeys(users))

    def _markdown_list(self, items: tuple[str, ...]) -> str:
        if not items:
            return "- None"
        return "\n".join(f"- {item}" for item in items)
