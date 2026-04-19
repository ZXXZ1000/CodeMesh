# 开发者API说明文档

> 这是一份公共接口说明，不是产品目标文档。
> 当前产品真相源以 [README.md](README.md)、[docs/产品文档.md](docs/产品文档.md)、[docs/v1完成判定.md](docs/v1完成判定.md)、[TODO.md](TODO.md) 为准。

当前边界先说清楚：

- 当前已经暴露稳定的最小 HTTP API，覆盖 mission 创建、Gate 审批、统一 Gate 审批包、工件查询、governance 读写，以及 `snapshot / timeline / SSE` 回放闭环。
- 默认决策链仍是规则策略；只有显式开启 `CODEMESH_USE_LLM_DECISION=true` 才会走 LLM。
- 默认执行器仍是 `StubExecutor`；只有显式接入外部执行器时，才会产出真实外部执行结果。
- 当前 API 收口重点不是继续扩路由数量，而是把现有公共面的真实语义做稳。

如果你要直接验证“真实 Codex 调用 + 人工 Gate 审批”，可直接跑 [docs/端到端真实Codex调用测试流程.md](docs/端到端真实Codex调用测试流程.md)。

先明确产品边界：CodeMesh 是一个外置工具，真正被构建或修改的是 `project_root` 指向的目标工程；`state_root` 只负责存 CodeMesh 自己的 mission 状态、workspace、patch 和审计工件。

后端公共面包括 Python 包级 API 与最小 HTTP API：

- `codemesh.build_runtime(project_root=..., state_root=..., repository_check_config=..., operation_exporter=...)`
- `codemesh.artifacts.ArtifactStore`
- `codemesh.missions.MissionControlService`
- `codemesh.missions.MissionRecord`
- `codemesh.missions.MissionService`
- `codemesh.gates.GateService`
- `codemesh.decision.DecisionService`
- `codemesh.decision.GoalBrief`
- `codemesh.governance.GovernanceService`
- `codemesh.planning.PlanningService`
- `codemesh.execution.ExecutionService`
- `codemesh.execution.ExecutorFailureKind`
- `codemesh.execution.CodexCliExecutionScope`
- `codemesh.execution.WorkspaceMergeBlockReason`
- `codemesh.execution.CommandCodexExecutor`
- `codemesh.execution.CodexCliExecutor`
- `codemesh.qa.QAService`
- `codemesh.qa.RepositoryCheckService`
- `codemesh.qa.RepositoryCheckConfig`
- `codemesh.qa.RepositoryCommandCheck`
- `codemesh.observability.OperationRecord`
- `codemesh.observability.OperationMetricsSummary`
- `codemesh.observability.OperationDiagnosis`
- `codemesh.observability.TraceMetricsSummary`
- `codemesh.observability.TraceTreeSummary`
- `codemesh.api.create_app`
- `codemesh.api.main`

当前已落地 CLI：

- `codemesh start "<requirement>" --project-root .`
- `codemesh start "<requirement>" --project-root . --plan-template backend_crud`
- `codemesh start "<requirement>" --project-root . --modules app api`
- `codemesh resume <mission_id> --project-root .`
- `codemesh mission auto "<requirement>" --project-root . --json`
- `codemesh mission auto "<requirement>" --project-root . --plan-template cli_tool --json`
- `codemesh mission auto "<requirement>" --project-root . --module app --json`
- `codemesh mission drive "<requirement>" --project-root . --gate-a approve --gate-b approve --json`
- `codemesh tui start "<requirement>" --project-root .`
- `codemesh tui resume <mission_id> --project-root .`
- `codemesh mission create "<requirement>" --project-root . --json`
- `codemesh mission create "<requirement>" --project-root . --plan-template library_package --json`
- `codemesh mission gate <mission_id> gate_a approve --project-root . --json`
- `codemesh mission proposal <mission_id> <proposal_id> approve --project-root . --json`
- `codemesh mission gate-package <mission_id> gate_a --project-root . --json`
- `codemesh mission inspect <mission_id> operations --project-root . --json`
- `codemesh mission inspect <mission_id> goal-brief --project-root . --json`
- `codemesh mission inspect <mission_id> runtime-health --project-root . --json`
- `codemesh mission inspect <mission_id> runtime-layout --project-root . --json`
- `codemesh mission inspect <mission_id> operations-summary --project-root . --json`
- `codemesh mission inspect <mission_id> operations-diagnosis --project-root . --json`
- `codemesh mission inspect <mission_id> operations-traces --project-root . --json`
- `codemesh mission inspect <mission_id> operation-trace-tree --project-root . --trace-id <trace_id> --json`
- `codemesh mission inspect <mission_id> brainstorm-markdown --project-root .`
- `codemesh mission inspect <mission_id> gate-markdown --project-root .`
- `codemesh mission inspect <mission_id> repository-qa-report --project-root . --json`
- `codemesh mission inspect <mission_id> workspaces --project-root . --json`
- `codemesh mission workspace <mission_id> <task_id> --project-root . --json`
- `codemesh mission workspace-recover <mission_id> <task_id> <retry|cleanup> --project-root . --json`
- `codemesh mission patch <mission_id> <task_id> --project-root . --json`
- `codemesh mission list --project-root . --json`
- `codemesh mission doctor [mission_id] --project-root . --json`
- `codemesh mission show <mission_id> --project-root . --json`
- `uv run python scripts/e2e_human_loop.py --requirement "..." --project-root /path/to/target --modules app api`

