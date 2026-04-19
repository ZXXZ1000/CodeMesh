# tui

职责：提供最小可用的 Textual 终端工作台，不改变既有 mission/workflow/execution/qa 核心逻辑，只把现有 `mission_control_service` 能力投影成可交互的 TUI。

输入：
- `CodeMeshRuntime`
- `mission_id`
- 用户在按钮区和命令栏输入的动作

输出：
- `sidebar + main panel + actions + command output` 四块工作台读面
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
- Header：展示 mission/phase/status/gate
- Sidebar：展示 mission 读面摘要与最近 timeline
- Main Panel：默认聚焦当前最该看的 gate/proposal/workspace/repository qa/trace tree，可被 `inspect` 覆盖
- Main Panel：新增 `inspect brainstorm-markdown` 与 `inspect gate-markdown`，可以直接阅读脑暴结论与当前 Gate 审批文档，不必在 JSON 工件里自己拼故事。
- Main Panel：新增 `inspect organization-blueprint`，可以直接查看 Builder 当前冻结的组织树与角色合同。
- Action：展示可直接触发的命令，包括 proposal/repository qa/workspace/trace tree 的直达 inspect 路径
- Inspect：当前支持 `runtime-health` 与 `runtime-layout` 两条运行时排障面（前者看健康，后者看目录职责边界）
- Command：允许输入 `status / next / inspect / recover-workspace / approve / revise / reject / watch [limit|mode] [limit|mode] / back / quit`
