# PROCESS

## 本轮推进：MissionControlService 类型债与全仓库全绿收口（2026-04-22）

### 本轮完成内容

- 收口了 `missions/control.py` 里最后一批 `mypy --strict` 阻断，重点是四类问题：
  - artifact lineage helpers 缺少 `ArtifactRecord` 返回类型，导致 `.artifact` 访问被推成 `object`
  - Gate A markdown 里复用循环变量，触发 `StrategicViewpointCard` / `ViewpointCard` 混淆
  - Gate B requirement coverage 里的 `module_evidence` 被推成定长 tuple，后续追加证据时报错
  - timeline signal helpers 里的 `extra_payload` 被推成 `dict[str, str]`，无法安全合并结构化 payload
- 同一轮还把 pytest 收集口径正式切到 `--import-mode=importlib`，并把跨测试文件的裸导入改成显式包路径，解决：
  - `tests/api/test_app.py`
  - `tests/app/test_app.py`
  - `tests/architecture/test_service.py`
  - `tests/observability/test_service.py`
  等同名测试文件的 import file mismatch。
- 补齐了两处过时期望：
  - LLM decision integration fake provider 现在对齐真实的 strategic + brief + viewpoints + memo 调用顺序
  - persistence 测试不再把 `qa` contract 数量硬编码成旧的 2 个，而是验证持久化后的模块过滤仍然成立

### 测试结果

- `uv run pytest -q`
- `uv run ruff check src tests`
- `UV_CACHE_DIR=/tmp/codemesh-uv-cache uv run mypy src`
- 结果：全部通过（`627 passed`，ruff clean，mypy clean）

## 本轮推进：MissionControlService 增加 artifact/review 前端聚合读面（2026-04-21）

### 本轮完成内容

- `MissionControlService` 新增七个前端聚合 read model：
  - `list_artifact_library(...)`
  - `get_artifact_detail(...)`
  - `get_artifact_versions(...)`
  - `export_artifact(...)`
  - `get_artifact_diff(...)`
  - `get_reviews_summary(...)`
  - `get_strategic_validation(...)`
- 新增了一组内部 helper，用来把 mission 历史 artifact ids 收口成真正用户可读的产品对象：
  - lineage id / lineage version
  - current / superseded 生命周期
  - markdown/json export
  - upward review / integrity / governance 的统一决策状态
- 这一步的本质不是“又多了几个查询函数”，而是把 mission control 自己知道的 artifact 历史、审查链和治理状态正式翻译成前端可消费的稳定对象。

### 测试结果

- `uv run pytest tests/api/test_app_observation.py tests/api/test_app_missions.py tests/api/test_app_runtime.py tests/missions/test_mission_control_observation.py -q`
- `uv run ruff check src/codemesh/api src/codemesh/missions/control.py tests/api/test_app.py tests/api/test_app_observation.py tests/missions/test_mission_control_observation.py`
- 结果：通过（`39 passed`，ruff clean）

## 本轮推进：MissionControlService 增加前端稳定观察读面（2026-04-21）

### 本轮完成内容

- `MissionControlService` 新增五个前端 read model：
  - `get_stage_statuses(...)`
  - `list_approvals(...)`
  - `get_approval(...)`
  - `get_execution_summary(...)`
  - `get_integrity_summary(...)`
- 这一步没有再往 `app.py` 里硬塞业务拼装，而是把 stage rail、approval inbox、execution summary、integrity badge 的聚合逻辑收回 mission control。
- `integrity` 摘要现在会同时看：
  - runtime health severity
  - configured executor kind
  - 是否存在 stub / 非真实执行器

### 测试结果

- `uv run pytest tests/api/test_app_observation.py tests/api/test_app_missions.py tests/api/test_app_runtime.py tests/missions/test_mission_control_observation.py -q`
- `uv run ruff check src/codemesh/api src/codemesh/missions/control.py tests/api/test_app.py tests/api/test_app_missions.py tests/api/test_app_observation.py tests/api/test_app_runtime.py tests/missions/test_mission_control_observation.py`
- 结果：通过（`35 passed`，ruff clean）

## 本轮推进：workflow touched-scope 从目录名收口到真实 Python 文件（2026-04-21）

### 本轮完成内容

- `missions.workflow` 在汇总 changed paths 时，不再把目录路径原样交给 repository QA。
- `_collect_touched_python_files(...)` 现在会把目录改动展开成目录下的真实 `.py` 文件集合。
- 这一步的意义不是“更精细一点”，而是让 touched-scope QA 真正能对准：
  - 本轮 branch 实际改了哪些 Python 文件
  - 哪些 duplicate basename / baseline debt 属于当前任务
  - 哪些只是仓库既有债务，不该阻断无关 mission

### 测试结果

- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev python -m pytest -q tests/missions/test_mission_workflow.py tests/qa/test_repository_checks.py`
- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev ruff check src/codemesh/missions/workflow.py src/codemesh/qa/repository_checks.py tests/missions/test_mission_workflow.py tests/qa/test_repository_checks.py`
- 结果：通过

## 本轮推进：Gate B / Gate A 工件语言收口到 T9 contract 主线（2026-04-20）

### 本轮完成内容

- Gate A repo-grounding 产生的约束不再泄漏 snake_case 内部 token：
  - `repo_grounded_module_selection`
  - `repo_grounded_product_scope_selection`
  已改成可直接给人审的自然语言约束说明。
- Gate B 架构读面现在会显式展示 `termination_contract`，而不是让审批人只看到模块图和接口数量：
  - canonical termination contract 名称
  - terminal kinds
  - polling policy
  - observation surfaces / source_ref / evidence_ref
- Gate B checklist 现在也会把 canonical termination contract 当成正式 requirement/documentation 项，而不是只做隐式背景知识。
- 显式 `--module / --modules` override 现在会在 create 阶段直接写回 `option_memo / product_document`，避免 Gate B 因产品模块与执行模块错配而机械阻断。

### 测试结果

- `uv run pytest tests/missions/test_mission_control.py tests/api/test_cli.py tests/api/test_app.py tests/api/test_app_missions.py tests/api/test_shell.py tests/missions/test_mission_workflow.py`
- 结果：通过

## 本轮推进：Gate B 进入长执行前先 checkpoint planning 工件（2026-04-20）

### 本轮完成内容

- `MissionControlService._advance_after_gate_b()` 现在会在真正启动 execution 之前，先把以下内容持久化：
  - `goal_brief_id`
  - `task_tree_id`
  - `task_contract_ids`
  - 当前 `planning` phase 与“execution delivery is in progress”状态说明
- 这样即使 Gate B approve 后的真实执行因为 CLI 超时、机器休眠或长任务被中断，外侧观察面也不会退回成“像什么都没发生过”。
- 同一轮还补上了 Gate A repo-grounding 的产品面过滤：
  - 内部控制模块和非 inventory 概念词不会再直接混进 `recommended_modules`
  - 只有显式点名的产品 surface 才会留在 Gate A 产品模块集合里

### 测试结果

- `uv run pytest tests/missions/test_mission_control.py`
- `uv run ruff check src/codemesh/missions/control.py tests/missions/test_mission_control.py`
- 结果：通过

## 本轮推进：timeline / SSE completion hooks 正式化（2026-04-19）

### 本轮完成内容

- `MissionControlService` 现在把主流程关键完成点正式发成 signal events：
  - `stage:started`
  - `stage:completed`
  - `artifact:ready`
  - `approval:requested`
  - `approval:resolved`
  - `mission:completed`
- 这次没有再额外造一套“完成回调接口”，而是把现有 timeline / SSE 收口成统一完成信号总线。CLI、TUI、前端、脚本和后续 AI probe 都应消费同一条主线。
- signal payload 现在也有统一产品合同：
  - 通用字段：`summary / artifact_refs / next_action / requires_human / inspect_target / api_path`
  - 类型字段：`stage_id / stage_kind / gate_id / action / artifact_kind`