CLI 当前运行时根目录约定：

- `--project-root`：目标工程目录；默认当前工作目录。
- `--state-root`：CodeMesh 状态目录；默认 `<project_root>/.codemesh`。
- `runtime.workspace_root`：当前默认会派生为 `<state_root>/workspaces`，workflow 会把任务执行落到这个目录下的 mission/task 工作区。
- 但工作区并不是“只要有就必用”；当前 workflow 已经按 `TaskContract.merge_policy.requires_isolated_workspace` 决定是否真的进入隔离工作区。
- `runtime.patch_root`：当前默认会派生为 `<state_root>/patches`，workflow 会把工作区相对于 `project_root` 的 diff 写到这个目录。
- 若任务启用隔离工作区且后续需要 merge 回 `project_root`，当前 workflow 会先校验 workspace 创建时记录的 `owned_paths` 基线；若发现同一路径已经被外部改动，merge 会被拒绝并转成受控失败，而不是把 stale workspace 静默覆盖回去。
- copy workspace 当前会按 `owned_paths` 做目录级回写；git worktree 当前会先把任务改动提交到 task branch，再尝试 merge 回 `target_branch`。为了避免适配层偷偷切换目标工程分支，只有当 `project_root` 当前检出的分支就是 `target_branch` 时，才允许自动 git merge。
- 对启用了 `task_branch` 隔离且最终成功合并的任务，workflow 会在安全条件成立时自动 cleanup workspace；失败、blocked、冲突任务会保留现场供人工介入。
- `mission auto/create/drive/show` 的 JSON payload 当前会额外回显 `runtime.project_root / runtime.state_root / runtime.workspace_root / runtime.patch_root`，方便 TUI 和人工核对当前会话绑定的是哪套工程与状态目录。
- `start / resume`：进入最小长期交互壳；会话内支持 `status / next / inspect <artifact> / inspect targets / approve / revise <comments> / reject <comments> / approve-all / reject-all / watch [limit|mode] [limit|mode] / open-workspace <task_id> / recover-workspace <task_id> <retry|cleanup> [comments...] / intervene <task_id> <manual_fix|retry_with_guidance|skip|abort_branch> [payload...] / help(?) / quit`。`next` 会输出带理由的下一步动作列表。shell inspect 同时接受连字符和下划线形式，已支持 `goal-brief`、`runtime-health`、`runtime-layout`、`operations-summary`、`operations-diagnosis`、`operations-traces`、`operations_trace <trace_id>`。`watch` 默认 `mode=all`，也支持 `watch failures`。错误反馈会统一附带 `hint: run 'next' ...` 引导。
- shell/TUI 现在支持直接读取人类可读中间态：`inspect brainstorm-markdown`（脑暴讨论+系统提示词+结论）与 `inspect gate-markdown`（当前 Gate 审批文档）。
- `tui start / tui resume`：进入正式 Textual TUI；它复用同一套 mission 读写协议，但现在已经是 `sidebar + main panel + actions + command output` 的 mission desk，并支持 `missions / switch <mission_id> / back`。其中 `main panel` 会默认聚焦当前 gate/task/proposal；如果当前尚未进入 gate，则默认聚焦 `goal-brief`，先看目标文档。`next` 命令（与 `Next` 按钮）会输出带理由的下一步动作，`watch [limit|mode] [limit|mode]` 会切到 timeline watch mode。
- TUI 当前 inspect 已支持 `goal-brief`、`task-interventions`、`runtime-health`、`runtime-layout`、`operations`、`operations-summary`、`operations-diagnosis`、`operations-traces`、`operations_trace <trace_id>`；并且同样接受连字符与下划线 selector。
- TUI 命令分发当前也支持 `intervene <task_id> <manual_fix|retry_with_guidance|skip|abort_branch> [payload...]`，与 shell/batch CLI 共用同一任务干预语义。
- 不显式传模块偏好时，Gate A 通过后会按 `option_memo.modules` 生成多模块 foundation plan；显式传 `--module` 会收窄为单模块，显式传 `--modules` 会固定模块顺序。
- `--module` 与 `--modules` / `module` 与 `modules` 互斥；调用端应该在入口层就拒绝这类冲突输入，而不是把歧义留到 planner。
- `create / start` 阶段传入的 `module/modules` 会持久化到 mission read model；后续跨进程 `gate / resume` 继续推进时不会丢失。
- `create / start` 阶段传入的 `plan_template` 也会持久化到 mission read model 的 `planning_template`；后续 Gate A 批准时会自动透传到 foundation planner。
- `mission patch`：读取指定 task 的 patch 工件；非 `--json` 模式直接输出 unified diff 原文，`--json` 模式输出结构化 patch payload。
- `mission workspace`：读取指定 task 的 workspace 读面；当前至少返回 `task_id / workspace_path`，如果工作区内存在 metadata 或 tombstone，还会附带 `metadata`，供调用方读取 workspace 模式与生命周期信息。
- `mission inspect <mission_id> workspaces`：读取 mission 级 workspace 生命周期列表；返回活跃目录和已 cleanup tombstone 的统一视图，调用方不需要自己遍历 `state_root/workspaces`。
- `mission doctor [mission_id]`：读取一条或多条 `runtime-health` 诊断；非 `--json` 输出会补充 `truth=<source_of_truth_keys>` 便于快速确认恢复真相源；`--fail-on-critical` 会在任一 mission 报告 `critical` 时返回非零退出码，适合脚本守门。
- `mission inspect <mission_id> operation-trace-tree --trace-id <trace_id>`：读取单条 trace 的 span tree；适合从 batch CLI 直接下钻具体链路。
- `--executor-command`：仅对 `mission auto`、`mission drive`、`mission gate` 生效；传入 shell 风格命令后，Gate A 之后的任务执行改走外部命令执行器。
- `--executor-protocol raw_request|codemesh_v1`：仅在传入 `--executor-command` 时有意义；`raw_request` 兼容普通命令执行器，`codemesh_v1` 会切到 `CodexCliExecutor`，通过正式 envelope 发送 `request + scope`。
- `codemesh.execution.codex_adapter`：可直接作为 `--executor-command` 的实现，输入 `codemesh.execution.v1` envelope，内部调用 `codex exec`，输出结构化 `ExecutionReport` envelope；`scripts/e2e_human_loop.py` 默认就使用该适配器。
- 当启用外部执行器时，mission payload 还会回显 `runtime.executor=external_command` 与 `runtime.executor_protocol`；否则 `executor=stub`、`executor_protocol=null`。
- `build_runtime(..., repository_check_config=...)`：可把结构化仓库 QA 配置直接注入 workflow / pipeline。命令检查会记录 `command / exit_code / stdout / stderr`，并进入 `repository_qa_report`。
- `build_runtime(..., operation_exporter=...)`：可把外部 observability exporter 接入组合根；若同时传入 `state_root`，会和默认 JSONL exporter 并行 fan-out 导出。
- `CommandCodexExecutor` / `CodexCliExecutor` 现在会尽量把协议失败翻译成结构化 `ExecutionReport`，并通过 `executor_failure_kind` 暴露错误分类。

