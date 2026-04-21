# app

职责：作为 CodeMesh 的组合根，负责把各业务模块装配成一个最小可运行时。

输入：
- 各业务模块的公共 API

输出：
- `CodeMeshRuntime`
- `ExecutorProtocol`
- `build_runtime(project_root=..., state_root=..., operation_exporter=...)`

公共 API：
- `CodeMeshRuntime`
- `ExecutorProtocol`
- `build_runtime`

当前装配内容：
- `ArtifactStore`
- `DecisionService`
- `OrganizationService`
- `PlanningService`
- `ExecutionService`
- `QAService`
- `MissionService`
- `GateService`
- `GovernanceService`
- `MissionControlService`
- `MissionOrchestrator`
- `MissionPipelineService`
- `MissionWorkflowService`

说明：
- `build_runtime(project_root=..., state_root=...)` 负责一次性装配最小可运行主链，不在导入时创建全局对象。
- `build_runtime()` 现在默认把决策主线装配为真实 AI；只有显式 `decision_mode=rule` 或环境变量 `CODEMESH_USE_LLM_DECISION=false` 时才退回规则模式。
- `build_runtime()` 现在也默认把架构主线装配为真实 AI；只有显式 `architecture_mode=rule` 或环境变量 `CODEMESH_USE_LLM_ARCHITECTURE=false` 时才退回规则模式。
- 当真实 AI 主线需要更长推理预算时，可用 `CODEMESH_LLM_TIMEOUT_SECONDS` 统一放大 timeout，或用 `CODEMESH_CODEX_TIMEOUT_SECONDS` 单独提高 codex provider 超时。
- `build_runtime()` 现在也支持 `execution_mode=env|real|disabled`：
  - 默认 `env` 语义会装配真实执行链
  - `disabled` 时不会再回退到 `StubExecutor`，而是要求调用方显式传入真实执行器或接受 `blocked`
- `build_runtime()` 现在也会装配 `OrganizationService`，让组织蓝图成为 runtime 的正式真相源，而不是只存在于根 README。
- `MissionControlService` 是当前 runtime 暴露给 API/CLI 的最小 mission 运行与查询后端。
- 当传入 `executor_command` 时，组合根会按 `executor_protocol` 自动选择 `CommandCodexExecutor` 或 `CodexCliExecutor`，并把它同时挂成 `MissionControlService` 与 `MissionPipelineService` 的默认执行器。
- 当没有显式 `executor_command` 且执行模式允许真实执行时，组合根会默认装配 `CodexCliExecutor(sys.executable -m codemesh.execution.codex_adapter)`。
- `project_root` 是执行器与 CLI 的正式代码工作目录，最终会成为 workspace / patch / merge 的路径基准。
- 当传入 `state_root` 时，组合根会额外装配 `MissionStateRepository`，让同一 runtime 具备重启恢复能力。
- 当传入 `state_root` 时，组合根还会派生 `workspace_root=<state_root>/workspaces`，让 workflow/pipeline 把任务执行落到受控工作区。
- 当传入 `operation_exporter` 时，组合根会把它接到 `ObservabilityStore`；若同时有 `state_root`，会与默认 JSONL exporter 以 fan-out 方式并行导出。
- 组合根只做依赖装配，不承担业务决策与状态迁移逻辑。
