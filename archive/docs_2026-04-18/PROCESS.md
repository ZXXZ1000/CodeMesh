# PROCESS

> 当前口径以顶部最新记录为准。下文出现的 `Phase 1 完成，Phase 2 入口` 等表述，都是对应日期下的历史快照，不代表今天的阶段判断。

## 本轮推进：收敛产品真相源并补齐 v1 完成判定（2026-04-18）

### 完成项

- 重写根 `README.md` 顶部口径：
  - 明确日常只看 `README + docs/产品文档.md + TODO.md`
  - 单独补 `docs/v1完成判定.md` 回答“今天离 v1 完成还差多少”
  - 把“目标故事”和“当前现实”强行拆开，不再默认把理想故事写成今天已经成立的现实
- 补齐默认运行时边界说明：
  - 默认决策链仍是规则策略，只有 `CODEMESH_USE_LLM_DECISION=true` 才走 LLM
  - 默认执行器仍是 `StubExecutor`，只有显式接入 `--executor-command` 才会产出真实外部执行结果
- 给 `docs/产品文档.md` 增加顶层说明：
  - 它只定义 v1 产品合同，不负责描述当前完成度
- 新增 `docs/v1完成判定.md`：
  - 明确目标
  - 列出当前现实
  - 列出 v1 完成判定和当前最该做的 5 件事
- 收口 `SDK使用说明.md` 与 `开发者API说明文档.md` 顶部口径：
  - 明确它们是接口文档，不是产品真相源
  - 去掉旧 `Phase/P0/P1/P2/P3` 口径，改回当前 `M0-M6` 完成主线

### 测试结果

- 本轮只调整文档，不涉及运行时代码逻辑。
- 已用真实 CLI 入口做文档校验：
  - `UV_CACHE_DIR=/tmp/codemesh-uv-cache uv run codemesh --help`
  - `UV_CACHE_DIR=/tmp/codemesh-uv-cache uv run codemesh mission --help`

### 阶段性判断

- CodeMesh 现在终于把“目标故事”和“当前现实”拆开了：不再默认把规则决策 + stub 执行器包装成已经完成的产品。
- 后续推进可以直接围绕 `docs/v1完成判定.md + TODO.md` 去做，不需要再从一堆草案和历史文档里猜当前主线。

## 本轮推进：Goal Brief 运行时协议与 Gate B 防偏航检查落地（2026-04-16）

### 完成项

- 把 `Goal Brief` 从文档概念落实到运行时主链：
  - `MissionBrief` 新增 `in_scope / out_of_scope / risk_boundaries`
  - 新增 `GoalBrief` 只读投影视图
  - `MissionControlService` 新增 `get_goal_brief(mission_id)`
- 把 `Goal Brief` 接进审批包：
  - `GateAReviewPackage` 现在显式带 `goal_brief`
  - `GateBReviewPackage` 现在显式带 `goal_brief`
  - Gate A / Gate B Markdown 都会直接展示目标文档、边界和风险护栏
- 把“逐层向上负责”接进 Gate B：
  - `GateBChecklist` 新增 `goal_alignment`
  - 当前会检查三类问题：执行 scope 是否仍在批准模块内、task contract 是否回指同一 `mission_brief`、最终交付证据是否回到目标文档验收
- 把任务追踪线补齐：
  - `Traceability` 新增 `mission_brief_ref`
  - foundation planner 生成的 task contract 现在都会回指 `mission_brief:{mission_id}`
- 把读面与外部接口补齐：
  - HTTP 新增 `GET /api/v1/missions/{mission_id}/goal-brief`
  - batch CLI 新增 `codemesh mission inspect <mission_id> goal-brief`
  - shell / TUI 都新增 `inspect goal-brief`
  - TUI 在未进入 gate 前会默认聚焦 `goal-brief`
- 同步更新对外文档：
  - `SDK使用说明.md`
  - `开发者API说明文档.md`

### 测试结果

- `uv run pytest -q` 通过（`648 passed`）
- `uv run ruff check src tests` 通过
- `uv run mypy src` 通过

### 阶段性判断

- 这轮完成后，CodeMesh 不再只是“有 Gate 的 mission 编排器”，而是第一次具备了真正的目标文档防偏航主链：
  - 目标文档可直接读取
  - Gate A 基于目标文档审批
  - task contract 能回指目标文档
  - Gate B 会显式回答“最终交付是否仍忠于最初批准的目标”

## 本轮推进：根 TODO 重构为“直到完工”的主线清单（2026-04-16）

### 完成项

- 重写根 `TODO.md`，不再按松散的 `P2/P3/P4` 状态描述推进，而是按当前唯一目标重排为 6 个收口里程碑：
  - `M1` 收稳真实 happy path
  - `M2` 收死失败与恢复闭环
  - `M3` 收口审批与证据面
  - `M4` 收稳终端工作台体验
  - `M5` 收紧发布前工程门禁
  - `M6` 文档收口并宣布 v1 完成
- 新 TODO 明确写死了当前唯一主线：
  - 单用户
  - 本地优先
  - CLI/TUI 工作台
  - human-in-loop mission 闭环
- 新 TODO 同时把“明确不做”的项单独列出，避免多用户、SaaS、网页、长期 memory、更多 agent 等研究项继续污染当前交付目标。

### 测试结果

- 本轮仅调整根文档，不涉及代码逻辑修改。
- 未新增测试；现有代码校验结果沿用本轮前的最新实际状态。

### 阶段性判断

- CodeMesh 现在的核心问题已经不是“目标不清楚”，而是“主干很强，但收口路线还不够硬”。这次重排之后，后续推进可以直接围绕完工条件逐项收口，不需要再重复讨论阶段命名。

## 本轮推进：把“目标文档驱动 + 逐层向上验收”升格为主线协议（2026-04-16）

### 完成项

- 更新根 `TODO.md`：
  - 新增 `分层审批骨架`，明确 `Goal Brief -> option_memo -> task_tree/task_contract -> execution/qa evidence -> final acceptance` 五层结构。
  - 新增 `M0. 固化目标文档与逐层上卷验收协议`，把“防止战略偏移”前移成当前主线的前置里程碑，而不是继续埋在后续交互优化里。
  - 明确规定每一层都必须向上负责，不能只证明“我自己做完了”。
- 更新 `docs/产品文档.md`：
  - 把 CodeMesh v1 的一句话定义收紧为“围绕目标文档逐层拆解、逐层审批、逐层上卷验收，防止工程战略偏移的本地工作台”。
  - 新增“目标文档与分层审批链”章节，明确目标文档最小结构、分层产物与打回机制。
  - 把端到端产品故事改成从 `Goal Brief` 起步，并在 Gate B 明确回看“是否仍然忠于 Goal Brief”。

### 测试结果

- 本轮仅调整文档，不涉及运行时代码逻辑。
- 未新增测试；代码门禁状态沿用本轮前的最新实际结果。

### 阶段性判断

- CodeMesh 现在的主线不应再被理解为“有 Gate 的编排器”，而应被理解为“围绕目标文档防偏航的分层审批系统”。
- 后续如果某项工作无法说明它如何加强“目标对齐 -> 分层验收 -> 向上追溯”，就不该进入当前主线。

## 本轮推进：脑暴与审批中间态 Markdown 一等化（2026-03-29）

### 完成项

- 决策层输出协议升级：
  - `ViewpointCard` 在兼容 `summary/recommendation` 的基础上，新增完整论证字段：
    `position / proposal / implementation_path / critical_analysis / convergence_advice / response_markdown`
  - `PromptContract` 新增 `system_prompt_template`
  - `DecisionService` 新增 `get_system_prompt(role)`，可直接读取角色系统提示词
- Mission 中间态可读性升级：
  - 新增 Gate A / Gate B Markdown 工件引用：
    `artifact_refs.gate_a_markdown_id`、`artifact_refs.gate_b_markdown_id`
  - `create_mission`、`gate_a revise`、`gate_a approve` 会生成/更新对应 Markdown
  - Gate A revise 采用版本化工件 id（`...:rev:n`），历史保留、最新前移
  - Markdown 工件在有 `state_root` 时会落盘到 `missions/<mission_id>/docs/*.md`
- 交互读面升级：
  - shell/TUI 新增 `inspect brainstorm-markdown`、`inspect gate-markdown`
  - batch CLI 新增 `mission inspect <mission_id> brainstorm-markdown|gate-markdown`
  - Markdown 读面默认原样输出，不再强制 JSON 化
- 文档同步：
  - 已同步 README、`SDK使用说明.md`、`开发者API说明文档.md`

### 测试结果

- `uv run ruff check` 通过
- `uv run mypy src` 通过
- `uv run pytest -q` 通过（`373 passed`）

### 阶段性判断

- “human-in-loop 看不懂中间态”的核心阻塞已解除：脑暴层和 Gate 审批层都已有人类可直接阅读的 Markdown 主视图，并可通过 CLI/TUI 直接查看。

## 本轮推进：真实 Codex E2E 测试路径落地（2026-03-29）

### 完成项

- 落地真实 codex 执行适配器：`python -m codemesh.execution.codex_adapter`
  - 消费 `codemesh.execution.v1` envelope
  - 真实调用 `codex exec`
  - 输出结构化 `ExecutionReport` envelope
  - 写入围栏、测试失败、协议失败均有稳定机器语义
- 新增端到端脚本：`scripts/e2e_human_loop.py`
  - 指定 `project_root / state_root`
  - 创建 mission 并在 Gate A/B/C 等待人工审批
  - Gate A 通过后真实走执行环（`codex_adapter + codemesh_v1`）
  - 输出最终 mission 状态、文档产出列表、runtime 真相源
- 新增文档与回归测试：
  - `docs/端到端真实Codex调用测试流程.md`
  - `tests/execution/test_codex_adapter.py`
  - README / `SDK使用说明.md` / `开发者API说明文档.md` 已同步外部入口口径

### 测试结果

- `uv run ruff check src/codemesh/execution/codex_adapter.py tests/execution/test_codex_adapter.py` 通过
- `uv run mypy src/codemesh/execution/codex_adapter.py` 通过
- `PYTHONPATH=src uv run pytest -q tests/execution/test_codex_adapter.py` 通过（`6 passed`）

### 阶段性判断

- 你现在可以不经过 stub，直接做“真实 codex + human-in-loop”的产品级联调。

## 本轮推进：doctor 文本输出补齐真相源提示（2026-03-29）

### 完成项

- `codemesh mission doctor` 非 JSON 输出新增 `truth=<source_of_truth_keys>`。
- 结合 `runtime-layout`，现在命令行可直接确认恢复真相源，无需再手工二次 inspect。

### 测试结果

- `uv run ruff check src tests`
- `uv run mypy src`
- `PYTHONPATH=src uv run pytest -q`
- 结果：`357 passed`

### 阶段性判断

- `P3-2` 的“真相源可见性”进一步提升：健康诊断命令本身已能暴露恢复依据。

## 本轮推进：`watch failures` 长任务可读性收口（2026-03-29）

### 完成项

- shell 与 TUI 的 `watch` 支持模式参数：
  - `watch` / `watch all`：全量 timeline
  - `watch failures`：只看失败/阻断/错误/拒绝等高风险事件
  - 两端统一参数格式：`watch [limit|mode] [limit|mode]`
- timeline 头部统一输出 `timeline(mode=<mode>,last=N)`，让当前观察窗口可见且可复现。

### 测试结果

- `uv run ruff check src tests`
- `uv run mypy src`
- `PYTHONPATH=src uv run pytest -q`
- 结果：`354 passed`

### 阶段性判断

- `P3-1` 的“长任务输出可读性”从纯截断推进到“可筛选高风险事件”，排障速度更稳定。

## 本轮推进：错误反馈统一引导（2026-03-29）

### 完成项

- shell 与 TUI 的错误输出现在统一附带：
  - `hint: run 'next' for guided actions or 'help' for full commands`
