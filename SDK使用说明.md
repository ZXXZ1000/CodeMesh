# SDK使用说明

当前定位是 `Phase 1 完成，Phase 2 入口`。当前版本还没有对外发布独立、稳定承诺兼容性的 SDK。

Phase 1 已经具备单进程、最小可恢复的公共面；当前已经补上 state-root 持久化、统一 Gate 审批包读面、最小恢复式 CLI，以及按 `option_memo.modules` 或显式 `module/modules` 偏好生成的可配置 foundation plan。Phase 2 会优先补真实执行器、执行隔离和更稳定的 SDK，不会为了“看起来完整”先发一套会反复变形的 SDK。执行顺序见根 `TODO.md`。

如果你关心 `project_root / state_root / workspaces / patches / memory` 的目录协议，先看 [docs/运行时目录与CLI体验设计.md](docs/运行时目录与CLI体验设计.md)。
如果你关心交互式终端会话、命令语义和 `/snapshot + /events` 的同步方式，再看 [docs/终端TUI交互设计.md](docs/终端TUI交互设计.md)。

当前产品边界也需要先说清楚：CodeMesh 是一个外置工具，不是嵌进目标工程里的运行时框架。它围绕 `project_root` 工作，并把自己的状态、workspace、patch 和 mission 工件落到 `state_root`。

本地推荐安装方式：

```bash
uv tool install -e .
```

在当前阶段，建议直接通过 Python 包公共 API 使用：

- `codemesh.build_runtime(project_root=..., state_root=..., repository_check_config=...)`
- `codemesh.artifacts.*`
- `codemesh.missions.*`
- `codemesh.gates.*`
- `codemesh.decision.*`
- `codemesh.governance.*`
- `codemesh.planning.*`
- `codemesh.execution.*`
- `codemesh.qa.*`

同时已经提供最小 CLI 入口：

- `codemesh start "<requirement>" --project-root .`
- `codemesh start "<requirement>" --project-root . --modules app api`
- `codemesh resume <mission_id> --project-root .`
- `codemesh mission auto "<requirement>" --project-root . --json`
- `codemesh mission auto "<requirement>" --project-root . --module app --json`
- `codemesh mission drive "<requirement>" --project-root . --gate-a approve --gate-b approve --json`
- `codemesh tui start "<requirement>" --project-root .`
- `codemesh tui resume <mission_id> --project-root .`
- `codemesh mission create "<requirement>" --project-root . --json`
- `codemesh mission gate <mission_id> gate_a approve --project-root . --json`
- `codemesh mission proposal <mission_id> <proposal_id> approve --project-root . --json`
- `codemesh mission gate-package <mission_id> gate_a --project-root . --json`
- `codemesh mission inspect <mission_id> operations --project-root . --json`
- `codemesh mission inspect <mission_id> operations-summary --project-root . --json`
- `codemesh mission inspect <mission_id> operations-traces --project-root . --json`
- `codemesh mission inspect <mission_id> operation-trace-tree --project-root . --trace-id <trace_id> --json`
- `codemesh mission inspect <mission_id> workspaces --project-root . --json`
- `codemesh mission patch <mission_id> <task_id> --project-root . --json`
- `codemesh mission list --project-root . --json`
- `codemesh mission show <mission_id> --project-root . --json`

说明：

