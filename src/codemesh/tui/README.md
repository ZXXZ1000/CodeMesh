# tui

职责：提供最小可用的 Textual 终端工作台，不改变既有 mission/workflow/execution/qa 核心逻辑，只把现有 `mission_control_service` 能力投影成可交互的 TUI。

输入：
- `CodeMeshRuntime`
- `mission_id`
- 用户在按钮区和命令栏输入的动作

输出：
- 一个 mission control 式终端仪表盘：`mission header + metrics + pipeline + current stage + artifact + goal/task + timeline + evidence + console`
- 对 `create/resume/status/inspect/approve/revise/reject/watch/back` 等基本动作的驱动
- 对 `recover-workspace <task_id> <retry|cleanup> [comments...]` 的直接驱动

公共 API：
- `CodeMeshTuiPresenter`
- `launch_tui_session`

说明：
- TUI 复用了现有 shell 的命令语义，但没有反向侵入 `api.shell`。
- `codemesh start/resume` 仍然保持旧的最小 shell；正式 Textual 入口走 `codemesh tui start|resume ...`。
- 为了不破坏旧 CLI，Textual 依赖采用惰性导入；只有真正进入 TUI 时才会导入 `textual`。

启动方式：
- 先执行 `uv sync`
- 新建 mission：`codemesh tui start "Build a user service" --project-root .`
- 恢复 mission：`codemesh tui resume <mission_id> --project-root .`

当前工作台：
- Header：展示 mission 标题、mission_id、phase/status/gate 与 live 状态。
- Metrics：展示 progress、总任务、已完成、运行中、阻塞任务。
- Pipeline：展示 `S1..S5` 阶段轨，当前阶段会被显式高亮。
- Current Stage：展示当前阶段的状态与产品语义摘要，而不是只露一个 phase 字段。
- Primary Work：默认聚焦当前阶段主工件；Gate A 默认看 `product-document`，Gate B 默认看 `architecture-document`，治理阶段默认看 proposal。
- Goal Brief / Task Tree：把目标收口和执行拓扑并排露出来，避免用户来回切 inspect。
- Timeline / Evidence：直接接 mission timeline、execution summary、reviews summary、integrity summary 等后端读面。
- Console：继续保留命令栏与动作按钮，适合下钻 inspect、审批、watch、workspace recovery。

后端连接方式：
- 快照面直接读 `mission_control_service` 的结构化 surfaces：
  - `get_stage_statuses`
  - `list_artifact_library`
  - `get_execution_summary`
  - `get_reviews_summary`
  - `get_integrity_summary`
- live 更新通过 `subscribe_events(mission_id)` 接 mission 事件，不再只是手工刷屏。
