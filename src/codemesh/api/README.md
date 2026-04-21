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
- `codemesh mission create "<requirement>" --project-root . --plan-template contract_freeze --json`
- `codemesh mission gate <mission_id> gate_a approve --project-root . --json`
- `codemesh mission proposal <mission_id> <proposal_id> approve --project-root . --json`
- `codemesh mission gate-package <mission_id> gate_a --project-root . --json`
- `codemesh mission gate-package <mission_id> gate_a --markdown-view audit --project-root . --json`
- `codemesh mission inspect <mission_id> workspaces --project-root . --json`
- `codemesh mission inspect <mission_id> organization-blueprint --project-root . --json`
- `codemesh mission intervene <mission_id> <task_id> <manual_fix|retry_with_guidance|skip|abort_branch> --project-root . --json`
- `codemesh mission patch <mission_id> <task_id> --project-root . --json`
- `codemesh mission list --project-root . --json`
- `codemesh mission show <mission_id> --project-root . --json`
- `create_app()`
- `GET /health`
- `GET /meta/public-api`
- `GET /meta/organization-blueprint`
- `POST /api/v1/missions`
- `GET /api/v1/missions`
- `GET /api/v1/missions/{mission_id}`
- `GET /api/v1/missions/{mission_id}/stages`
- `GET /api/v1/missions/{mission_id}/stages/stream`
- `GET /api/v1/approvals`
- `GET /api/v1/approvals/{approval_id}`
- `GET /api/v1/missions/{mission_id}/artifact-library`
- `GET /api/v1/missions/{mission_id}/artifact-library/stream`
- `GET /api/v1/artifacts/{artifact_id}`
- `GET /api/v1/artifacts/{artifact_id}/versions`
- `GET /api/v1/artifacts/{artifact_id}/export?format=json|markdown`
- `GET /api/v1/artifacts/{artifact_id}/diff`
- `GET /api/v1/missions/{mission_id}/gates/{gate_name}`
- `GET /api/v1/missions/{mission_id}/gates/{gate_name}/markdown?view=human|audit`
- `GET /api/v1/missions/{mission_id}/snapshot`
- `POST /api/v1/missions/{mission_id}/gates/{gate_name}/decision`
- `GET /api/v1/missions/{mission_id}/brief`
- `GET /api/v1/missions/{mission_id}/goal-brief`
- `GET /api/v1/missions/{mission_id}/product-document`
- `GET /api/v1/missions/{mission_id}/architecture-document`
- `GET /api/v1/missions/{mission_id}/product-execution-mapping`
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
- `GET /api/v1/missions/{mission_id}/module-delivery-bundles`
- `GET /api/v1/missions/{mission_id}/tasks/{task_id}`
- `GET /api/v1/missions/{mission_id}/repository-qa-report`
- `GET /api/v1/missions/{mission_id}/task-interventions`
- `GET /api/v1/missions/{mission_id}/upward-review-chain`
- `GET /api/v1/missions/{mission_id}/runtime-health`
- `GET /api/v1/missions/{mission_id}/execution`
- `GET /api/v1/missions/{mission_id}/execution/stream`
- `GET /api/v1/missions/{mission_id}/reviews`
- `GET /api/v1/missions/{mission_id}/reviews/stream`
- `GET /api/v1/missions/{mission_id}/strategic-validation`
- `GET /api/v1/missions/{mission_id}/integrity`
- `GET /api/v1/missions/{mission_id}/integrity/stream`
- `GET /api/v1/missions/{mission_id}/runtime-layout`
- `GET /api/v1/missions/{mission_id}/operations`
- `GET /api/v1/missions/{mission_id}/operations/summary`
- `GET /api/v1/missions/{mission_id}/operations/diagnosis`
- `GET /api/v1/missions/{mission_id}/operations/traces`
- `GET /api/v1/missions/{mission_id}/operations/traces/{trace_id}`
- `GET /api/v1/missions/{mission_id}/workspaces`
- `GET /api/v1/missions/{mission_id}/workspaces/{task_id}`
- `POST /api/v1/missions/{mission_id}/workspaces/{task_id}/recover`
- `POST /api/v1/missions/{mission_id}/tasks/{task_id}/intervene`
- `GET /api/v1/missions/{mission_id}/patches/{task_id}`
- `GET /api/v1/missions/{mission_id}/codebase?path=.`
- `GET /api/v1/missions/{mission_id}/diff`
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
- `inspect brainstorm-markdown`、`inspect gate-markdown` 与 `inspect gate-markdown-audit` 现在会直接输出 Markdown 审阅文档；其中 `gate-markdown-audit` 会保留角色 prompt、阶段占位和审计细节。
- `codemesh mission gate-package <mission_id> <gate_name> --markdown-view human|audit` 与 `GET /api/v1/missions/{mission_id}/gates/{gate_name}/markdown?view=human|audit` 现在共享同一套 Gate Markdown 读面；用户可以在结构化审批包和原始审阅文档之间显式切换。
- `GET /meta/organization-blueprint` 与 `mission inspect ... organization-blueprint` 现在共享同一份组织蓝图读面，验收时不必再从 README 里手工比对角色树。
- `mission inspect <mission_id> architecture-document` 与 `GET /api/v1/missions/{mission_id}/architecture-document` 现在共享同一份架构文档读面。
- `mission inspect <mission_id> product-execution-mapping`、shell `inspect product-execution-mapping` 与 `GET /api/v1/missions/{mission_id}/product-execution-mapping` 现在共享同一份 Gate B traceability 工件读面。
- `tui start / tui resume` 会复用同一套 mission_control 读写能力，但通过 `codemesh.tui` 的 presenter + Textual App 渲染出 `header / status / timeline / action / command` 五块工作台。
- 启动 Textual TUI 前需要先执行 `uv sync`，让运行环境安装 `textual` 依赖。
- `create / start` 现在同时支持 `--module` 和 `--modules` 两类模块偏好入口；两者互斥，且偏好会持久化到 mission read model，后续 `gate / resume` 不会丢失。
- `create / start / auto / drive` 的 `--plan-template` 现在支持：
  - `library_package`
  - `backend_crud`
  - `cli_tool`
  - `contract_freeze`
