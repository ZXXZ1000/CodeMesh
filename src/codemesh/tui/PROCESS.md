# PROCESS

## 2026-04-21（Mission Control TUI 重构）

- 把原来的 `sidebar + main panel + actions + command output` 命令检视台，收成了更接近产品面板的 Mission Control 仪表盘。
- Presenter 现在除了保留旧的 `main_title/main_text/actions_text` 命令语义，还会额外生成 `dashboard` 结构化状态，供 Textual 直接渲染：
  - mission header / metrics
  - pipeline rail
  - current stage summary
  - primary artifact preview
  - goal brief / task tree
  - timeline / evidence / blockers / next action / system status
- 默认主读面不再优先落在 `gate_packet`，而是按阶段切到更接近用户心智的主工件：
  - Gate A -> `product-document`
  - Gate B -> `architecture-document`
  - Gate C -> pending proposal
- Textual app 新增 mission 事件 live refresh：后台 worker 通过 `subscribe_events(mission_id)` 监听 mission event，收到事件后自动刷新 timeline、状态和证据区。
- 为了不破坏现有命令流，命令栏、按钮映射、`inspect`/`approve`/`watch`/`recover-workspace` 等交互全部保留，只是界面不再以原始 inspect 输出为唯一中心。
- 新增回归：
  - presenter dashboard summary
  - presenter live event subscription
  - Textual dashboard mount smoke

## Verification

- `uv run ruff check src/codemesh/tui tests/tui`
- `uv run pytest tests/tui -q`

## 2026-04-21（Gate Markdown audit inspect 读面）

- Presenter inspect 新增 `gate-markdown-audit`，主面板现在可以直接读取当前 Gate 的审计版 Markdown。
- 这次没有改默认主面板路由，只是把已有的审计工件接到正式 TUI 读面上，方便对比人读版和审计版。

## Verification

- `UV_CACHE_DIR=/tmp/codemesh-uv-cache uv run pytest tests/tui/test_presenter.py tests/api/test_shell.py`

## 2026-04-19（OrganizationBlueprint inspect 读面）

- Presenter inspect 新增 `organization-blueprint`，现在可以直接在主面板查看组织树与角色合同。
- 这一步没有改变默认主面板路由，只是让 TUI 能和 API/CLI 一样读取统一的组织真相源。

## Verification

- `PYTHONPATH=src uv run pytest -q tests/tui/test_presenter.py`

## 2026-04-19（ProductDocument inspect 读面）

- Presenter inspect 新增 `product-document`，Gate A 阶段现在可以直接查看正式产品文档，而不是只看 `goal-brief` 或 gate packet。
- 本轮没有改默认主面板策略，仍保持当前 TUI 浏览流；只是把新的 Gate A 主工件接成一等读面。

## Verification

- `PYTHONPATH=src uv run pytest -q tests/tui/test_presenter.py`

## 2026-04-01（修正 Markdown inspect 过时期望）

- 重新核对了 `inspect brainstorm-markdown` 与 `inspect gate-markdown` 的真实语义：
  - shell 侧输出原始 Markdown 文本；
  - TUI 主面板输出的是经过 Rich 渲染后的可读正文。
- 因此本轮失败不是产品 Bug，而是测试把 shell 契约错误套到了 TUI 上，误以为主面板必须保留 `# / ##` 标记。
- 收口方式不是回退功能，而是修正 TUI 测试，让它验证用户真正看到的标题、段落和要点文本。

## Verification

- `PYTHONPATH=src uv run pytest -q tests/tui/test_presenter.py`
- `PYTHONPATH=src uv run pytest -q`

## 2026-03-29（Markdown 审阅文档 selector）

- Presenter inspect 新增 `brainstorm-markdown` 与 `gate-markdown`。
- 主面板对字符串 payload 现在直接原样渲染，不再把 markdown 变成带引号的 JSON 字符串。
- 动作面板同步增加 `inspect brainstorm-markdown`；当 mission 正在等待 Gate 时，也会显式提示 `inspect gate-markdown`。

## Verification

- `PYTHONPATH=src uv run pytest -q tests/tui/test_presenter.py`
- 结果：通过

## 2026-03-29（watch failures 过滤模式）

- Presenter `watch` 命令升级为 `watch [limit|mode] [limit|mode]`。
- 新增 `mode=failures`：主面板 Timeline Watch 可只显示高风险事件，不再强制全量回放。
- watch 激活提示统一为 `timeline watch mode enabled (mode=<mode>, last=<N>)`。
- 补齐回归：覆盖默认模式、自定义 limit、failures 过滤和参数错误提示。

## Verification

- `PYTHONPATH=src uv run pytest -q tests/tui/test_presenter.py`
- 结果：通过

## 2026-03-29（TUI 错误反馈统一 next/help 引导）

- Presenter 在命令失败时，现在统一返回两行输出：
  - `error: ...`
  - `hint: run 'next' for guided actions or 'help' for full commands`