- CLI 现在同时提供三条入口：batch mission driver、保守的长期交互壳（`start / resume`），以及正式 Textual TUI 最小版（`tui start / tui resume`）。
- 如果你要在一次命令里完成创建、审批、查看工件，优先用 CLI。
- 如果你要把 CodeMesh 嵌进自己的 Python 进程，优先用 `build_runtime(project_root=..., state_root=...)` + `MissionControlService`。
- 不显式传模块偏好时，Gate A 通过后会按 `option_memo.modules` 生成多模块 foundation plan；显式传 `--module` 会收窄为单模块，显式传 `--modules` 会固定模块顺序。
- `--module` 与 `--modules` 互斥；如果同时传，CLI 会直接拒绝，而不是把冲突语义留给后端猜。
- `create / start` 阶段传入的 `module/modules` 会写进 mission state；后续跨进程 `gate / resume` 继续推进时不会丢失。
- CLI 默认会把 `state_root` 解析为 `<project_root>/.codemesh`，并在 mission payload 中回显 `runtime.project_root / runtime.state_root`。
- 当 `state_root` 存在时，runtime 还会派生 `runtime.workspace_root=<state_root>/workspaces`；当前 workflow 会把任务执行落到这个受控工作区。
- `merge_policy.requires_isolated_workspace=True` 的任务才会真正进入受控工作区；如果合同显式关闭这条规则，workflow 会直接在 `project_root` 上执行，并跳过 patch 元数据回填。
- 当 `state_root` 存在时，runtime 还会派生 `runtime.patch_root=<state_root>/patches`；当前 workflow 会把工作区 diff 写成 patch，并通过 `ExecutionReport.patch_path / patch_empty / patch_changed_files` 暴露出来。
- 如果 task workspace 创建后，`project_root` 在同一 `owned_paths` 上又被别的执行流改动，merge 会被拒绝；默认 `conflict_policy=escalate` 时，任务会被降级成 `blocked + escalate`，`qa_report` 也会 blocked，mission 继续停在 `executing`，不会打开 Gate B；显式改成 `abort` 时才会得到 `failed + abort`。
- copy workspace 当前走的是 `owned_paths` 目录级回写；git worktree 当前会先把任务改动提交到 task branch，再尝试 merge 回 `target_branch`。为了避免 CodeMesh 偷偷切换用户仓库状态，只有当 `project_root` 当前检出的分支就是 `target_branch` 时，才允许自动 git merge。
- `codemesh mission patch <mission_id> <task_id>` 会直接读取 `.codemesh/patches/<mission>/<task>.patch`；非 `--json` 模式输出 diff 原文，`--json` 模式输出结构化 patch payload。
- `codemesh mission workspace <mission_id> <task_id> --json` 与 `runtime.mission_control_service.get_task_workspace()` 现在除了返回 `task_id / workspace_path`，还会在工作区内存在 metadata 或 tombstone 时附带 `metadata`，供上层读取 workspace 生命周期、恢复语义与执行模式信息。
- `runtime.mission_control_service.list_task_workspaces(mission_id)` 与 `codemesh mission inspect <mission_id> workspaces --json` 会统一返回 mission 下所有工作区生命周期条目，包含仍活跃的目录和已 cleanup 的 tombstone；`metadata` 当前稳定给出 `lifecycle_status / recovery_action / recovery_state / openable / retry_safe / cleanup_safe / manual_resolution_required / terminal / last_transition_at`。
- `codemesh start / resume` 进入长期交互壳后，当前支持 `status / inspect <artifact> / approve / revise <comments> / reject <comments> / approve-all / reject-all / watch / open-workspace <task_id> / quit`。shell 现在也已经能读 `inspect operations-traces` 与 `inspect operations_trace <trace_id>`；只有存在可打开的活跃工作区时，`open-workspace` 才会暴露；已 cleanup 的 workspace 只通过 `inspect workspaces` 暴露。
- `codemesh tui start / tui resume` 会进入正式 Textual 工作台，当前已不是简单命令输出窗，而是 `sidebar + main panel + actions + command output` 的 mission desk：`main panel` 默认聚焦当前 gate/task/proposal，`watch` 会切到 timeline watch mode，`back` 会恢复默认主面板。
- `mission auto`、`mission drive`、`mission gate` 还支持 `--executor-command "<shell style command>"`，可把 Gate A 之后的任务执行切换到外部命令执行器。
- `--executor-protocol raw_request|codemesh_v1` 现在已经进入 CLI 公共面：`raw_request` 兼容普通命令执行器，`codemesh_v1` 会切到 `CodexCliExecutor`，通过正式的 `codemesh.execution.v1` envelope（`request + scope`）对接外部 codex 执行器。
- execution 模块当前同时保留 `CommandCodexExecutor` 与 `CodexCliExecutor`，组合根会按 `build_runtime(..., executor_protocol=...)` 自动选型。
- `build_runtime(..., repository_check_config=...)` 现在会把仓库级 QA 配置同时注入 workflow / pipeline；不传时保持旧行为，不会强制开启命令检查。
- 默认情况下，Gate A 批准后生成的任务树会按 `option_memo.modules` 展开为多模块 foundation plan；例如 `"Build a user service"` 当前会生成 `app + api` 两个模块分支。显式传 `module=` 仍然会强制收敛成单模块路径。
- 在默认 `stub executor + 空 project_root` 场景下，foundation workflow 现在不会再伪装成 completed：因为 `branch_acceptance` 已经是真实 verify，若目标工程里没有实际代码可验，mission 会合理停在 `executing / active`，等待真实 executor 或人工处理。