- 这条规则与 `next` 导航联动，形成“报错 -> 给出下一步”最小闭环，减少用户卡住后的空白时间。
- 对外文档（README/SDK/API）同步更新了错误引导语义。

### 测试结果

- `uv run ruff check src tests`
- `uv run mypy src`
- `PYTHONPATH=src uv run pytest -q`
- 结果：`354 passed`

### 阶段性判断

- `P3-1` 的“错误提示统一”进一步收口：错误信息从“只描述失败”变成“描述失败 + 提供下一步动作”。

## 本轮推进：runtime-layout 真相源读面（2026-03-29）

### 完成项

- 新增 `runtime-layout` 读面，明确区分：
  - `source_of_truth`（`state.json`）
  - `evidence_log`（`operations.jsonl`）
  - `derived_artifact`（`patches`）
  - `working_set`（`project_root/state_root/mission_dir/workspaces`）
  - `placeholder`（`memory`，v3+）
- 控制面新增 `MissionControlService.get_runtime_layout(mission_id)`，返回结构化 `RuntimeLayoutReport`。
- 对外入口打通：
  - HTTP：`GET /api/v1/missions/{mission_id}/runtime-layout`
  - batch CLI：`codemesh mission inspect <mission_id> runtime-layout --json`
  - shell/TUI：`inspect runtime-layout`
- 对外文档同步了 inspect 目标与 selector，避免“知道有 runtime-health，但不知道哪份文件才是恢复真相源”的歧义。

### 测试结果

- `uv run ruff check src tests`
- `uv run mypy src`
- `PYTHONPATH=src uv run pytest -q`
- 结果：`354 passed`

### 阶段性判断

- `P3-2` 从“口头强调 state.json 是真相源”推进到“系统可直接给出目录职责图”，恢复与排障边界更清晰。

## 本轮推进：CLI/TUI `next` 导航命令收口（2026-03-29）

### 完成项

- 交互 shell 新增 `next` 命令：
  - 输出当前 `phase/gate`；
  - 给出带理由的下一步动作列表（例如 `inspect task_tree`、`inspect operations-diagnosis`、`recover-workspace ...`）。
- Textual TUI 新增 `next` 命令与 `Next` 按钮：
  - 命令栏和按钮语义一致；
  - 与 `help`/`status` 一致复用同一套下一步推导逻辑。
- shell 与 TUI 的 `help`、动作面板、命令发现口径同步更新，减少“知道能做什么，但不知道先做什么”的摩擦。
- 对外文档同步：
  - `README.md`
  - `SDK使用说明.md`
  - `开发者API说明文档.md`

### 测试结果

- `uv run ruff check src/codemesh/api/shell.py src/codemesh/tui/presenter.py src/codemesh/tui/app.py tests/api/test_shell.py tests/tui/test_presenter.py tests/tui/test_textual_app.py`
- 结果：`All checks passed!`
- `uv run mypy src/codemesh/api/shell.py src/codemesh/tui/presenter.py src/codemesh/tui/app.py`
- 结果：`Success: no issues found in 3 source files`
- `PYTHONPATH=src uv run pytest -q tests/api/test_shell.py tests/tui/test_presenter.py tests/tui/test_textual_app.py`
- 结果：`47 passed`

### 阶段性判断

- `P3-1` 的“命令发现性”从静态提示推进到了动态导航：用户不只看到命令列表，还能看到“现在为什么先做这一步”。

## 本轮推进：runtime-health 运行时一致性读面（2026-03-29）

### 完成项

- `MissionControlService` 新增 `get_runtime_health(mission_id)`，正式产出 `RuntimeHealthReport`：
  - 覆盖 `state_repository/state.json`、状态快照一致性、artifact refs、patch 可读性、workspace 生命周期、operations JSONL 导出六类检查；
  - 输出统一 `severity`、`checks[]`、`primary_inspect_selector` 与 `suggested_queries`，可直接驱动 CLI/TUI 排障。
- 对外协议已打通：
  - HTTP：`GET /api/v1/missions/{mission_id}/runtime-health`
  - batch CLI：`codemesh mission inspect <mission_id> runtime-health --json`
  - batch CLI：`codemesh mission doctor [mission_id] [--fail-on-critical]`
  - 交互 shell / Textual TUI：`inspect runtime-health`
- `MissionStateRepository` 增补 mission 目录路径 helpers（`mission_state_path / mission_operations_path / mission_patch_dir`），避免上层继续拼字符串路径。
- 根文档与 SDK/API 文档已补齐 `runtime-health` 能力口径；TODO 基线同步到最新全测结果。

### 测试结果

- `uv run ruff check src tests`
- 结果：`All checks passed!`
- `uv run mypy src`
- 结果：`Success: no issues found in 60 source files`
- `PYTHONPATH=src uv run pytest -q tests/api/test_cli.py tests/api/test_shell.py tests/tui/test_presenter.py tests/api/test_app.py`
- 结果：`121 passed`
- `PYTHONPATH=src uv run pytest -q`
- 结果：`349 passed in 44.74s`

### 阶段性判断

- `P3-2` 从“纯文档讨论”推进到“有可执行诊断读面”的状态：目录协议虽然还未完全物化，但现在已经能机械判断当前运行时是否一致、哪里异常、下一步该看什么。

## 本轮推进：分支终止联动收口（2026-03-29）

### 完成项

- `abort_branch` 不再停留在 task 级 cleanup：
  - 任务干预已写入 mission 级 `task_interventions`；
  - 干预响应新增 `payload.intervention`，直接返回 `branch_task_id / waived_task_ids / blocked_task_ids`。
- `MissionControlService.record_task_intervention(...)` 已落地：
  - 支持 `skip` 与 `abort_branch`；
  - `abort_branch` 会做分支/依赖传播计算，并触发 Gate B 就绪重评估。
- 当干预后满足交付条件时，mission 会自动从 `executing` 推进到 `gate_b_pending`，并输出标准事件链（`mission:all_passed`、`gate:pending`）。
- API/CLI/shell/fake runtime 回归已对齐新协议，文档口径（README / SDK / 开发者API / TODO）同步更新。

### 测试结果

- `uv run ruff check src tests`
- 结果：`All checks passed!`
- `uv run mypy src`
- 结果：`Success: no issues found in 59 source files`
- `PYTHONPATH=src uv run pytest -q`
- 结果：`332 passed in 26.59s`

### 阶段性判断

- 我们把 “P3-1 最大契约裂缝” 收掉了：`intervene` 现在不仅能动 workspace，还能真正影响 mission 主流程判定。

## 本轮推进：混合规划入口 + 决策 Prompt Contract 收口（2026-03-29）

### 完成项

- 规划链路升级为“模板库 + 选择器 + 显式覆盖”：
  - `PlanningService` 新增模板选择接口，支持 `library_package / backend_crud / cli_tool`
  - `TaskContract` 新增 `plan_template / template_reason`
  - `build_foundation_plan(..., plan_template=...)` 向后兼容，不传时走 deterministic selector
- 产品入口已打通 `plan_template`：
  - API：`POST /api/v1/missions` 新增 `plan_template`
  - CLI：`start/auto/drive/create/tui start` 新增 `--plan-template`
  - mission state：`planning_template` 持久化并在 Gate A approve 后透传到 foundation planner
- 决策层新增结构化 Prompt Contract 协议：
  - 覆盖 `Strategist / Scout / Explorer / Critic / Decider`
  - 字段固定：`role / objective / allowed_inputs / forbidden_behaviors / required_output_schema / negative_example`
  - `DecisionService` 新增 `get_prompt_contracts()` 与 `get_prompt_contract(role)` 只读接口

### 测试结果

- `uv run ruff check src tests`
- 结果：`All checks passed!`
- `uv run mypy src`
- 结果：`Success: no issues found in 59 source files`
- `PYTHONPATH=src uv run pytest -q`
- 结果：`327 passed in 32.88s`

### 阶段性判断

- 这轮把两条“只在内部存在”的能力变成了产品级协议：规划模板偏好可由用户明确指定并稳定传递，决策角色 prompt 也有了可审计、可复用的结构化 contract。

## 本轮推进：Gate B 结构化验收清单口径同步（2026-03-29）

### 完成项

- 根文档与模块文档已统一补齐 `GateBReviewPackage.gate_b_checklist` 的现状口径，不再把 Gate B 写成“只有 acceptance summary 的人工判断”。
- 已明确 `gate_b_checklist` 的三块结构：
  - `requirement_coverage`：来源于 `mission_brief.acceptance_criteria`，并映射执行/QA证据
  - `risk_assessment`：汇总 `unresolved_risks` 与 repository check 失败
  - `documentation_check`：覆盖任务合同文档以及根文档 `SDK使用说明.md / 开发者API说明文档.md`
- 本轮没有改运行时代码，只做文档收口，避免 Gate B 已落地实现与对外文档继续漂移。

### 测试结果

- 全量回归基线已同步到当前口径：`ruff + mypy + pytest` 全通过
- `pytest`：`316 passed`

### 阶段性判断

- Gate B 的结构化验收清单现在已经是公开产品语义，而不是只存在于控制面代码里的隐含实现。

## 本轮推进：P3-1 任务干预语义补全与测试口径收口（2026-03-29）

### 完成项

- `POST /api/v1/missions/{mission_id}/tasks/{task_id}/intervene` 已从“半可用”推进到“4 动作全部可执行”：
  - `retry_with_guidance` -> workspace `retry`
  - `manual_fix` -> `git apply`（要求 git 仓库 + 非空补丁）
  - `skip` -> workspace `cleanup`，返回 `result=task_skipped`
  - `abort_branch` -> workspace `cleanup`，返回 `result=branch_abort_recorded`
- `intervene` 逻辑已抽到 `api.services.invoke_task_intervention(...)`，HTTP / batch CLI / 交互 shell 三条入口复用同一套语义，避免通道漂移。
- CLI 新增 `mission intervene <mission_id> <task_id> <manual_fix|retry_with_guidance|skip|abort_branch>`，shell 新增 `intervene <task_id> <action> [payload...]`。
- API 测试补齐 `skip/abort_branch` 两条用例，确保回执字段和 workspace lifecycle 语义固定。
- CLI / shell 测试预期已收口到当前真实流程语义：`Gate A` 后若 `ready_for_gate_b=True` 会进入 `gate_b_pending`，`auto`/`drive` happy path 可直接完成，不再沿用旧的 `executing` 停驻假设。
- 根文档同步更新：
  - `TODO.md` 本地基线更新到 `315 passed`
  - `开发者API说明文档.md` 对齐 `intervene` 四动作的当前运行时语义

### 测试结果

- `uv run ruff check src tests`
- 结果：`All checks passed!`
- `uv run mypy src`
- 结果：`Success: no issues found in 57 source files`
- `PYTHONPATH=src uv run pytest -q`
- 结果：`315 passed in 18.46s`

### 阶段性判断

- `P3-1` 的任务干预接口不再是“设计有 4 个动作、运行时只落 1 个动作”的契约裂缝状态。
- 当前剩余缺口已经收敛为更高阶语义：`abort_branch` 还不是完整 branch 状态机传播（task 级受控终止已可用）。

## 本轮推进：P2-2/P2-3 收口联动（2026-03-29）

### 完成项

- `execution` adapter 语义继续补硬：
  - `ExecutionReport` 新增 `adapter_attempt_count`、`adapter_timeout_seconds`
  - `CommandCodexExecutor` 在成功/阻断两条路径统一回填 attempts/timeout 机器语义
  - diagnosis 能区分 timeout、retry exhausted、start_failed、protocol、exit_nonzero
- `observability` exporter 对接口径补齐：
  - 新增 `CompositeOperationExporter`、`CallbackOperationExporter`、`OTelLikeOperationExporter`
  - `build_runtime(..., operation_exporter=...)` 已支持接入外部 exporter；若同时有 `state_root`，会和 JSONL exporter 并行 fan-out