当前已落地 HTTP API：

- `GET /health`
- `GET /meta/public-api`
- `POST /api/v1/missions`
- `GET /api/v1/missions`
- `GET /api/v1/missions/{mission_id}`
- `DELETE /api/v1/missions/{mission_id}`
- `GET /api/v1/missions/{mission_id}/gates`
- `GET /api/v1/missions/{mission_id}/gates/{gate_name}`
- `GET /api/v1/missions/{mission_id}/snapshot`
- `POST /api/v1/missions/{mission_id}/gates/{gate_name}/decision`
- `GET /api/v1/missions/{mission_id}/brief`
- `GET /api/v1/missions/{mission_id}/goal-brief`
- `GET /api/v1/missions/{mission_id}/cards`
- `GET /api/v1/missions/{mission_id}/option-memo`
- `GET /api/v1/missions/{mission_id}/acceptance`
- `GET /api/v1/missions/{mission_id}/governance`
- `GET /api/v1/missions/{mission_id}/decision-log`
- `GET /api/v1/missions/{mission_id}/failure-registry`
- `GET /api/v1/missions/{mission_id}/proposals`
- `GET /api/v1/missions/{mission_id}/artifacts`
- `GET /api/v1/missions/{mission_id}/task-tree`
- `GET /api/v1/missions/{mission_id}/task-contracts`
- `GET /api/v1/missions/{mission_id}/tasks/{task_id}`
- `POST /api/v1/missions/{mission_id}/tasks/{task_id}/intervene`
- `GET /api/v1/missions/{mission_id}/execution-reports`
- `GET /api/v1/missions/{mission_id}/qa-reports`
- `GET /api/v1/missions/{mission_id}/branch-acceptance-reports`
- `GET /api/v1/missions/{mission_id}/repository-qa-report`
- `GET /api/v1/missions/{mission_id}/runtime-health`
- `GET /api/v1/missions/{mission_id}/operations`
- `GET /api/v1/missions/{mission_id}/operations/summary`
- `GET /api/v1/missions/{mission_id}/operations/diagnosis`
- `GET /api/v1/missions/{mission_id}/operations/traces`
- `GET /api/v1/missions/{mission_id}/operations/traces/{trace_id}`
- `GET /api/v1/missions/{mission_id}/workspaces`
- `GET /api/v1/missions/{mission_id}/workspaces/{task_id}`
- `POST /api/v1/missions/{mission_id}/workspaces/{task_id}/recover`
- `GET /api/v1/missions/{mission_id}/patches/{task_id}`
- `GET /api/v1/missions/{mission_id}/codebase`
- `GET /api/v1/missions/{mission_id}/diff`
- `GET /api/v1/missions/{mission_id}/timeline`
- `GET /api/v1/missions/{mission_id}/events`
- `POST /api/v1/missions/{mission_id}/proposals/{proposal_id}/decision`

