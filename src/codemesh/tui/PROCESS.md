# PROCESS

## 本轮推进：从最小入口收口成 mission desk（2026-03-28）

- TUI 现在不再只是“按下按钮后把输出丢到窗口里”。主面板会按当前 phase 自动聚焦默认工件，`watch` 进入 timeline watch mode，`back` 回到默认主面板。
- presenter 新增 `missions / switch <mission_id>`，允许在同一工作台内切 mission，不必退回 CLI 外层再重开。
- `inspect operations-traces` 现在不只是命令语义存在，而会真正进入主面板，和 Gate Packet / Task Tree / Proposals 一样成为正式审阅对象。
- Textual app 的布局也开始向设计稿收敛：当前已经固定成 `sidebar + main panel + actions + command output` 四块明确区域，而不再只有一块命令输出窗。

## 测试

- `PYTHONPATH=src .venv/bin/pytest tests/tui/test_presenter.py tests/tui/test_cli_tui.py -q`
- 结果：`7 passed in 0.31s`

## 本轮补齐：状态栏接入 operations summary（2026-03-28）

- TUI presenter 现在不只显示 mission phase/status/gate，还会直接显示 mission 级 `operations` 汇总。
- `inspect operations_summary` 已加入 presenter 命令语义，和 HTTP / batch CLI / shell 对齐成同一份 observability 摘要读面。
- 这让最小 TUI 不再只是“能按按钮”，而开始具备真正的健康概览能力。

## 本轮新增：正式 Textual TUI 最小可用入口（2026-03-28）

本轮目标：
- 在不修改 `mission/workflow/execution/qa` 核心逻辑的前提下，为 CodeMesh 增加正式 Textual TUI 最小入口。
- 保持既有 batch CLI 与最小 shell 行为不破坏。

已完成：
- 新增 `CodeMeshTuiPresenter`，把现有 `mission_control_service` 读写能力整理成可测试的纯 Python 命令分发层。
- 新增 `CodeMeshTextualApp`，落地最小工作台：`header + status + timeline + action + command output`。
- 新增惰性 `launch_tui_session()` 入口，只有真正进入 TUI 时才导入 `textual`。

实现方式：
- 不碰 `api.shell`，而是在 `tui.presenter` 中做一份受控的最小命令语义复用。
- CLI 新增 `codemesh tui start` / `codemesh tui resume` 两个正式入口，旧 `start / resume` 仍保留原 shell。
- 测试重点放在 presenter/state 与 CLI 入口装配，不要求测试环境真的启动完整 Textual event loop。

验收标准：
- `create/resume/status/inspect/approve/revise/reject` 基本动作可通过 TUI presenter 驱动。
- CLI 能进入新的 TUI 入口，且不破坏既有 `mission *` 与 `start/resume` 行为。