- Gate A、Gate B、execution、upward review、Gate C proposal 决策和最终 mission 完成这些边界，都已经有正式完成/审批信号，不需要再靠 heartbeat 猜“是不是结束了”。

### 测试结果

- `uv run pytest -q tests/missions/test_mission_control.py`
- `uv run ruff check src/codemesh/missions/control.py tests/missions/test_mission_control.py`
- 结果：通过（`53 passed`）

## 本轮推进：GoalBrief / TaskContract 接上正式 ProductExecutionMapping（2026-04-19）

### 本轮完成内容

- `MissionControlService` 生成的正式 `GoalBrief` 现在不再只是“执行摘要”，而是显式带上：
  - `approved_product_modules`
  - `execution_modules`
  - `module_traceability`
  - `product_execution_mapping_ref`
- `MissionOrchestrator.run_minimal_flow()` 也切到同一套路径：先落 `ProductExecutionMapping`，再生成 `GoalBrief`，再把 mapping ref 透传到 foundation planning。
- 这样无论是 gate-driven 主线还是最小 orchestration 路径，`GoalBrief -> TaskContract` 的 traceability 都是同一口径。

### 测试结果

- `uv run pytest -q tests/missions/test_mission_control.py tests/missions/test_orchestrator.py tests/planning/test_planning_service.py`
- `uv run ruff check src/codemesh/missions src/codemesh/planning tests/missions/test_mission_control.py tests/missions/test_orchestrator.py tests/planning/test_planning_service.py`
- 结果：本轮回归验证

## 本轮推进：Gate B 引入正式 ProductExecutionMapping 工件（2026-04-19）

### 本轮完成内容

- `MissionArtifactRefs` 新增 `product_execution_mapping_id`。
- `MissionControlService` 在 Gate A approve -> Gate B converge、以及 Gate B revise 重收敛时，都会正式落库 `ProductExecutionMapping`。
- `GateBReviewPackage`、Gate B Markdown 和 checklist 现在都会直接消费这份工件：
  - direct / explicit / unmapped 执行模块状态
  - `uncovered_product_modules`
  - `summary`
- 这意味着 Gate B 现在不是“从架构文档猜 traceability”，而是“审核一份正式 traceability artifact”。

### 测试结果

- `uv run pytest -q tests/missions/test_mission_control.py`
- `uv run ruff check src/codemesh/missions/control.py tests/missions/test_mission_control.py`
- 结果：通过

## 本轮推进：Gate B checklist 变成真实审批真相源（2026-04-19）

### 本轮完成内容

- `MissionControlService` 不再把 Gate B summary / Markdown 结论写死成 “ready for approval”。
- Gate B 现在会从真实 `gate_b_checklist` 推导：
  - `goal_alignment`
  - `requirement_coverage`
  - `documentation_check`
- 当产品批准模块词表与执行模块词表不一致且没有显式 traceability 时：
  - packet `summary` 会明确显示仍在等待 unresolved Gate B checklist items
  - Markdown `Current Conclusion` 会明确写出 `ready for approval: no`

### 测试结果

- `uv run pytest tests/missions/test_mission_control.py`
- `uv run ruff check src/codemesh/missions/control.py tests/missions/test_mission_control.py`
- 结果：通过

## 本轮推进：L1/L3 新工件接入 mission 主链并完成外侧读面验证（2026-04-19）

### 本轮完成内容

- `MissionArtifactRefs` 现在正式追踪：
  - `strategic_intent_id`
  - `strategic_viewpoint_cards_id`
  - `oss_leverage_memo_id`
- `MissionControlService` 新增：
  - `get_strategic_intent()`
  - `get_strategic_cards()`
  - `get_oss_leverage_memo()`
- Gate A / Gate B 审批包和 Markdown 已同步挂上这三类新工件。
- 持久化、API、CLI、TUI 读面都已经验证过，不只是 mission 内部状态接上。

### 测试结果

- `uv run pytest tests/missions/test_mission_control.py tests/missions/test_persistence.py tests/api/test_app_missions.py tests/api/test_cli.py tests/tui/test_presenter.py`
- `uv run ruff check src/codemesh/missions src/codemesh/gates tests/missions/test_mission_control.py tests/missions/test_persistence.py`
- 结果：通过

## 本轮推进：L4/L3/L2 upward review chain 进入 mission 主线（2026-04-19）

### 本轮完成内容

- `MissionControlService` 新增 `get_upward_review_chain()`。
- 这条链现在会机械消费当前 mission 的真实工件，而不是再停在 `L5`：
  - `L4 Planning/Contract Layer` 做 verification
  - `L3 Architecture Layer` 做 validation
  - `L2 Product Layer` 用 `GoalBrief + ProductDocument + AcceptanceSummary` 判断是否仍忠于最初战略目标
- `Gate C` 审批包与 Markdown 已同步挂上这条链，因此上层不需要自己重新拼 `module bundles + docs + acceptance`。

### 测试结果

- `uv run pytest -q tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py`
- `uv run ruff check src/codemesh/missions/control.py tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/missions/control.py`
- 结果：通过

## 本轮推进：mission 主线改成“无真实执行器则阻断”，不再伪造完成（2026-04-19）

### 本轮完成内容

- `MissionControlService._advance_after_gate_b()` 不再在缺省情况下回退到 `StubExecutor()`。
- `MissionOrchestrator.run_minimal_flow()` 和 `MissionPipelineService` 也同步切换到同一语义：
  - 有真实执行器就执行
  - 没有真实执行器就显式 `blocked`
  - 不再靠默认 happy-path stub 把 mission 伪造成 completed
- 因为这次改动，mission 主链和根 `TODO` 的硬约束终于一致了：
  - mock / stub 还能存在于孤立单测
  - 但不再能被拿来证明产品能力已成立

### 测试结果

- `uv run pytest -q tests/missions/test_mission_control.py tests/missions/test_mission_pipeline.py tests/missions/test_persistence.py tests/missions/test_mission_workflow.py tests/missions/test_scheduler.py`
- `uv run ruff check src/codemesh/missions/control.py src/codemesh/missions/orchestrator.py src/codemesh/missions/pipeline.py tests/missions/test_mission_control.py tests/missions/test_mission_pipeline.py tests/missions/test_persistence.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/missions/control.py src/codemesh/missions/orchestrator.py src/codemesh/missions/pipeline.py`
- 结果：通过

## 本轮推进：demo pipeline 对齐 Gate B 与 Goal Brief 语义（2026-04-19）

### 本轮完成内容

- `MissionPipelineService.run_demo()` 不再沿用旧的“Gate A approve 后直接执行”路径。
- demo 主线现在最少会落出并消费：
  - `product_document`
  - `architecture_document`
  - `goal_brief`
  - `task_tree`
  - `task_contract`
- 也就是说 demo path 已经对齐当前 Builder 真相：
  - `Gate A approve` 之后先收敛架构
  - `Gate B approve` 之后再进入 planning / execution
- demo 任务合同也同步切到显式上下文合同：
  - `inputs` 只引用批准过的 artifact refs
  - `traceability` 显式挂上 `product_document_ref / architecture_document_ref / goal_brief_ref`
- 持久化测试口径同步更新，不再在 `Gate A approve` 后错误期待 task contracts。

### 测试结果

- `uv run pytest -q tests/missions/test_mission_pipeline.py tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py tests/missions/test_persistence.py`
- `uv run ruff check src/codemesh/missions/pipeline.py tests/missions/test_mission_pipeline.py tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py tests/missions/test_persistence.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/missions/pipeline.py`
- 结果：通过

## 本轮推进：自动 send-back 进入公开读面与 branch 详情（2026-04-19）

### 本轮完成内容