当前 request / response 约定：

- `POST /api/v1/missions`
  - request: `{"requirement": "<自然语言需求>", "module": "<可选模块名>", "modules": ["<可选模块名>", ...], "plan_template": "backend_crud|cli_tool|library_package"}`
  - response: `MissionResponse`
  - 当前语义：创建 mission，并停在 `Gate A pending`
  - 规划语义：如果未显式传 `module/modules`，Gate A 批准后 foundation plan 会按 `option_memo.modules` 展开为多模块任务树；如果显式传 `module`，则强制收敛成单模块路径；如果显式传 `modules`，则按给定顺序固定多模块路径
  - 模板语义：如果显式传 `plan_template`，Gate A 批准后会强制使用该规划模板；不传则走 deterministic selector（关键词规则）自动选择
  - 校验语义：`module` 与 `modules` 不能同时出现；HTTP 当前会返回 `422`
- `POST /api/v1/missions/{mission_id}/gates/{gate_name}/decision`
  - request: `{"action": "approve|revise|reject", "comments": "<可选意见>", "decided_by": "<默认 human_founder>"}`
  - response: `MissionResponse`
  - 说明：`gate_a + revise` 当前语义是增量重跑，不是覆盖式改写。系统会累积 revise comments，按“最新优先、历史保留”重算 `mission_brief / viewpoint_cards / option_memo`，并重新打开 Gate A。
  - 说明：CLI `mission gate` 入口现在会先校验 mission 当前是否真的等待该 gate；如果当前没有 pending gate，或等待的是别的 gate，会直接返回受控错误，而不是把内部状态机异常原样炸给用户。
- `GET /api/v1/missions`
  - response: `{"missions": [MissionResponse, ...]}`
- `DELETE /api/v1/missions/{mission_id}`
  - response: `{"mission_id": "...", "payload": {"mission_id": "...", "deleted": true}}`
  - 说明：删除会清理 mission 读模型、timeline 事件、operations 记录和持久化 state 文件；删除后再读该 mission 返回 `404`。
- `GET /api/v1/missions/{mission_id}/snapshot`
  - response: `{"mission_id": "...", "payload": <MissionRecord-like payload>}`
  - 说明：`payload` 是当前 mission read model，至少包含 `mission_snapshot`、`acceptance_summary`、`governance_summary`、`artifact_refs`
  - 说明：若 mission 创建时传入 `plan_template`，read model 会显式带 `planning_template`，用于跨进程恢复后继续按同一模板推进 Gate A。
- `GET /api/v1/missions/{mission_id}/gates/{gate_name}`
  - response: `{"mission_id": "...", "payload": <GatePacket-like payload>}`
  - 说明：`payload` 至少包含 `gate`、`status`、`allowed_actions`、`artifact_refs`、`decision_history`、`review_package`
  - 说明：当 `gate_name=gate_a` 或 `gate_name=gate_b` 时，`payload.review_package` 现在都会显式带 `goal_brief`，用于把审批重新锚定到批准过的目标文档。
  - 说明：当 `gate_name=gate_b` 时，`payload.review_package` 已是 `GateBReviewPackage`，并固定带 `gate_b_checklist.goal_alignment / requirement_coverage / risk_assessment / documentation_check`
  - 说明：当 `gate_name=gate_c` 时，`payload.review_package` 已是 `GateCReviewPackage`，并固定带 `goal_brief / brief / acceptance / governance / decision_log / failure_registry / proposals`；Gate C 的 Markdown 读面由控制层按当前治理读模型动态渲染。
