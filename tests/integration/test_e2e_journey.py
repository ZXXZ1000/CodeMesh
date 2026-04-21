from __future__ import annotations

import json
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from codemesh.api.cli import _run_start
from codemesh.api.shell import InteractiveMissionShell
from codemesh.artifacts import CodingProfile
from codemesh.decision import DecisionBundle, DecisionService, LlmDecisionStrategy
from codemesh.gates import GateName


class _FakeCodexProvider:
    instances: list[_FakeCodexProvider] = []

    def __init__(self, config: Any) -> None:
        self.model = getattr(config, "model", "unknown")
        self.calls: list[tuple[str, str | None]] = []
        self._responses = [
            json.dumps(
                {
                    "summary": "Start from a real decision loop, not a fake fallback.",
                    "recommendation": "Keep the strategic goal explicit before product slicing.",
                    "position": "Strategy must constrain the implementation shape.",
                    "proposal": "Freeze a bounded first slice around the decision loop.",
                    "implementation_path": ["State the mission intent", "Bound the first slice"],
                    "critical_analysis": "Skipping strategic framing leaks scope into later gates.",
                    "convergence_advice": "Approve a narrow strategic intent first.",
                    "response_markdown": "# Strategic Owner View",
                    "evidence": ["raw_request"],
                    "risks": ["scope drift"],
                }
            ),
            json.dumps(
                {
                    "summary": "The user value is a trustworthy decision bundle.",
                    "recommendation": "Keep user-facing artifacts explicit and auditable.",
                    "position": "Users need a bounded output, not hidden fallback behavior.",
                    "proposal": "Make the loop produce one reviewable bundle.",
                    "implementation_path": ["Name the deliverables", "Keep approvals explicit"],
                    "critical_analysis": "Implicit value claims create review churn.",
                    "convergence_advice": "Anchor on one user-visible outcome.",
                    "response_markdown": "# User Value Interpreter View",
                    "evidence": ["deliverables"],
                    "risks": ["review ambiguity"],
                }
            ),
            json.dumps(
                {
                    "summary": (
                        "The first slice must stay inside strict JSON and typing "
                        "boundaries."
                    ),
                    "recommendation": "Make constraints explicit before implementation details.",
                    "position": "Constraint drift is a higher risk than missing optional polish.",
                    "proposal": "Keep contracts and provider boundaries typed.",
                    "implementation_path": ["State hard constraints", "Preserve typing"],
                    "critical_analysis": "Loose constraints will force noisy rework.",
                    "convergence_advice": "Let constraints narrow the first product slice.",
                    "response_markdown": "# Constraint Analyst View",
                    "evidence": ["coding_profile", "revision_comments"],
                    "risks": ["typing drift"],
                }
            ),
            json.dumps(
                {
                    "summary": "Synthesize the strategy into one bounded delivery loop.",
                    "recommendation": "Approve the smallest strategic intent that still compiles.",
                    "position": "A narrow strategic loop will survive later architecture review.",
                    "proposal": "Ship a real LLM-backed decision bundle with strict JSON outputs.",
                    "implementation_path": ["Freeze strategic intent", "Compile to product bundle"],
                    "critical_analysis": "Oversized ambition will break the review chain.",
                    "convergence_advice": "Use one explicit mission intent and one user value.",
                    "response_markdown": "# Strategy Synthesizer View",
                    "evidence": ["prior cards"],
                    "risks": ["overreach"],
                    "mission_intent": "Turn a raw request into one reviewable LLM decision bundle.",
                    "target_users": ["repo operator"],
                    "user_value": "A real decision loop with bounded, reviewable artifacts.",
                    "success_criteria": ["decision output is structured"],
                    "risk_budget": ["accept narrow scope"],
                    "non_goals": ["full execution pipeline"],
                    "goal": "Implement the LLM decision loop",
                }
            ),
            json.dumps(
                {
                    "goal": "Implement the LLM decision loop",
                    "constraints": ["tests_required", "json_only"],
                    "deliverables": ["mission brief", "viewpoint cards", "option memo"],
                    "acceptance_criteria": ["decision output is structured"],
                    "coding_profile": {
                        "language": "python",
                        "runtime": "3.11",
                        "test_framework": "pytest",
                        "formatter": "ruff",
                        "linter": "ruff",
                        "type_checker": "mypy --strict",
                        "module_structure": "package_by_business",
                    },
                }
            ),
            json.dumps(
                {
                    "summary": "Bound the first slice.",
                    "recommendation": "Start with contracts.",
                    "position": "Keep it small.",
                    "proposal": "Ship the minimum spine.",
                    "implementation_path": ["Define contracts", "Implement provider"],
                    "critical_analysis": "Big rewrites are noise.",
                    "convergence_advice": "Approve the smallest slice.",
                    "response_markdown": "# Product Strategist View",
                    "evidence": ["raw_request", "constraints"],
                    "risks": ["scope drift"],
                }
            ),
            json.dumps(
                {
                    "summary": "Stay typed.",
                    "recommendation": "Use conservative Python boundaries.",
                    "position": "Typed modules win.",
                    "proposal": "Keep provider and strategy separate.",
                    "implementation_path": ["Model outputs", "Validate JSON"],
                    "critical_analysis": "Skipping types leaks bugs.",
                    "convergence_advice": "Keep interfaces explicit.",
                    "response_markdown": "# JTBD Analyst View",
                    "evidence": ["coding_profile"],
                    "risks": ["typing drift"],
                }
            ),
            json.dumps(
                {
                    "summary": "Leave room for growth.",
                    "recommendation": "Keep extension seams at module boundaries.",
                    "position": "Future hooks, not future code.",
                    "proposal": "Keep adapters swappable.",
                    "implementation_path": ["Stabilize contract", "Add hooks later"],
                    "critical_analysis": "Speculative code expands scope.",
                    "convergence_advice": "Document seams only.",
                    "response_markdown": "# UX-Flow Designer View",
                    "evidence": ["deliverables"],
                    "risks": ["future coupling"],
                }
            ),
            json.dumps(
                {
                    "summary": "Expose merge risks early.",
                    "recommendation": "Lock ownership and JSON contracts.",
                    "position": "Unclear ownership is a blocker.",
                    "proposal": "Validate every role output.",
                    "implementation_path": ["Name risks", "Reject invalid payloads"],
                    "critical_analysis": "Hidden coupling will break later.",
                    "convergence_advice": "Review critic output before execution.",
                    "response_markdown": "# Business-Risk Analyst View",
                    "evidence": ["prior cards", "owned paths"],
                    "risks": ["merge hazards", "contract leaks"],
                }
            ),
            json.dumps(
                {
                    "recommended_option": "llm_decision_slice",
                    "rationale": "It keeps the loop real and bounded.",
                    "risks": ["cli timeout", "json drift"],
                    "modules": ["decision", "llm"],
                    "rejected_options": ["rule_only_fallback"],
                }
            ),
        ]
        self.__class__.instances.append(self)

    def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        self.calls.append((prompt, system_prompt))
        return self._responses.pop(0)