- `MissionControlService` 生成的自动 `retry_with_guidance` send-back 不再只是藏在 mission state 里。
- `api` 层新增 `GET /api/v1/missions/{mission_id}/module-delivery-bundles`，CLI / shell / TUI 也同步新增 `module-delivery-bundles` inspect selector。
- `GET /api/v1/missions/{mission_id}/tasks/{task_id}` 现在会在 branch 节点详情里直接附带对应的 `module_delivery_bundle`，上层节点不需要自己重新拼 `branch_acceptance + child qa + interventions`。
- automatic send-back 现在还会同步刷新 `governance_summary.failures`，把模块级打回结果翻译成标准 `FailureRecord`。

### 测试结果

- `uv run pytest -q tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py tests/tui/test_presenter.py`
- 结果：通过

### 阶段性判断

- `L6 -> L5 -> mission read model` 的第一段自动打回现在已经不仅存在，而且有了稳定的公开读面。
- 高层已经开始消费这段结果：`failure-registry` 不再只记录 execution unresolved risks，也会承载模块级 send-back 失败。
- 但这还不是完整闭环；`L4 -> L3 -> L2` 仍然没有根据这些 send-back 结果继续自动重审或重新编排。

## 本轮推进：MissionWorkflow 接入 L5 ModuleDeliveryBundle（2026-04-19）

### 本轮完成内容

- `MissionWorkflowSummary` 新增 `module_delivery_bundle_ids`。
- `MissionWorkflowService.execute_foundation()` 现在会在 `BranchAcceptanceReport` 之后继续生成模块级 `ModuleDeliveryBundle`，并把 bundle 挂进 mission artifact 链。
- `MissionControlService` 新增 `get_module_delivery_bundles()`，同时把 `module_delivery_bundle_ids` 写入 `MissionArtifactRefs`。
- 顶层 acceptance 汇总现在优先引用 `ModuleDeliveryBundle`，不再直接把叶子 `qa_report` 当作上卷锚点。

### 测试结果

- `uv run pytest -q tests/qa/test_qa_service.py tests/missions/test_mission_workflow.py tests/missions/test_mission_control.py`
- `uv run pytest --import-mode=importlib -q tests/app/test_bootstrap.py tests/api/test_app.py tests/api/test_cli.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/qa src/codemesh/missions src/codemesh/artifacts`
- 结果：通过

### 阶段性判断

- `missions` 主链现在已经不再只会“跑叶子任务 -> 存 branch report”，而是开始显式表达 `L5` 的模块级交付工件。
- 但自动回卷还没有闭环：bundle 已经能给出 send-back 结论，真正让 workflow 根据这些结论继续派发修正任务，仍在后续范围里。

## 本轮推进：任务合同显式绑定 ProductDocument 与 architecture-derived scope（2026-04-19）

### 本轮完成内容

- `MissionControlService._advance_after_gate_b()` 现在会把 `product_document_ref` 和完整 `architecture_document` 一起传给 `workflow.plan_foundation(...)`。
- 这意味着 mission 主线生成的 `TaskContract` 不再只是“知道某个 architecture artifact id 存在”，而是直接基于批准后的架构模块边界导出 scope contract。
- 生成出的任务合同现在会：
  - 显式追溯到 `product_document_ref`
  - 在多模块场景下写出 sibling `forbidden_paths`
  - 把 verify 任务的文档义务收回到 `owned_paths`

### 测试结果

- `uv run pytest -q tests/planning/test_planning_service.py tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py`
- `uv run pytest --import-mode=importlib -q tests/api/test_shell.py tests/app/test_bootstrap.py tests/gates/test_gate_service.py`
- 结果：通过

## 本轮推进：missions 读面与 L2/L3 新语义对齐（2026-04-19）

### 本轮完成内容

- `MissionControlService` 现在把 `mission_brief / product_document / option_memo` 的 `produced_by` 对齐到：
  - `product_strategist`
  - `product_integrator`
- Gate A Markdown 里的产品角色标题已经直接使用目标 `L2` 角色名，不再显示旧 `Strategist / Scout / Explorer / Critic`。
- 这让 mission 级 artifact 元数据、Markdown 审阅读面和组织蓝图三者不再互相打架。

### 测试结果

- `uv run pytest -q tests/missions/test_mission_control.py tests/gates/test_models.py tests/integration/test_e2e_journey.py`
- `uv run ruff check src/codemesh/missions/control.py src/codemesh/missions/pipeline.py tests/missions/test_mission_control.py tests/gates/test_models.py tests/integration/test_e2e_journey.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/missions`
- 结果：通过

## 本轮推进：Gate B 改为架构批准停点，执行主线后移（2026-04-19）

### 本轮完成内容

- `MissionService` 状态机已改写为：
  - `Gate A approve -> architecting -> Gate B pending`
  - `Gate B approve -> planning/executing`
- `MissionControlService` 不再在 Gate A 后直接拆 task 和执行；Gate A 现在只负责产出并持久化：
  - `ArchitectureDocument`
  - `architecture_viewpoint_cards`
  - `Gate B` 审核 Markdown
- `GoalBrief` 已升格为正式 artifact，并且只会在 `Gate B approve` 后写出，再驱动 `TaskTree / TaskContract / Execution / QA`。
- 旧的 post-execution review 被压到 `Gate C / governance`，因此完成态不会再残留 `current_gate=gate_c`。

### 测试结果

- `uv run pytest -q tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py tests/missions/test_orchestrator.py`
- `uv run ruff check src/codemesh/missions tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py tests/missions/test_orchestrator.py`
- `UV_CACHE_DIR=/tmp/codemesh-uv-cache uv run mypy src/codemesh/missions`
- 结果：通过

## 本轮推进：MissionControl 暴露组织蓝图读面（2026-04-19）

### 本轮完成内容

- `MissionControlService` 新增 `get_organization_blueprint()`。
- missions 控制层现在不只暴露 mission 级动态工件，也正式暴露 Builder 当前冻结的组织蓝图。
- 这为后续“按层接线角色”提供了统一真相源，避免 API/CLI/TUI 各自复制一份角色树。

### 测试结果

- `uv run pytest -q tests/missions/test_mission_control.py`
- `uv run ruff check src/codemesh/missions tests/missions/test_mission_control.py`
- 结果：通过

## 本轮推进：ArchitectureDocument 接入 mission 主链（2026-04-19）

### 本轮完成内容

- `MissionArtifactRefs` 新增 `architecture_document_id`。
- Gate A 通过后，`MissionControlService` 会先生成并持久化 `ArchitectureDocument`，再继续进入 planning。
- `MissionControlService.get_architecture_document()` 已成为正式读面；对于旧 mission，如果流程已经走过 Gate A 但还没有持久化该工件，会按当前 `product_document + planning_modules` 做兼容性回填。
- 任务合同的 traceability 已开始记录 `architecture_document_ref`，为后续 T4 的严格追溯链打底。

### 测试结果

- `uv run pytest -q tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py`
- `uv run ruff check src/codemesh/missions tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py`
- 结果：通过

## 本轮推进：Gate A 改为围绕 ProductDocument 审批（2026-04-19）

### 本轮完成内容

- `MissionArtifactRefs` 新增 `product_document_id`，mission 读模型现在正式追踪 Gate A 的主工件。
- `create_mission()` 与 Gate A `REVISE` 重跑链路都会持久化 `product_document`，并把版本化 artifact id 纳入 mission 历史。
- `MissionControlService.get_product_document()` 已成为正式读面；对旧 mission 若没有该工件，会按现有 `brief/cards/memo` 做兼容性回填，避免直接断读。
- Gate A markdown 顶部现在先展示 `Product Document`，再展示 `Goal Brief` 与角色证据，审批对象不再是散装中间工件。
- Gate A 审批包 `GateAReviewPackage` 已补入 `product_document`，CLI/TUI/API 读取到的审批包结构已与新主工件对齐。

### 测试结果

- `uv run pytest -q tests/missions/test_mission_control.py tests/missions/test_persistence.py tests/gates/test_gate_service.py`
- 结果：通过

## 本轮推进：Gate C 审批包与 Markdown 读面对齐（2026-04-17）

### 本轮完成内容

