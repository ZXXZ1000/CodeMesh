# PROCESS

## 本轮推进：ArchitectureDocument 分离产品模块与执行模块词表（2026-04-19）

### 本轮完成内容

- `ArchitectureDocument` 新增 `approved_product_modules`，专门承接 Gate A 批准后的产品模块集合。
- `recommended_modules` 继续保留为执行/计划层使用的模块词表，避免直接打断下游 planning / execution 约束。
- 这样 Gate B 现在可以同时表达“上游产品 scope”和“当前执行分解”，而不是把两个概念挤在一个字段里。

### 测试结果

- `uv run pytest tests/planning/test_planning_service.py`
- `uv run ruff check src/codemesh/planning tests/planning`
- 结果：通过

## 本轮推进：TaskContextContract 显式收口任务上下文（2026-04-19）

### 本轮完成内容

- `TaskContract` 不再依赖不稳定的 `after validator` 回填上下文字段。
- 新增 `before validator` 归一化逻辑，`context_contract` 会稳定派生自：
  - `depends_on`
  - `traceability.option_memo_ref`
  - `traceability.mission_brief_ref`
  - `traceability.product_document_ref`
  - `traceability.goal_brief_ref`
  - `traceability.architecture_document_ref`
- 合同校验进一步收紧：
  - 只要声明了 `depends_on`，就必须显式声明 `inputs`
  - `inputs` 只能引用声明过的依赖任务或批准过的 artifact refs
  - `context_contract` 必须与 `traceability` 派生出的最小上下文完全一致
- foundation planner 产出的任务合同现在会稳定落出这份结构化上下文，而不是让执行层去猜。

### 测试结果

- `uv run pytest -q tests/planning/test_planning_service.py tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py tests/missions/test_persistence.py tests/missions/test_scheduler.py`
- `uv run ruff check src/codemesh/planning tests/planning tests/missions/test_mission_workflow.py tests/missions/test_persistence.py tests/missions/test_scheduler.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/planning`
- 结果：通过

## 本轮推进：TaskContract scope 与上游追溯收紧（2026-04-19）

### 本轮完成内容

- `Traceability` 新增 `product_document_ref`，任务合同现在不再只追到 `mission_brief / architecture_document / goal_brief`，也会显式挂上批准后的产品文档。
- `PlanningService.build_foundation_plan(...)` 新增 `architecture_document` 输入，并会校验待规划模块必须属于批准后的 `ArchitectureDocument.recommended_modules`。
- 多模块 foundation plan 现在会从批准后的 `ArchitectureDocument.module_responsibilities` 派生 sibling `forbidden_paths`，把跨模块边界写进合同，而不是只留在口头规则里。
- `verify` 类任务现在把 `PROCESS.md / README.md` 纳入自己的 `owned_paths`，让 docs 义务和执行围栏保持一致。

### 测试结果

- `uv run pytest -q tests/planning/test_planning_service.py tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py`
- `uv run ruff check src/codemesh/planning src/codemesh/missions/workflow.py src/codemesh/missions/control.py src/codemesh/missions/orchestrator.py tests/planning/test_planning_service.py tests/missions/test_mission_control.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/planning src/codemesh/missions`
- 结果：通过

## 本轮推进：TaskContract traceability 补入 Goal Brief 正式引用（2026-04-19）

### 本轮完成内容

- `Traceability` 新增 `goal_brief_ref`。
- `PlanningService.build_foundation_plan(...)` 与模板层现在会把正式 `GoalBrief` 的 artifact id 透传到每个 `TaskContract`。
- 这意味着 task 已经不再只追到：
  - `mission_brief`
  - `architecture_document`
- 还会继续追到 `Gate B approve` 之后写出的正式执行锚点 `goal_brief`。

### 测试结果

- `uv run pytest -q tests/planning/test_planning_service.py tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py`
- `uv run ruff check src/codemesh/planning tests/planning`
- 结果：通过

## 本轮推进：ArchitectureDocument 最小工件落地（2026-04-19）

### 本轮完成内容

- planning 模块新增正式 `ArchitectureDocument` 及其结构化字段：
  - `module_responsibilities`
  - `data_flow`
  - `interface_contracts`
  - `boundary_rules`
  - `task_decomposition_rules`
- `PlanningService.build_architecture_document(...)` 已能基于已批准的 `ProductDocument` 生成最小架构蓝图。
- foundation planner 新增 `architecture_document_ref` 透传，生成出的 `TaskContract.traceability` 不再只追到 `mission_brief`，也开始追到架构文档。

### 测试结果

- `uv run pytest -q tests/planning/test_planning_service.py tests/missions/test_mission_control.py`
- `uv run ruff check src/codemesh/planning tests/planning`
- 结果：通过