当前值得优先关注的公共协议：

- `codemesh.planning.TaskContract`
- `codemesh.planning.MergePolicy`
- `codemesh.execution.ExecutorFailureKind`
- `codemesh.execution.ExecutionReport`
- `codemesh.execution.CodexCliExecutionScope`
- `codemesh.execution.WorkspaceMergeBlockReason`
- `codemesh.execution.CommandCodexExecutor`
- `codemesh.execution.CodexCliExecutor`
- `codemesh.qa.RepositoryCheckService`
- `codemesh.qa.RepositoryCheckConfig`
- `codemesh.qa.RepositoryCommandCheck`
- `codemesh.missions.MissionControlService`
- `codemesh.missions.MissionEvent`
- `codemesh.missions.MissionRecord`
- `codemesh.observability.ObservabilityStore`
- `codemesh.observability.OperationRecord`
- `codemesh.observability.OperationStatus`

当前 `MissionControlService` 里和执行隔离最相关的公共读面包括：

- `get_operations(mission_id)`
- `get_operations_summary(mission_id)`
- `get_task_workspace(mission_id, task_id)`
- `list_task_workspaces(mission_id)`

当前 `build_runtime()` 会装配：

- `ArtifactStore`
- `DecisionService`
- `MissionService`
- `GateService`
- `GovernanceService`
- `PlanningService`
- `ExecutionService`
- `QAService`
- `MissionControlService`
- `MissionPipelineService`
- `MissionOrchestrator`

如果你已经有一个外部执行器命令，也可以直接把它接进组合根：

```python
runtime = build_runtime(
    project_root=".",
    state_root=".codemesh",
    executor_command=("python", "-m", "my_executor"),
    executor_protocol="codemesh_v1",
)
```

如果你要把仓库级 QA 接到真实工程命令，也可以直接从组合根注入：

```python
from codemesh.app import build_runtime
from codemesh.qa import QAService, RepositoryCommandCheck

qa_service = QAService()
runtime = build_runtime(
    project_root=".",
    state_root=".codemesh",
    repository_check_config=qa_service.build_repository_config(
        command_working_directory=".",
        command_checks=(
            RepositoryCommandCheck(
                name="ruff",
                command=("uv", "run", "ruff", "check", "src", "tests"),
            ),
        ),
    ),
)
```

说明：

- 这些命令检查会写进 `repository_qa_report`，并把 `command / exit_code / stdout / stderr` 保留下来。
- foundation workflow 现在会把 `repository_qa_report` 纳入 Gate B 准入和 Gate B 审批包；最新工件 id 会写进 `artifact_refs.repository_qa_report_id`。
- 成功完成且使用 `task_branch` 隔离策略的任务，workspace 会在安全条件成立时于 merge 后自动清理；失败、blocked、冲突任务会保留现场，方便继续人工排查。

当前可直接调用的主流程入口：

- `runtime.mission_pipeline.run_demo(raw_request)`
- `runtime.mission_orchestrator.run_minimal_flow(raw_request)`
- `runtime.mission_control_service.create_and_run(raw_request, module=None, modules=None)`
- `runtime.mission_control_service.create_mission(raw_request, module=None, modules=None)`
- `runtime.mission_control_service.decide_gate(mission_id, decision, module=None, modules=None)`
- `runtime.mission_control_service.list_missions()`
- `runtime.mission_control_service.get_mission(mission_id)`
- `runtime.mission_control_service.get_gate_packet(mission_id, gate_name)`
- `runtime.mission_control_service.get_brief(mission_id)`
- `runtime.mission_control_service.get_cards(mission_id)`
- `runtime.mission_control_service.get_option_memo(mission_id)`
- `runtime.mission_control_service.get_acceptance(mission_id)`
- `runtime.mission_control_service.get_governance(mission_id)`
- `runtime.mission_control_service.get_decision_log(mission_id)`
- `runtime.mission_control_service.get_failure_registry(mission_id)`
- `runtime.mission_control_service.get_proposals(mission_id)`
- `runtime.mission_control_service.get_artifact_refs(mission_id)`
- `runtime.mission_control_service.get_task_tree(mission_id)`
- `runtime.mission_control_service.get_task_contracts(mission_id)`
- `runtime.mission_control_service.get_execution_reports(mission_id)`
- `runtime.mission_control_service.get_qa_reports(mission_id)`
- `runtime.mission_control_service.get_branch_acceptance_reports(mission_id)`
- `runtime.mission_control_service.get_repository_qa_report(mission_id)`
- `runtime.mission_control_service.get_operations(mission_id)`
- `runtime.mission_control_service.get_operations_summary(mission_id)`
- `runtime.mission_control_service.get_task_workspace(mission_id, task_id)`
- `runtime.mission_control_service.get_patch(mission_id, task_id)`
- `runtime.mission_control_service.get_timeline(mission_id)`
- `runtime.mission_control_service.decide_proposal(mission_id, proposal_id, action=..., comments=None, decided_by="human_founder")`
- `proposal_id` 是稳定内容 ID，而不是递增序号；调用方应把它视为不透明标识并原样透传。