- `MissionControlService.get_gate_markdown()` 已支持 `GateName.GATE_C`，并直接基于当前治理读模型动态渲染审批文档。
- `GateCReviewPackage` 的正式字段已经收口为 `goal_brief / brief / acceptance / governance / decision_log / failure_registry / proposals`，不再依赖临时 dict。
- Gate A / Gate B / Gate C 的 Markdown 阅读结构已经统一到同一套骨架，用户看页面时不需要再猜内部 artifact 名称。

### 测试结果

- `uv run pytest tests/gates/test_gate_service.py tests/missions/test_mission_control.py tests/api/test_app.py tests/api/test_cli.py tests/integration/test_e2e_journey.py`
- 结果：`137 passed`

### 阶段性判断

- Gate C 现在已经是正式读面的一部分，但它仍然是动态投影，不是独立持久化的 markdown artifact。

## 本轮推进：runtime-layout 真相源/派生源目录图（2026-03-29）

### 本轮完成内容

- 新增 `runtime_layout.py` 模型层：
  - `RuntimeLayoutReport` / `RuntimeLayoutEntry` / `RuntimeLayoutCategory`
  - 分类覆盖 `source_of_truth / evidence_log / derived_artifact / working_set / placeholder`
- `MissionControlService` 新增 `get_runtime_layout(mission_id)`：
  - 明确输出 `state.json` 是恢复真相源；
  - 明确 `operations.jsonl` 仅是观测证据日志；
  - 明确 `patch/workspace` 是执行现场和派生产物，不参与恢复真相判定。
- `missions.__init__` 已导出 runtime layout 公共模型，供 API/CLI/TUI 统一消费。

### 测试结果

- `uv run mypy src`
- `PYTHONPATH=src uv run pytest -q tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py tests/tui/test_presenter.py`
- 结果：通过

### 阶段性判断

- missions 控制面现在不仅能判断“健康不健康”，还能解释“哪个目录决定恢复、哪个目录只是证据”，目录协议语义更硬。

## 本轮推进：runtime-health 读面与目录一致性检查（2026-03-29）

### 本轮完成内容

- 新增 `runtime_health.py` 模型层：
  - `RuntimeHealthReport` / `RuntimeHealthCheck` / `RuntimeHealthSeverity` / `RuntimeHealthCheckStatus`
  - 统一 severity 聚合和默认排障建议（`primary_inspect_selector/suggested_queries`）。
- `MissionControlService` 新增 `get_runtime_health(mission_id)`：
  - `state_repository_configured/state_file_present`
  - `state_snapshot_consistency`
  - `artifact_reference_integrity`
  - `patch_artifact_integrity`
  - `workspace_lifecycle_integrity`
  - `operations_export_integrity`
  六类检查都收为结构化检查项，避免调用方自行拼判断逻辑。
- `MissionStateRepository` 新增路径 helper：
  - `mission_state_path()`、`mission_operations_path()`、`mission_patch_dir()`
  - 控制面不再散落字符串路径拼接。

### 测试结果

- `uv run mypy src`
- 结果：通过
- `PYTHONPATH=src uv run pytest -q tests/missions/test_mission_control.py tests/api/test_cli.py`
- 结果：通过

### 阶段性判断

- missions 控制面现在已经能直接回答“当前运行时目录是否一致、有哪些高风险漂移、下一步怎么排障”，这为后续目录协议继续物化提供了可执行安全网。

## 本轮推进：`abort_branch` 从任务动作升级到分支终止语义（2026-03-29）

### 本轮完成内容

- `MissionRecord` 新增 `task_interventions`，并引入 `TaskInterventionRecord` 结构化模型，干预历史正式进入 mission 持久化读面。
- `MissionControlService` 新增 `record_task_intervention(...)`：
  - 支持 `skip` 与 `abort_branch`；
  - `abort_branch` 会自动解析 `branch_task_id`，计算 `waived_task_ids / blocked_task_ids`，并写入 timeline 事件 `task:intervened`、`branch:aborted`。
- 新增分支终止后的 Gate B 重评估：
  - 基于 `qa_reports / branch_acceptance_reports / repository_qa_report` + 干预覆盖集合重算 `ready_for_gate_b`；
  - 条件满足时，mission 从 `executing` 自动推进到 `gate_b_pending`，并发出标准 `mission:all_passed` + `gate:pending` 事件。
- 干预后 `acceptance_summary` 会增量追加 `intervention summary` 注记，保持“历史不覆盖，只增量追加”的产品语义。

### 测试结果

- `PYTHONPATH=src uv run pytest -q tests/missions/test_mission_control.py`
- 结果：通过

### 阶段性判断

- missions 控制面现在已经具备“人类终止分支 -> 系统传播影响 -> 重新评估是否进入 Gate B”的最小闭环，不再是纯 task 级 cleanup 动作。

## 本轮推进：planning_template 偏好持久化与 Gate A 透传（2026-03-29）

### 本轮完成内容

- `MissionRecord` 新增 `planning_template` 字段，mission 创建阶段即可持久化模板偏好。
- `MissionControlService.create_mission(..., plan_template=...)` 现已支持模板输入并做合法化校验。
- Gate A 批准推进时，`_advance_after_gate_a()` 会把 `planning_template` 透传给 `workflow.plan_foundation(...)`，最终进入 `PlanningService.build_foundation_plan(plan_template=...)`。
- 这条链路保证“创建时指定的规划模板”不会在跨进程 `gate/resume` 时丢失。

### 测试结果

- `PYTHONPATH=src uv run pytest -q tests/missions/test_mission_control.py tests/missions/test_persistence.py`
- 结果：通过

### 阶段性判断

- missions 层已经具备“模板偏好可持续传递”的能力，不再只能依赖 planner 的自动关键词选择。

## 本轮推进：Gate B checklist 生成语义对外收口（2026-03-29）

### 本轮完成内容

- missions 相关文档已补齐 `MissionControlService` 当前对 `GateBReviewPackage.gate_b_checklist` 的真实生成语义。
- `requirement_coverage` 已明确来自 `mission_brief.acceptance_criteria`，并映射 `execution_reports / qa_reports / acceptance` 证据。
- `risk_assessment` 已明确会汇总 `execution_report.unresolved_risks` 与失败的 `repository_qa_report.checks`。
- `documentation_check` 已明确覆盖 `task_contract.docs` 与根文档 `SDK使用说明.md / 开发者API说明文档.md`，不再让外部调用方猜 Gate B 到底在审什么。

### 测试结果

- 本轮只同步 missions 对外文档口径；仓库当前全量回归基线已更新为 `ruff + mypy + pytest` 全通过，`316 passed`。

### 阶段性判断

- Gate B checklist 的生成逻辑现在不再只埋在 `missions.control` 内部，外部文档已经能准确说明这条验收链。

## 本轮推进：根文档检查切换到 README/TODO（2026-04-18）

### 本轮完成内容

- `MissionControlService` 生成 Gate B `documentation_check` 时，不再把已归档的 `SDK使用说明.md / 开发者API说明文档.md` 当成当前根文档。
- 根文档检查现统一收口到 `README.md` 与 `TODO.md`，与仓库现行“两份当前文档”规则保持一致。
- 回归测试已补上，明确断言 Gate B 文档清单包含 `README.md / TODO.md`，并排除旧根文档名。

### 测试结果

- `uv run pytest -q tests/missions/test_mission_control.py`

### 阶段性判断

- Gate B 的文档检查不再指向已归档材料，T0 文档体系收尾的运行时口径已经对齐。

## 本轮推进：MissionControl workspace 恢复动作闭环（2026-03-29）

### 本轮完成内容

- `MissionControlService` 新增 `recover_task_workspace(...)`，正式承接 workspace 恢复动作编排。
- 恢复编排使用 runtime 真实 `project_root`（通过 workflow 的只读 accessor 获取），避免恢复动作误落到错误工作目录。
- 恢复动作执行后会立即回写 lifecycle 事件并持久化 mission state，控制面读模型可实时反映恢复后状态。
- 为恢复路径新增辅助能力：
  - `_get_task_contract(...)`：恢复动作能拿到任务 `owned_paths` 边界
  - `get_task_workspace(..., include_finalized=True)`：恢复后可直接读取 finalized 场景，不再被默认异常短路
