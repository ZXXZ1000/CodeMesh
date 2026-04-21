# PROCESS

## 本轮推进：把 cli_tool 从模块脚手架修正为完整产品 bundle 合同（2026-04-21）

### 本轮完成内容

- `cli_tool` 模板不再把空目录 CLI 产品误收口成“只拥有模块子目录”的三叶任务。
- 现在 `cli_tool` 三个 leaf 都会明确绑定同一份最小产品 bundle：
  - `src/codemesh/<module>/`
  - `tests/<module>/`
  - `src/codemesh/<module>/PROCESS.md`
  - `src/codemesh/<module>/README.md`
  - `src/codemesh/__init__.py`
  - `pyproject.toml`
  - 根 `README.md`
  - `USAGE.md`
  - `examples/`
- branch acceptance 也不再只看模块内 artifacts。
  - `cli_tool` 现在会跑专门的 product probe
  - 要求根级 package init、packaging metadata、README/USAGE、examples bundle 一起存在
  - 同时检查 console script 是否指向 `codemesh.<module>.cli:main`
- 这轮修的是一个真实产品 bug：
  - CodeMesh 已经能写出模块代码
  - 但旧模板无法把“空目录可运行产品”编进合同
  - 所以 execution report 能成功，module bundle 却会被自己打回

### 测试结果

- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev python -m pytest -q tests/planning/test_planning_service.py`
- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev ruff check src/codemesh/planning/templates.py tests/planning/test_planning_service.py`
- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev mypy src/codemesh/planning`

### 阶段性判断

- 这一步不是把限制拿掉，而是把限制对象从“模块目录”改成“完整 CLI 产品交付包”。
- 对空目录产品任务，这才是正确的 attention slice；否则系统只能稳定地产出半成品。

## 本轮推进：任务树收口为 phase + rollback 的三叶合同树（2026-04-21）

### 本轮完成内容

- `TaskContract` 新增正式 phase 语义：
  - `CONTRACT`
  - `IMPLEMENT`
  - `VERIFY`
  - `DOCUMENT`
- `TaskContract` 现在固定带 `RollbackPlan`，把每个叶子的回退路径写成正式合同，而不是只靠 reviewer 口头打回。
- `library_package` 默认模板不再只拆成 `implement / verify` 两叶，而是收口为：
  - `implement <module> approved slice`
  - `verify <module> contract evidence`
  - `document <module> delivery evidence`
- leaf scope 也进一步压窄：
  - implement 只拥有源码路径
  - verify 只拥有测试路径
  - document 只拥有文档路径
- planner 仍保留必要的 integration branch：
  - termination contract slice 会补 `cross-entry termination consistency branch`
  - multi-module contract freeze 会补 `cross-module contract alignment branch`
- 这轮目标很直接：让任务树更像真正可并行、可回卷、可隔离的执行合同树，而不是“每个模块两步走”的松散拆分。

### 测试结果

- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev python -m pytest -q tests/planning/test_planning_service.py tests/missions/test_mission_workflow.py tests/missions/test_mission_control.py tests/missions/test_orchestrator.py`
- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev ruff check src/codemesh/planning tests/planning/test_planning_service.py tests/missions/test_mission_workflow.py tests/missions/test_mission_control.py tests/missions/test_orchestrator.py`
- 结果：通过

## 本轮推进：把 contract-freeze 做成正式 planner 模板（2026-04-20）

### 本轮完成内容

- `PlanTemplate` 新增 `contract_freeze`，不再要求语义冻结 / 边界冻结任务伪装成：
  - `library_package`
  - 或更糟的 `backend_crud`
- `DeterministicPlanTemplateSelector` 现在会识别：
  - shared definition
  - semantics / semantic
  - baseline debt
  - boundary rule
  - reviewer rule
  - freeze / explicit boundary
  这一类“先冻结 contract，再局部传播”的任务形状。
- `PlanningService.build_foundation_plan(...)` 新增了架构对齐保护：
  - 如果 Gate B / `architecture_document` 已经明确要求 `contract-freeze`
  - L4 即使原始 selector 误判，也会被审批后的架构信号拉回正确模板
- `contract_freeze` 模板的 leaf 现在固定拆成三步：
  - `freeze <module> contract anchor`
  - `propagate <module> contract through local surfaces`
  - `verify <module> contract evidence`
- branch acceptance 进一步增强：
  - 所有模块 branch 现在都带 `module artifact probe`
  - `contract_freeze` 任务额外带 `contract-freeze probe`
  - 多模块 `contract_freeze` 任务会再补 `cross-module contract alignment branch`

### 测试结果

- 待本轮统一回归

### 阶段性判断

- 这一步修的不是“任务数量”，而是“任务形状”。
- 用户现在更容易看到 planner 真正理解了“先冻结什么，再传播什么，再验证什么”，而不是看见一套熟练但偏题的 CRUD 任务书。

## 本轮推进：修正 repository 语义被误编译成 backend CRUD（2026-04-20）

### 本轮完成内容

- 这轮不是改 prompt，而是修 deterministic selector 的误判边界：
  - 旧规则把 `repository` 直接当成 `backend_crud` 信号
  - 结果 `repository QA baseline debt semantics` 这种治理/语义型需求，会被错误拆成 `scaffold backend boundary -> implement CRUD flow -> verify backend contract`
- 这会把战略目标直接带偏：
  - 上游明明在谈 repository QA baseline debt 语义
  - planning 却给原子执行层发了 CRUD 软件实现合同
- 当前修法很克制：
  - 从 `DeterministicPlanTemplateSelector._BACKEND_KEYWORDS` 里移除裸 `repository`
  - 保留 `crud / endpoint / database / persistence / orm / backend` 这些更强的 backend 信号
  - 让 `repository QA` 这类需求默认回到保守的 `library_package`
- 同时把 `library_package` 合同本身再收紧一层：
  - `goal` 不再只写“approved feature slice”
  - `scope_description` 显式挂回 mission focus
  - `acceptance` 至少保留一条 mission-level 语义锚点
  - 避免执行器虽然进对模块，却在模块内做一堆“看起来合理、实际上偏题”的改动
- 同步补了回归测试，明确锁住：
  - `build backend CRUD endpoints with repository persistence` 仍然会走 `backend_crud`
  - `make repository QA baseline debt semantics explicit` 必须回到 `library_package`

### 测试结果

- `uv run pytest -q tests/planning/test_planning_service.py`
- `uv run ruff check src/codemesh/planning/selectors.py tests/planning/test_planning_service.py`

### 阶段性判断

- 这一步修的是“任务合同是否仍然承接战略目标”。
- 如果 selector 继续把宽词面误判成 CRUD，execution 即使完全跑通，也只会稳定地交付错误的软件。

## 本轮推进：T9-A / T9-B / T9-C 收口到 planning 主链（2026-04-20）

### 本轮完成内容

- `ArchitectureDocument` 新增可选 `termination_contract`，并由 `shared.types.termination` 提供正式 shared schema：
  - `TerminationContract`
  - `TerminationKind`
  - `TerminationSignal`
  - `TerminationObservation`
- `PlanningService.build_architecture_document(...)` 现在会在 `api / missions / shell / observability` 这类终止语义主线上生成 canonical `unified_termination_contract`，把：
  - `completed`
  - `review_completed`
  - canonical fields
  - polling fallback policy
  - source/evidence refs
  收口成一个权威语义源。
- foundation planner 不再把顶层 mission acceptance 原样复制给每个 leaf。
  现在 leaf acceptance 会按模块和阶段生成局部验收：
  - `api`
  - `missions`
  - `shell`
  - `observability`
  各自承担自己的 termination contract 责任。
- 当 `termination_contract` 存在时，task tree 会额外补一个显式 `cross-entry termination consistency branch`，而不是假设“各模块局部通过 == 统一语义已经成立”。
- branch acceptance 也不再只剩 import smoke：
  - 保留 import smoke
  - 额外加入不依赖 pytest 的 probe，验证 canonical termination contract / polling demotion / cross-entry consistency

### 测试结果

- `uv run pytest tests/planning/test_planning_service.py tests/architecture/test_service.py tests/missions/test_mission_control.py tests/api/test_app.py`
- `uv run pytest tests/api/test_cli.py tests/api/test_app_missions.py tests/api/test_shell.py tests/missions/test_mission_workflow.py`
- 结果：通过

### 阶段性判断

- `planning` 现在不只是“会拆模块树”，而是已经能把统一终止语义编进架构工件、leaf acceptance 和 integration branch。
- 这一步把 GPT Pro 指出的三条主缺口真正压到了 planner contract 里，而不是继续停留在 TODO 里口头描述。

## 本轮推进：L4 不再把 shell surface 误判成 CLI scaffold（2026-04-20）

### 本轮完成内容

- `DeterministicPlanTemplateSelector` 不再使用模块名本身去推断 `cli_tool` 模板，也不再把 `shell` 直接当成 CLI 信号。
- `library_package` 默认模板的任务语义已改成 feature-slice：
  - `implement <module> approved slice`
  - `verify <module> approved slice`
- 这一步的目的很直接：让 planning 层产出的合同围绕“批准后的产品切片”展开，而不是把任意带 `shell` 的需求误翻成 “bootstrap/wire/verify cli entrypoint”。

### 测试结果

- `uv run pytest tests/planning/test_planning_service.py tests/missions/test_mission_control.py tests/architecture/test_service.py tests/api/test_app_missions.py`
- `uv run ruff check src/codemesh/planning/selectors.py src/codemesh/planning/templates.py tests/planning/test_planning_service.py`
- 结果：通过

## 本轮推进：ProductExecutionMapping 继续下沉到 GoalBrief 与 TaskContract（2026-04-19）

### 本轮完成内容

- `build_foundation_plan(...)` 现在会把 `product_execution_mapping_ref` 正式透传到每个 `TaskContract`。
- `Traceability.product_scope_refs` 会和 `ArchitectureModule.product_scope_refs` 保持一致，把原子任务和批准产品 scope 明确绑定。
- `TaskContextContract.approved_artifact_refs` 现在也会把 `product_execution_mapping_ref` 收进最小上下文，不再让执行层自己猜 Gate B traceability 证据。

### 测试结果

- `uv run pytest -q tests/planning/test_planning_service.py tests/missions/test_mission_control.py tests/missions/test_orchestrator.py`
- `uv run ruff check src/codemesh/planning src/codemesh/missions tests/planning/test_planning_service.py tests/missions/test_mission_control.py tests/missions/test_orchestrator.py`
- 结果：本轮回归验证

## 本轮推进：ProductExecutionMapping 正式收口 Gate B traceability（2026-04-19）

### 本轮完成内容

- `ArchitectureModule` 新增 `product_scope_refs`，直接同名模块会自动挂上产品 scope 引用。
- `planning` 新增正式工件：
  - `ProductExecutionMapping`
  - `ProductExecutionMappingEntry`
  - `ProductExecutionMappingStatus`
- `PlanningService.build_product_execution_mapping(...)` 现在会把：
  - 批准产品模块
  - 当前执行模块
  - 每个执行模块的 direct / explicit / unmapped 状态
  - 仍未被覆盖的批准产品模块
  收口为可验证模型。
- 这一步把“execution modules without explicit product mapping”从 Gate B 的临时词表比对，收成了 planning 层的正式审批工件。

### 测试结果

- `uv run pytest -q tests/planning/test_planning_service.py`
- `uv run ruff check src/codemesh/planning tests/planning/test_planning_service.py`
- 结果：通过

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
  - `traceability.product_execution_mapping_ref`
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
- 非 verify 的实现类任务现在把模块测试目录一并纳入 `owned_paths`，避免 `implement_test_document` 合同要求和真实 writable scope 冲突。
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

## 2026-04-20

- 收紧 `planning` 文案泄漏问题：
  - `DeterministicPlanTemplateSelector` 的 `template_reason` 改成面向人类审批的自然语言，不再把 “deterministic selector” 这类编译器语气直接暴露到工件里。
  - `ArchitectureDocument.decision_rationale` 从 `Planning template:` 改成 `Delivery pattern:`。
  - `task_decomposition_rules` 不再输出裸 `library_package` 模板名，改成更接近审批语言的 delivery pattern 说明。
- 补充测试：
  - `tests/planning/test_planning_service.py` 现在锁住新的 delivery pattern 文案，避免旧模板术语重新漏回 Gate B 工件。
- 本轮验证：
  - `uv run pytest tests/planning/test_planning_service.py tests/architecture/test_service.py tests/missions/test_mission_control.py -q`
  - `uv run ruff check src/codemesh/planning/selectors.py src/codemesh/planning/service.py src/codemesh/architecture/service.py src/codemesh/missions/control.py tests/planning/test_planning_service.py tests/missions/test_mission_control.py`
  - 结果：通过

## 2026-04-21

- 收口 `cli_tool` delivery pattern 的叶子合同树：
  - 旧的 `bootstrap -> wire -> verify` 三段式被拆成六个受限叶子：
    - `bootstrap cli product bundle`
    - `implement cli argument surface`
    - `wire command workflow`
    - `ship product docs and examples`
    - `verify shipped bundle`
    - `document delivery evidence`
  - 每个 leaf 现在有更窄的 `owned_paths`，不再让整个 CLI product bundle 在所有任务里共享同一写入范围。
  - CLI leaf acceptance 不再只绑定 `mission_acceptance[:1]`，改成继承完整 mission acceptance，再叠加各叶子的局部验收语义。
- 同步保持 branch acceptance 不变：
  - CLI branch 仍然要通过模块 import smoke check 与 `run_cli_tool_product_branch_acceptance_probe()`。
- 本轮验证：
  - `UV_CACHE_DIR=/tmp/codemesh-uv-cache uv run pytest tests/planning/test_planning_service.py`
  - 结果：`25 passed`
