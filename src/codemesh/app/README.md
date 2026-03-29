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
- `MissionControlService` 是当前 runtime 暴露给 API/CLI 的最小 mission 运行与查询后端。
- 当传入 `executor_command` 时，组合根会按 `executor_protocol` 自动选择 `CommandCodexExecutor` 或 `CodexCliExecutor`，并把它同时挂成 `MissionControlService` 与 `MissionPipelineService` 的默认执行器。
- `project_root` 是执行器与 CLI 的正式代码工作目录，最终会成为 workspace / patch / merge 的路径基准。
- 当传入 `state_root` 时，组合根会额外装配 `MissionStateRepository`，让同一 runtime 具备重启恢复能力。
- 当传入 `state_root` 时，组合根还会派生 `workspace_root=<state_root>/workspaces`，让 workflow/pipeline 把任务执行落到受控工作区。
- 当传入 `operation_exporter` 时，组合根会把它接到 `ObservabilityStore`；若同时有 `state_root`，会与默认 JSONL exporter 以 fan-out 方式并行导出。
- 组合根只做依赖装配，不承担业务决策与状态迁移逻辑。
