from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Literal, Protocol

from pydantic import Field, field_validator, model_validator

from codemesh.shared import StrictModel


def _normalize_text_items(value: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(item.strip() for item in value if item.strip())


def _normalize_raw_text_items(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        return _normalize_text_items((value,))
    if isinstance(value, tuple):
        return _normalize_text_items(value)
    if isinstance(value, list):
        return _normalize_text_items(tuple(item for item in value if isinstance(item, str)))
    return ()


def _normalize_optional_text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    return normalized or None


class PlanningError(ValueError):
    pass


class TaskNodeType(StrEnum):
    LEAF = "leaf"
    BRANCH = "branch"
    SHARED = "shared"


class SharedModulePolicy(StrEnum):
    PLANNED_ONLY = "planned_only"
    NEVER = "never"
    FREE = "free"


class PlanTemplate(StrEnum):
    BACKEND_CRUD = "backend_crud"
    CLI_TOOL = "cli_tool"
    LIBRARY_PACKAGE = "library_package"


class ArchitectureModule(StrictModel):
    module: str
    responsibility: str
    owned_paths: tuple[str, ...] = ()
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()

    @field_validator("owned_paths", "inputs", "outputs", "depends_on")
    @classmethod
    def normalize_sequences(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)


class ArchitectureFlowStep(StrictModel):
    step: int
    source: str
    target: str
    description: str


class InterfaceContract(StrictModel):
    name: str
    producer: str
    consumer: str
    contract_type: str
    description: str


class BoundaryRule(StrictModel):
    rule: str
    rationale: str


class ArchitectureDocument(StrictModel):
    artifact_type: Literal["architecture_document"] = "architecture_document"
    version: int = 1
    title: str
    goal: str
    product_document_ref: str | None = None
    approved_product_modules: tuple[str, ...] = ()
    recommended_modules: tuple[str, ...] = ()
    module_responsibilities: tuple[ArchitectureModule, ...] = Field(min_length=1)
    data_flow: tuple[ArchitectureFlowStep, ...] = Field(min_length=1)
    interface_contracts: tuple[InterfaceContract, ...] = Field(min_length=1)
    boundary_rules: tuple[BoundaryRule, ...] = Field(min_length=1)
    task_decomposition_rules: tuple[str, ...] = Field(min_length=1)
    implementation_constraints: tuple[str, ...] = ()
    acceptance_alignment: tuple[str, ...] = ()
    review_synthesis: tuple[str, ...] = ()
    approval_recommendation: str | None = None
    review_risks: tuple[str, ...] = ()
    decision_rationale: str

    @field_validator(
        "approved_product_modules",
        "recommended_modules",
        "task_decomposition_rules",
        "implementation_constraints",
        "acceptance_alignment",
        "review_synthesis",
        "review_risks",
    )
    @classmethod
    def normalize_document_sequences(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)


class ModelTier(StrEnum):
    DEFAULT = "default"
    HIGH = "high"
    STANDARD = "standard"
    MINI = "mini"


class MergeStrategy(StrEnum):
    TASK_BRANCH = "task_branch"
    ISOLATED_WORKTREE = "isolated_worktree"


class MergeConflictPolicy(StrEnum):
    ESCALATE = "escalate"
    ABORT = "abort"


class MergePolicy(StrictModel):
    strategy: MergeStrategy = MergeStrategy.TASK_BRANCH
    target_branch: str = "main"
    branch_prefix: str = "task/"
    conflict_policy: MergeConflictPolicy = MergeConflictPolicy.ESCALATE
    requires_isolated_workspace: bool = True


class BranchAcceptance(StrictModel):
    trigger: str = "all_children_passed"
    scope: tuple[str, ...] = ()
    acceptance_checks: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_checks(self) -> BranchAcceptance:
        if not self.acceptance_checks:
            raise ValueError("branch acceptance must define at least one acceptance check")
        return self


class TaskNode(StrictModel):
    task_id: str
    name: str
    node_type: TaskNodeType
    depends_on: tuple[str, ...] = ()
    children: tuple[str, ...] = ()
    branch_acceptance: BranchAcceptance | None = None

    @model_validator(mode="after")
    def validate_node_shape(self) -> TaskNode:
        if self.node_type == TaskNodeType.BRANCH and not self.children:
            raise ValueError("branch nodes must define children")
        if self.node_type != TaskNodeType.BRANCH and self.children:
            raise ValueError("only branch nodes can define children")
        if self.node_type == TaskNodeType.LEAF and self.branch_acceptance is not None:
            raise ValueError("leaf nodes cannot define branch acceptance")
        return self


class TaskTree(StrictModel):
    nodes: tuple[TaskNode, ...]


class FilesystemScope(StrictModel):
    owned_paths: tuple[str, ...]
    readable_paths: tuple[str, ...] = ()
    forbidden_paths: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_scope(self) -> FilesystemScope:
        if not self.owned_paths:
            raise ValueError("filesystem scope must define at least one owned path")

        owned = set(self.owned_paths)
        readable = set(self.readable_paths)
        forbidden = set(self.forbidden_paths)
        if owned & readable or owned & forbidden or readable & forbidden:
            raise ValueError("filesystem scope paths must not overlap")
        return self


class ImportPolicy(StrictModel):
    allowed_external_imports: tuple[str, ...] = ()
    forbidden_cross_module_imports: tuple[str, ...] = ()
    shared_module_policy: SharedModulePolicy = SharedModulePolicy.PLANNED_ONLY


class Traceability(StrictModel):
    option_memo_ref: str
    mission_brief_ref: str | None = None
    product_document_ref: str | None = None
    goal_brief_ref: str | None = None
    architecture_document_ref: str | None = None
    architecture_module: str
    acceptance_criteria_refs: tuple[str, ...] = ()
    decision_rationale: str

    @field_validator("acceptance_criteria_refs")
    @classmethod
    def normalize_traceability_sequences(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)

    def approved_artifact_refs(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                ref
                for ref in (
                    self.option_memo_ref,
                    self.mission_brief_ref,
                    self.product_document_ref,
                    self.goal_brief_ref,
                    self.architecture_document_ref,
                )
                if ref
            )
        )


class TaskContextContract(StrictModel):
    dependency_task_ids: tuple[str, ...] = ()
    approved_artifact_refs: tuple[str, ...] = ()
    forbid_peer_chat_context: bool = True

    @field_validator("dependency_task_ids", "approved_artifact_refs")
    @classmethod
    def normalize_context_sequences(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)


class ExecutionProtocol(StrictModel):
    cycle: str = "implement_test_document"
    process_doc_path: str
    module_readme_required: bool = True
    update_sdk_docs_on_public_api_change: bool = True


class PlanTemplateSelection(StrictModel):
    plan_template: PlanTemplate
    template_reason: str


class PlanTemplateSelector(Protocol):
    def select(
        self,
        *,
        goal: str,
        modules: tuple[str, ...],
        acceptance_criteria: tuple[str, ...],
    ) -> PlanTemplateSelection: ...


class TaskContract(StrictModel):
    task_id: str
    title: str
    goal: str
    module: str
    plan_template: PlanTemplate | None = None
    template_reason: str | None = None
    scope_description: str
    model_tier: ModelTier = ModelTier.DEFAULT
    depends_on: tuple[str, ...] = ()
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    tests: tuple[str, ...] = ()
    docs: tuple[str, ...] = ()
    acceptance: tuple[str, ...] = ()
    filesystem_scope: FilesystemScope
    import_policy: ImportPolicy
    traceability: Traceability
    context_contract: TaskContextContract = Field(default_factory=TaskContextContract)
    merge_policy: MergePolicy = Field(default_factory=MergePolicy)
    execution_protocol: ExecutionProtocol

    @model_validator(mode="before")
    @classmethod
    def derive_context_contract(cls, data: object) -> object:
        if not isinstance(data, Mapping):
            return data

        payload = dict(data)
        depends_on = _normalize_raw_text_items(payload.get("depends_on"))
        approved_artifact_refs = cls._approved_artifact_refs_from_payload(
            payload.get("traceability")
        )

        raw_context = payload.get("context_contract")
        if isinstance(raw_context, TaskContextContract):
            context_payload = raw_context.model_dump(mode="python")
        elif isinstance(raw_context, Mapping):
            context_payload = dict(raw_context)
        else:
            context_payload = {}

        context_payload.setdefault("dependency_task_ids", depends_on)
        context_payload.setdefault("approved_artifact_refs", approved_artifact_refs)
        context_payload.setdefault("forbid_peer_chat_context", True)
        payload["context_contract"] = context_payload
        return payload

    @field_validator("depends_on", "inputs", "outputs", "tests", "docs", "acceptance")
    @classmethod
    def normalize_contract_sequences(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)

    @model_validator(mode="after")
    def validate_contract(self) -> TaskContract:
        if not self.scope_description.strip():
            raise ValueError("task contract scope_description must not be empty")
        if not self.tests:
            raise ValueError("task contract must declare at least one test command or target")
        if self.execution_protocol.process_doc_path not in self.docs:
            raise ValueError("process doc path must be included in docs")
        if self.depends_on and not self.inputs:
            raise ValueError(
                "task contract with depends_on must declare structured inputs explicitly"
            )

        approved_artifact_refs = self.traceability.approved_artifact_refs()
        allowed_inputs = set(self.depends_on) | set(approved_artifact_refs)
        unexpected_inputs = tuple(item for item in self.inputs if item not in allowed_inputs)
        if unexpected_inputs:
            raise ValueError(
                "task contract inputs must reference declared dependencies or approved "
                "artifact refs only"
            )

        context_contract = self.context_contract
        if context_contract.dependency_task_ids != self.depends_on:
            raise ValueError("context contract dependency_task_ids must match depends_on")
        if context_contract.approved_artifact_refs != approved_artifact_refs:
            raise ValueError(
                "context contract approved_artifact_refs must match "
                "traceability-approved artifact refs"
            )
        if context_contract.forbid_peer_chat_context is not True:
            raise ValueError("task context contract must forbid peer chat context")
        return self

    @staticmethod
    def _approved_artifact_refs_from_payload(value: object) -> tuple[str, ...]:
        if isinstance(value, Traceability):
            return value.approved_artifact_refs()
        if not isinstance(value, Mapping):
            return ()
        return tuple(
            dict.fromkeys(
                ref
                for ref in (
                    _normalize_optional_text(value.get("option_memo_ref")),
                    _normalize_optional_text(value.get("mission_brief_ref")),
                    _normalize_optional_text(value.get("product_document_ref")),
                    _normalize_optional_text(value.get("goal_brief_ref")),
                    _normalize_optional_text(value.get("architecture_document_ref")),
                )
                if ref
            )
        )
