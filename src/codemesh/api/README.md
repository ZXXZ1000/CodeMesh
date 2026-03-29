# api

职责：承载对外 REST / SSE / CLI 适配层，把系统内部工件与状态机暴露给用户或前端。

输入：
- HTTP 请求
- SSE 订阅
- CLI 命令

输出：
- API 响应
- 流式事件
- 适配后的命令结果

公共 API：
- `create_app`
- `main`

当前已落地：
- `codemesh start "<requirement>" --project-root .`
- `codemesh start "<requirement>" --project-root . --modules app api`
- `codemesh resume <mission_id> --project-root .`
- `codemesh tui start "<requirement>" --project-root .`
- `codemesh tui resume <mission_id> --project-root .`
- `codemesh mission auto "<requirement>" --project-root . --json`
- `codemesh mission auto "<requirement>" --project-root . --executor-command "python -m my_executor" --executor-protocol codemesh_v1 --json`
- `codemesh mission drive "<requirement>" --project-root . --gate-a approve --gate-b approve --json`
- `codemesh mission create "<requirement>" --project-root . --json`
- `codemesh mission create "<requirement>" --project-root . --modules app api --json`
- `codemesh mission gate <mission_id> gate_a approve --project-root . --json`
- `codemesh mission proposal <mission_id> <proposal_id> approve --project-root . --json`
- `codemesh mission gate-package <mission_id> gate_a --project-root . --json`
- `codemesh mission inspect <mission_id> workspaces --project-root . --json`
- `codemesh mission intervene <mission_id> <task_id> <manual_fix|retry_with_guidance|skip|abort_branch> --project-root . --json`
- `codemesh mission patch <mission_id> <task_id> --project-root . --json`
- `codemesh mission list --project-root . --json`
- `codemesh mission show <mission_id> --project-root . --json`
- `create_app()`
- `GET /health`
- `GET /meta/public-api`
- `POST /api/v1/missions`
- `GET /api/v1/missions`
- `GET /api/v1/missions/{mission_id}`
- `GET /api/v1/missions/{mission_id}/gates/{gate_name}`
- `GET /api/v1/missions/{mission_id}/snapshot`
- `POST /api/v1/missions/{mission_id}/gates/{gate_name}/decision`
- `GET /api/v1/missions/{mission_id}/brief`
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
- `GET /api/v1/missions/{mission_id}/execution-reports`
- `GET /api/v1/missions/{mission_id}/qa-reports`
- `GET /api/v1/missions/{mission_id}/branch-acceptance-reports`
- `GET /api/v1/missions/{mission_id}/repository-qa-report`
- `GET /api/v1/missions/{mission_id}/task-interventions`
- `GET /api/v1/missions/{mission_id}/workspaces`
- `GET /api/v1/missions/{mission_id}/workspaces/{task_id}`
- `POST /api/v1/missions/{mission_id}/tasks/{task_id}/intervene`
- `GET /api/v1/missions/{mission_id}/patches/{task_id}`
- `GET /api/v1/missions/{mission_id}/timeline`
- `GET /api/v1/missions/{mission_id}/events`
- `POST /api/v1/missions/{mission_id}/proposals/{proposal_id}/decision`