- `GET /api/v1/missions/{mission_id}/gates`
  - response: `{"mission_id": "...", "payload": [<GatePacket-like payload>, ...]}`
  - 说明：返回 `gate_a / gate_b / gate_c` 三个审批包快照，便于控制台一次性渲染 Gate 全貌。
- `GET /api/v1/missions/{mission_id}/brief|goal-brief|cards|option-memo|acceptance`
  - response: `{"mission_id": "...", "payload": <artifact payload>}`
- `GET /api/v1/missions/{mission_id}/governance|decision-log|failure-registry|proposals`
  - response: `{"mission_id": "...", "payload": <governance payload>}`
  - 说明：`failure-registry` 当前每条 failure 已带 `artifact_refs`，调用方可以直接跳回对应的 `execution_report / qa_report`
- `GET /api/v1/missions/{mission_id}/artifacts|task-tree|task-contracts|execution-reports|qa-reports|branch-acceptance-reports|repository-qa-report|task-interventions|runtime-health`
  - response: `{"mission_id": "...", "payload": <artifact payload>}`
  - 说明：`execution-report` payload 当前额外包含 `patch_path`、`patch_empty`、`patch_changed_files`，用于追踪当前任务的 patch 工件
  - 说明：foundation workflow 当前还会产出 `repository_qa_report:{mission_id}` 工件，用于记录 scoped repository QA 的结构化结果（检查项、总判定、检查时刻）
  - 说明：最新仓库级 QA 工件 id 会同步写入 mission `artifact_refs.repository_qa_report_id`；Gate B review package 也会直接携带同一份 `repository_qa_report`
  - 说明：若配置了 `RepositoryCommandCheck`，对应 payload 里的检查项会额外带 `command / exit_code / stdout / stderr`
  - 说明：`goal-brief` 是从 `mission_brief` 投影出来的防偏航视图，固定暴露 `goal / in_scope / out_of_scope / acceptance_criteria / risk_boundaries`
  - 说明：Gate B 的 `gate_b_checklist.goal_alignment` 会逐条回答“交付是否仍然服务于批准过的 Goal Brief”，当前至少覆盖 scope、task traceability、最终交付证据三类判断
  - 说明：Gate B 的 `gate_b_checklist.requirement_coverage` 以 `mission_brief.acceptance_criteria` 为准，并把 `execution_reports / qa_reports / acceptance` 映射成逐条 evidence
  - 说明：Gate B 的 `gate_b_checklist.risk_assessment` 会汇总 `execution_report.unresolved_risks` 与失败的 `repository_qa_report.checks`
  - 说明：Gate B 的 `gate_b_checklist.documentation_check` 会覆盖 `task_contract.docs` 以及根文档 `SDK使用说明.md / 开发者API说明文档.md`
  - 说明：若隔离工作区 merge 被拒绝，`execution-report` 会按 `TaskContract.merge_policy.conflict_policy` 显式返回冲突后的 `status / retry_directive`；默认 `escalate` 时是 `blocked + escalate`，`abort` 时是 `failed + abort`
  - 说明：当前 foundation planner 已支持多模块首批切片，因此 `task-contracts / execution-reports / qa-reports / branch-acceptance-reports` 的数量应视 `option_memo.modules` 而定，不再默认固定为单模块的 `2 / 2 / 2 / 1`
  - 说明：`task-interventions` 会返回人工干预记录，包含 `action / task_id / branch_task_id / waived_task_ids / blocked_task_ids / guidance / ready_for_gate_b` 等字段，便于工作台做“分支终止影响面”可视化。
- `GET /api/v1/missions/{mission_id}/tasks/{task_id}`
  - response: `{"mission_id": "...", "payload": {"task_id": "...", ...}}`
  - 说明：这是 task 聚合读面；会把 `node / task_contract / execution_report / qa_report / branch_acceptance_report / workspace / patch` 聚合到同一 payload，减少调用方手工拼装成本。