- Textual TUI 从最小工作台推进到稳定工作台：
  - 增加 `recover-workspace <task_id> <retry|cleanup> [comments...]` 命令
  - 主面板与动作区补齐 proposal / repository QA / workspaces / trace tree 快捷路径
  - `watch`/`back` 语义收口为 overlay + 恢复上一个焦点
  - 按钮映射改为走 presenter 动态命令，不再写死
- 修复并行协作引入的测试收集冲突：
  - `tests/tui/test_app.py` 重命名为 `tests/tui/test_textual_app.py`，避免和 `tests/api/test_app.py` basename 冲突
- P3-1 先行补齐两条高价值 HTTP 读面：
  - `GET /api/v1/missions/{mission_id}/gates`：一次返回三层 Gate 审批包
  - `GET /api/v1/missions/{mission_id}/tasks/{task_id}`：返回 task 聚合视图（node/contract/report/qa/workspace/patch）
- P3-1 继续补齐两条工程排障读面：
  - `GET /api/v1/missions/{mission_id}/codebase?path=...`：按 `project_root` 返回目录视图或文件内容，并阻断路径逃逸
  - `GET /api/v1/missions/{mission_id}/diff`：支持 `task_id` 定向 patch 读取，或在 git 仓库上返回工作区 diff
- P3-1 追加最小任务干预入口：
  - `POST /api/v1/missions/{mission_id}/tasks/{task_id}/intervene`
  - 当前先落地 `retry_with_guidance -> workspace retry`；`manual_fix/skip/abort_branch` 返回受控 `409`，避免假装能力已经完整
- P3-1 补齐 mission 删除入口与状态清理：
  - `DELETE /api/v1/missions/{mission_id}`
  - `MissionControlService.delete_mission()` 现在会清理 mission 读模型、timeline 事件、operations 记录与持久化 `state.json`

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 57 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`308 passed in 15.31s`

### 阶段性判断

- `P2-2` 已从“可读”推进到“可定位 + 可外送 + 可落地诊断”。
- `P2-3` 已从“最小工作台”推进到“稳定工作台”，主面板切换、恢复路径、按钮语义都有回归测试覆盖。
- 主线已进入 P3 设计领先项分流阶段，后续不再把未启动的终局能力和当前收口任务混写。

## 本轮推进：P2-2 可观测性收口与诊断读面统一（2026-03-29）

### 完成项

- observability 增加正式 exporter 接缝，并落地 mission 级 JSONL 导出：
  - 新增 `OperationRecordExporter` / `JsonlOperationExporter`
  - `build_runtime(..., state_root=...)` 会自动把导出路径配置到 `state_root/missions/<mission_id>/operations.jsonl`
  - 导出失败为 best-effort，不会打断 `ObservabilityStore.append()` 主流程
- `MissionControlService` 增加 `get_operations_diagnosis()`，把诊断视图从“临时解析 summary 字段”升级为正式读面。
- API / CLI / shell / TUI 的 diagnosis 读取语义统一：
  - HTTP：`GET /api/v1/missions/{mission_id}/operations/diagnosis`
  - batch CLI：`mission inspect ... operations-diagnosis`
  - 交互 shell：`inspect operations-diagnosis|operations_diagnosis`
  - Textual TUI：`inspect operations-diagnosis|operations_diagnosis`
- 根文档已按最新实现修正：不再把 TUI diagnosis 写成“待补”。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 57 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`278 passed in 14.61s`

### 阶段性判断

- `P2-2` 从“有读面”推进到“可导出 + 可诊断 + 交互入口一致”的状态，排障闭环比上一轮更可用。
- 当前仍待补的是 exporter 外送（OTel 等）和 adapter 级失败分类深化，不是基础可观测能力缺失。

## 本轮推进：根文档口径收口到当前真实实现（2026-03-29）

### 完成项

- 根文档统一继续使用 `CodeMesh` 命名，不再混入旧称呼。
- `README.md`、`SDK使用说明.md`、`开发者API说明文档.md` 已把阶段定位统一改成“`Phase 2 主干已成立，当前处于收口阶段`”，不再把当前实现误写成 `Phase 1` 入口态。
- observability / operations 读面说明已按真实实现收口：
  - HTTP 已明确列出 `operations`、`operations-summary`、`operations-diagnosis`、`operations-traces`、`operation-trace-tree`
  - batch CLI inspect 已明确列出连字符 selector：`operations-summary`、`operations-diagnosis`、`operations-traces`、`operation-trace-tree --trace-id`
  - 长期 shell 已明确接受连字符与下划线两套 selector
  - TUI 当前只支持 `operations`、`operations-summary`、`operations-traces`、`operations_trace <trace_id>`；`operations_diagnosis` 已明确标注为待补，而不是继续假装已经实现
- `TODO.md` 已改成可执行口径：一方面补记已完成主轴，一方面把当前未完成项拆成能直接落代码和测试的动作；同时去掉了“门禁全绿”这类与当前仓库不符的旧口径。

### 测试结果

- 本轮没有修改业务代码，只做根文档收口。
- 为了校正文档基线，额外执行了当前仓库校验：
  - `uv run mypy src`
  - 结果：`Success: no issues found in 57 source files`
  - `uv run ruff check src tests`
  - 结果：失败，当前命中 `src/codemesh/missions/control.py:1:1 I001 Import block is un-sorted or un-formatted`
  - `uv run pytest -q`
  - 结果：`266 passed, 5 failed in 21.19s`
  - 当前失败集中在 CLI / shell 相关测试仍假设任务会停在 `executing`，但当前真实行为已经推进到 `completed` / `gate_b`

### 阶段性判断

- 文档口径现在终于和真实实现对齐了：CodeMesh 不是“Phase 2 入口”，而是“Phase 2 主干已成立，当前收口中”。
- operations 读面已经形成稳定主链，但交互面还没有完全对齐；最直接的剩余缺口是 TUI 还没有独立 `operations_diagnosis` inspect selector。

## 本轮推进：P2-1 workspace 恢复动作正式闭环（2026-03-29）

### 完成项

- `P2-1` 从“恢复语义提示”推进到“可执行恢复动作”：`retry / cleanup` 现在都有正式动作路径，而不是只留给人工看 metadata 猜下一步。
- 核心恢复引擎新增正式动作执行：
  - 可重试冲突（`project_root_drifted / target_branch_mismatch`）支持真实重试 merge
  - 非可重试冲突（例如 `git_merge_failed`）会明确拒绝自动重试并保留人工介入语义
  - `cleanup` 只在安全状态可执行，防止误清理活跃现场
- 控制面/API/CLI/shell 完整打通：
  - `MissionControlService.recover_task_workspace(...)`
  - `POST /api/v1/missions/{mission_id}/workspaces/{task_id}/recover`
  - `codemesh mission workspace-recover <mission_id> <task_id> <retry|cleanup>`
  - shell `recover-workspace <task_id> <retry|cleanup> [comments...]`
- 兼容性保持：原有 `get_task_workspace / list_task_workspaces` 读面语义不变，新增能力以增量方式接入，不破坏既有命令与接口。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 56 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`264 passed in 12.72s`

### 阶段性判断

- `P2-1` 的“恢复接口缺口”已经收口，当前系统从“可观察恢复语义”升级到了“可执行恢复动作”。
- 下一阶段主线应切到 `P2-2`（可观测性深化与错误语义产品化）和 `P2-3`（Textual TUI 稳定工作台收口）。

## 本轮推进：P2-1 冲突恢复分流（2026-03-28）

### 完成项

- `execution/workspace` 的 `merge_blocked` 恢复语义从“一刀切 manual”升级为按冲突原因分流：
  - `project_root_drifted / target_branch_mismatch` -> `recovery_state=retryable`、`recovery_action=retry`
  - 其余 merge blocked 原因 -> `manual_intervention / manual_resolution`
- `MissionControlService.get_task_workspace()` 顶层 payload 新增 `recovery_state / manual_resolution_required / terminal`，并把 `recommended_action` 与恢复语义打通；可重试场景现在会给出 `retry_from_workspace`。
- 控制面恢复提示补齐原因级文案：`target_branch_mismatch` 与 `project_root_drifted` 会给出明确“可重试前置动作”提示。
- 补强回归测试：
  - `tests/execution/test_workspace.py`：覆盖 merge blocked 的可重试/人工介入分流
  - `tests/missions/test_mission_control.py`：覆盖 workspace payload 新字段与 `retry_from_workspace`
  - `tests/missions/test_persistence.py`：收紧为持久化语义验证，避免依赖本地仓库是否 git/是否干净

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 56 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`241 passed in 11.01s`

### 阶段性判断

- 这轮的价值不在“再加字段”，而在把 P2-1 的关键判断做成机器可消费的恢复分流：现在上层不需要猜 `merge_blocked` 到底该重试还是该人工处理。

## 本轮推进：TODO 与设计差距重新对齐（2026-03-28）

### 完成项

- 基于当前真实实现与四份设计文档的差距，重写了根 [TODO.md](TODO.md) 的顶部定位，不再把 CodeMesh 写成“Phase 2 入口”，而是明确为“本地核心服务已成型，但仍有实现尾巴和设计领先缺口”。
- 把剩余收口点分成两类：
  - 继续把当前主干做深的实现缺口：`P2-1 / P2-2 / P2-3`
  - 仍停留在设计领先层的能力：`P3-1 / P3-2 / P3-3 / P3-4`
- 这次真正单独挂账的设计领先项包括：
  - `P3-1` 产品/API 面补齐
  - `P3-2` 运行时目录协议物化
  - `P3-3` 终端 TUI 远端客户端化
  - `P3-4` 真实多 agent 决策环与 Codex 原生接入
- 这一轮没有改动运行时代码，但把“当前实现已经做到哪里”和“设计文档还领先了哪些能力”明确分开，避免后续协作者继续把设计稿中的终局能力当成现状。

### 测试结果

- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 56 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`240 passed in 10.67s`

### 阶段性判断

- 现在 TODO 终于和当前真实状态对上了：剩余工作不再是一团“继续补完”的口号，而是被拆成了可执行的工程尾巴和设计领先项两类。后续推进时，主线程可以更清楚地区分“该直接实现什么”和“该暂时保留在设计层什么”。

## 本轮推进：workspace 恢复语义 + trace 树读面 + TUI mission desk 收口（2026-03-28）

### 完成项

- execution 的 workspace metadata/tombstone 现在不只表达生命周期，还会稳定暴露 `recovery_action / recovery_state / openable / retry_safe / cleanup_safe / manual_resolution_required / terminal / last_transition_at`，上层终于能机械回答“这个现场还能不能开、能不能直接重试、是否必须人工处理、能不能安全清理、是否已经终态”。
- observability 新增 trace 级摘要与 trace tree：`MissionControlService`、HTTP、CLI、shell、TUI 现在都可以直接读 mission 下有哪些链路，以及某条链路内部的 span 树，而不必手工扫描全量 operations 反推。
- 正式 Textual TUI 从“最小按钮壳”继续收口成 mission desk：主面板会按当前 phase 自动聚焦 gate/task/proposal，`watch` 进入 timeline watch mode，`back` 回到默认主面板，`missions / switch <mission_id>` 可以在同一工作台内切 mission。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 56 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`240 passed in 11.42s`

### 阶段性判断

- 这一轮收掉的不是“再多一个接口”，而是把剩余缺口里最容易虚化的三件事补成了正式产品能力：workspace 恢复语义、trace 级可观测读面，以及更像真正工作台的 Textual TUI。

## 本轮推进：workspace 恢复语义 + trace 读面 + TUI 主工作台收口（2026-03-28）

