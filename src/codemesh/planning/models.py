from __future__ import annotations

from enum import StrEnum

from pydantic import Field, model_validator

from codemesh.shared import StrictModel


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
    architecture_module: str
    acceptance_criteria_refs: tuple[str, ...] = ()
    decision_rationale: str


class ExecutionProtocol(StrictModel):
    cycle: str = "implement_test_document"
    process_doc_path: str
    module_readme_required: bool = True
    update_sdk_docs_on_public_api_change: bool = True


class TaskContract(StrictModel):
    task_id: str
    title: str
    goal: str
    module: str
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
    merge_policy: MergePolicy = Field(default_factory=MergePolicy)
    execution_protocol: ExecutionProtocol

    @model_validator(mode="after")
    def validate_contract(self) -> TaskContract:
        if not self.scope_description.strip():
            raise ValueError("task contract scope_description must not be empty")
        if not self.tests:
            raise ValueError("task contract must declare at least one test command or target")
        if self.execution_protocol.process_doc_path not in self.docs:
            raise ValueError("process doc path must be included in docs")
        return self