- `POST /api/v1/missions/{mission_id}/tasks/{task_id}/intervene`
  - request: `{"action": "manual_fix|retry_with_guidance|skip|abort_branch", "guidance": "...", "patch_content": "...", "decided_by": "..."}`
  - response: `{"mission_id": "...", "payload": {...}}`
  - 说明：`retry_with_guidance` 会映射到 workspace `retry` 恢复动作，并把 `guidance` 传入恢复注释。
  - 说明：`manual_fix` 会在 `project_root` 是 git 仓库时尝试 `git apply`（补丁来自 `patch_content`）；补丁为空或应用失败会返回受控 `409`。
  - 说明：`skip` / `abort_branch` 会映射到 workspace `cleanup` 恢复动作，并返回结构化结果（`task_skipped` / `branch_abort_recorded`）。
  - 说明：`skip` / `abort_branch` 还会调用 mission 控制层的 `record_task_intervention`，在响应 `payload.intervention` 中返回任务终止传播信息（含 `branch_task_id / waived_task_ids / blocked_task_ids`）。
  - 说明：当 `abort_branch` 使剩余任务满足交付条件时，控制层会自动把 mission 从 `executing` 推进到 `gate_b_pending`（即 `intervention.gate_b_opened=true`）。
- `GET /api/v1/missions/{mission_id}/operations`
  - response: `{"mission_id": "...", "payload": [OperationRecord, ...]}`
  - 可选过滤：`task_id`、`status_filter`、`module`、`trace_id`、`span_id`、`parent_span_id`
  - 说明：这是结构化 observability 读面，和 timeline 并行存在；调用方可以按 `module / entity / verb / status / task_id / gate_id` 解释执行、QA、workspace merge/cleanup 的原因链，并可按 trace/span 回溯链路。
- `GET /api/v1/missions/{mission_id}/runtime-health`
  - response: `{"mission_id": "...", "payload": RuntimeHealthReport}`
  - 说明：返回 mission 级运行时目录一致性诊断（`state.json / operations.jsonl / artifacts / patch / workspace`），并附带 `primary_inspect_selector / suggested_queries` 便于 CLI/TUI 直接引导排障。
- `GET /api/v1/missions/{mission_id}/operations/summary`
  - response: `{"mission_id": "...", "payload": OperationMetricsSummary}`
  - 可选过滤：`task_id`、`module`、`trace_id`
  - 说明：返回 mission 级轻量 observability 汇总，至少包含 `total_count / succeeded_count / failed_count / blocked_count / module_summaries / diagnosis`
- `GET /api/v1/missions/{mission_id}/operations/diagnosis`
  - response: `{"mission_id": "...", "payload": OperationDiagnosis}`
  - 可选过滤：`task_id`、`module`、`trace_id`
  - 说明：当前是从 `operations/summary.payload.diagnosis` 提取出来的稳定只读视图，不是独立的第二套存储；字段会显式带 `primary_inspect_selector / suggested_inspect_selectors`，适合先判断“下一步该看 timeline、repository QA、execution reports、trace tree 还是 governance”。
- `GET /api/v1/missions/{mission_id}/operations/traces`
  - response: `{"mission_id": "...", "payload": [TraceMetricsSummary, ...]}`
  - 可选过滤：`task_id`、`module`
  - 说明：返回 trace 级摘要，适合先看 mission 下有哪些链路、每条链路根事件是什么、最新状态是什么。
- `GET /api/v1/missions/{mission_id}/operations/traces/{trace_id}`
  - response: `{"mission_id": "...", "payload": TraceTreeSummary}`
  - 说明：返回单条 trace 的 span tree；调用端不必再自行扫描全部 `operations` 用 `parent_span_id` 回推树结构。
- `GET /api/v1/missions/{mission_id}/workspaces`
  - response: `{"mission_id": "...", "payload": [{"task_id": "...", "workspace_path": "...", "metadata": {...}}, ...]}`
  - 说明：这是 mission 级 workspace 生命周期读面，既可能包含仍然存在的工作区目录，也可能包含已 cleanup 的 tombstone 条目。
  - 说明：`metadata.lifecycle_status` 当前稳定覆盖 `active / retained / merged / merge_blocked / cleaned`；调用方不应再靠目录存在性自己推断状态。
  - 说明：`metadata.recovery_state` 会把恢复语义收成 `live / retryable / manual_intervention / cleanup_ready / finalized`；`recovery_action` 继续给出上层建议动作。
  - 说明：`metadata` 还会额外给出 `recovery_action / recovery_state / openable / retry_safe / cleanup_safe / manual_resolution_required / terminal / last_transition_at`，让 CLI/TUI/API 可以机械决定“是打开、重试、人工解决、安全清理，还是已经终态”。
  - 说明：`metadata` 当前至少可稳定包含 `lifecycle_status / workspace_exists / mergeable / finalized_reason / merge_block_reason / merge_block_detail / workspace_mode / recovery_action / recovery_state / openable / retry_safe / cleanup_safe / manual_resolution_required / terminal / last_transition_at`
  - 说明：`merge_block_reason=project_root_drifted|target_branch_mismatch` 会被归类为 `recovery_state=retryable`；其他 merge blocked 原因默认归类为 `manual_intervention`。
  - 说明：mission 控制面顶层 payload 还会补 `workspace_openable / recommended_action / recovery_hint`，方便工作台直接渲染恢复建议；目前 `recommended_action` 可能返回 `open_workspace / retry_from_workspace / inspect_and_resolve / review_merge_result / retry_to_recreate / inspect_workspaces`。