说明：`runtime.mission_pipeline.run_demo()` 不再把失败或 unresolved risks 伪装成完成态；失败会停在 `executing`，存在治理提案时会停在 `Gate C`。

当前对前端或外部集成最重要的 mission 读取能力：

- `runtime.mission_control_service.get_mission(mission_id)` 返回 `MissionRecord`。HTTP `GET /api/v1/missions/{mission_id}/snapshot` 就是把这个 read model 包进 `ArtifactPayloadResponse`，其中 `payload.mission_snapshot` 是当前状态快照，`payload.acceptance_summary / governance_summary / artifact_refs` 则是同一时刻的配套视图。
- `runtime.mission_control_service.get_timeline(mission_id)` 返回按 `event_id` 排序的 `MissionEvent` 元组。HTTP `GET /api/v1/missions/{mission_id}/timeline` 直接暴露结构化事件数组，适合审计和调试。
- `MissionEvent.payload` 现在会稳定带 `_event_context`，至少包含 `namespace / entity / verb / trace_id`；主流程关键事件还会补 `phase / current_gate / status / task_id / artifact_id`，因此 timeline 已经开始具备排障所需的最小结构化上下文。
- `runtime.mission_control_service.get_gate_packet(mission_id, gate_name)` 返回统一 `GatePacket`。HTTP `GET /api/v1/missions/{mission_id}/gates/{gate_name}` 直接暴露同一结构，前端或 CLI 不必自己拼审批包。
- `runtime.mission_control_service.get_patch(mission_id, task_id)` 返回指定任务的 patch 工件，包含 `task_id / patch_path / patch_empty / patch_changed_files / content`；HTTP `GET /api/v1/missions/{mission_id}/patches/{task_id}` 与 CLI `codemesh mission patch ...` 暴露同一读面。
- `runtime.mission_control_service.get_execution_reports(mission_id)` 返回的 `ExecutionReport` 若因 workspace merge 冲突被拒绝，会明确带出冲突后的 `status / retry_directive / blocked_reason / unresolved_risks`；默认是 `blocked + escalate`，合同显式要求 `abort` 时才是 `failed + abort`。调用方不需要再猜“进不进 Gate B”。
- 外部 executor 协议错误现在也会尽量落成结构化 `ExecutionReport`，并通过 `executor_failure_kind` 区分 `command_start_failed / command_exit_nonzero / empty_stdout / invalid_json / invalid_response_envelope / invalid_report_payload`。
- Gate A 的 `REVISE` 现在是增量重跑语义：系统会累积历史 revise comments、把最新 revise 作为最高优先级、重算 `brief/cards/memo`，并重新进入 Gate A 审批；旧版本工件不会被覆盖，而是继续保留在历史里。
- foundation workflow 现在会生成 `repository_qa_report` 并将其纳入 Gate B 准入判定；仓库级 QA 是 scoped 的（只覆盖当前 TaskContract 路径集合），不会越权扫描整仓。
- `repository_qa_report` 现在也有统一读面；Python `get_repository_qa_report()`、HTTP `/repository-qa-report` 与交互 shell `inspect repository_qa` / `repository-qa` / `repository_qa_report` 读取的是同一份工件。batch CLI 当前稳定暴露的是 `mission show` 的 `artifact_refs.repository_qa_report_id` 与 `mission gate-package ... gate_b` 的 review package，而不是单独的 inspect target。
- `get_task_workspace()` 现在会优先返回 workspace metadata；如果目录已经被自动 cleanup，但 tombstone 记录仍在，则错误语义会明确说明该 workspace 已被清理。
- `list_task_workspaces()` / `get_task_workspace()` 返回的 metadata 现在已经显式带 `lifecycle_status / mergeable / finalized_reason / merge_block_reason / merge_block_detail / recovery_action / openable / retry_safe / cleanup_safe / last_transition_at`，其中 `merge_block_reason` 会稳定区分 `project_root_drifted / out_of_scope_changes / target_branch_mismatch / git_merge_failed / invalid_metadata`。
- mission 控制面的 workspace 读面顶层现在还会统一补出 `workspace_openable / recommended_action / recovery_hint`，上层工作台不必再自己把 metadata 翻译成人类动作建议。
- `get_operations()` 返回结构化 `OperationRecord` 元组，和 timeline 并行存在：timeline 负责“走到哪了”，operations 负责“为什么这样做、哪里失败、证据是什么”。
- `get_operations_summary()` 返回 mission 级轻量 observability 汇总，适合 CLI/TUI 顶部状态条或健康概览卡片，不必每次都下钻全量 `OperationRecord`。
- `get_operation_traces()` 返回 trace 级摘要；`get_operation_trace_tree(mission_id, trace_id)` 返回单条链路的 span tree，适合直接回答“哪条链路卡住了、根 span 是谁、子步骤有哪些”。
- `runtime.mission_control_service.get_failure_registry(mission_id)` 现在返回的每条 failure 都会附带 `artifact_refs`，可直接回指产生该治理失败的 `execution_report / qa_report` 工件。
- `runtime.mission_control_service.get_governance()` / `get_decision_log()` / `get_failure_registry()` / `get_proposals()` 对应治理读面；当 Gate B 后出现 proposal 时，mission 不会直接 completed，而会停在 `Gate C`。
- HTTP `GET /api/v1/missions/{mission_id}/events` 现在会先回放 timeline，再在同一连接上持续推送该 mission 的新事件。当前实现仍然支持 `Last-Event-ID` 增量回放：没有 header 就先回放全量 timeline；header 是合法整数时先回放 `event_id > cursor` 的事件；header 非法、为负数或超出当前最新事件时，服务端先返回单条 `mission:snapshot` 事件，要求客户端用 snapshot 全量重建。
- 当启用 workspace protocol 时，timeline 还会额外发出 `workspace:lifecycle` 事件，把 `lifecycle_status / workspace_exists / mergeable / merge_block_reason / workspace_mode` 接进同一条事件流。
- 现在的 `/events` 已经是进程内实时事件流，但还不是跨进程 durable bus。它适合当前 CLI/TUI 的实时观察与恢复，不该被继续写成“只有静态回放”，也不该被夸成完整消息基础设施。