- `mission auto`、`mission drive`、`mission gate` 已支持 `--executor-command "<shell style command>"`，让适配层可以直接切到外部命令执行器，而不是永远依赖 stub。
- `--executor-protocol raw_request|codemesh_v1` 已正式进入 CLI 入口：前者兼容普通命令执行器，后者切到 `codemesh.execution.v1` envelope，对接真正按 contract scope 消费输入的 codex 执行器。
- `mission patch` 和 `GET /patches/{task_id}` 让 patch 工件成为正式公共读面，不再要求调用端自己翻 `.codemesh/patches/`。
- 适配层当前也已经把 `open-workspace <task_id>` 接到真实 workspace 协议；只有存在可打开的活跃工作区时，这个动作才会显示。已 cleanup 的 tombstone 只通过 `inspect workspaces` 或 `/workspaces` 读面暴露，不会继续伪装成可打开目录。
- `mission intervene` 与 `POST /tasks/{task_id}/intervene` 当前共享同一套任务干预语义：`retry_with_guidance -> retry + mission intervention`、`manual_fix -> git apply`、`skip/abort_branch -> cleanup + mission intervention`；其中 `abort_branch` 会执行分支终止传播与 Gate B 重评估。
- `mission inspect <mission_id> task-interventions` 与 `GET /api/v1/missions/{mission_id}/task-interventions` 是同一份读面；`mission inspect <mission_id> module-delivery-bundles` 与 `GET /api/v1/missions/{mission_id}/module-delivery-bundles` 则把 `L5` 的模块交付包正式公开出来。
- `mission inspect <mission_id> upward-review-chain` 与 `GET /api/v1/missions/{mission_id}/upward-review-chain` 现在会直接暴露 `L4 / L3 / L2` 的机械审查链，调用方不必再自己从 Gate C Markdown 里反解析。
- `GET /api/v1/missions/{mission_id}/tasks/{task_id}` 聚合视图现在除了 `task_interventions`，还会在 branch 节点上附带对应 `module_delivery_bundle`，方便上层直接读取 send-back 上下文。
- automatic send-back 现在还会进入 `GET /api/v1/missions/{mission_id}/failure-registry` 对应的标准 `FailureRecord` 读面；调用方可以先读统一失败模型，再按 `artifact_refs` 追到 bundle 证据。
- `/api/v1/missions/{mission_id}/workspaces` 与 `mission inspect <mission_id> workspaces` 现在会统一返回任务工作区生命周期读面；调用端不需要自己去 `state_root/workspaces/` 遍历目录和 tombstone 文件。
- 测试通过 fake runtime 注入 `mission_control_service`，避免为了替换后端而越界修改 `missions` 或 `app`。
- 当前不在路由层实现 mission 业务逻辑，便于后续把真实 orchestrator/query service 接进来。
- 当前 API 已经能把 mission 下的关键 planning/execution/qa 工件以只读方式暴露出来，并提供最小 Gate 决策入口，方便 CLI 或前端先做最小审计和审批界面。
- 当前 API 也已经暴露 governance 读面和 Gate C proposal 审批入口；若 Gate B 后产生 proposal，mission 会在 `gate_c` 停住，而不是直接 completed。
- 当前 API 也已经暴露统一 Gate 审批包读面；`GET /api/v1/missions/{mission_id}/gates/{gate_name}` 会返回 `GatePacket`，调用端无需自己拼 `brief / option_memo / acceptance / proposals`。
- `GET /api/v1/missions/{mission_id}/architecture-document` 现在会同时暴露：
  - `approved_product_modules`：Gate A 批准的产品模块词表
  - `recommended_modules`：当前架构冻结下来的执行模块词表