- `execution/workspace` 这轮把 lifecycle 从“只有状态名”补成“可恢复语义”：metadata / tombstone 现在统一带 `recovery_action / recovery_state / openable / retry_safe / cleanup_safe / manual_resolution_required / terminal / last_transition_at`，让上层可以机械判断是继续打开、重试、人工处理、安全清理，还是已经走到终态。
- `observability` 这轮把 trace 正式做成一等读面：除了 mission 级 `operations/summary`，现在还新增 trace 级摘要和单 trace span tree，CLI / shell / TUI / HTTP 都可以直接沿 `trace_id` 看根链路和子步骤。
- 正式 Textual TUI 这轮不再只是“命令输出窗 + 几个按钮”，而是收成 `sidebar + main panel + actions + output` 的 mission desk：主面板会默认聚焦当前最该看的 gate/task/proposal，`watch` 会切到 timeline watch mode，`back` 会恢复默认焦点。

验收：
- `.venv/bin/ruff check src/codemesh/execution src/codemesh/observability src/codemesh/tui src/codemesh/api src/codemesh/missions tests/execution/test_workspace.py tests/observability/test_service.py tests/tui/test_presenter.py tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py`
- `.venv/bin/mypy src`
- `PYTHONPATH=src .venv/bin/pytest tests/execution/test_workspace.py tests/observability/test_service.py tests/tui/test_presenter.py tests/tui/test_cli_tui.py tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py -q`

## 本轮推进：branch verify 实化 + operations summary 读面 + 正式 Textual TUI 最小闭环（2026-03-28）

### 完成项

- `branch_acceptance` 已彻底从“声明式 release gate”升级成真实 verify 合同执行：QA 会在 child QA 全部 `PASS` 后真正运行 branch 验收命令，并把 `command / working_directory / exit_code / stdout / stderr` 写进 `BranchAcceptanceReport`。
- workflow 已把这条 verify 链真正接回主流程：branch 验收现在在 `codebase_root` 上执行，其结果直接参与 `ready_for_gate_b` 判定，不再只是模块内的局部能力。
- `observability` 读面正式补齐 mission 级轻量汇总：新增 `GET /api/v1/missions/{mission_id}/operations/summary`、CLI `mission inspect <mission_id> operations-summary`、shell/TUI `inspect operations_summary`，并把 `trace_id` 正式穿到 mission/gate 事件与 workflow 任务轨迹上。
- foundation planner 默认 branch verify 从递归 `pytest` 调整为更轻的 import smoke check，避免 CodeMesh 自举测试时出现“pytest 套 pytest”的验证风暴，同时保留 branch 组合验收的真实执行语义。
- 正式 Textual TUI 最小版已经落地：`codemesh tui start ...` / `codemesh tui resume ...` 可用，旧 `start / resume` 保持为保守 shell，不再承担正式 TUI 角色。
- CLI/shell 的旧 happy-path 测试口径已经校准到新现实：在 `stub executor + 空 target project` 场景下，mission 会合理停在 `executing / active`，不会再伪装成 completed。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 56 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`229 passed in 9.73s`

### 阶段性判断

- 这一轮真正收掉了四个长期挂着的产品缺口里的三大块：真实 branch verify、更完整 observability 读面、以及正式 Textual TUI 最小工作台。
- 剩余未完全做满的，主要是更深一层的 worktree 并发生命周期治理和更完整的 adapter 级 trace/metrics，而不是主流程还停留在“只有概念没有产品面”。

## 本轮推进：核心思想与协作方法论文档收口（2026-03-28）

### 完成项

- 新增根文档 `CodeMesh 核心思想与协作方法论.md`，把这套系统背后的信任模型、架构判断、人类在环原则、任务闭环、并发边界、REVISE 机制和治理闭环正式收成一份统一口径。
- 这份文档不是接口说明，而是把“为什么这样做”和“应该如何这样做”分开写清，避免后续实现推进时只剩零散设计讨论，没有稳定方法论锚点。
- 根 `README.md` 已补上该文档入口，方便从产品说明直接跳到方法论说明。

### 测试结果

- 本轮仅新增和整理文档，不涉及代码行为修改，因此未新增专项运行时测试。

### 阶段性判断

- 这一步补完后，CodeMesh 不再只有产品文档、架构文档和实现过程记录，也开始拥有一份明确描述“信任模型与协作制度”的方法论文档。
- 这对后续继续扩执行器、TUI 和治理机制很重要，因为大家终于可以对着同一套原则推进，而不是每轮都从头解释为什么要这么做。

## 本轮推进：依赖批次 workflow + branch barrier + 安全并发 worker phase（2026-03-28）

### 完成项

- `missions` 层的 `build_execution_batches()` 已不再停留在独立工具函数，而是正式接入 `MissionWorkflowService`。
- foundation workflow 现在明确拆成三段：`prepare workspace` 串行、同批安全任务的 worker phase 并发、`merge / cleanup / task QA / artifact attach / branch acceptance / repository QA` 串行提交。
- 并发边界已经收硬：只有启用了隔离 workspace，且同批任务 `owned_paths` 不重叠时，才允许并发执行；否则自动降级为串行。
- branch barrier 现在进入真实主流程：workflow 会把 branch 依赖展开成叶子依赖用于粗粒度 batching，但真正放行仍以 branch acceptance 为准。branch 未 `COMPOSED_PASS` 时，下游任务会被受控阻断，而不是继续调 executor。
- 对应回归已补上：`branch dependent` 被 branch failure 正确挡住；隔离 workspace 场景下的独立任务确实出现 worker 并发。
- 新增根文档 [CodeMesh 核心思想与协作方法论](CodeMesh%20核心思想与协作方法论.md)，把“Agent 不可信、系统可信”“模块是上下文单元”“REVISE 是增量重收敛”“执行并发、提交串行”等核心思想和方法论正式写成产品资产。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 53 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`212 passed in 2.64s`

### 阶段性判断

- 这一步之后，CodeMesh 的“并发 coding”终于开始有真正的后端语义了：不是把整条任务执行粗暴扔进线程池，而是在不污染 repo、不中断 QA 证据链、不绕过 branch 验收的前提下，先把可安全并发的 worker phase 做实。
- 剩下的真缺口也更集中：更完整的并发 worktree 生命周期、统一 trace/metrics、以及后续正式 TUI，而不是继续补基础主流程。

## 本轮推进：operations 读面正式成型 + workspace 生命周期收硬（2026-03-28）

### 完成项

- 新增 `observability` 模块，并把 `OperationRecord / OperationStatus / ObservabilityStore` 接进 runtime、mission workflow、MissionControl、持久化恢复、HTTP `/api/v1/missions/{mission_id}/operations`、CLI `mission inspect <mission_id> operations` 与交互 shell `inspect operations`。
- `workspace` 生命周期已经从“目录是否存在”的隐式语义，收成 `active / retained / merged / merge_blocked / cleaned` 的显式读模型；merge blocked 和 retained 现在都能稳定进入 mission 读面、timeline 和 operations。
- `MissionControlService.list_task_workspaces()` / `get_task_workspace()` 与 timeline `workspace:lifecycle` 事件已经对齐成同一口径；上层不需要再猜执行现场是否还可用。
- 根 README、SDK 与开发者 API 文档已同步 `operations` 与更完整的 workspace 生命周期口径。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 52 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`201 passed in 2.52s`

### 阶段性判断

- 这一轮之后，CodeMesh 不再只是“能看 timeline 的任务编排器”，而是开始具备真正产品级的排障证据链。接下来剩下的真缺口，更多是并发 worktree 生命周期和更完整的 metrics/trace，而不是基本语义缺失。

## 本轮推进：workspace merge 阻断读模型 + timeline 结构化上下文（2026-03-28）

### 完成项

- `execution` 层现在把 workspace merge 阻断原因正式结构化为 `WorkspaceMergeBlockReason`，并写入 `merge_block_reason / merge_block_detail / mergeable`，不再让上层靠异常文本猜状态。
- `missions` 层的 timeline 事件现在会统一带 `_event_context`；至少有 `namespace / entity / verb / trace_id`，关键主流程事件还会稳定补 `phase / current_gate / status / task_id / artifact_id`。
- 当启用 workspace protocol 时，主流程会额外发出 `workspace:lifecycle` 事件，把 `lifecycle_status / workspace_exists / mergeable / merge_block_reason / workspace_mode` 接进同一条证据链。
- 根 SDK、开发者 API、execution/missions 模块文档与 PROCESS 已同步当前真实语义。

### 测试结果

- `.venv/bin/ruff check src/codemesh/execution src/codemesh/missions tests/execution/test_workspace.py tests/missions/test_events.py tests/missions/test_mission_control.py`
- 结果：`All checks passed!`
- `.venv/bin/mypy src/codemesh/execution src/codemesh/missions`
- 结果：`Success: no issues found in 15 source files`
- `PYTHONPATH=src .venv/bin/pytest tests/execution/test_workspace.py tests/missions/test_events.py tests/missions/test_mission_control.py -q`
- 结果：`41 passed in 0.34s`

### 阶段性判断

- 这一步真正补上的不是“又多了几个字段”，而是两条产品级证据链：workspace 为什么被保留/阻断，以及 timeline 事件如何稳定回指状态和工件。
- 这让后续 CLI/TUI、排障脚本和人类审批都可以消费同一份结构化上下文，而不是继续在实现细节里挖证据。

## 本轮推进：workspace 生命周期正式进入产品读面（2026-03-28）

### 完成项