最小使用示例：

```python
from codemesh.app import build_runtime
from codemesh.gates import GateAction, GateDecision, GateName

runtime = build_runtime(
    project_root=".",
    state_root=".codemesh",
)
record = runtime.mission_control_service.create_mission(
    "我需要一个用户管理服务",
    modules=("app", "api"),
)
record = runtime.mission_control_service.decide_gate(
    record.mission_snapshot.mission_id,
    GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
)
record = runtime.mission_control_service.decide_gate(
    record.mission_snapshot.mission_id,
    GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
)
if record.mission_snapshot.current_gate == GateName.GATE_C:
    proposal = runtime.mission_control_service.get_proposals(record.mission_snapshot.mission_id)[0]
    record = runtime.mission_control_service.decide_proposal(
        record.mission_snapshot.mission_id,
        proposal.proposal_id,
        action=GateAction.APPROVE,
    )
gate_packet = runtime.mission_control_service.get_gate_packet(
    record.mission_snapshot.mission_id,
    GateName.GATE_B,
)
brief = runtime.mission_control_service.get_brief(record.mission_snapshot.mission_id)
acceptance = runtime.mission_control_service.get_acceptance(record.mission_snapshot.mission_id)
timeline = runtime.mission_control_service.get_timeline(record.mission_snapshot.mission_id)
```

后续只有在 `TODO.md` 的 `P0 / P1` 收稳后，才会补齐稳定 SDK 入口；届时本文件会同步维护：

- 安装方式
- 初始化方式
- Mission 发起接口
- Gate 提交接口
- Gate C proposal 决策接口
- mission snapshot / timeline / SSE 订阅接口
- 任务与工件查询接口