- `GET /api/v1/missions/{mission_id}/workspaces/{task_id}`
  - response: `{"mission_id": "...", "payload": {"task_id": "...", "workspace_path": "...", "metadata": {...}}}`
  - 说明：若 workspace 仍存在，返回真实目录；若任务只剩 tombstone，则调用端应使用列表读面或处理明确的“已清理”错误，而不是假设目录一定存在。
- `GET /api/v1/missions/{mission_id}/patches/{task_id}`
  - response: `{"mission_id": "...", "payload": {"task_id": "...", "patch_path": "...", "patch_empty": false, "patch_changed_files": [...], "content": "<unified diff>"}}`
  - 说明：这是 patch 工件的直接读面，调用方不应自己拼接 `.codemesh/patches/...` 路径去读文件
- `GET /api/v1/missions/{mission_id}/codebase`
  - query: `path=<相对 project_root 的路径，默认 "." >`
  - response: `{"mission_id": "...", "payload": {"kind": "directory|file", ...}}`
  - 说明：目录返回 `entries`；文件返回 `content`。路径若逃逸 `project_root` 会返回 `409`。
- `GET /api/v1/missions/{mission_id}/diff`
  - query: `task_id=<可选>`
  - response: 当传 `task_id` 时返回该任务 patch；未传时在 git 仓库返回工作区 `git diff`，非 git 仓库返回 `kind=unavailable`。
- `GET /api/v1/missions/{mission_id}/timeline`
  - response: `{"mission_id": "...", "events": [MissionEvent, ...]}`
  - `MissionEvent` 当前包含：`mission_id`、`event_id`、`event_type`、`payload`、`created_at`
  - 说明：`payload` 当前会稳定带 `_event_context`，至少包含 `namespace / entity / verb / trace_id`；主流程关键事件还会补 `phase / current_gate / status / task_id / artifact_id`
- `GET /api/v1/missions/{mission_id}/events`
  - request header: `Last-Event-ID: <可选整数>`
  - response media type: `text/event-stream`
  - 当前帧格式：`id: <event_id>`、`event: <event_type>`、`data: <json payload>`
- `POST /api/v1/missions/{mission_id}/proposals/{proposal_id}/decision`
  - request: `{"action": "approve|reject", "comments": "<可选意见>", "decided_by": "<默认 human_founder>"}`
  - response: `MissionResponse`

当前仓库级 QA 的读取路径需要分清：

- HTTP 直接读面：`GET /api/v1/missions/{mission_id}/repository-qa-report`
- 交互 shell 直接读面：`inspect repository_qa` / `repository-qa` / `repository_qa_report`
- batch CLI 直接读面：`mission inspect <mission_id> repository-qa-report --json`；同时 `mission show <mission_id> --json` 的 `artifact_refs.repository_qa_report_id` 与 `mission gate-package <mission_id> gate_b --json` 也会回指同一份工件
- Python 直接读面：`MissionControlService.get_repository_qa_report(mission_id)`
  - Python 直接读面：`MissionControlService.get_brainstorm_markdown(mission_id)`、`MissionControlService.get_gate_markdown(mission_id, gate_name)`
  - 持久化落盘：`<state_root>/missions/<mission_id>/docs/gate_a_review_markdown__*.md` 与 `gate_b_review_markdown__*.md`
  - 说明：`proposal_id` 是稳定内容 ID，不保证是递增整数；客户端应把它当成不透明标识

当前 operations / diagnosis 的读面也要分清：

- Python 直接读面：`MissionControlService.get_operations()`、`get_operations_summary()`、`get_operations_diagnosis()`、`get_operation_traces()`、`get_operation_trace_tree(mission_id, trace_id)`
- Python 直接读面：`MissionControlService.get_runtime_health(mission_id)`
- HTTP 直接读面：`/operations`、`/operations/summary`、`/operations/diagnosis`、`/operations/traces`、`/operations/traces/{trace_id}`
- HTTP 直接读面：`/runtime-health`
- batch CLI inspect target：`operations`、`operations-summary`、`operations-diagnosis`、`operations-traces`、`operation-trace-tree --trace-id <trace_id>`
- batch CLI inspect target：`runtime-health`
- 交互 shell inspect selector：同时接受连字符与下划线，如 `runtime-health|runtime_health`、`runtime-layout|runtime_layout`、`operations-summary|operations_summary`、`operations-diagnosis|operations_diagnosis`
- Textual TUI：当前支持 `operations`、`operations-summary`、`operations-diagnosis`、`operations-traces`、`operations_trace <trace_id>`；同样支持连字符与下划线 selector

