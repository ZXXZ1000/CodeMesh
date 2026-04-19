from __future__ import annotations

import json
from ast import literal_eval
from collections.abc import Mapping, Sequence
from json import JSONDecodeError, JSONDecoder

from pydantic import ValidationError

from codemesh.architecture.models import (
    ArchitectureBundle,
    ArchitecturePromptContract,
    ArchitectureRole,
    ArchitectureViewpointCard,
    OssLeverageMemo,
)
from codemesh.architecture.service import PROMPT_CONTRACTS, ArchitectureError
from codemesh.decision import MissionBrief, OptionMemo, ProductDocument
from codemesh.llm import LlmProvider
from codemesh.planning import ArchitectureDocument, PlanningService, PlanTemplate


class LlmArchitectureStrategy:
    """LLM-backed strategy for the L3 architecture viewpoints."""

    def __init__(
        self,
        provider: LlmProvider,
        *,
        planning_service: PlanningService | None = None,
    ) -> None:
        self._provider = provider
        self._planning_service = planning_service or PlanningService()
        self._contracts = {contract.role: contract for contract in PROMPT_CONTRACTS}

    def build_bundle(
        self,
        *,
        product_document: ProductDocument,
        mission_brief: MissionBrief,
        option_memo: OptionMemo,
        modules: tuple[str, ...],
        product_document_ref: str | None = None,
        plan_template: PlanTemplate | str | None = None,
        revision_comments: tuple[str, ...] = (),
    ) -> ArchitectureBundle:
        normalized_revisions = self._normalize_revision_comments(revision_comments)
        architecture_document = self._planning_service.build_architecture_document(
            product_document=product_document,
            mission_brief=mission_brief,
            option_memo=option_memo,
            modules=modules,
            product_document_ref=product_document_ref,
            plan_template=plan_template,
        )
        cards = self.collect_viewpoints(
            product_document=product_document,
            mission_brief=mission_brief,
            option_memo=option_memo,
            architecture_document=architecture_document,
            revision_comments=normalized_revisions,
        )
        oss_leverage_memo = self._build_oss_leverage_memo(
            product_document=product_document,
            option_memo=option_memo,
            cards=cards,
            revision_comments=normalized_revisions,
        )
        return ArchitectureBundle(
            oss_leverage_memo=oss_leverage_memo,
            architecture_document=architecture_document,
            cards=cards,
        )

    def collect_viewpoints(
        self,
        *,
        product_document: ProductDocument,
        mission_brief: MissionBrief,
        option_memo: OptionMemo,
        architecture_document: ArchitectureDocument,
        revision_comments: tuple[str, ...] = (),
    ) -> tuple[ArchitectureViewpointCard, ...]:
        normalized_revisions = self._normalize_revision_comments(revision_comments)
        cards: list[ArchitectureViewpointCard] = []
        for role in (
            ArchitectureRole.OPEN_SOURCE_LEVERAGE_ANALYST,
            ArchitectureRole.SYSTEM_ARCHITECT,
            ArchitectureRole.DOMAIN_BOUNDARY_ARCHITECT,
            ArchitectureRole.DATA_API_ARCHITECT,
            ArchitectureRole.RELIABILITY_SECURITY_ARCHITECT,
            ArchitectureRole.DELIVERY_ARCHITECT,
            ArchitectureRole.ARCHITECTURE_INTEGRATOR,
        ):
            contract = self._contracts[role]
            payload = self._generate_payload(
                role_label=role.value,
                prompt=self._build_role_prompt(
                    contract,
                    product_document=product_document,
                    mission_brief=mission_brief,
                    option_memo=option_memo,
                    architecture_document=architecture_document,
                    revision_comments=normalized_revisions,
                    prior_cards=tuple(cards),
                ),
                system_prompt=self._build_system_prompt(
                    contract,
                    extra_instruction=(
                        "Return one JSON object only. `evidence` and `risks` must be "
                        "JSON arrays of strings. `response_markdown` should be a concise "
                        "review note for a human architecture approver."
                    ),
                ),
            )
            cards.append(self._build_card(role=role, payload=payload))
        return tuple(cards)

    def _build_oss_leverage_memo(
        self,
        *,
        product_document: ProductDocument,
        option_memo: OptionMemo,
        cards: tuple[ArchitectureViewpointCard, ...],
        revision_comments: tuple[str, ...],
    ) -> OssLeverageMemo:
        leverage_card = next(
            (
                card
                for card in cards
                if card.role is ArchitectureRole.OPEN_SOURCE_LEVERAGE_ANALYST
            ),
            None,
        )
        candidate_components = (
            leverage_card.evidence
            if leverage_card is not None and leverage_card.evidence
            else tuple(f"module:{module}" for module in option_memo.modules)
        )
        risks = leverage_card.risks if leverage_card is not None else ()
        return OssLeverageMemo(
            decision=(
                leverage_card.summary
                if leverage_card is not None
                else "reuse_or_vendor_if_real_candidate_passes_review_else_rebuild"
            ),
            rationale=(
                leverage_card.recommendation
                if leverage_card is not None
                else "No explicit OSS leverage card was produced."
            ),
            candidate_components=candidate_components,
            license_risks=tuple(
                risk for risk in risks if "license" in risk.lower()
            ),
            maturity_risks=tuple(
                risk for risk in risks if "maturity" in risk.lower() or "adoption" in risk.lower()
            ),
            extensibility_notes=tuple(
                dict.fromkeys(
                    (
                        "approved modules: "
                        + ", ".join(
                            product_document.recommended_modules or option_memo.modules
                        ),
                        *(
                            candidate_components[:2]
                            if candidate_components
                            else ("no explicit OSS candidate list",)
                        ),
                    )
                )
            ),
            revision_comments=revision_comments,
        )

    def _build_role_prompt(
        self,
        contract: ArchitecturePromptContract,
        *,
        product_document: ProductDocument,
        mission_brief: MissionBrief,
        option_memo: OptionMemo,
        architecture_document: ArchitectureDocument,
        revision_comments: tuple[str, ...],
        prior_cards: tuple[ArchitectureViewpointCard, ...],
    ) -> str:
        return self._join_sections(
            f"Objective:\n{contract.objective}",
            f"Allowed inputs:\n{self._render_list(contract.allowed_inputs)}",
            f"Forbidden behaviors:\n{self._render_list(contract.forbidden_behaviors)}",
            "Required output JSON fields:\n"
            + self._render_schema_fields(contract.required_output_schema),
            "Approved product document:\n"
            + json.dumps(product_document.model_dump(mode="json"), indent=2),
            "Mission brief:\n" + json.dumps(mission_brief.model_dump(mode="json"), indent=2),
            "Approved option memo:\n" + json.dumps(option_memo.model_dump(mode="json"), indent=2),
            "Deterministic architecture document:\n"
            + json.dumps(architecture_document.model_dump(mode="json"), indent=2),
            (
                "Architecture constraint:\n"
                "- Treat `approved_product_modules` as the frozen product scope anchor.\n"
                "- Treat `recommended_modules` plus module responsibilities as the current "
                "execution decomposition.\n"
                "- If execution modules are not explicitly traceable to approved product "
                "modules, call it out instead of silently approving it.\n"
                "- You may critique it, point out risks, and recommend tightening.\n"
                "- You must stay inside the approved product scope and avoid speculative rewrites."
            ),
            self._render_revision_section(revision_comments),
            self._render_prior_cards(prior_cards),
            "Return one JSON object and do not wrap it in markdown fences.",
        )

    def _build_system_prompt(
        self,
        contract: ArchitecturePromptContract,
        *,
        extra_instruction: str,
    ) -> str:
        return f"{contract.system_prompt_template} {extra_instruction}"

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
            raise ArchitectureError(f"{role_label} generation failed: {exc}") from exc
        return self._parse_payload_text(response_text, role_label=role_label)

    def _parse_payload_text(
        self,
        response_text: str,
        *,
        role_label: str,
    ) -> Mapping[str, object]:
        payload = self._extract_json_object(response_text, role_label=role_label)
        if not isinstance(payload, Mapping):
            raise ArchitectureError(
                f"{role_label} generation failed: response must be a JSON object"
            )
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
                raise ArchitectureError(
                    f"{role_label} generation failed: response is not valid JSON: "
                    f"{preview[:200]}"
                ) from None
            return candidate[1]

    def _build_card(
        self,
        *,
        role: ArchitectureRole,
        payload: Mapping[str, object],
    ) -> ArchitectureViewpointCard:
        summary = self._require_text(payload, "summary")
        recommendation = self._require_text(payload, "recommendation")
        response_markdown = self._optional_text(payload.get("response_markdown"))
        evidence = self._coerce_sequence(payload.get("evidence"))
        risks = self._coerce_sequence(payload.get("risks"))
        if response_markdown is None:
            response_markdown = self._render_markdown(
                role=role,
                summary=summary,
                recommendation=recommendation,
                evidence=evidence,
                risks=risks,
            )
        try:
            return ArchitectureViewpointCard.model_validate(
                {
                    "role": role,
                    "summary": summary,
                    "recommendation": recommendation,
                    "response_markdown": response_markdown,
                    "evidence": evidence,
                    "risks": risks,
                }
            )
        except ValidationError as exc:
            raise ArchitectureError(f"{role.value} viewpoint validation failed: {exc}") from exc

    def _require_text(self, payload: Mapping[str, object], field: str) -> str:
        value = self._optional_text(payload.get(field))
        if value is None:
            raise ArchitectureError(f"missing required field `{field}` in LLM response")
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
        return normalized or None

    def _coerce_sequence(self, value: object) -> tuple[str, ...]:
        if value is None:
            return ()
        if isinstance(value, str):
            parsed_sequence = self._parse_stringified_sequence(value)
            if parsed_sequence:
                return parsed_sequence
            lines = [item.strip(" -") for item in value.splitlines()]
            return tuple(item for item in lines if item)
        if isinstance(value, Sequence) and not isinstance(value, bytes | bytearray):
            return self._normalize_sequence_items(value)
        text = self._optional_text(value)
        return (text,) if text is not None else ()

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
            text = self._coerce_scalar_text(item)
            if text is not None:
                normalized.append(text)
        return tuple(normalized)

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
        normalized = text.strip()
        return normalized or None

    def _normalize_revision_comments(self, revision_comments: tuple[str, ...]) -> tuple[str, ...]:
        stripped = tuple(comment.strip() for comment in revision_comments if comment.strip())
        if not stripped:
            return ()
        return (stripped[-1], *stripped[:-1])

    def _render_schema_fields(self, fields: Sequence[str]) -> str:
        return "\n".join(f"- {field}" for field in fields)

    def _render_revision_section(self, revision_comments: tuple[str, ...]) -> str:
        if not revision_comments:
            return "Revision comments:\n- none"
        return "Revision comments (latest first):\n" + self._render_list(revision_comments)

    def _render_prior_cards(
        self,
        prior_cards: tuple[ArchitectureViewpointCard, ...],
    ) -> str:
        if not prior_cards:
            return ""
        return "Prior architecture cards:\n" + json.dumps(
            [card.model_dump(mode="json") for card in prior_cards],
            indent=2,
        )

    def _render_list(self, items: Sequence[str]) -> str:
        return "\n".join(f"- {item}" for item in items)

    def _join_sections(self, *sections: str) -> str:
        return "\n\n".join(section for section in sections if section)

    def _render_markdown(
        self,
        *,
        role: ArchitectureRole,
        summary: str,
        recommendation: str,
        evidence: tuple[str, ...],
        risks: tuple[str, ...],
    ) -> str:
        title = role.value.replace("_", " ").title()
        return (
            f"# {title}\n\n"
            f"## Summary\n{summary}\n\n"
            f"## Recommendation\n{recommendation}\n\n"
            f"## Evidence\n{self._markdown_list(evidence)}\n\n"
            f"## Risks\n{self._markdown_list(risks)}\n"
        )

    def _markdown_list(self, items: tuple[str, ...]) -> str:
        if not items:
            return "- None"
        return "\n".join(f"- {item}" for item in items)