- `GET /api/v1/missions/{mission_id}/product-execution-mapping` 现在会正式暴露：
  - `entries[].execution_module`
  - `entries[].product_scope_refs`
  - `entries[].status`
  - `uncovered_product_modules`
  - `summary`
- `GET /api/v1/missions/{mission_id}/gates/gate_b` 的 `summary` 与 Gate B Markdown 现在都从真实 `gate_b_checklist` 推导 readiness；只要 goal alignment / requirement coverage / documentation 还有 blocking gap，就不会再假阳性地声称 ready。
- 其中 `gate_c` 对应的 `review_package` 是 `GateCReviewPackage`，固定带 `goal_brief / brief / acceptance / governance / decision_log / failure_registry / proposals`，并且其 Markdown 读面由控制层按当前治理数据动态渲染。
- 当前 `POST /api/v1/missions` 对真实 `MissionControlService` 的语义是“创建 mission 并停在 Gate A pending”，不是直接冒充完整产品态的一键交付。
- `/api/v1/missions/{mission_id}/snapshot` 返回 `MissionRecord` 风格的只读视图；`payload.mission_snapshot` 是状态快照，其他字段用于恢复验收、治理和工件引用上下文。
- `/api/v1/missions/{mission_id}/timeline` 返回结构化 `MissionEvent` 列表；`/events` 会先回放 timeline，再在同一 SSE 连接上继续推送新事件，供前端或集成方走恢复 + 实时观察协议。
- `/events` 支持 `Last-Event-ID`：合法游标走增量回放；非法、越界或负数游标会退化为单条 `mission:snapshot` 事件，要求客户端执行 snapshot fallback。
- `/timeline` 与 `/events` 现在也是正式 completion / approval hook，而不是“只读日志流”。关键事件类型固定为：
  - `stage:started`
  - `stage:completed`
  - `artifact:ready`
  - `approval:requested`
  - `approval:resolved`
  - `mission:completed`
- 集成方应优先消费这些结构化事件，而不是继续轮询 `snapshot.phase / current_gate` 猜状态。每条信号至少稳定带出：
  - `summary`
  - `artifact_refs`
  - `next_action`
  - `requires_human`
  - `inspect_target`
  - `api_path`
  以及类型字段：`stage_id / stage_kind / gate_id / action / artifact_kind`。
- 推荐消费规则：
  - 等阶段完成，监听 `stage:completed`
  - 等人工审批，监听 `approval:requested`
  - 等审批结果，监听 `approval:resolved`
  - 等 mission 结束，监听 `mission:completed`
- 当前 `/events` 已经是进程内常驻推送管道，但还不是跨进程 durable bus。文档和集成方都应该按这个真实能力边界来理解它。

## 前端产品化可见面

CodeMesh 的主 UI 不应该直接把现有所有 REST 路由一股脑暴露成前台能力。前端真正要消费的是 Mission Control 的对象模型，而不是底层 orchestration 调试面。

当前建议冻结的前端可见对象只有八组：

1. `Mission`
2. `Approval`
3. `Artifact`
4. `Planning`
5. `Execution`
6. `Review`
7. `Audit`
8. `Integrity`

### 推荐的前端可见 API 分组

| 产品对象 | 推荐前端入口 | 当前后端基础 | 当前状态 |
| --- | --- | --- | --- |
| `Mission` | `/api/v1/missions`, `/api/v1/missions/{mission_id}`, `/api/v1/missions/{mission_id}/stages` | 已有 mission create/list/show，现已补 stage rail | `第一版已具备，仍缺 manual-stop` |
| `Approval` | `/api/v1/approvals`, `/api/v1/approvals/{approval_id}` | 已把 `gates/*` 包装成统一审批对象 | `第一版已具备` |
| `Artifact` | `/api/v1/missions/{id}/artifact-library`, `/api/v1/artifacts/{artifact_id}`, `/versions`, `/diff`, `/export` | 主工件读面 + artifact library/version lineage 已包装 | `第一版已具备` |
| `Planning` | `/api/v1/missions/{id}/task-tree`, `/task-contracts`, `/tasks/{task_id}` | 已有 | `已具备可用底座` |
| `Execution` | `/api/v1/missions/{id}/execution`, `/tasks/{task_id}/execution-report`, `/tasks/{task_id}/evidence` | 已从 execution/qa/branch/module bundle 聚合出 summary | `第一版已具备，evidence detail 仍缺` |
| `Review` | `/api/v1/missions/{id}/reviews`, `/strategic-validation` | 已从 upward-review-chain + governance + integrity 聚合摘要 | `第一版已具备` |
| `Audit` | `/api/v1/missions/{id}/timeline`, `/api/v1/missions/{id}/events` | 已有 timeline + SSE | `已具备` |
| `Integrity` | `/api/v1/missions/{id}/integrity`, `/ai-invocations` | 已把 runtime-health + executor 信息收口成安全摘要 | `第一版已具备` |