说明：
- API 层只通过 `runtime.mission_control_service` 读取与推进 mission 数据。
- 若运行时类型未完全收口，路由层通过轻量 `MissionRuntime` / `MissionApiService` 协议适配，不越界侵入 `missions` 模块。
- `create_app()` 默认会创建 runtime，并把 `runtime.mission_control_service` 作为 mission 查询与运行后端。
- `main()` 现在同时承载 batch driver 与最小长期交互壳；`start / resume` 用于人类长会话，`mission *` 用于脚本化和调试。
- `main()` 现在同时承载正式 Textual TUI 入口；`tui start / tui resume` 用于最小可用 mission desk，旧 `start / resume` 继续保留为纯文本 shell。
- CLI 现在会显式区分 `project_root` 与 `state_root`；当 `--state-root` 未传入时，默认落到 `<project_root>/.codemesh`。
- `start / resume` 已支持最小会话命令：`status / inspect <artifact> / approve / revise <comments> / reject <comments> / approve-all / reject-all / watch / recover-workspace ... / intervene ... / quit`。
- `tui start / tui resume` 会复用同一套 mission_control 读写能力，但通过 `codemesh.tui` 的 presenter + Textual App 渲染出 `header / status / timeline / action / command` 五块工作台。
- 启动 Textual TUI 前需要先执行 `uv sync`，让运行环境安装 `textual` 依赖。
- `create / start` 现在同时支持 `--module` 和 `--modules` 两类模块偏好入口；两者互斥，且偏好会持久化到 mission read model，后续 `gate / resume` 不会丢失。
- `mission auto`、`mission drive`、`mission gate` 已支持 `--executor-command "<shell style command>"`，让适配层可以直接切到外部命令执行器，而不是永远依赖 stub。
- `--executor-protocol raw_request|codemesh_v1` 已正式进入 CLI 入口：前者兼容普通命令执行器，后者切到 `codemesh.execution.v1` envelope，对接真正按 contract scope 消费输入的 codex 执行器。
- `mission patch` 和 `GET /patches/{task_id}` 让 patch 工件成为正式公共读面，不再要求调用端自己翻 `.codemesh/patches/`。
- 适配层当前也已经把 `open-workspace <task_id>` 接到真实 workspace 协议；只有存在可打开的活跃工作区时，这个动作才会显示。已 cleanup 的 tombstone 只通过 `inspect workspaces` 或 `/workspaces` 读面暴露，不会继续伪装成可打开目录。
- `mission intervene` 与 `POST /tasks/{task_id}/intervene` 当前共享同一套任务干预语义：`retry_with_guidance -> retry`、`manual_fix -> git apply`、`skip/abort_branch -> cleanup`；其中 `skip/abort_branch` 会额外写入 mission 级 `intervention` 记录，`abort_branch` 会执行分支终止传播与 Gate B 重评估。
- `mission inspect <mission_id> task-interventions` 与 `GET /api/v1/missions/{mission_id}/task-interventions` 是同一份读面；`GET /tasks/{task_id}` 聚合视图也会附带该任务相关干预条目。
- `/api/v1/missions/{mission_id}/workspaces` 与 `mission inspect <mission_id> workspaces` 现在会统一返回任务工作区生命周期读面；调用端不需要自己去 `state_root/workspaces/` 遍历目录和 tombstone 文件。
- 测试通过 fake runtime 注入 `mission_control_service`，避免为了替换后端而越界修改 `missions` 或 `app`。
- 当前不在路由层实现 mission 业务逻辑，便于后续把真实 orchestrator/query service 接进来。
- 当前 API 已经能把 mission 下的关键 planning/execution/qa 工件以只读方式暴露出来，并提供最小 Gate 决策入口，方便 CLI 或前端先做最小审计和审批界面。
- 当前 API 也已经暴露 governance 读面和 Gate C proposal 审批入口；若 Gate B 后产生 proposal，mission 会在 `gate_c` 停住，而不是直接 completed。
- 当前 API 也已经暴露统一 Gate 审批包读面；`GET /api/v1/missions/{mission_id}/gates/{gate_name}` 会返回 `GatePacket`，调用端无需自己拼 `brief / option_memo / acceptance / proposals`。
- 当前 `POST /api/v1/missions` 对真实 `MissionControlService` 的语义是“创建 mission 并停在 Gate A pending”，不是直接冒充完整产品态的一键交付。
- `/api/v1/missions/{mission_id}/snapshot` 返回 `MissionRecord` 风格的只读视图；`payload.mission_snapshot` 是状态快照，其他字段用于恢复验收、治理和工件引用上下文。
- `/api/v1/missions/{mission_id}/timeline` 返回结构化 `MissionEvent` 列表；`/events` 会先回放 timeline，再在同一 SSE 连接上继续推送新事件，供前端或集成方走恢复 + 实时观察协议。
- `/events` 支持 `Last-Event-ID`：合法游标走增量回放；非法、越界或负数游标会退化为单条 `mission:snapshot` 事件，要求客户端执行 snapshot fallback。
- 当前 `/events` 已经是进程内常驻推送管道，但还不是跨进程 durable bus。文档和集成方都应该按这个真实能力边界来理解它。