- 对应回归已覆盖 retry 成功/拒绝、cleanup 场景与 payload 读面一致性。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_mission_control.py -q`
- 结果：通过
- `.venv/bin/mypy src/codemesh/missions/control.py`
- 结果：通过

### 阶段性判断

- missions 层已经从“提示恢复建议”升级到“提供正式恢复动作入口”，产品侧恢复闭环成立。

## 本轮推进：workspace 恢复动作与控制面打通（2026-03-28）

### 本轮完成内容

- `MissionControlService._build_workspace_payload()` 顶层补齐 `recovery_state / manual_resolution_required / terminal`，控制面不再只透传 `recovery_action`。
- `_workspace_recommended_action()` 现在优先读取恢复语义字段：
  - `open` -> `open_workspace`
  - `retry` -> `retry_from_workspace`
  - `manual_resolution` -> `inspect_and_resolve`
  - `cleanup` -> `review_merge_result`
- `_workspace_recovery_hint()` 补了原因级提示：`target_branch_mismatch` 与 `project_root_drifted` 会明确引导到可重试路径，而不是统一提示“先人工排查”。
- 对应回归测试新增/更新于 `tests/missions/test_mission_control.py`，覆盖 payload 新字段与 `retry_from_workspace` 动作。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_mission_control.py -q`
- 结果：通过
- `.venv/bin/mypy src/codemesh/missions/control.py`
- 结果：通过

### 阶段性判断

- `missions` 层现在不只是展示 lifecycle 状态，而是已经具备“下一步恢复动作建议”的稳定读面，可以直接支撑 CLI/TUI 恢复操作编排。

## 本轮推进：branch verify 真实接主流程 + trace_id 贯穿任务轨迹（2026-03-28）

### 本轮完成内容

- `_finalize_ready_branches()` 现在会把 `codebase_root` 显式传入 QA branch verify，branch acceptance 不再停留在模块内“会执行，但 workflow 没喂对上下文”的半接入状态。
- workflow 任务链上的 `execution.task.run`、`qa.task.evaluate`、`execution.workspace.*`、`qa.branch.compose`、`qa.repository.evaluate` 现在都带稳定 `trace_id`，至少能按 `mission:task:<task_id>`、`mission:branch:<branch_id>`、`mission:repository:qa` 聚合。
- 分支验收记录现在在 operations 里明确暴露 `failed_checks`，后续 TUI/审计页不需要先翻完整 `BranchAcceptanceReport` 才知道失败落在哪条命令。
- workflow 集成测试新增了真实 branch verify 路径，明确验证“命令真的执行”“working_directory 真的是 `project_root`”“通过后才能 `ready_for_gate_b`”。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_mission_workflow.py -q`
- 结果：通过

### 阶段性判断

- `missions` 这一层现在对 branch acceptance 的定义已经变成真正的“组合验收”，而不是“等叶子都过了我就顺手标个 PASS”。

## 本轮推进：依赖批次接入 workflow + branch barrier 收硬（2026-03-28）

### 本轮完成内容

- `MissionWorkflowService` 已正式消费 `build_execution_batches()`，不再把 contracts 当作一条平铺串行链路执行。
- foundation 执行链路现在被明确拆成三段：
  - `prepare workspace` 串行
  - `worker phase` 仅在启用了隔离 workspace 且同批 `owned_paths` 不重叠时并发
  - `merge / cleanup / task QA / artifact attach / branch acceptance / repository QA` 串行提交
- branch 依赖不再只是文档承诺：workflow 会先把 branch 展开成叶子依赖用于粗粒度 batching，但真正放行仍以 branch acceptance 为准；branch 未 `COMPOSED_PASS` 时，下游任务会直接产出受控 `blocked` 报告，而不是偷偷越过 barrier。
- 对应回归已经补上两条最关键的新语义：
  - branch 失败会阻断 branch-dependent task，且不会调用 executor
  - 启用隔离 workspace 时，同批独立任务的 worker phase 确实会并发运行

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 53 source files`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 结果：`212 passed in 2.64s`

### 阶段性判断

- `missions` 这一层现在已经不只是“有一个纯调度函数”，而是把依赖批次、branch barrier、workspace 隔离和主流程提交语义真正收成了一条安全主干。
- 剩余缺口也更清楚了：不是再争论要不要并发，而是继续把并发 worktree 生命周期、冲突恢复和真正的 branch verify 合同做深。

## 本轮推进：任务依赖批次调度模型独立落地（2026-03-28）

### 本轮完成内容

- 新增 `scheduler.py`，把“按依赖拓扑分批、同批任务可并行、跨批任务必须等待”收成独立帮助模块，不再要求上层 workflow 自己从平铺拓扑序里反推批次。
- 新公共 API 为 `build_execution_batches(contracts)`，输入是 `TaskContract` 列表或元组，输出是稳定排序的批次结构 `((contract_a, contract_b), (contract_c,), ...)`。
- 调度层现在对三类坏输入给出机械失败：
  - 缺失依赖：`MissingTaskDependencyError`
  - 循环依赖：`CircularTaskDependencyError`
  - 重复 task id：`DuplicateTaskContractError`
- 排序策略显式固定为 `task_id` 稳定顺序，因此同一组 contracts 即使输入顺序被打乱，批次结构也不会轻易漂移。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_scheduler.py -q`
- 结果：`6 passed in 0.07s`
- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_scheduler.py tests/planning/test_planning_service.py -q`
- 结果：`15 passed in 0.07s`
- 覆盖点：
  - 独立任务同批
  - 链式依赖拆批
  - 菱形依赖分批
  - 缺失依赖失败
  - 循环依赖失败
  - 输入重排后批次顺序稳定

### 阶段性判断

- `missions` 现在已经具备一个可单测、可复用、无副作用的批次调度层。后续 workflow 要接真正并发，只需要消费这个批次输出，在每一批内部决定并发策略；不需要把拓扑推导、坏输入校验和执行器逻辑揉成一团。
- 剩余风险也很明确：这个模块当前只基于 `TaskContract.depends_on` 调度，不关心 branch 节点，也不处理“任务运行中途失败后的动态重排”。这不是缺陷，而是有意收窄职责，避免把简单问题重新做复杂。

## 本轮推进：operations 证据链 + retained / merge_blocked 生命周期收硬（2026-03-28）

### 本轮完成内容

- `MissionWorkflowService` 现在会把 execution、workspace、QA 的关键动作写入统一 `operations` 记录，和 timeline 并行存在。
- `MissionControlService` 已把 `operations` 暴露成公共读面，并接入持久化恢复、HTTP `/api/v1/missions/{mission_id}/operations`、CLI `mission inspect <mission_id> operations` 与交互 shell `inspect operations`。
- mission 侧消费的 workspace 生命周期不再停留在 `active / merged / cleaned`；主流程已经稳定表达 `active / retained / merged / merge_blocked / cleaned`，并保持 `workspace:lifecycle` 事件与 workspace 读面的语义一致。
- `list_task_workspaces()` 与 `get_task_workspace()` 现在都以生命周期对象为准，而不是继续让上层通过目录存在性自己猜状态。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_mission_workflow.py tests/missions/test_mission_control.py tests/observability/test_service.py -q`
- 结果：通过
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`201 passed in 2.52s`

### 阶段性判断

- `missions` 这一层现在已经同时能回答“系统做到哪了”和“系统为什么这样做”。这是后续 TUI 真正可排障的前提，不再只是漂亮的状态页。

## 本轮推进：timeline 事件上下文结构化 + workspace 生命周期入链（2026-03-28）

### 本轮完成内容

- `MissionEventStore` 现在会对所有 timeline 事件补齐 `_event_context`，至少稳定带出 `namespace / entity / verb / trace_id`，不再让调用方只拿到一坨无上下文 payload。
- `MissionControlService._record_event()` 进一步把 mission 级上下文补进同一结构：关键主流程事件现在会稳定带 `phase / current_gate / status / task_id / artifact_id`。
- Gate A 通过后的执行链路中，`task:execution_completed`、`task:qa_verdict`、`branch:composed_*`、`repository:qa_verdict` 事件都已经开始写入 artifact 证据与状态上下文。
- 当启用 workspace protocol 时，missions 层现在还会发出 `workspace:lifecycle` 事件，把 execution 的 `lifecycle_status / workspace_exists / mergeable / merge_block_reason / workspace_mode` 接进统一 timeline。

### 测试结果

- `.venv/bin/ruff check src/codemesh/missions tests/missions/test_events.py tests/missions/test_mission_control.py`
- 结果：`All checks passed!`
- `.venv/bin/mypy src/codemesh/missions`
- 结果：`Success: no issues found in 9 source files`
- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_events.py tests/missions/test_mission_control.py -q`
- 结果：`28 passed in 0.23s`