- `MissionControlService.list_task_workspaces()` 不再只看仍存在的工作区目录；已 cleanup 的 tombstone 现在也进入统一读面。
- HTTP 新增 `GET /api/v1/missions/{mission_id}/workspaces` 与 `GET /api/v1/missions/{mission_id}/workspaces/{task_id}`；CLI 新增 `mission inspect <mission_id> workspaces`；shell 也能通过 `inspect workspaces` 直接查看生命周期条目。
- shell 的 `open-workspace` 可见性现在收硬为“只对可打开的活跃工作区显示”，避免把 tombstone 误导成可交互目录。
- 根 SDK 与开发者 API 文档已同步这套新读面，产品语义开始从“目录存在性”转成“生命周期对象”。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_mission_control.py tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py -q`
- 结果：`73 passed in 1.34s`
- `.venv/bin/ruff check src/codemesh/missions/control.py src/codemesh/api/app.py src/codemesh/api/cli.py src/codemesh/api/services.py src/codemesh/api/shell.py tests/missions/test_mission_control.py tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py`
- 结果：`All checks passed!`

### 阶段性判断

- 这一步补完后，CodeMesh 的执行隔离终于开始有稳定产品语义了：活跃工作区、已清理工作区、历史 tombstone 都能被统一读取和解释，不需要再靠路径探测和异常字符串猜状态。

## 本轮推进：executor 协议产品化 + workspace 生命周期接入主流程（2026-03-28）

### 完成项

- `execution` 层新增结构化 `executor_failure_kind`，把启动失败、非零退出、空 stdout、坏 JSON、坏 envelope、坏 report payload 从自然语言错误提升成机器可读分类。
- `CodexCliRequestEnvelope.scope` 已收成 `CodexCliExecutionScope`，协议不再靠松散 dict 传输一组隐式键。
- `workflow / pipeline` 现在会把 executor 协议异常翻译成受控 `blocked + escalate` 报告，不再让坏 executor 直接把 mission 主流程炸死。
- `workspace` 生命周期已经接进产品面：execution 侧记录 `active / merged / cleaned`，主流程在保留现场时会写明原因，`MissionControlService.get_task_workspace()` 在目录已 cleanup 但 tombstone 仍在时，会明确返回“该 workspace 已被清理”的语义。
- 根 README、SDK、开发者 API 与 execution/missions 模块文档已同步当前真实语义。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 49 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`190 passed in 2.70s`

### 阶段性判断

- 这一轮之后，CodeMesh 的“真实 executor 接缝”和“真实 workspace 生命周期”终于都不再只是局部实现，而是进入了主流程和产品读面。
- 下一步可以继续往剩余的真缺口推进：更完整的并发 worktree 生命周期、统一 observability，以及后面的正式 TUI。

## 本轮推进：repository QA 读面 + workflow 时序修复 + 文档收口（2026-03-28）

### 完成项

- 修正了 Gate A 通过后 foundation workflow 的工件装配时序：`task:execution_completed`、`task:qa_verdict`、`branch:composed_*`、`repository:qa_verdict` 现在直接消费本轮 `workflow_summary` 的 artifact ids，不再错误地回读旧的 mission record。
- `repository_qa_report` 已进入统一产品读面：`MissionArtifactRefs` 新增 `repository_qa_report_id`，Gate B review package 会携带仓库级 QA 工件，HTTP 新增 `GET /api/v1/missions/{mission_id}/repository-qa-report`，CLI/shell 的 `inspect repository_qa` 也读同一份工件。
- workflow / pipeline 已经把成功任务的工作区清理策略收硬：仅当任务使用隔离工作区、执行成功、且 `merge_policy.strategy=task_branch` 时，才自动清理 workspace，并在 git worktree 场景下删除临时 task branch；失败、blocked、冲突场景保留现场。
- `mission workspace` / `get_task_workspace()` 现在会在工作区内存在 `.codemesh-workspace.json` 时附带 `metadata`，把 workspace 生命周期信息从执行层内部细节抬成统一读面，方便后续 TUI 和审计页直接消费。
- 根 README、`SDK使用说明.md`、`开发者API说明文档.md`、`TODO.md` 已同步到当前真实语义，补齐 `repository_qa_report`、`repository_check_config`、命令化仓库检查、以及成功任务工作区自动清理的对外口径。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 49 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`178 passed in 2.14s`

### 阶段性判断

- 这一轮收完后，CodeMesh 的产品读面、workflow 事件流、仓库级 QA 验收和成功任务清理策略已经对齐成同一条主干，不再是“代码做了一半、文档讲另一半”的状态。

## 本轮推进：最小 CI 门禁落地（2026-03-28）

### 完成项

- 新增 `.github/workflows/ci.yml`，在 `push / pull_request` 上统一执行 `uv sync --extra dev`、`ruff`、`mypy`、`pytest`。
- 根 README 同步补齐本地开发校验命令，避免仓库只在口头上要求工程护栏，却没有可复制的执行入口。
- `TODO.md` 也同步记录当前“工程护栏已全绿”的状态，后续推进重点可以回到产品能力，而不是继续清仓库卫生。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 49 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`170 passed in 3.61s`

### 阶段性判断

- CodeMesh 现在不只是“本地这次碰巧是绿的”，而是已经具备最小自动门禁，能防止仓库质量再次无声倒退。

## 本轮推进：仓库级工程护栏全绿收口（2026-03-28）

### 完成项

- 清理了 repo 剩余的 `ruff` 问题，主要集中在 `tests/api`、`tests/execution`、`tests/missions`、`tests/planning`、`tests/qa` 的长行、重复测试名和可读性很差的断言表达。
- 没有新增产品概念，也没有改运行时语义；这一轮只做一件事：把“已经能跑”的代码库推进到“lint、类型、测试同时干净”的工程状态。
- 顺手把这轮收口结果补记进相关模块 `PROCESS.md`，避免后续只看到结果，不知道为什么仓库会突然变干净。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 49 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`170 passed in 3.61s`

### 阶段性判断

- 这一轮完成后，CodeMesh 至少在当前实现边界内，已经把最基本的工程护栏全部拉齐了。
- 接下来继续推进时，注意力就可以重新回到“产品能力增量”，而不是继续被仓库卫生问题拖后腿。

## 本轮推进：REVISE 增量重跑 + Codex executor/worktree + scoped repository QA（2026-03-28）

### 完成项

- Gate A `REVISE` 从“仅记录 comments”升级为“增量历史输入 + 最新优先级 + 决策链重跑”，并生成版本化决策工件（`:rev:<n>`）而不覆盖历史。
- execution 层新增 `CodexCliExecutor`（`codemesh.execution.v1` envelope），`CommandCodexExecutor` 保持兼容，并可读取 envelope 响应。
- 隔离执行单元升级为 git-aware：`prepare_task_workspace()` 会在 git 仓库中优先创建 task 级 worktree/branch，不可用时自动回退目录复制；metadata 记录 `workspace_mode` / `git_ref`。
- QA 层新增 `RepositoryQAReport` 与 `RepositoryCheckConfig`，补齐 `python_file_line_limit` 与 `domain_purity` 检查，并保持旧接口兼容。
- missions/workflow/pipeline 已接入 scoped repository QA（只检查当前合同路径集合），并将结果纳入 `ready_for_gate_b` 判定。
- timeline 新增 `decision:reconverged` 与 `repository:qa_verdict` 事件，便于追踪 revise 重跑和仓库级 QA verdict。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/execution tests/qa tests/missions -q`
- 结果：`74 passed in 0.96s`
- `PYTHONPATH=src python3 -m pytest -q`
- 结果：`158 passed in 2.26s`

### 阶段性判断

- 你要求的三件主线（真实 executor 接缝、隔离执行单元、QA/observability 收口）都已经从“文档存在”推进到了“代码可运行 + 测试覆盖”。
- 下一阶段可以继续把 git worktree 生命周期管理和主流程并发调度做深（当前已具备接口与基础行为，尚未做完整编排器策略）。

## 本轮推进：demo pipeline 回到主流程语义（2026-03-28）

### 完成项

- `MissionPipelineService.run_demo()` 现在会消费和 workflow 一致的 `merge_policy / workspace / patch / merge` 语义。
- demo pipeline 不再把失败或 unresolved risks 伪装成 completed：失败时留在 `executing`，存在治理提案时停在 `gate_c`。
- `build_runtime()` 传入的默认执行器现在也会同时注入 `MissionPipelineService`，不再只有 control 流程能吃到外部执行器。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/missions/test_mission_pipeline.py tests/app/test_bootstrap.py -q`
- 结果：`6 passed in 0.12s`
- 全量测试：`PYTHONPATH=src python3 -m pytest -q`
- 结果：`142 passed in 1.54s`

### 阶段性判断

- 现在系统不再维护两套偷偷分叉的“完成条件”；demo 路径和正式主流程重新对齐了。

## 本轮推进：治理 proposal_id 稳定化（2026-03-28）

### 完成项

- `GovernanceService.build_proposal_from_failures()` 不再硬编码 `proposal-001`，而是基于 `failure refs + unresolved risks` 生成稳定内容 ID。
- 同一组治理输入重复汇总时会得到同一个 `proposal_id`；只有 failure 来源或风险集合变化时才会切换 id。
- 根 README、SDK、开发者 API 文档已同步“`proposal_id` 是不透明稳定标识”的对外口径。
- 补齐 governance service 回归，验证 proposal id 稳定且对输入变化敏感。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/governance/test_governance_service.py tests/missions/test_mission_control.py -q`
- 结果：`23 passed in 0.20s`
- 全量测试：`PYTHONPATH=src python3 -m pytest -q`
- 结果：`142 passed in 1.54s`

### 阶段性判断

- Gate C 现在不再依赖脆弱的固定示例 ID，持久化恢复和重复汇总语义更干净。
- 这一步不花哨，但它把治理层从“能演示”又往“能长期跑”推进了一步。

## 本轮推进：治理失败记录接上证据链（2026-03-28）

### 完成项

- `FailureRecord` 新增 `artifact_refs`，治理失败记录现在可以直接回指对应的 `execution_report / qa_report`。
- `MissionControlService._advance_after_gate_b()` 现在会在生成 failure registry 时，把执行和 QA 工件 id 一起写进治理摘要。
- `governance` / `missions` 模块 README、根 README、SDK、开发者 API 文档已同步这条新追溯链。
- 补齐 governance service 和 mission control 回归，保证 Gate C review package 里不再只有脱离上下文的失败摘要。

### 实现方式

- 这一步没有加“治理索引器”之类的大抽象，只是把已有 artifact id 明确串进 failure record。
- 失败摘要如果不能点回证据，治理就是空话；先把 traceability 做实，再谈更复杂的 observability。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/governance/test_governance_service.py tests/missions/test_mission_control.py -q`
- 结果：`23 passed in 0.20s`
- 全量测试：`PYTHONPATH=src python3 -m pytest -q`
- 结果：`142 passed in 1.54s`

### 阶段性判断

- `failure_registry` 现在终于不是“给人看一句总结”，而是能把人带回原始执行证据。
- 这一步让 P2-2 开始从“有治理摘要”推进到“治理摘要可审计、可追溯”。

## 本轮推进：workspace merge 冲突变成受控结果（2026-03-28）

### 完成项

- `MissionWorkflowService.execute_foundation()` 现在会在 workspace merge 前先把 `owned_paths` 写入工作区元数据，保证冲突检测基线和合同围栏一致。
- 当隔离工作区准备 merge 回 `project_root` 时，如果同一 `owned_paths` 已在此期间发生漂移，workflow 不再抛未处理异常。
- 默认 `conflict_policy=escalate` 时，任务会生成 `blocked + escalate` 的 `execution_report`，`qa_report` 也会 blocked，mission 保持在 `executing`，不会进入 Gate B。
- 显式 `conflict_policy=abort` 时，冲突会生成 `failed + abort` 的 `execution_report`，用于更强硬的中止策略。
- 补齐了 workspace 单测、workflow 冲突回归和 abort 分支回归；README / SDK / 开发者 API / 模块 README / TODO 同步到当前真实语义。

### 实现方式

- 这一步没有发明新的“merge manager”抽象，只是把真正有价值的语义收口到现有 `merge_policy` 上：是否隔离、怎么 merge、冲突时 escalate 还是 abort。
- QA 保持在 merge 之后再判定，这样不会出现“QA 先 PASS，随后 merge 才炸掉”的倒挂状态。
- 冲突检测只看合同声明的 `owned_paths`，不去把整个仓库都拖进比较范围；边界要和 TaskContract 一致，不能靠猜。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/execution/test_workspace.py tests/missions/test_mission_workflow.py -q`
- 结果：`14 passed in 0.28s`
- 全量测试：`PYTHONPATH=src python3 -m pytest -q`
- 结果：`142 passed in 1.54s`

### 阶段性判断

- 现在 `merge_policy` 已经不只是“决定要不要建工作区”，还开始决定“冲突发生后系统如何对外表达”。
- 这一步补完后，P2-1 剩下的就更清楚了：不是再加字段，而是把当前目录级 merge 继续推进成真正的 task branch / isolated worktree 执行单元。

## 本轮推进：`merge_policy` 开始驱动执行隔离（2026-03-28）

### 完成项

- `prepare_task_workspace()` 写出的工作区元数据现在带 `merge_strategy / target_branch / branch_name`。
- `MissionWorkflowService.execute_foundation()` 已开始按 `TaskContract.merge_policy.requires_isolated_workspace` 决定是否真的进入 task workspace。
- 关闭隔离的任务会直接在 `project_root` 上执行，并跳过 patch 元数据回填；隔离任务则继续使用 `.codemesh/workspaces` 与 `.codemesh/patches`。
- 补齐了工作区元数据测试和“关闭隔离回退 project_root”的 workflow 回归测试。

### 实现方式

