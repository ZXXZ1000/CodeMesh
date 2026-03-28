from __future__ import annotations

from codemesh.artifacts import CodingProfile
from codemesh.decision.models import (
    DecisionBundle,
    MissionBrief,
    OptionMemo,
    ViewpointCard,
    ViewpointRole,
)


class DecisionError(RuntimeError):
    pass


class DecisionService:
    def build_mission_brief(
        self,
        raw_request: str,
        coding_profile: CodingProfile | None = None,
        revision_comments: tuple[str, ...] = (),
    ) -> MissionBrief:
        normalized_request = raw_request.strip()
        if not normalized_request:
            raise DecisionError("raw_request must not be empty")

        profile = coding_profile or CodingProfile(language="python", runtime="3.11")
        normalized_revisions = self._normalize_revision_comments(revision_comments)
        decision_input = self._compose_decision_input(normalized_request, normalized_revisions)
        lowered_request = decision_input.lower()
        return MissionBrief(
            goal=normalized_request,
            constraints=self._build_constraints(profile, lowered_request, normalized_revisions),
            deliverables=self._build_deliverables(lowered_request),
            acceptance_criteria=self._build_acceptance_criteria(lowered_request),
            coding_profile=profile,
        )

    def collect_viewpoints(
        self,
        mission_brief: MissionBrief,
        revision_comments: tuple[str, ...] = (),
    ) -> tuple[ViewpointCard, ...]:
        goal = mission_brief.goal
        profile = mission_brief.coding_profile
        normalized_revisions = self._normalize_revision_comments(revision_comments)
        decision_input = self._compose_decision_input(goal, normalized_revisions)
        module_hint = self._infer_modules(decision_input)
        default_risks = self._infer_goal_risks(decision_input)
        revision_evidence = tuple(
            f"human revise: {comment}" for comment in normalized_revisions
        )
        revision_summary = self._summarize_revisions(normalized_revisions)
        return (
            ViewpointCard(
                role=ViewpointRole.STRATEGIST,
                summary=(
                    "Break the request into bounded modules, explicit contracts, "
                    "and a single first slice."
                ),
                recommendation=(
                    f"Anchor the first implementation around {module_hint[0]} "
                    "and keep the initial decision chain deterministic."
                    f"{revision_summary}"
                ),
                evidence=(
                    goal,
                    f"deliverables={', '.join(mission_brief.deliverables)}",
                    *revision_evidence,
                ),
            ),
            ViewpointCard(
                role=ViewpointRole.SCOUT,
                summary=(
                    "Prefer strong typing, immutable artifacts, and testable "
                    "service boundaries."
                ),
                recommendation=(
                    f"Use {profile.language} {profile.runtime} with "
                    f"{profile.test_framework} and {profile.module_structure} modules."
                    f"{revision_summary}"
                ),
                evidence=(
                    "existing CodeMesh contract-first architecture",
                    f"type_checker={profile.type_checker}",
                    *revision_evidence,
                ),
            ),
            ViewpointCard(
                role=ViewpointRole.EXPLORER,
                summary=(
                    "Keep room for later API and governance expansion "
                    "without blocking the first slice."
                ),
                recommendation=(
                    "Ship a minimal orchestration path first, then extend "
                    "adapters after the contracts hold."
                    f"{revision_summary}"
                ),
                evidence=revision_evidence,
                risks=default_risks[:1] or ("future integration growth may widen surface area",),
            ),
            ViewpointCard(
                role=ViewpointRole.CRITIC,
                summary="The main risks are scope drift and cross-module leakage.",
                recommendation=(
                    "Lock owned paths and keep merge strategy explicit."
                    f"{revision_summary}"
                ),
                evidence=revision_evidence,
                risks=tuple(
                    dict.fromkeys(
                        ("merge conflicts", "implicit shared abstractions", *default_risks)
                    )
                ),
            ),
        )

    def decide(
        self,
        mission_brief: MissionBrief,
        cards: tuple[ViewpointCard, ...],
        revision_comments: tuple[str, ...] = (),
    ) -> OptionMemo:
        if not cards:
            raise DecisionError("decision requires viewpoint cards")

        roles = {card.role for card in cards}
        required_roles = {
            ViewpointRole.STRATEGIST,
            ViewpointRole.SCOUT,
            ViewpointRole.EXPLORER,
            ViewpointRole.CRITIC,
        }
        missing = sorted(role.value for role in required_roles - roles)
        if missing:
            raise DecisionError(f"decision requires viewpoint cards from: {', '.join(missing)}")
        if len(roles) != len(cards):
            raise DecisionError("decision requires at most one viewpoint card per role")

        normalized_revisions = self._normalize_revision_comments(revision_comments)
        decision_input = self._compose_decision_input(mission_brief.goal, normalized_revisions)
        modules = self._infer_modules(decision_input)
        recommended_option = self._choose_recommended_option(mission_brief.goal)
        rationale = self._build_rationale(cards, normalized_revisions)
        risks = tuple(
            dict.fromkeys(
                risk
                for card in cards
                for risk in card.risks
            )
        )
        rejected_options = tuple(
            option
            for card in cards
            for option in self._rejected_options_for(card.role)
            if option != recommended_option
        )
        return OptionMemo(
            recommended_option=recommended_option,
            rationale=rationale,
            risks=risks,
            modules=modules,
            rejected_options=tuple(dict.fromkeys(rejected_options)),
        )

    def build_bundle(
        self,
        raw_request: str,
        coding_profile: CodingProfile | None = None,
        revision_comments: tuple[str, ...] = (),
    ) -> DecisionBundle:
        normalized_revisions = self._normalize_revision_comments(revision_comments)
        brief = self.build_mission_brief(
            raw_request,
            coding_profile=coding_profile,
            revision_comments=normalized_revisions,
        )
        cards = self.collect_viewpoints(brief, revision_comments=normalized_revisions)
        memo = self.decide(brief, cards, revision_comments=normalized_revisions)
        return DecisionBundle(mission_brief=brief, cards=cards, option_memo=memo)

    def _infer_modules(self, goal: str) -> tuple[str, ...]:
        lowered = goal.lower()
        modules = ["app"]
        keyword_modules = (
            (("api", "service", "http"), "api"),
            (("workflow", "orchestrat", "mission"), "missions"),
            (("decision", "brief", "memo"), "decision"),
            (("plan", "task", "contract"), "planning"),
            (("executor", "execute", "codex", "workspace", "patch"), "execution"),
            (("qa", "test", "acceptance"), "qa"),
            (("governance", "policy", "rule"), "governance"),
        )
        for keywords, module in keyword_modules:
            if any(keyword in lowered for keyword in keywords):
                modules.append(module)
        return tuple(dict.fromkeys(modules))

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

    def _build_deliverables(self, lowered_request: str) -> tuple[str, ...]:
        deliverables = [
            "mission brief",
            "viewpoint cards",
            "option memo",
            "task tree",
            "validated execution summary",
        ]
        if "api" in lowered_request or "service" in lowered_request:
            deliverables.append("service contract")
        return tuple(deliverables)

    def _build_acceptance_criteria(self, lowered_request: str) -> tuple[str, ...]:
        criteria = [
            "mission brief is generated from the raw request",
            "all four decision viewpoints are available",
            "option memo contains modules, rationale, and risks",
            "task contracts are generated",
            "execution reports are produced",
            "qa evaluation is available",
        ]
        if "api" in lowered_request or "service" in lowered_request:
            criteria.append("public-facing service boundaries are named before execution")
        return tuple(criteria)

    def _infer_goal_risks(self, goal: str) -> tuple[str, ...]:
        lowered = goal.lower()
        risks = ["scope drift"]
        if "api" in lowered or "service" in lowered:
            risks.append("api surface creep")
        if "parallel" in lowered or "concurrent" in lowered:
            risks.append("merge coordination")
        return tuple(dict.fromkeys(risks))

    def _choose_recommended_option(self, goal: str) -> str:
        lowered = goal.lower()
        if "cli" in lowered:
            return "workflow_cli_slice"
        if "api" in lowered or "service" in lowered:
            return "service_first_contract_slice"
        return "contract_first_backend_slice"

    def _build_rationale(
        self,
        cards: tuple[ViewpointCard, ...],
        revision_comments: tuple[str, ...],
    ) -> str:
        recommendations = [card.recommendation for card in cards]
        rationale = " ".join(recommendations)
        if not revision_comments:
            return rationale
        prioritized = self._prioritize_revisions(revision_comments)
        return f"{rationale} Human revise guidance: {' | '.join(prioritized)} (latest first)."

    def _normalize_revision_comments(self, revision_comments: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(comment.strip() for comment in revision_comments if comment.strip())

    def _compose_decision_input(
        self,
        raw_request: str,
        revision_comments: tuple[str, ...],
    ) -> str:
        if not revision_comments:
            return raw_request
        prioritized = self._prioritize_revisions(revision_comments)
        latest = prioritized[0]
        previous = prioritized[1:]
        if not previous:
            return f"{raw_request}\n\nHighest-priority human revise guidance:\n- {latest}"
        return (
            f"{raw_request}\n\nHighest-priority human revise guidance:\n- {latest}\n\n"
            "Prior accumulated revise guidance:\n- "
            + "\n- ".join(previous)
        )

    def _summarize_revisions(self, revision_comments: tuple[str, ...]) -> str:
        if not revision_comments:
            return ""
        prioritized = self._prioritize_revisions(revision_comments)
        return f" Apply the latest human revise guidance first: {' | '.join(prioritized)}."

    def _prioritize_revisions(self, revision_comments: tuple[str, ...]) -> tuple[str, ...]:
        if not revision_comments:
            return ()
        latest = revision_comments[-1]
        previous = revision_comments[:-1]
        return (latest, *previous)

    def _rejected_options_for(self, role: ViewpointRole) -> tuple[str, ...]:
        if role is ViewpointRole.STRATEGIST:
            return ("unbounded_feature_sprawl",)
        if role is ViewpointRole.SCOUT:
            return ("weakly_typed_spike",)
        if role is ViewpointRole.EXPLORER:
            return ("frontend_first_shell",)
        return ("fully_parallel_executor_before_contracts",)