### 当前最值得前端直接用的现有接口

- `POST /api/v1/missions`
- `GET /api/v1/missions`
- `GET /api/v1/missions/{mission_id}`
- `GET /api/v1/missions/{mission_id}/gates/{gate_name}`
- `GET /api/v1/missions/{mission_id}/gates/{gate_name}/markdown?view=human|audit`
- `GET /api/v1/missions/{mission_id}/product-document`
- `GET /api/v1/missions/{mission_id}/architecture-document`
- `GET /api/v1/missions/{mission_id}/goal-brief`
- `GET /api/v1/missions/{mission_id}/artifact-library`
- `GET /api/v1/artifacts/{artifact_id}`
- `GET /api/v1/artifacts/{artifact_id}/versions`
- `GET /api/v1/artifacts/{artifact_id}/diff`
- `GET /api/v1/artifacts/{artifact_id}/export`
- `GET /api/v1/missions/{mission_id}/task-tree`
- `GET /api/v1/missions/{mission_id}/task-contracts`
- `GET /api/v1/missions/{mission_id}/tasks/{task_id}`
- `GET /api/v1/missions/{mission_id}/execution`
- `GET /api/v1/missions/{mission_id}/reviews`
- `GET /api/v1/missions/{mission_id}/strategic-validation`
- `GET /api/v1/missions/{mission_id}/integrity`
- `GET /api/v1/missions/{mission_id}/timeline`
- `GET /api/v1/missions/{mission_id}/events`
- `GET /api/v1/missions/{mission_id}/stages/stream`
- `GET /api/v1/missions/{mission_id}/artifact-library/stream`
- `GET /api/v1/missions/{mission_id}/execution/stream`
- `GET /api/v1/missions/{mission_id}/reviews/stream`
- `GET /api/v1/missions/{mission_id}/integrity/stream`

这些已经足够支撑第一版：

- Mission Dashboard
- Approval Inbox
- Product / Architecture Approval
- Artifact Library
- Goal Brief + Task Tree + Task Contract
- Execution Monitor
- Review / Strategic Validation
- Integrity Badge
- Timeline / Event Stream

流式读面补充：

- `/events` 仍是 mission 级总线
- `stages / artifact-library / execution / reviews / integrity` 现在各自有 SSE sibling route，前端可以直接订阅具体面板
- 所有 stream route 都支持 `?once=true`，用于预览、smoke test 和不保长连的集成环境

### 当前不应直接暴露给主 UI 的调试面

下面这些接口保留价值很高，但应默认归到 debug / operator 视图，而不是普通用户主工作台：

- `/api/v1/missions/{mission_id}/operations*`
- `/api/v1/missions/{mission_id}/workspaces*`
- `/api/v1/missions/{mission_id}/patches/{task_id}`
- `/api/v1/missions/{mission_id}/codebase`
- `/api/v1/missions/{mission_id}/diff`
- `/api/v1/missions/{mission_id}/task-interventions`
- `/api/v1/missions/{mission_id}/runtime-health`
- `/api/v1/missions/{mission_id}/runtime-layout`

原因很简单：它们描述的是运行细节、工作区、patch、诊断和恢复机制，不是 Mission Control 主页面的稳定心智模型。

### 当前产品化缺口

现在 API 层的主要缺口不是“没有接口”，而是“没有前端稳定读面”：

- 许多前台对象仍然只能从 `GatePacket` 或多个底层 payload 里拼出来
- `ArtifactPayloadResponse(payload: Any)` 还太宽，不适合作为正式前端合同
- execution evidence detail 还没有正式 wrapper
- 前端仍然需要理解 `phase / gate / artifact refs / bundle` 这些内部结构，认知负担过高

因此，下一阶段 API 产品化的重点不是继续加更多底层路由，而是把现有工件和状态收口成前端稳定对象。
