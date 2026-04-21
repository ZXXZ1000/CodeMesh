from __future__ import annotations

import json
from ast import literal_eval
from collections.abc import Mapping, Sequence
from json import JSONDecodeError, JSONDecoder

from pydantic import ValidationError

from codemesh.architecture.models import (
    ArchitectureApprovalVerdict,
    ArchitectureBundle,
    ArchitecturePromptContract,
    ArchitectureRole,
    ArchitectureViewpointCard,
    OssLeverageMemo,
)
from codemesh.architecture.service import (
    PROMPT_CONTRACTS,
    ArchitectureError,
    ArchitectureProgressCallback,
)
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
        progress_callback: ArchitectureProgressCallback | None = None,
    ) -> ArchitectureBundle:
        normalized_revisions = self._normalize_revision_comments(revision_comments)
        self._emit_progress(
            progress_callback,
            role_id="architecture_document_compiler",
            role_name="Architecture Document Compiler",
            status="started",
        )
        architecture_document = self._planning_service.build_architecture_document(
            product_document=product_document,
            mission_brief=mission_brief,
            option_memo=option_memo,
            modules=modules,
            product_document_ref=product_document_ref,
            plan_template=plan_template,
        )
        self._emit_progress(
            progress_callback,
            role_id="architecture_document_compiler",
            role_name="Architecture Document Compiler",
            status="completed",
        )
        cards = self.collect_viewpoints(
            product_document=product_document,
            mission_brief=mission_brief,
            option_memo=option_memo,
            architecture_document=architecture_document,
            revision_comments=normalized_revisions,
            progress_callback=progress_callback,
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
        progress_callback: ArchitectureProgressCallback | None = None,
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
            self._emit_progress(
                progress_callback,
                role_id=role.value,
                role_name=role.value,
                status="started",
            )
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
            self._emit_progress(
                progress_callback,
                role_id=role.value,
                role_name=role.value,
                status="completed",
            )
        return tuple(cards)

    @staticmethod
    def _emit_progress(
        progress_callback: ArchitectureProgressCallback | None,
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
                "- Use approval language, not planning template ids or compiler-like labels.\n"
                "- State architecture invariants directly when they are needed to justify "
                "approval.\n"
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
        return " ".join(
            (
                contract.system_prompt_template,
                (
                    "Output discipline: every scalar field must be one plain natural-language "
                    "string. Do not return Python list literals, JSON arrays inside strings, "
                    "pseudo-JSON prose, or escaped newline blobs. Only fields explicitly "
                    "described as arrays may be arrays. `response_markdown` must be one "
                    "markdown string with real newlines. Deduplicate risks and keep only the "
                    "highest-signal 3-5 items."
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
        response_markdown = self._coerce_markdown_text(payload.get("response_markdown"))
        evidence = self._coerce_sequence(payload.get("evidence"))
        risks = self._coerce_sequence(payload.get("risks"), limit=5)
        approval_verdict = self._coerce_approval_verdict(payload.get("approval_verdict"))
        blocking_items = self._coerce_sequence(payload.get("blocking_items"), limit=5)
        must_fix_before_freeze = self._coerce_sequence(
            payload.get("must_fix_before_freeze"),
            limit=5,
        )
        if role == ArchitectureRole.ARCHITECTURE_INTEGRATOR:
            blocking_items = self._normalize_review_items(blocking_items)
            must_fix_before_freeze = self._normalize_review_items(must_fix_before_freeze)
            approval_verdict = self._infer_integrator_approval_verdict(
                explicit_verdict=approval_verdict,
                summary=summary,
                recommendation=recommendation,
                response_markdown=response_markdown,
                blocking_items=blocking_items,
                must_fix_before_freeze=must_fix_before_freeze,
            )
        if response_markdown is None:
            response_markdown = self._render_markdown(
                role=role,
                summary=summary,
                recommendation=recommendation,
                evidence=evidence,
                risks=risks,
                approval_verdict=approval_verdict,
                blocking_items=blocking_items,
                must_fix_before_freeze=must_fix_before_freeze,
            )
        try:
            return ArchitectureViewpointCard.model_validate(
                {
                    "role": role,
                    "summary": summary,
                    "recommendation": recommendation,
                    "approval_verdict": approval_verdict,
                    "blocking_items": blocking_items,
                    "must_fix_before_freeze": must_fix_before_freeze,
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
            text = self._coerce_scalar_text(item)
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

    def _coerce_approval_verdict(
        self,
        value: object,
    ) -> ArchitectureApprovalVerdict | None:
        normalized = self._optional_text(value)
        if normalized is None:
            return None
        lowered = normalized.lower()
        if lowered in {"approve", "approved", "ready", "ready_for_approval"}:
            return ArchitectureApprovalVerdict.APPROVE
        if lowered in {"revise", "revision", "rework", "not_ready", "not ready", "partial"}:
            return ArchitectureApprovalVerdict.REVISE
        if lowered in {"reject", "rejected", "block", "blocked"}:
            return ArchitectureApprovalVerdict.REJECT
        return None

    def _normalize_review_items(self, items: tuple[str, ...]) -> tuple[str, ...]:
        if len(items) != 1:
            return items
        normalized = self._normalize_scalar_text(items[0]).lower().strip(" .:")
        empty_prefixes = (
            "none",
            "no blockers",
            "no blocking items",
            "no blocking item",
            "no blocking issues",
            "no must fix",
            "no must-fix",
            "no fixes required",
            "nothing to fix",
        )
        if any(
            self._matches_empty_review_prefix(normalized, prefix)
            for prefix in empty_prefixes
        ):
            return ()
        return items

    @staticmethod
    def _matches_empty_review_prefix(normalized: str, prefix: str) -> bool:
        return normalized == prefix or normalized.startswith(
            (f"{prefix} ", f"{prefix}.", f"{prefix}:", f"{prefix};")
        )

    def _infer_integrator_approval_verdict(
        self,
        *,
        explicit_verdict: ArchitectureApprovalVerdict | None,
        summary: str,
        recommendation: str,
        response_markdown: str | None,
        blocking_items: tuple[str, ...],
        must_fix_before_freeze: tuple[str, ...],
    ) -> ArchitectureApprovalVerdict | None:
        if explicit_verdict is not None:
            return explicit_verdict
        verdict_sections = []
        if response_markdown:
            verdict_sections.append(response_markdown)
        verdict_sections.extend((summary, recommendation))
        combined = "\n".join(section for section in verdict_sections if section).lower()
        if not combined:
            return None
        if "reject" in combined or "rejected" in combined or "blocked" in combined:
            return ArchitectureApprovalVerdict.REJECT
        if (
            "revise" in combined
            or "revision" in combined
            or "rework" in combined
            or "not ready" in combined
        ):
            return ArchitectureApprovalVerdict.REVISE
        if not blocking_items and not must_fix_before_freeze and (
            "approved" in combined
            or "approve the frozen" in combined
            or "ready for approval" in combined
            or "no blocking items remain" in combined
        ):
            return ArchitectureApprovalVerdict.APPROVE
        return None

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
        approval_verdict: ArchitectureApprovalVerdict | None = None,
        blocking_items: tuple[str, ...] = (),
        must_fix_before_freeze: tuple[str, ...] = (),
    ) -> str:
        title = role.value.replace("_", " ").title()
        verdict_section = (
            f"## Approval Verdict\n{approval_verdict.value}\n\n"
            if approval_verdict is not None
            else ""
        )
        blocking_section = (
            f"## Blocking Items\n{self._markdown_list(blocking_items)}\n\n"
            if blocking_items
            else ""
        )
        must_fix_section = (
            f"## Must Fix Before Freeze\n{self._markdown_list(must_fix_before_freeze)}\n\n"
            if must_fix_before_freeze
            else ""
        )
        return (
            f"# {title}\n\n"
            f"## Summary\n{summary}\n\n"
            f"## Recommendation\n{recommendation}\n\n"
            f"{verdict_section}"
            f"{blocking_section}"
            f"{must_fix_section}"
            f"## Evidence\n{self._markdown_list(evidence)}\n\n"
            f"## Risks\n{self._markdown_list(risks)}\n"
        )

    def _markdown_list(self, items: tuple[str, ...]) -> str:
        if not items:
            return "- None"
        return "\n".join(f"- {item}" for item in items)