### 阶段性判断

- missions 模块的 timeline 现在更像真正的产品观测面了：同一条事件流里既有状态变化，也有证据定位点和 workspace 生命周期信息。
- 这一步补完后，后续 CLI/TUI/排障脚本都可以优先消费 timeline 的结构化上下文，而不是继续猜 payload 形状或回头翻源码。

## 本轮推进：workspace tombstone 进入 mission 统一读面（2026-03-28）

### 本轮完成内容

- `MissionControlService.list_task_workspaces()` 不再只枚举仍然存在的工作区目录；同一 mission 下的 cleaned tombstone 现在也会并入统一读面。
- 这意味着 `missions` 层第一次能稳定回答“这个 task 的 workspace 还活着吗、是否已经清理、为什么结束”，而不是把这类判断继续留给 CLI/TUI 去猜目录状态。
- shell/status 已经能消费这条读面，把 `workspace_tasks` 显示为 `task_id(lifecycle_status)`；但 `open-workspace` 只对可打开工作区可见，避免把 tombstone 误导成可交互目录。
- 对应补齐回归：mission 读面会同时返回 active workspace 与 cleaned tombstone，且顺序稳定。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_mission_control.py tests/api/test_shell.py -q`
- 结果：通过
- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_mission_control.py tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py -q`
- 结果：`73 passed in 1.34s`

### 阶段性判断

- `missions` 模块的 workspace 读面现在更接近真正产品对象了：活跃目录和历史 tombstone 被统一收进一个稳定接口，后续 TUI 可以直接消费，不需要继续碰 execution 私有文件名规则。

## 本轮推进：executor 协议失败受控化 + retained workspace 读面（2026-03-28）

### 本轮完成内容

- `MissionWorkflowService` / `MissionPipelineService` 现在会把 `ExecutionError` 翻译成受控 `blocked` 报告，而不是让坏 executor 直接中断 mission 主流程。
- 当隔离 workspace 因 `blocked / failed` 被保留时，missions 主流程会把保留原因写回 workspace lifecycle 记录，不再只留下一个目录让人猜。
- `MissionControlService.get_task_workspace()` 在目录已被 cleanup 但 tombstone 记录仍在时，会明确说明 workspace 已被清理，而不是统一报“目录不存在”。
- 对应回归已补上：坏 executor 不再炸 workflow/pipeline，retained workspace 有明确 metadata，cleaned workspace 的错误语义可判。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_mission_workflow.py tests/missions/test_mission_pipeline.py tests/missions/test_mission_control.py -q`
- 结果：通过
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`190 passed in 2.70s`

### 阶段性判断

- `missions` 模块现在已经开始稳定吸收 execution 的坏结果，而不是假设下游协议永远正确。
- 这一步补完后，主流程对“任务为什么停住、workspace 为什么还在/不在”的表达明显更像产品，而不只是内部实现细节。

## 本轮推进：workflow summary 直连事件流与仓库级 QA 读面（2026-03-28）

### 本轮完成内容

- `MissionControlService._advance_after_gate_a()` 现在直接从本轮 `workflow_summary` 的 artifact ids 反序列化 `execution_report / qa_report / branch_acceptance_report / repository_qa_report`，再生成 timeline 事件。
- 这修掉了一个很真实的时序 bug：之前事件层会在 `MissionRecord.artifact_refs` 更新前去读工件，导致 `task:execution_completed` 和 `repository:qa_verdict` 等事件在 Gate A approve 后丢失。
- `MissionArtifactRefs` 已正式纳入 `repository_qa_report_id`，Gate B review package 也会带上仓库级 QA 工件，mission 读面终于不需要靠 acceptance summary 去猜 repository verdict。
- workflow / pipeline 的成功任务清理策略也已经接进主流程：只有隔离工作区 + 成功 + `task_branch` 策略才自动清理，失败和阻断会保留 workspace 现场。
- `MissionControlService.get_task_workspace()` 现在会在工作区存在 `.codemesh-workspace.json` 时直接回传 `metadata`，因此 workspace 生命周期信息开始进入 mission 读面，而不再只是 execution 目录里的私有实现细节。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py -q`
- 结果：通过
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`178 passed in 2.14s`

### 阶段性判断

- `missions` 模块现在的主流程读写关系更干净了：workflow 产出什么，事件层就消费什么，不再绕回旧快照造成时序漂移。

## 本轮补强：workflow/control 测试命名与断言收口（2026-03-28）

### 本轮完成内容

- 收整 `tests/missions/test_mission_workflow.py` 里的重复测试名和过长断言，把多模块规划与 workspace merge 行为拆成更清晰的单元。
- 保留原有 mission 语义不变，只把“重复定义同名测试”这种纯工程噪音清掉，避免后续回归结果被测试文件质量拖累。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_mission_control.py tests/missions/test_mission_workflow.py -q`
- 结果：通过
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`170 passed in 3.61s`

### 阶段性判断

- `missions` 模块这轮没有改主流程语义，但把关键回归测试重新收到了可长期维护的状态。

## 本轮补强：Gate A revise 的规划继承链路验收（2026-03-28）

### 本轮完成内容

- 新增回归测试，明确验证 `Gate A revise -> 重算 decision bundle -> 再 approve Gate A` 后，后续 foundation planning 必须继承最新 revise 产出的 `option_memo.modules`。
- 这条测试故意不只看“memo 变了没有”，而是继续追到 `planning_modules` 和最终生成的 `task_contract.module`，确保人类 revise 真的影响后续架构/任务规划，而不是只改了一份审阅材料。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_mission_control.py -q`
- 结果：`18 passed in 0.31s`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`167 passed in 3.20s`

### 阶段性判断

- `missions` 模块现在对“人类 revise 参与并影响决议/架构生成”这条产品承诺，有了更硬的回归保护。

## 本轮推进：workspace 读面进入 MissionControl（2026-03-28）

### 本轮完成内容

- `MissionControlService` 现在正式承担 workspace 读面：`workspace_protocol_enabled()`、`list_task_workspaces()`、`get_task_workspace()`。
- 这让 CLI/TUI 可以通过 missions 模块的公共 API 打开任务工作区，而不是越界去猜 execution 目录结构。
- 同步把模块 README 和项目级文档更新为同一口径：workspace 属于 `state_root` 管理的任务执行资产，不属于目标工程公共 API 的一部分。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/api/test_shell.py tests/missions/test_mission_control.py -q`
- 结果：`26 passed in 0.54s`

### 阶段性判断

- `missions` 模块现在不仅输出 mission 快照和工件，还开始稳定输出“任务工作区在哪里”这类产品级只读信息。
- 这一步让后续 TUI 的 `open-workspace`、任务导航和人工核查都能建立在同一份读模型上。

## 本轮推进：Gate A revise 增量迭代 + repository QA 接 Gate B（2026-03-28）

### 本轮完成内容

- `MissionControlService` 的 Gate A `REVISE` 现在是增量重跑闭环：会累积历史 revise comments，重算 `mission_brief / viewpoint_cards / option_memo`，并重新打开 Gate A。
- 每轮重跑的决策工件改为版本化 id（`:rev:<n>`），最新版本写入 `artifact_refs`，历史版本继续保留在 `artifact_ids`，不覆盖。
- `MissionWorkflowService` 新增 scoped repository QA：基于当前 contracts 的路径集合做仓库级检查，写出 `repository_qa_report`，并将结果纳入 `ready_for_gate_b`。
- `MissionPipelineService.run_demo()` 同步接入 repository QA 语义，保持和 workflow 一致。
- 新增事件：`decision:reconverged`、`repository:qa_verdict`，让 timeline 能直接看见“重跑发生了什么”和“仓库级 QA 判定”。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/missions/test_mission_workflow.py tests/missions/test_mission_pipeline.py tests/missions/test_mission_control.py -q`
- 结果：`34 passed in 0.34s`