class _TtyBuffer(StringIO):
    def isatty(self) -> bool:
        return True


class _RendererIntegrationService:
    def get_mission(self, mission_id: str) -> SimpleNamespace:
        del mission_id
        return SimpleNamespace(
            mission_snapshot=SimpleNamespace(current_gate=GateName.GATE_A)
        )

    def get_task_tree(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "nodes": [
                {
                    "task_id": "B-1",
                    "name": "execution branch",
                    "node_type": "branch",
                    "children": ["T-1", "T-2"],
                    "branch_acceptance": {"scope": ["src/codemesh/execution/"]},
                },
                {
                    "task_id": "T-1",
                    "name": "build executor view",
                    "node_type": "leaf",
                },
                {
                    "task_id": "T-2",
                    "name": "verify executor qa",
                    "node_type": "leaf",
                    "depends_on": ["T-1"],
                },
            ]
        }

    def get_task_contracts(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return [
            {
                "task_id": "T-1",
                "filesystem_scope": {"owned_paths": ["src/codemesh/execution/"]},
            },
            {
                "task_id": "T-2",
                "filesystem_scope": {"owned_paths": ["tests/execution/"]},
            },
        ]

    def get_execution_reports(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return [
            {"task_id": "T-1", "status": "succeeded"},
            {"task_id": "T-2", "status": "running"},
        ]

    def get_branch_acceptance_reports(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return [{"branch_task_id": "B-1", "status": "pass"}]

    def get_gate_markdown(self, mission_id: str, gate_name: GateName) -> str:
        return (
            f"# Gate A Review - {mission_id}\n\n"
            "## Goal Brief\n\n"
            "- Goal: tree rendering stays human readable\n\n"
            "## Current Conclusion\n\n"
            f"- Current gate: {gate_name.value}\n"
        )


@dataclass
class _RendererRuntime:
    mission_control_service: _RendererIntegrationService
    project_root: Path = Path("/tmp/project")
    state_root: Path = Path("/tmp/project/.codemesh")


@pytest.fixture(autouse=True)
def _clear_decision_env(monkeypatch: pytest.MonkeyPatch) -> None:
    _FakeCodexProvider.instances.clear()
    monkeypatch.setenv("CODEMESH_USE_LLM_DECISION", "false")
    monkeypatch.delenv("CODEMESH_CODEX_MODEL", raising=False)


def test_decision_loop_integration_uses_llm_strategy_and_provider_bundle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CODEMESH_USE_LLM_DECISION", "true")
    monkeypatch.setenv("CODEMESH_CODEX_MODEL", "gpt-test")
    monkeypatch.setattr("codemesh.decision.service.CodexProvider", _FakeCodexProvider)

    service = DecisionService()
    bundle = service.build_bundle(
        "Implement the LLM decision loop",
        coding_profile=CodingProfile(language="python", runtime="3.11"),
        revision_comments=("Prefer strict typing.",),
    )

    assert isinstance(service._strategy, LlmDecisionStrategy)
    assert isinstance(bundle, DecisionBundle)
    assert bundle.mission_brief.deliverables == (
        "mission brief",
        "viewpoint cards",
        "option memo",
    )
    assert bundle.cards[0].summary == "Bound the first slice."
    assert bundle.option_memo.recommended_option == "llm_decision_slice"
    assert bundle.option_memo.modules == ("decision", "llm")
    assert bundle.option_memo.rationale == "It keeps the loop real and bounded."
    assert len(_FakeCodexProvider.instances) == 1
    assert _FakeCodexProvider.instances[0].model == "gpt-test"
    assert len(_FakeCodexProvider.instances[0].calls) == 10


def test_start_command_e2e_surfaces_gate_a_prompt_and_review_path(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "state"
    stdout = StringIO()
    commands = iter(["quit"])

    exit_code = _run_start(
        "Build a user service",
        module=None,
        project_root=str(project_root),
        state_root=str(state_root),
        executor_command=None,
        out=stdout,
        prompt_input=lambda _prompt: next(commands),
    )

    output = stdout.getvalue()

    assert exit_code == 0
    assert "🚪 Gate A — 请审批方向" in output
    assert "📄 完整报告已保存:" in output
    assert "approve              - 批准方向，继续执行" in output
    assert 'revise "your notes"  - 提出修改意见' in output
    assert "reject               - 拒绝方向" in output
    assert "gate_a_review_markdown__" in output


def test_start_command_e2e_auto_surfaces_gate_b_results_after_gate_a_approval(
    tmp_path: Path,
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "state"
    stdout = StringIO()
    commands = iter(["approve", "quit"])

    exit_code = _run_start(
        "Build a user service",
        module=None,
        project_root=str(project_root),
        state_root=str(state_root),
        executor_command=None,
        out=stdout,
        prompt_input=lambda _prompt: next(commands),
    )

    output = stdout.getvalue()

    assert exit_code == 0
    assert "架构收敛完成" in output
    assert "架构摘要：" in output
    assert "Architecture Roles:" in output
    assert "🚪 Gate B — 请审批架构" in output
    assert "可用操作：[approve] [revise] [reject]" in output
    assert "📄 Gate B 报告:" in output
    assert "gate_b_review_markdown__" in output


def test_shell_renderer_integration_renders_task_tree_instead_of_json() -> None:
    runtime = _RendererRuntime(mission_control_service=_RendererIntegrationService())
    stdout = StringIO()
    shell = InteractiveMissionShell(
        runtime=runtime,
        mission_id="mission-001",
        out=stdout,
    )

    shell._write_inspect(["task_tree"])

    output = stdout.getvalue()

    assert "Task Tree" in output
    assert "execution branch [PASS]" in output
    assert "build executor view [PASS]" in output
    assert "verify executor qa [RUNNING]" in output
    assert "owned: execution/" in output
    assert "depends: T-1" in output
    assert '"nodes"' not in output


def test_shell_renderer_integration_uses_rich_for_markdown_reports() -> None:
    runtime = _RendererRuntime(mission_control_service=_RendererIntegrationService())
    stdout = _TtyBuffer()
    shell = InteractiveMissionShell(
        runtime=runtime,
        mission_id="mission-001",
        out=stdout,
    )

    shell._write_inspect(["gate-markdown"])

    output = stdout.getvalue()

    assert "\x1b[" in output
    assert "Gate A Review - mission-001" in output
    assert "Current Conclusion" in output
    assert "# Gate A Review - mission-001" not in output