### 阶段性判断

- `planning` 现在不再只会“直接拆 task”；它开始先把批准后的产品目标压成一个可读、可查、可追溯的架构工件。

## 本轮推进：混合规划模板与选择器接缝（2026-03-29）

### 本轮完成内容

- `PlanningService` 从“固定模板”升级到“模板库 + 选择器 + 填参”的混合规划：
  - 模板：`library_package`、`backend_crud`、`cli_tool`
  - 选择器：`PlanTemplateSelector` 协议 + 默认 `DeterministicPlanTemplateSelector`
  - 执行：`build_foundation_plan(..., plan_template=...)` 支持显式强制模板，不传时走确定性选择
- `TaskContract` 新增 `plan_template` 与 `template_reason`，每个任务合同都能追溯“为什么是这个模板”。
- 模板实现被拆到 `planning/templates.py`，不再把所有路径硬编码在 `PlanningService` 一个函数里。

### 测试结果

- `uv run ruff check src/codemesh/planning tests/planning`
- 结果：`All checks passed!`
- `uv run mypy src/codemesh/planning`
- 结果：`Success: no issues found in 5 source files`
- `PYTHONPATH=src uv run pytest -q tests/planning`
- 结果：`12 passed`

### 阶段性判断

- planning 模块已经从“单路径首批切片”迈到“可约束选择的多模板规划”，同时保留了向后兼容默认行为。

## 本轮推进：foundation 默认 branch verify 改为轻量 smoke contract（2026-03-28）

### 本轮完成内容

- foundation planner 默认生成的 branch acceptance 命令，已经从递归 `pytest tests/<module>` 调整为更轻的 import smoke contract。
- 这样做不是降级验收，而是把 branch acceptance 重新对齐到它本来的职责：验证组合件是否能被系统正常装配和导入，而不是在 branch 层再重复跑一遍叶子测试。
- 这也顺手解决了 CodeMesh 自举测试里的“pytest 套 pytest”风暴，避免运行时验证成本被默认 planner 放大成指数噪音。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/planning/test_planning_service.py -q`
- 结果：通过

### 阶段性判断

- `planning` 模块这一步收掉的不是一个命令字符串，而是 branch acceptance 的职责边界：叶子任务负责自己的测试，branch 负责组合烟测和集成级确认。

## 本轮补强：planning 多模块测试去重与 lint 收口（2026-03-28）

### 本轮完成内容

- 清理 `tests/planning/test_planning_service.py` 中重复定义的多模块测试名，把原本互相覆盖的用例拆成“模块配对”“稳定 task id”“完整多模块路径”三类断言。
- 顺手把 execution order 和 scope description 的长行写法改成更直接的中间变量断言。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `PYTHONPATH=src .venv/bin/pytest tests/planning/test_planning_service.py -q`
- 结果：通过
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`170 passed in 3.61s`

### 阶段性判断

- `planning` 模块这轮没有继续扩 planner 概念，而是把已有多模块能力的测试护栏补扎实了。

## 本轮完成内容（2026-03-28）

- `PlanningService.build_foundation_plan()` 现在正式支持 `module=` 与 `modules=` 两种入口。
- foundation plan 会按模块列表生成多组 `bootstrap -> verify -> branch_acceptance` 结构，不再硬编码成单模块的 `2 task + 1 branch`。
- `MissionWorkflowService.plan_foundation()` 直接回传本轮生成的 `contracts`，`MissionControlService` 与 `MissionOrchestrator` 不再重复重算规划结果。
- 补齐多模块 planning / workflow / mission control 测试，并锁住 `create/start` 阶段模块偏好的持久化语义。

## 实现说明

- 没有发明新的 planner DSL，只是在现有 `TaskTree` / `TaskContract` 模型上把单模块路径扩成多模块循环生成。
- 保留显式 `module=` 的单模块兼容，避免打断当前 CLI / HTTP / SDK 的保守调用方式。
- 显式 `modules=` 用于保留多模块顺序；不允许 `module` 和 `modules` 同时传入，避免规划语义发散。
- 当前 planner 仍然只做“模块驱动的首批切片”，不做自由 DAG 编辑器；先把真实可执行的多模块路径收稳。

## 测试结果

- `PYTHONPATH=src python3 -m pytest tests/planning -q`
- 结果：`7 passed in 0.08s`

## 阶段性判断

- `planning` 现在已经不再只是给单模块 demo 铺路，而是开始具备真实的多模块任务切片能力。
- 下一步不是继续增加 planner 概念，而是把执行隔离和真实 executor 接进来，让这些 contract 真正落地写代码。