- 错误后不再把用户留在“只有异常文本”的状态，直接提示下一步恢复路径。
- 补齐回归：`watch` 参数错误、workspace 恢复失败都已验证 hint 行存在。

## Verification

- `PYTHONPATH=src uv run pytest -q tests/tui/test_presenter.py`
- 结果：通过

## 2026-03-29（runtime-layout inspect 读面）

- Presenter inspect selector 新增 `runtime-layout`（兼容 `runtime_layout`），主面板可直接展示运行时目录职责图。
- `Inspect Targets` 与动作面板同步纳入 `runtime-layout`，排障时可在 `runtime-health` 和 `runtime-layout` 之间快速切换：前者看健康，后者看真相源/派生源边界。
- 补齐回归：验证 selector 暴露与 `Runtime Layout` 主面板渲染。

## Verification

- `PYTHONPATH=src uv run pytest -q tests/tui/test_presenter.py`
- 结果：通过

## 2026-03-29（`next` 命令与 `Next` 按钮导航）

- Presenter 新增 `next` 命令，输出 `next_phase / next_gate` 与带理由的下一步动作列表。
- `_next_actions` 从“字符串列表”升级为“动作+原因”推导，再统一降维给 `help/status`，避免多套提示逻辑漂移。
- `actions` 面板新增 `next`，Textual App 新增 `Next` 按钮并映射到同一命令语义。
- 补齐回归：验证 `next` 输出结构、动作面板暴露、按钮映射。

## Verification

- `PYTHONPATH=src uv run pytest -q tests/tui/test_presenter.py tests/tui/test_textual_app.py`
- 结果：通过

## 2026-03-29（TUI 干预语义与 selector 对齐）

- Presenter 命令分发新增 `intervene <task_id> <manual_fix|retry_with_guidance|skip|abort_branch> [payload...]`，并复用 `invoke_task_intervention(...)`，和 shell/CLI 共用同一语义。
- TUI inspect 新增 `task-interventions` selector，主面板可直接查看干预历史。
- 动作面板新增 `inspect task-interventions` 快捷路径，排障时可在 workspace/干预历史之间直接切换。
- 补齐回归：覆盖 `intervene skip` 成功路径、非法动作报错、`inspect targets` 暴露新 selector。

## Verification

- `PYTHONPATH=src uv run pytest -q tests/tui/test_presenter.py`
- 结果：通过

## 2026-03-29（runtime-health 主面板诊断入口）

- Presenter `inspect` 新增 `runtime-health` selector，并接入同一 mission service 读面。
- `Inspect Targets` 列表和动作面板现在都包含 `inspect runtime-health`，排障时可以直接在 TUI 下钻运行时目录一致性诊断。
- 新增回归覆盖：`inspect runtime-health` 可渲染 `Runtime Health` 主面板，并验证 selector 暴露稳定。

## Verification

- `PYTHONPATH=src uv run pytest -q tests/tui/test_presenter.py`
- 结果：通过

## 2026-03-29（命令发现性与主面板容错收口）

- Presenter 新增命令发现能力：
  - `inspect targets` 可列出可用 selector。
  - `help` / `?` 输出包含 `next_actions` 的引导信息。
  - sidebar `Status` 读面新增 `next_actions`，让用户始终看到下一步动作建议。
  - `watch [limit]` 支持可选事件条数，Timeline Watch 仅展示最近 N 条并对 payload 做截断，长任务观测更稳定。
- Presenter 新增错误恢复能力：
  - 未知命令和未知 inspect selector 都会给出最近匹配建议（did you mean）。
  - 未知 selector 统一引导 `inspect targets`，减少试错成本。
- 修复一个交互稳定性边角：
  - `inspect` 现在先解析后落焦点，避免 selector 输入错误时把主面板卡在无效焦点。
- Textual App 新增 `Help` 按钮并映射到 presenter `help` 命令。

## Verification

- `uv run ruff check src tests`
- `uv run mypy src`
- `PYTHONPATH=src uv run pytest -q tests/tui/test_presenter.py tests/tui/test_textual_app.py`
- `PYTHONPATH=src uv run pytest -q`
- 结果：全通过

## 2026-03-29

- Added `recover-workspace <task_id> <retry|cleanup> [comments...]` to the TUI presenter and aligned its validation and payload flow with the interactive shell.
- Changed watch/back semantics so `watch` becomes a temporary timeline overlay and `back` restores the previous main-panel focus instead of always discarding it.
- Surfaced direct inspect paths for proposal, repository QA, workspaces, and trace tree in both the action panel and the Textual button row.
- Added focused TUI tests for workspace recovery success/failure, inspect switching, button mapping, and watch/back restoration semantics.

## Verification

- `PYTHONPATH=src .venv/bin/pytest -q tests/tui`
- `13 passed in 0.76s`
- `.venv/bin/ruff check src/codemesh/tui tests/tui`
- `passed`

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