- 这一步没有去假装实现完整 git merge，而是先让 `merge_policy` 真的影响执行路径。
- 先把“合同字段会不会改变系统行为”这件事做实，再继续推进真正的 branch/worktree 合并，顺序才是对的。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/execution/test_workspace.py tests/missions/test_mission_workflow.py -q`
- 结果：`11 passed in 0.12s`
- 全量测试：`PYTHONPATH=src python3 -m pytest -q`
- 结果：`136 passed in 10.36s`

### 阶段性判断

- `merge_policy` 现在终于不只是 schema 字段，而是开始改变执行器拿到的真实工作目录。
- 下一步继续收 `P2-1`，重点应该是把 branch/worktree 策略再推进到真实合并和冲突处理，而不是继续加描述性字段。

## 本轮推进：模块偏好持久化与 CLI/API 多模块入口收口（2026-03-28）

### 完成项

- `MissionControlService.create_mission()` / `create_and_run()` / `decide_gate()` 现在统一支持 `module` 与 `modules` 两类入口，并把显式模块偏好持久化到 `MissionRecord.planning_modules`。
- `Gate A` 批准后的规划优先级已经收口成：显式 `modules` > 显式 `module` > 已持久化的 `planning_modules` > `option_memo.modules`。
- CLI 的 `start / auto / drive / create` 已支持 `--modules`，并在入口层拒绝 `--module` 与 `--modules` 同时传入的坏输入。
- HTTP `POST /api/v1/missions` 已支持 `modules` 请求字段，并对 `module + modules` 冲突返回 `422`。
- 补齐多模块 planner、mission control、CLI、HTTP 的回归测试。

### 实现方式

- 这轮没有再发明一层“模块选择配置对象”，而是直接把显式模块偏好提升成 mission 级已记录输入。
- 这样做的好处很直接：`create/start` 与后续跨进程 `gate/resume` 终于消费的是同一份模块计划，不再靠调用方记得重复传参。
- CLI 和 HTTP 的入口也同步收紧，避免把互斥语义留给 planner 在更深层报错。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/planning/test_planning_service.py tests/missions/test_mission_control.py tests/api/test_cli.py tests/api/test_app.py tests/api/test_shell.py -q`
- 结果：`62 passed in 0.87s`
- 全量测试：`PYTHONPATH=src python3 -m pytest -q`
- 结果：`133 passed in 11.87s`

### 阶段性判断

- 现在 CodeMesh 的“多模块规划”终于不是一段 planner 内部逻辑，而是一个从 create/start 到 gate/resume 都能持续成立的产品行为。
- 这一步收稳后，下一步继续做 `P2-1` 才有意义，因为执行隔离必须建立在稳定的合同输入之上。

## 本轮推进：QA 开始真正执行 `filesystem_scope` 围栏（2026-03-28）

### 完成项

- `QAService.evaluate_execution()` 新增 `filesystem_scope_compliance` 检查。
- 当执行报告声明改动了 `owned_paths` 和声明文档之外的文件时，QA 现在会直接判 FAIL。
- 补充越界写文件失败用例，以及“README 等声明文档允许更新”的正向用例。
- `src/codemesh/qa/README.md`、`src/codemesh/qa/PROCESS.md`、根 `TODO.md` 已同步当前进展。

### 实现方式

- 先把最值钱的边界控制做成机器检查，不继续依赖“执行器应该自觉遵守合同”这种空话。
- 范围检查优先使用 `patch_changed_files`；没有 patch 时再回退到 `changed_files`，同时把 `docs_updated` 纳入允许变更集。
- 这一步仍然不是完整 merge policy，但它已经让 `TaskContract.filesystem_scope` 真正参与交付判定。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/qa/test_qa_service.py tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py -q`
- 结果：`29 passed in 0.12s`
- 全量测试：`PYTHONPATH=src python3 -m pytest -q`
- 结果：`129 passed in 1.03s`

### 阶段性判断

- 现在 CodeMesh 不只是“把围栏写在合同里”，而是开始真的拒收越界执行结果。
- 下一步如果继续收 P2-1，最应该做的是让 `merge_policy` 直接驱动工作区与合并动作，而不是只做更多检测。

## 本轮推进：可配置 foundation 任务树与多模块合同生成（2026-03-28）

### 完成项

- `PlanningService.build_foundation_plan()` 已支持 `module=` 单模块路径和 `modules=` 多模块路径。
- `DecisionService._infer_modules()` 从“内部模块清单”收敛成“首批产品切片模块”，`"Build a user service"` 当前会产出 `("app", "api")`。
- `MissionWorkflowService.plan_foundation()` 现在直接返回同一批 `TaskContract`，`MissionControlService` 与 `MissionOrchestrator` 不再重复重算规划结果。
- Gate A 批准后的默认 foundation plan 不再固定为 `2 task + 1 branch`；service 类 mission 现在会按模块列表生成多组 `bootstrap -> verify -> branch_acceptance`。
- `create / start` 阶段传入的 `module/modules` 偏好现在会持久化到 mission state；后续跨进程 `gate / resume` 继续推进时不会丢失。
- 补齐 planning / decision / workflow / mission control / CLI 的多模块回归测试，并同步根 README、SDK、开发者 API、planning 模块文档和 TODO。

### 实现方式

- 这轮没有新发明 planner DSL，也没有上复杂 DAG 编辑器；直接在现有 `TaskTree` / `TaskContract` 模型上做模块循环生成。
- 保留显式 `module=` 的单模块兼容，避免把当前 CLI / HTTP / 测试全打碎。
- 模块偏好不再依赖同进程临时参数，而是落到 `MissionRecord.planning_modules` 里，保证 `create -> gate` 和 `start -> approve` 走的是同一份规划意图。
- 先把“能按模块列表切片”做实，再谈更自由的任务图编辑；否则就是拿更复杂的抽象掩盖当前 planner 其实只会演示。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/planning/test_planning_service.py tests/decision/test_decision_service.py tests/missions/test_mission_workflow.py tests/missions/test_mission_control.py tests/missions/test_orchestrator.py tests/api/test_cli.py -q`
- 结果：`47 passed in 0.69s`
- 全量测试：`PYTHONPATH=src python3 -m pytest -q`
- 结果：`128 passed in 1.00s`

### 阶段性判断

- 现在 CodeMesh 的 planner 终于从“单模块演示器”进化成了“能产出首批多模块任务树的真实规划器”。
- 下一步该做的是 `P2-1`：让这些 contract 不只是模型上写了 merge policy，而是在执行隔离里真正兑现。

## 本轮推进：`/events` 升级为进程内实时分发（2026-03-28）

### 完成项

- `MissionEventStore` 新增订阅能力，mission 事件不再只能静态读取 timeline。
- `MissionControlService` 新增 `subscribe_events()`，把 live event 订阅正式暴露给 API 适配层。
- HTTP `/api/v1/missions/{mission_id}/events` 现在会先做 replay，再在同一 SSE 连接上继续推送新事件。
- 补齐事件订阅测试、live stream 生成器测试与 snapshot fallback 契约测试。

### 实现方式

- 没有引入重消息中间件，也没有把系统拖进过度设计；先做一个线程安全的进程内 event hub，把当前 CLI/TUI 真正需要的实时性补上。
- 保留原有 `Last-Event-ID` 语义不动：合法游标继续增量回放，非法游标继续 snapshot fallback。
- 明确当前能力边界：这是进程内实时分发，不是跨进程 durable bus。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/missions/test_events.py tests/api/test_app.py tests/api/test_contract_baseline.py -q`
- 局部结果：`26 passed in 0.42s`
- 全量测试：待本轮文档同步完成后统一再跑

### 阶段性判断

- 现在 `/events` 不再只是“已有 timeline 的静态投影”，而是已经具备当前产品真正需要的最小实时性。
- 这一步做完后，CLI/TUI 的实时观察面终于有了可靠后端，不用再靠轮询或假 stream 撑门面。

## 本轮推进：最小长期交互式 CLI shell（2026-03-28）

### 完成项

- CLI 新增 `codemesh start "<requirement>"` 与 `codemesh resume <mission_id>`，最小长期交互壳已经正式可跑。
- 新增 `InteractiveMissionShell`，当前支持 `status / inspect <artifact> / approve / revise <comments> / reject <comments> / approve-all / reject-all / watch / quit`。
- 交互壳直接消费既有 `MissionControlService.get_*` 与 Gate 决策接口，没有额外发明第二套前端状态模型。
- 补齐 shell/CLI 回归测试，覆盖 Gate A/B 推进、brief/gate_packet inspect 和 resume 恢复。

### 实现方式

- 先用最简单的 REPL 壳把长期会话语义跑通，不急着一上来把 UI 绑定到 Textual。
- 所有 inspect 行为都直接复用 `MissionControlService` 现有工件读面；交互层只负责命令解析和输出，不越权持有状态真相源。
- Gate C 保持 proposal 级决策语义：支持 `approve <proposal_id> / reject <proposal_id> / approve-all / reject-all`，单 proposal 时允许快捷 `approve / reject`。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/api/test_shell.py tests/api/test_cli.py tests/api/test_app.py -q`
- 局部结果：`33 passed in 0.48s`
- 全量测试：`PYTHONPATH=src python3 -m pytest -q`
- 结果：`118 passed in 0.70s`

### 阶段性判断

- 现在 CLI 已经不只是“能跑 mission 的 batch driver”，而是开始具备真正的人类长期工作台入口。
- 这一步先把交互语义做实，后面再换更强的 TUI 渲染，不会把产品节奏卡在前端框架上。

## 本轮推进：patch 工件正式接入产品读面（2026-03-28）

### 完成项

- `MissionControlService` 新增 `get_patch(mission_id, task_id)`，可以直接读取某个任务的 patch 工件，不再要求调用方自己去 `.codemesh/patches/` 下拼路径找文件。
- HTTP 新增 `GET /api/v1/missions/{mission_id}/patches/{task_id}`，把 patch 工件纳入正式 artifact 读面。
- CLI 新增 `codemesh mission patch <mission_id> <task_id>`；非 `--json` 模式直接输出 unified diff 原文，`--json` 模式输出 `task_id / patch_path / patch_empty / patch_changed_files / content`。
- API 契约基线新增 `PATCH_PAYLOAD_BASELINE_FIELDS`，把 patch 工件公共面冻进回归测试，避免后续开发把字段改漂。
- README / SDK / 开发者 API 文档 / 运行时目录文档同步补齐 patch 读面说明。

### 实现方式

- 不新建“patch query service”这类虚假抽象，直接把 patch 作为 `MissionControlService` 的一个正式工件查询能力。
- patch 读面严格复用 `ExecutionReport.patch_path / patch_empty / patch_changed_files`，避免在 API 层再维护第二份 patch 元数据。
- CLI 文本模式直接吐出 patch 内容本身，避免为了“好看”额外包一层无意义格式。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/api/test_contract_baseline.py tests/api/test_cli.py tests/api/test_app.py -q`
- 局部结果：`35 passed in 0.48s`
- 全量测试：`PYTHONPATH=src python3 -m pytest -q`
- 结果：`118 passed in 0.70s`

### 阶段性判断

- 现在 patch 不再只是“执行层写出的一个文件”，而是被提升成了正式的产品工件读面。
- 这一步补完后，CLI / HTTP / 未来 TUI 都可以基于同一 patch 协议做审查、对比和人工决策，不会再各自长出私有路径逻辑。

## 本轮推进：patch 工件正式落地（2026-03-28）

### 完成项

- `ExecutionReport` 现在显式带 `patch_path / patch_empty / patch_changed_files`，执行结果不再只有“状态和摘要”，还会带 patch 工件信息。
- 新增 `execution.write_task_patch()`，会把工作区相对于 `project_root` 的 unified diff 写到 `.codemesh/patches/<mission>/<task>.patch`。
- `build_runtime()` 现在会从 `state_root` 派生 `patch_root=<state_root>/patches`，并把它暴露在 `CodeMeshRuntime` 上。
- workflow / pipeline 在任务执行完成后会自动生成 patch，并把 patch 元数据回填到 `ExecutionReport`。
- CLI mission payload 现在会回显 `runtime.patch_root`，`execution_reports[*]` 也会直接带出 patch 路径和 patch 是否为空。
- 新增 patch 单测与 CLI/workflow 回归，验证 patch 文件真的被写出，且空 patch 不会把工作区元数据误判成用户改动。

### 实现方式

- 这轮没有引入“patch service”大抽象，只补一个单一职责函数：从 `project_root` 和 `workspace_root` 算 diff，然后稳定落盘。
- 先用文本 unified diff 满足 v1 的可审计性，暂不急着处理 binary patch、三方 merge 或 git index。
- 把 `.codemesh-workspace.json` 纳入忽略集合，避免系统自写元数据污染 patch。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/app/test_bootstrap.py tests/api/test_cli.py tests/execution/test_execution_service.py tests/execution/test_workspace.py tests/execution/test_patches.py tests/missions/test_mission_workflow.py tests/missions/test_mission_control.py -q`
- 局部结果：`42 passed in 0.46s`