`MissionResponse` 当前包含：

- `mission_id`
- `status`
- `phase`
- `current_gate`
- `artifact_ids`
- `gate_history`
- `created_at`
- `updated_at`

当前 SSE 协议语义：

- 不带 `Last-Event-ID`：回放该 mission 当前整条 timeline。
- `Last-Event-ID` 可解析为整数，且处于 `0 <= cursor <= latest_event_id`：只回放 `event_id > cursor` 的增量事件。
- `Last-Event-ID` 非法、为负数或大于当前最新事件：返回单条 `mission:snapshot` 事件，而不是返回错误。
- `mission:snapshot` 的 `data` 当前形状为 `{"mission": <MissionRecord-like payload>, "reason": "gap_too_large"}`。客户端收到后应丢弃本地状态，并以 `mission` 做全量重建。
- 当前 `/events` 会先回放 timeline，再在同一 SSE 连接上继续推送该 mission 的新事件。它已经是进程内实时通道，但还不是跨进程、可持久恢复的完整消息总线。
- 当启用 workspace protocol 时，timeline / events 还会发出 `workspace:lifecycle` 事件，把 `lifecycle_status / workspace_exists / mergeable / merge_block_reason / workspace_mode` 接进统一观测链。

当前行为边界：

- `POST /api/v1/missions` 当前会创建 mission 并停在 `gate_a_pending`，不会直接自动交付。
- `POST /api/v1/missions` 里提交的 `module/modules` 偏好会被持久化；后续 `gate` 推进时不需要重复提交同一份模块计划。
- `POST /api/v1/missions` 里提交的 `plan_template` 偏好也会被持久化为 `planning_template`，并在 Gate A approve 后自动用于 foundation 规划。
- `GET /api/v1/missions/{mission_id}/gates/{gate_name}` 当前是统一审批包读入口；CLI 和前端不需要再自己拼 `brief / option_memo / acceptance / governance / proposals`。
- `Gate C` 在统一审批包里不再是“只有治理摘要”的空壳，而是带 `goal_brief / brief / acceptance / governance / decision_log / failure_registry / proposals` 的正式读模型；它的 Markdown 读面由控制层动态渲染，而不是单独存一份 artifact。
- `POST /api/v1/missions/{mission_id}/gates/gate_a|gate_b/decision` 是当前最小的人类审批入口。
- `POST /api/v1/missions/{mission_id}/proposals/{proposal_id}/decision` 是当前最小 Gate C 审批入口；若 Gate B 后存在 proposal，mission 会停在 `gate_c` 直到 proposal 被决定。
- 同一组 `failure refs + unresolved risks` 反复汇总时会得到同一个 `proposal_id`；只有治理输入变化时才会切换 id。
- `branch-acceptance-reports` 会在 Gate A 批准并跑过 workflow 后返回分支级组合验收结果；在任务树尚未生成前不会有内容。
- `branch-acceptance-reports` 现在已经是真 verify 结果，不再是声明式 PASS。调用方应把它视为真实执行过的组合验收命令结果，并读取 `checks[].command / exit_code / stdout / stderr / working_directory`。
- 当 task workspace merge 冲突发生时，mission 不会异常中断；它会继续停在 `executing`，并因为冲突后的 `execution_report + qa_report` 保持 `Gate B` 未就绪。默认冲突策略是 `blocked + escalate`，不是静默失败。
- `snapshot` / `timeline` / `events` 都建立在同一个 mission read model + timeline 上；最终一致性恢复应优先信任 `snapshot`，而不是依赖客户端自己拼接历史事件。

待 `TODO.md` 中的 `M5 / M6` 主干收稳后，如确有新增公共路由或协议，本文件会同步维护：

- REST 路由
- 请求/响应 schema
- Task 查询与干预接口

当前补充的内部协议约束：

- `TaskContract.scope_description`
- `TaskContract.model_tier`
- `TaskContract.merge_policy`
- `ExecutionReport.docs_updated`
- `ExecutionReport.unresolved_risks`
- `GatePacket.review_package / artifact_refs / decision_history`
- `MissionControlService.create_and_run / list_missions / get_*`
- `MissionControlService.create_mission / decide_gate`
- `MissionControlService.get_patch`
- `MissionControlService.get_repository_qa_report`
- `MissionControlService.get_goal_brief`
- `MissionControlService.get_brainstorm_markdown`
- `MissionControlService.get_gate_markdown`
- `MissionControlService.get_operations_diagnosis`
- `MissionControlService.get_operation_traces`
- `MissionControlService.get_operation_trace_tree`
- `MissionControlService.get_task_workspace`