### 阶段性判断

- Gate A revise 现在不再是“记录意见”，而是“增量输入 -> 重跑决议 -> 生成新结论”的真实闭环。
- Gate B 准入从“只看 task QA”升级为“task QA + branch acceptance + scoped repository QA”三层组合。

## 本轮推进：demo pipeline 回到主流程语义（2026-03-28）

### 本轮完成内容

- `MissionPipelineService.run_demo()` 现在会消费 `TaskContract.merge_policy`，不再走一条和 workflow 脱节的旧路径。
- 执行失败时，demo pipeline 会把 mission 留在 `executing`；成功但带 unresolved risks 时，则会停在 `gate_c`，而不是直接 completed。
- `build_runtime()` 传入的默认执行器现在也会真正影响 demo pipeline，不再只有 control 流程能吃到外部执行器。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/missions/test_mission_pipeline.py tests/app/test_bootstrap.py -q`
- 结果：`6 passed in 0.12s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`142 passed in 1.54s`

### 阶段性判断

- `missions` 模块现在不再维护两套偷偷分叉的“完成条件”，demo 路径和正式主流程终于重新对齐。

## 本轮推进：mission 把治理失败和执行证据绑回一起（2026-03-28）

### 本轮完成内容

- `MissionControlService._advance_after_gate_b()` 现在会在构建 `failure_registry` 时补上 `artifact_refs`，把每条治理失败回指到对应的 `execution_report / qa_report`。
- Gate C review package 里的 failure registry 因此不再只是摘要数组，而是可跳回工件证据的读模型。
- 补齐 mission control 回归，保证这条追溯链在 Gate C 入口仍然成立。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/governance/test_governance_service.py tests/missions/test_mission_control.py -q`
- 结果：`23 passed in 0.20s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`142 passed in 1.54s`

### 阶段性判断

- `missions` 模块现在不只是拼 governance summary，也开始负责把治理摘要和底层执行证据连起来。

## 本轮推进：workflow 收住 merge 冲突语义（2026-03-28）

### 本轮完成内容

- `MissionWorkflowService` 现在会在 workspace merge 之后再做最终 QA 判定，避免“QA 先通过、merge 后失败”的状态倒挂。
- 默认 `conflict_policy=escalate` 时，merge 冲突会产出 `blocked + escalate` 的 `execution_report`，对应 `qa_report` 也会 blocked。
- 显式 `conflict_policy=abort` 时，workflow 会产出 `failed + abort` 的执行结果。
- mission 在这两类冲突下都会留在 `executing`，`ready_for_gate_b=False`，不会再因为未处理异常把整条主流程打断。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/execution/test_workspace.py tests/missions/test_mission_workflow.py -q`
- 结果：`14 passed in 0.28s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`142 passed in 1.54s`

### 阶段性判断

- `missions` 模块现在已经把 merge 冲突从“执行层异常”翻译成“主流程可理解的受控状态”。
- 这一步收稳后，后续再接真正的 task branch / worktree，主流程语义就不会再漂。

## 本轮推进：workflow 开始消费 `merge_policy`（2026-03-28）

### 本轮完成内容

- `MissionWorkflowService.execute_foundation()` 现在会按 `TaskContract.merge_policy.requires_isolated_workspace` 决定是否真的物化 task workspace。
- 只有进入隔离工作区的任务才会生成 patch 元数据；关闭隔离时，workflow 会直接把 `project_root` 传给执行器。
- 补齐“关闭隔离回退 project_root”的 workflow 测试，避免后续重构把这层行为再打回纯字段。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/missions/test_mission_workflow.py -q`
- 结果：`9 passed in 0.11s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`136 passed in 10.36s`

### 阶段性判断

- `missions` 模块现在不只是转 phase 和搬 artifact，也开始真正把执行围栏翻译成运行行为。

## 本轮推进：mission 级模块偏好持久化（2026-03-28）

### 本轮完成内容

- `MissionRecord` 新增 `planning_modules`，显式模块偏好不再只是创建时的一次性参数。
- `MissionControlService.create_mission()` 现在会记录 `module/modules` 偏好；`decide_gate()` 在 Gate A 后会优先消费这份已持久化的规划输入。
- `create/start` 与后续跨进程 `gate/resume` 终于消费同一份模块计划，不再依赖调用方手动重复传参。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/missions/test_mission_control.py tests/missions/test_persistence.py -q`
- 结果：`19 passed in 0.28s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`133 passed in 11.87s`

### 阶段性判断

- `missions` 模块现在不只是管理 phase 和 artifact refs，也开始管理“任务规划输入的持续性”。
- 这一步收稳后，多模块 planner 才真正从“本进程内的一次调用结果”变成“mission 生命周期内可恢复的真实计划”。

## 本轮 P0-2 收口：统一 Gate 审批包（2026-03-28）

### 本轮完成内容