### 阶段性判断

- 现在 CodeMesh 的执行闭环已经从“有受控工作区”推进到“有可审计 patch 工件”。
- 下一步最该做的是把外部执行器的 patch 回传协议和 `.codemesh/patches/` 对齐，再往后才是 patch merge 和更强隔离。

## 本轮推进：workspace 协议正式接入执行层（2026-03-28）

### 完成项

- 新增 `execution.prepare_task_workspace()`，会把 `project_root` 复制到 `.codemesh/workspaces/<mission>/<task>/`，并写入 `.codemesh-workspace.json` 元数据。
- `MissionWorkflowService` 与 `MissionPipelineService` 现在在存在 `workspace_root` 时，会先物化 task workspace，再把 `ExecutionRequest.codebase_root` 指向该工作区。
- `build_runtime()` 现在会从 `state_root` 派生 `workspace_root=<state_root>/workspaces`，并把它暴露在 `CodeMeshRuntime` 上。
- CLI mission payload 现在会回显 `runtime.workspace_root`，用户和未来 TUI 可以直接看到当前工作区根目录。
- 补齐了 workspace 单元测试与 workflow 集成测试，验证复制行为、忽略 `.codemesh/.git`、以及 executor 收到的确实是 task workspace 路径。

### 实现方式

- 没有立刻上 git worktree 或 patch merge；v1 先用目录复制把任务执行从原始工程目录隔离开。
- `prepare_task_workspace()` 只做一件事：物化一个干净工作区并写元数据，不掺杂执行器或 QA 逻辑。
- workflow / pipeline 只在 `workspace_root` 存在时启用工作区；纯内存 runtime 仍然保持最小路径，不强行引入文件系统副作用。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/app/test_bootstrap.py tests/api/test_cli.py tests/execution/test_execution_service.py tests/execution/test_workspace.py tests/missions/test_mission_workflow.py tests/missions/test_mission_control.py -q`
- 结果：`41 passed in 0.39s`

### 阶段性判断

- 真实外部执行器现在至少不会默认直接踩在 `project_root` 上，这是当前最重要的安全边界。
- 下一步该做的是让 `CommandCodexExecutor` 产出 patch 并把 patch 落到 `.codemesh/patches/`，而不是继续扩散更多执行模式。

## 本轮推进：project_root 正式接入 runtime 与 CLI（2026-03-28）

### 完成项

- `build_runtime()` 正式支持 `project_root`，组合根不再只知道“状态写去哪”，也知道“代码在哪个工程里被执行”。
- `MissionWorkflowService` 与 `MissionPipelineService` 现在会把 `project_root` 传给 `ExecutionRequest.codebase_root`，执行器拿到的终于是真实工程目录。
- CLI 全面支持 `--project-root`；当 `--state-root` 未显式传入时，默认收敛为 `<project_root>/.codemesh`。
- `mission auto/create/drive/show` 的 payload 现在会直接回显 `runtime.project_root / runtime.state_root`，让用户和未来 TUI 都能看到当前会话绑定了哪个工程与状态目录。
- 补齐了 runtime / workflow / execution / CLI 相关测试，覆盖路径传播和默认目录推导。

### 实现方式

- 这轮没有发明第三套路径协议，直接让 `project_root` 从组合根一路流到 workflow 和 execution request。
- CLI 不再硬编码旧的 `.codemesh_state`，而是遵循运行时目录设计文档里的 `<project_root>/.codemesh` 约定。
- 仍然保留 `state_root` 可选，避免把纯内存 runtime 直接打碎。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/app/test_bootstrap.py tests/api/test_cli.py tests/execution/test_execution_service.py tests/missions/test_mission_workflow.py tests/missions/test_mission_control.py -q`，结果 `35 passed in 0.34s`。

### 阶段性判断

- `project_root / state_root` 不再只是设计文档，已经进入实际运行时协议。
- 这一步打通后，下一步接真实 Codex executor、workspace 和交互式 TUI 才有稳固地基。

## 本轮推进：外部执行器真正接入 runtime 与 CLI（2026-03-28）

### 完成项

- `build_runtime()` 现在支持 `executor_command`，组合根可以直接构造 `CommandCodexExecutor` 并把它挂成默认执行器。
- `MissionControlService` 不再只会在调用点显式传 executor；当 runtime 配了默认执行器时，Gate A 之后会自动复用它。
- CLI 为 `mission auto`、`mission drive`、`mission gate` 增加了 `--executor-command`，外部命令执行器终于从“代码里有这个类”变成“用户可实际使用的能力”。
- mission payload 现在会回显 `runtime.executor=stub|external_command`，便于 CLI/TUI 和人工确认当前执行后端。
- 补齐 runtime 与 CLI 回归测试，验证默认执行器装配、命令解析和真实外部执行链路。

### 实现方式

- 这轮没有引入新的执行器抽象层，而是直接复用已经存在的 `CommandCodexExecutor`，把它提升到组合根和 CLI 参数层。
- `create`、`list`、`show`、`gate-package` 不接无意义的执行器参数，避免把命令面做成一锅粥。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/app/test_bootstrap.py tests/api/test_cli.py tests/missions/test_mission_control.py -q`，结果 `28 passed in 0.31s`。

### 阶段性判断

- “真实 Codex executor” 这件事还没最终完成，但已经从“孤立接缝”推进到了“runtime/CLI 可选外部执行器”的产品能力。

## 本轮补充：运行时目录与 CLI 体验设计（2026-03-28）

### 完成项

- 新增 [docs/运行时目录与CLI体验设计.md](docs/运行时目录与CLI体验设计.md)。
- 明确了用户使用 CodeMesh 时必须面对的两类路径：`project_root` 与 `state_root`。
- 给出统一 `.codemesh/` 目录协议，覆盖 mission 状态、事件、审计文档、memory、patch、task workspace。
- 给出目标 CLI 体验：启动后第一屏看到什么、哪些是交互命令、哪些是 batch 命令。
- 把这份设计挂到了根 README 和 SDK 文档，避免后续实现时又各写一套“运行目录理解”。

### 实现方式

- 这轮只补设计，不碰运行时代码。
- 文档明确区分“当前已落地实现”和“下一步必须遵守的目录协议”，避免拿未来设计冒充当前能力。

### 测试结果

- 本轮为纯文档变更，未额外运行测试。

### 阶段性判断

- 真实 Codex executor 和交互式 CLI 现在终于有了统一的路径协议，不会再一边做功能一边重写状态布局。

## 本轮补充：终端 TUI 交互设计（2026-03-28）

### 完成项

- 新增 [docs/终端TUI交互设计.md](docs/终端TUI交互设计.md)。
- 定义了 CodeMesh 终端产品面的正式形态：不是聊天壳，而是 `mission control desk`。
- 明确了页面布局、命令语义、phase/gate 状态切换，以及 `/snapshot + /events` 的前端同步协议。
- 同时按 Claude 的建议收口了 [docs/运行时目录与CLI体验设计.md](docs/运行时目录与CLI体验设计.md)：
  - 删除了 `snapshot.json` 的二义性设计
  - 明确了 `workspace -> patch -> merge` 产出链
  - 把 `memory/` 标成 `v3+` 占位
  - 把 `operator_log.md` 收口成系统自动生成的 `mission_summary.md`
  - 把 Gate C 动作收口为 proposal 级命令
  - 把 `watch` 明确成全屏 timeline 模式
  - 把 `open-workspace` 改成能力感知动作，而不是默认常驻按钮

### 实现方式

- 这轮只补设计协议，不碰 TUI 代码。
- 把当前已经存在的 `snapshot / events / gate_packet` 能力当作前端同步底座，不虚构额外实时协议。

### 测试结果

- 本轮为纯文档变更，未额外运行测试。

### 阶段性判断

- CodeMesh 现在已经同时具备了“运行时目录协议”和“终端交互协议”，后续做真实 executor 与 TUI 时，不需要再重新发明状态和界面模型。

## 本轮 P0-2 收口：统一 Gate 审批包（2026-03-28）

### 完成项

- 把 Gate 审批包真正接成统一读模型：`MissionControlService.get_gate_packet()` 现在会返回统一 `GatePacket`。
- Gate A/B/C 分别落到 `GateAReviewPackage / GateBReviewPackage / GateCReviewPackage`，审批输入不再需要前端或 CLI 自己拼接。
- HTTP 已支持 `GET /api/v1/missions/{mission_id}/gates/{gate_name}`，CLI 已支持 `codemesh mission gate-package <mission_id> <gate_name>`。
- Gate 包现在带 `review_package`、`artifact_refs`、`decision_history`、`allowed_actions`，把审批所需上下文和追溯线索收口到一个对象里。
- `mission show/create/gate` 在 mission 正停在 Gate 上时，也会直接带出当前 `gate_package`，减少调用端再拼装。

### 实现方式

- 没有新发明“第 N 个协议对象”，直接复用已经存在的 `gates` 模块骨架，把 `GatePacket` 从占位模型接成真实读面。
- 在 `MissionControlService` 中按 Gate 类型聚合对应 review package，同时保持 Gate 决策写入口不变，避免破坏现有流程。
- 顺手修掉了 `gates -> governance -> gates` 的循环依赖，把 Gate 的基础枚举和快照定义前置，避免包初始化时互相咬死。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/gates/test_models.py tests/gates/test_gate_service.py tests/missions/test_mission_control.py tests/api/test_app.py tests/api/test_cli.py -q`，结果 `47 passed in 0.40s`。
- `PYTHONPATH=src python3 -m pytest -q`，结果 `101 passed in 0.46s`。

### 阶段性判断

- `P0-2 Gate A/B/C 审批包产品化` 可以从 TODO 的“待做”改成“已落地”。
- 现在真正排在前面的 P0 已经不是“再补一个 Gate 页面”，而是 `P0-3 公共契约冻结与兼容性基线`。

## 本轮 P0-1 收口：持久化、恢复式 CLI、执行器接缝（2026-03-28）

### 完成项

- 新增 `MissionStateRepository`，把 mission、record、timeline 和 mission 关联 artifacts 落到磁盘，并在 `build_runtime(state_root=...)` 时自动恢复。
- CLI 新增 `create / gate / proposal / gate-package / list / show`，支持基于同一 `state_root` 跨进程续跑 Gate A/B/C。
- 新增 `CommandCodexExecutor`，通过 stdin/stdout JSON 与外部命令通信，把真实 Codex 集成从“想法”推进到正式接口缝。
- 补齐 persistence / CLI / command executor 测试，并把全量回归推进到 `88 passed`。

### 实现方式