- `MissionControlService` 新增 `get_gate_packet()`，把 Gate A/B/C 审批输入收口成统一 `GatePacket`。
- 审批包现在统一带 `review_package`、`artifact_refs`、`decision_history` 和 `allowed_actions`，不再让调用端自己拼 mission 读面。
- 同步 `missions` 模块 README，明确 `/gates/{gate_name}` 与 CLI `gate-package` 的后端来源就在 `MissionControlService`。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/missions/test_mission_control.py -q`，结果 `15 passed in 0.19s`。
- `PYTHONPATH=src python3 -m pytest -q`，结果 `101 passed in 0.46s`。

### 阶段性判断

- `missions` 模块已经不只是暴露 mission snapshot 和 timeline，还直接承担统一审批包的读模型聚合职责。

## 本轮治理与 Gate C 收口（2026-03-28）

### 本轮完成内容

- 在 `MissionControlService` 中接入 governance proposal 判定：Gate B 后存在 proposal 时停在 `gate_c`，决策 proposal 后再完成 mission。
- 新增 governance 读接口与 `decide_proposal()` 控制面，并同步到 missions 模块文档。

### 测试结果

- `PYTHONPATH=src python3 -m pytest -q`
- 结果：`82 passed in 0.34s`

## 本轮文档同步（2026-03-28）

### 本轮完成内容

- 同步 `missions` 模块 README 与项目级说明文档，补齐 `MissionRecord`、`MissionEvent`、`MissionEventStore` 对 snapshot / timeline / SSE 接口的支撑关系。
- 记录 `MissionControlService.get_timeline()` 的对外读面职责，以及 `MissionEventStore` 按 mission 递增 `event_id` 的约束。
- 明确 snapshot fallback 不是 missions 模块额外发明的新状态，而是 API 层基于 `MissionRecord + MissionEvent` 做的恢复协议。
- 本轮只改文档，不修改 `missions` 模块代码。

### 实现说明

- 文档依据来自 `src/codemesh/missions/control.py` 的 `get_mission()/get_timeline()` 读接口、`src/codemesh/missions/events.py` 的事件存储实现，以及 `src/codemesh/missions/models.py` 的 `MissionRecord` 结构。
- 说明重点放在真实数据结构上：snapshot 背后是 `MissionRecord`，timeline 背后是 `MissionEvent` 序列，而不是客户端自己拼状态。

### 测试结果

- 测试命令：`PYTHONPATH=src python3 -m pytest -q`
- 说明：当前主流程已验证通过，结果 `82 passed in 0.34s`。

### 阶段性判断

- `missions` 模块文档现在已经把读模型、事件时间线和 API 恢复协议之间的边界讲清楚了。

## 本轮完成内容（2026-03-29）

- 为 `MissionArtifactRefs` 增加 `gate_a_markdown_id / gate_b_markdown_id`，把人类可读中间态文档纳入 mission read model。
- `create_mission()` 现在会生成 Gate A Markdown 审阅文档，内容覆盖需求摘要、多角色脑暴、证据、风险与决策结论。
- Gate A `REVISE` 重跑时会同时生成版本化 Markdown 工件，历史文档不覆盖，最新文档前移到新的 ref。
- Gate A `APPROVE` 执行完成后会生成 Gate B Markdown 审阅文档，汇总 task tree、执行结果、QA、branch acceptance、repository QA 与最终结论。
- 新增 `MissionControlService.get_brainstorm_markdown()` / `get_gate_markdown()` 读面，供后续 API/TUI 直接展示 Markdown。
- 补充 missions 测试，覆盖 Gate A / Gate B Markdown 生成、revise 历史保留，以及跨进程持久化恢复。

## 实现说明

- Markdown 继续走现有 artifact store，不另起第二套存储；这样历史版本保留、持久化恢复和 artifact_ids 追踪都天然复用已有机制。
- 这轮没有改旧的 JSON 审批包结构，只是新增 Markdown 引用和读接口，保证下游还没接 Markdown 的调用方不会被打坏。
- Gate A Markdown 重点回答“为什么这么想、各角色分别怎么想、最后为什么这样收敛”；Gate B Markdown 重点回答“做了什么、测了什么、还有什么风险”。

## 测试结果

- `uv run pytest tests/missions/test_mission_control.py -q`
- `uv run pytest tests/missions/test_persistence.py -q`
- 结果：相关 missions 测试全部通过。

## 阶段性判断

- `missions` 模块现在不再只给机器读 JSON，也开始正式给 human in loop 提供可直接审阅的主文档。
- Gate A revise 的“增量保留、最新前移”已经在 Markdown 工件层成立，后续 API/TUI 只需要把这层读面接出来即可。

## 本轮完成内容

- 建立模块目录骨架。
- 创建 `Mission` / `MissionSnapshot` / `MissionPhase` / `MissionStatus`。
- 增加 `MissionArtifactRefs` / `MissionRecord`，把 mission 级 read model 结构固定下来。
- 创建 `MissionService`，提供基础阶段迁移和 Gate 决策应用。
- 创建 `MissionWorkflowService`、`MissionPipelineService`、`MissionOrchestrator`，把主流程接成可运行链条。
- 创建 `MissionControlService`，提供 `create_and_run`、`create_mission`、`decide_gate`、`list_missions`、`get_mission` 与 mission 级工件查询能力。
- 扩展 `MissionControlService` 的工件读取面，补齐 `artifact_refs`、`task_tree`、`task_contracts`、`execution_reports`、`qa_reports`、`branch_acceptance_reports` 查询。
- 补充模块 `README.md`、`PROCESS.md` 与 pytest 测试。

## 实现说明

- 用不可变 Mission 模型表达状态。
- 所有阶段变化都通过 `MissionService` 返回新对象，不直接在外部修改 Mission。
- 先覆盖最重要的主干迁移：创建、开 Gate、应用 Gate A/B 决策、生成 snapshot。
- 在 missions 层编排 decision -> planning -> execution -> qa -> governance 的最小 demo flow。
- 通过 `MissionControlService` 复用现有 `ArtifactStore`、`DecisionService`、`PlanningService`、`MissionWorkflowService` 和 `GovernanceService`，把最小主流程产出注册成 API 可消费的内存 read model，而不引入额外持久化。
- 任务与报告工件查询直接从 `ArtifactStore` 读取并做模型校验，避免 API 层自己猜测 artifact 结构。
- `create_mission()` 现在停在 `Gate A pending`，`decide_gate()` 再推进后续 planning/execution/governance，避免所有入口都被强行折叠成一次性自动执行。
- `MissionWorkflowService` 现在会在所有子任务 QA 通过后生成 `branch_acceptance_report`，并把 `ready_for_gate_b` 绑定到分支级组合验收。

## 测试结果

- `PYTHONPATH=src python3 -m pytest tests/missions -q` 通过，结果 `18 passed`。

## 阶段性判断

- 当前已经超过“纯骨架”阶段，具备最小可运行主干。
- 当前模块已具备最小 end-to-end orchestration 能力。
- 当前模块也具备了最小 mission registry/query 能力，可以作为 API 层的稳定后端接口。
- 当前 mission read model 已经不只暴露 mission snapshot，还能暴露规划与执行阶段的关键审计工件。
- 当前主流程已经从“只有自动跑到底”进化成“可停在 Gate A，再由 gate 决策继续推进”的最小 human-in-the-loop 骨架。
- 当前已经具备 branch acceptance 执行闭环；workflow 现在会把 `codebase_root` 传给 QA，分支级 `acceptance_checks` 不再是声明式通过，而是真实 verify 命令执行。

## 2026-04-20

- 收口 `T9-D` 的 Gate 工件 hygiene：
  - Gate A / Gate B summary 改成当前真实审批对象：`strategic anchor / product document / decision evidence` 与 `architecture document / execution mapping / goal brief preview / role evidence`。
  - `Goal Brief` 渲染里的空字段改成阶段感知文案，例如：
    - `No approved product modules are available yet.`
    - `Product execution mapping ref: not generated yet`
  - `Gate B` 风险汇总现在会做文本级去重，并且不再把 `implementation_constraints` 误当成 `Main Risks`。
  - `Goal Brief` 的 `risk_boundaries` 不再混入 `package_by_business` 这类实现约束或 boundary rule 原文，改成真正的风险/边界集合。
- 补充测试：
  - `tests/missions/test_mission_control.py` 新增 Gate A 占位文案、Gate B 风险去重、约束项不污染风险边界的回归覆盖。
- 本轮验证：
  - `uv run pytest tests/planning/test_planning_service.py tests/architecture/test_service.py tests/missions/test_mission_control.py tests/api/test_app.py tests/api/test_cli.py tests/api/test_app_missions.py tests/api/test_shell.py tests/missions/test_mission_workflow.py -q`
  - `uv run ruff check src/codemesh/planning/selectors.py src/codemesh/planning/service.py src/codemesh/architecture/service.py src/codemesh/missions/control.py tests/planning/test_planning_service.py tests/missions/test_mission_control.py`
  - 结果：通过

## 2026-04-21

- 收口 Gate review markdown 的人读/审计双视图：
  - `MissionArtifactRefs` 现在显式保存 `gate_a_markdown_audit_id` 与 `gate_b_markdown_audit_id`。
  - `MissionControlService.get_gate_markdown()` 默认返回人读版；新增 `get_gate_markdown_audit()` 返回包含角色 prompt 与阶段占位信息的审计版。
  - Gate A 人读版不再泄漏 `Role System Prompt`，且不再暴露 `not generated yet` 一类阶段占位语；审计版保留完整证据。
  - Gate B 人读版也不再默认回显 architecture role system prompt，但审计版继续保留。
- 修正 `requested_modules` override 的工件污染：
  - 覆盖现在只改 `option_memo.modules` 与 `product_document.recommended_modules`。
  - 不再向 `mission_brief.constraints`、`product_document.constraints`、`decision_rationale`、`option_memo.rationale` 追加 override 说明。
- 本轮验证：
  - `UV_CACHE_DIR=/tmp/codemesh-uv-cache uv run pytest tests/missions/test_mission_control.py`
  - 结果：`63 passed`