- 在 `missions` 内新增 persistence 模块，不把状态恢复逻辑散落到 `api` 或 `app`。
- 让组合根 `build_runtime()` 显式接收 `state_root`，避免把持久化偷偷硬编码成全局副作用。
- 让 CLI 和 runtime 共用同一 state root 协议，避免又长出一套“CLI 私有状态”。
- 用 `CommandCodexExecutor` 把外部执行器约定收口为：`ExecutionRequest` 经 stdin 输入，`ExecutionReport` 经 stdout 返回。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/missions/test_persistence.py tests/api/test_cli.py tests/execution/test_execution_service.py tests/app/test_bootstrap.py -q`，结果 `14 passed in 0.28s`。
- `PYTHONPATH=src python3 -m pytest -q`，结果 `88 passed in 0.40s`。

### 阶段性判断

- `P0-1 Mission 持久化与重启恢复` 可以从 TODO 的“待做”改成“已落地”。
- CLI 已经从单次 batch driver 进化到最小恢复式命令集，但还没到 Codex 风格的长期交互壳。

## 本轮阶段定位与 TODO 收口（2026-03-28）

### 完成项

- 新增根 `TODO.md`，把当前产品定位统一收口为 `Phase 1 完成，Phase 2 入口`。
- 按 `P0 / P1 / P2 / P3` 整理后续工作，并为每项补齐验收标准与建议顺序。
- 同步根 `README.md`、`SDK使用说明.md`、`开发者API说明文档.md` 的阶段定位和下一步表述，避免继续把当前实现写成“只是骨架”。
- 本轮只改文档，不触碰 `src/` 与 `tests/`。

### 实现方式

- 以现有根文档和当前已落地公共面为依据，只写已经存在的最小闭环，不补写不存在的能力。
- 将 `mission + Gate A/B/C + governance + snapshot / timeline / SSE 回放` 归为 `Phase 1` 已完成边界。
- 将 mission 持久化、Gate 审批包产品化、实时事件分发、可配置任务树与稳定 SDK 归入 `Phase 2+` 的 TODO 清单。

### 测试结果

- `PYTHONPATH=src python3 -m pytest -q`
- 说明：当前主流程已再次验证通过，最新结果 `88 passed in 0.40s`。

### 阶段性判断

- CodeMesh 当前不应继续表述为“可执行骨架待补主流程”，而应明确标记为 `Phase 1 完成，Phase 2 入口`。
- 下一步执行顺序以 `TODO.md` 为准：先做 `P0` 的持久化、审批包产品化和公共契约冻结，再进入 `P1 / P2 / P3`。

## 本轮治理与 Gate C 收口（2026-03-28）

### 完成项

- 把 `governance` 真正接进 mission 主流程：Gate B 后若存在 proposal，则 mission 停在 `Gate C`；proposal 决策完成后再进入 `completed`。
- 新增治理读写产品面：`/governance`、`/decision-log`、`/failure-registry`、`/proposals`、`/proposals/{proposal_id}/decision`。
- 补齐治理层测试，收回原来的 `xfail`，把 Gate C proposal 读写接口变成正式回归护栏。
- 同步 README、SDK、开发者 API 和模块文档，避免产品面与实现再次漂移。

### 实现方式

- 以 `src/codemesh/missions/control.py` 为主，把 governance summary 从“完成态附带信息”提升为“可能阻塞完成的审批输入”。
- 以 `src/codemesh/api/app.py`、`src/codemesh/api/schemas.py` 暴露治理读面和 Gate C 写入口。
- 以 `tests/governance/test_governance_service.py`、`tests/missions/test_mission_control.py`、`tests/api/test_app.py` 固化 proposal 生成、Gate C 状态推进和 API 读写行为。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/governance/test_governance_service.py tests/missions/test_mission_control.py tests/api/test_app.py -q`，结果 `33 passed in 0.31s`。
- `PYTHONPATH=src python3 -m pytest -q`，结果 `82 passed in 0.34s`。

### 阶段性判断

- CodeMesh 现在已经不只是“能执行并验收任务”的骨架，而是具备了最小完整产品面的核心 service：mission、Gate A/B、任务执行、QA、governance、Gate C、snapshot/timeline/SSE 都已经连成闭环。
- 按当前收口口径，这个边界应标记为 `Phase 1 完成`，而不是继续写成“主干还没建立”。

## 本轮文档同步（2026-03-28）

### 完成项

- 同步根 README、SDK 文档、开发者 API 文档，以及 `api/`、`missions/` 模块文档，补齐 mission snapshot / timeline / SSE 事件流能力说明。
- 明确新增接口：`/api/v1/missions/{mission_id}/snapshot`、`/timeline`、`/events`。
- 明确 `Last-Event-ID` 的增量回放语义，以及游标非法、负数或越界时的 snapshot fallback 行为。
- 在根 README 增加 mission 读模型与事件流说明，强调当前 `/events` 是基于 timeline 的 SSE 投影，不夸大为常驻实时事件总线。
- 本轮只改文档，不触碰 `src/` 和 `tests/` 代码文件。

### 实现方式

- 以 `src/codemesh/api/app.py`、`src/codemesh/api/schemas.py`、`src/codemesh/missions/control.py`、`src/codemesh/missions/events.py` 与 `tests/api/test_app.py` 为文档对齐依据。
- 所有文案都按当前已落地实现收口，不补写不存在的产品化能力。

### 测试结果

- 测试命令：`PYTHONPATH=src python3 -m pytest -q`
- 说明：当前主流程已验证通过，结果 `82 passed in 0.34s`。

### 阶段性判断

- 项目根文档与当前实现的 mission 读模型恢复链路已对齐。
- 文档现在明确区分了“已落地的 snapshot/timeline/SSE 回放能力”和“尚未产品化的常驻推流能力”，减少前后端协作误判。
- 阶段口径统一为 `Phase 1 完成，Phase 2 入口`，后续待办以根 `TODO.md` 为单一来源。

## 本轮完成

- 创建独立的 `CodeMesh/` 工程根目录，没有污染现有设计文档目录。
- 建立 `src/` 包结构、`pyproject.toml`、根 README 与文档占位。
- 落下 `artifacts` 工件层最小实现与测试。
- 落下 `missions` / `gates` 的领域模型、状态迁移服务与测试。
- 落下 `decision` / `governance` / `api` 的最小业务实现与测试。
- 落下 `planning` 的任务树、任务合同、branch acceptance typed skeleton 与测试。
- 落下 `execution` / `qa` 的执行请求、StubExecutor、QAReport 最小闭环与测试。
- 采纳并落地 merge policy、validation semantics、repository QA checks、worker 协议补字段。
- 增加运行时装配入口 `build_runtime()`，并接通 demo pipeline / minimal orchestrator。
- 增加 `MissionControlService` 与 `MissionRecord`，把 mission 最小运行结果注册成内存 query/read model。
- 把 `MissionControlService` 接入 runtime 与最小 HTTP API，落地 mission 创建、列表、详情和关键工件查询路由。
- 把 `MissionControlService` 补成兼容两种模式：`create_and_run()` 全自动最小主流程，以及 `create_mission()` + `decide_gate()` 的分阶段 Gate 驱动流程。
- 接上最小 Gate 写入口 `POST /api/v1/missions/{mission_id}/gates/{gate_name}/decision`，让 API 可以真实推进阶段。
- 增加最小 CLI driver：`codemesh mission auto` / `codemesh mission drive`，在单进程内走通 mission 创建、Gate 决策与工件输出。
- 重写根 README，把系统拓扑、工件数据流、上下文空间矩阵和当前运行时入口补齐，并用 Mermaid 明确表达架构关系。
- 修复 README 回归验证中暴露的 runtime 装配漂移：`MissionOrchestrator` 改为按当前 `workflow_service` 协议装配；同步修正最小主流程测试对 task id 的旧假设。
- 复核 `docs/` 与当前实现的设计一致性，并把设计文档中的历史命名 `DuoAgent / duoagent` 全部统一为 `CodeMesh / codemesh`。

## 实现方式

- 用 `src/` 布局隔离包代码与仓库根目录。
- 用 Pydantic 模型做工件与状态对象约束。
- 用不可变 Mission 模型 + 服务函数返回新值的方式减少隐式状态污染。
- 用最小运行时对象把 decision、planning、execution、qa、governance、missions 相关服务统一装配起来。
- 用 `MissionControlService` 复用现有 artifact store、decision/planning/workflow/governance 服务，避免为查询层重写主流程。
- 用根 README 直接承载“系统级设计视图”，避免架构认知只散落在模块 README 和过程文档里。

## 测试结果

- `PYTHONPATH=src python3 -m pytest tests/missions tests/api tests/app -q` 通过，结果 `32 passed`。
- 本轮重点覆盖 `MissionControlService` 的 staged gate 流程、branch acceptance、默认 runtime wiring、mission HTTP 路由、CLI auto/drive、404/409/503 行为以及根级 runtime 装配。
- `PYTHONPATH=src python3 -m pytest -q` 通过，结果 `69 passed`。
- README 本轮为文档增强，不引入代码路径变化；全量测试已再次确认基线未受影响。
- README 验证过程中暴露 1 个 runtime wiring 回归和 1 个旧测试假设，已修复后重新执行全量测试。
- 本轮 `docs/` 复核聚焦“方向是否漂移”，不要求设计文档收缩到当前实现细节，只要求核心设计意图与当前骨架不相互冲突。

## 阶段性判断

- 当前已经完成 `Phase 1`：单进程、内存态、最小 mission 产品闭环可运行，且 CLI / HTTP / Gate / governance / snapshot / timeline / SSE 回放已经连通。
- 当前已经具备最小的 mission 运行与查询闭环，HTTP 层可以通过稳定接口消费 `MissionControlService`。
- 当前已经具备最小 human-in-the-loop 主干：Mission 可停在 Gate A，再经 Gate 决策推进到规划/执行/分支验收，最后由 Gate B 收口完成。
- 当前已经具备最小 CLI 使用面，在没有前端和持久化后端的前提下，仍可通过单进程 driver 真正跑完整个审批闭环。
- 根 README 现在已经可以作为项目的第一入口，向新读者解释 CodeMesh 的拓扑、工件流、上下文边界和当前实现折叠关系。
- 当前实现与设计的主干方向一致：工件驱动、合同执行、人类 Gate、治理闭环都还在；主要差距集中在 Gate 审批包产品化、SSE/CLI 入口，以及更真实的多任务并发执行。
- 下一步按 `TODO.md` 推进：`P0` 先收口 mission 持久化、Gate 审批包产品化、公共契约冻结；`P1` 再进入实时事件分发与可配置任务树；`P2 / P3` 处理隔离执行、SDK、部署与权限边界。
- 当前新增的硬约束总结见 `docs/ARCHITECTURE_GUARDRAILS.md`。

## 本轮文档收口（2026-03-29）

### 完成项

- 把产品边界正式收口为**单用户 CLI/TUI 工作台**，明确网页、多用户、SaaS 不进入当前交付范围。
- 更新 [docs/终端TUI交互设计.md](docs/终端TUI交互设计.md)：
  - 同步协议命名改为“终端客户端同步协议”。
  - “与当前实现关系”改成已落地能力（`start/resume`、`tui start/resume`、`watch/back`、proposal/workspace 恢复等）。
- 更新 [docs/运行时目录与CLI体验设计.md](docs/运行时目录与CLI体验设计.md)：
  - 去掉“长期交互式 TUI 未落地”的过时描述。
  - 补充 shell/TUI 双入口已落地状态，保留真实执行器围栏作为下一收口点。
- 更新 [TODO.md](TODO.md)：
  - 将“网页产品面”从当前主线缺口移出。
  - 把 P3 主线改为 CLI/TUI 产品面补齐。
  - 将远端客户端化与多租户能力标记为冻结研究项/独立产品线。

### 测试结果

- 本轮仅做文档收口，不涉及 `src/` 或 `tests/` 代码改动，未触发新的运行时回归风险。

### 阶段性判断

- 产品叙事、交互设计和待办路线已与“单用户 CLI/TUI 工具”目标一致，不再混入网页/多用户导向的执行噪音。

## 本轮推进：watch 可读性与终端交互稳态收口（2026-03-29）

### 完成项

- shell 与 TUI 都支持 `watch [limit]`，可限制回放最近事件数。
- timeline 输出增加 `timeline(last=N)` 头部，并对 payload 做长度截断，降低长任务时的阅读噪音。
- TUI `watch` 进入时会回显实际窗口大小（`timeline watch mode enabled (last=N)`），便于确认当前观察范围。
- 继续补强命令发现：`help`/状态读面保持 `next_actions`，并与 `inspect targets` 形成闭环。

### 测试结果

- `uv run ruff check src tests` 通过
- `uv run mypy src` 通过
- `PYTHONPATH=src uv run pytest -q tests/api/test_shell.py tests/tui/test_presenter.py tests/tui/test_textual_app.py` 通过（`41 passed`）
- `PYTHONPATH=src uv run pytest -q` 通过（`342 passed`）

### 阶段性判断

- P3-1 从“命令可用”继续推进到了“长任务可读 + 观测可控”的交互稳态阶段，终端产品面的日常可用性进一步提升。
