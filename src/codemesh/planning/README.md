# planning

职责：承载任务树、任务拆解、任务合同与分支级验收规划，把已批准的方向转成可执行的任务编排。

输入：
- 已批准的 `product_document`
- 已批准后的最小 `architecture_document` 生成输入
- 模块边界约束
- 代码/文件所有权规则

输出：
- `ArchitectureDocument`
- `ProductExecutionMapping`
- `TaskTree`
- `TaskContract`
- `BranchAcceptance`

公共 API：
- `ArchitectureDocument`
- `ArchitectureFlowStep`
- `ArchitectureModule`
- `BranchAcceptance`
- `BoundaryRule`
- `ExecutionProtocol`
- `FilesystemScope`
- `ImportPolicy`
- `InterfaceContract`
- `MergeConflictPolicy`
- `MergePolicy`
- `MergeStrategy`
- `ModelTier`
- `PlanTemplate`
- `PlanTemplateSelection`
- `PlanTemplateSelector`
- `PlanningError`
- `PlanningService`
- `ProductExecutionMapping`
- `ProductExecutionMappingEntry`
- `ProductExecutionMappingStatus`
- `DeterministicPlanTemplateSelector`
- `RollbackPlan`
- `SharedModulePolicy`
- `TaskContract`
- `TaskPhase`
- `TaskNode`
- `TaskNodeType`
- `TaskTree`
- `TerminationContract`
- `TerminationKind`
- `TerminationSignal`
- `TerminationObservation`
- `Traceability`

当前已落地：
- 最小 `ArchitectureDocument` 模型与生成逻辑
- 强类型任务树模型
- 强类型任务合同模型
- `TaskContract.plan_template / template_reason` 可追溯字段
- `TaskContract.phase / rollback_plan` 正式表达叶子阶段与回退方案
- merge policy 与 model tier
- branch acceptance 校验
- task tree 建树与拓扑排序
- foundation plan 的单模块 / 多模块生成
- 每模块默认三叶闭环：
  - `implement approved slice`
  - `verify contract evidence`
  - `document delivery evidence`
- foundation planner 已支持按模块列表生成多模块任务树与多份 TaskContract
- `TaskContract.traceability` 已可回链到 `architecture_document_ref`
- `TaskContract.traceability` 现在也会显式记录 `product_document_ref`
- `TaskContract.traceability` 现在还会显式记录：
  - `product_execution_mapping_ref`
  - `product_scope_refs`
  让每个原子任务都知道自己对应的是哪个批准产品 scope，而不是只知道执行模块名
- `ArchitectureDocument` 现在显式区分：
  - `approved_product_modules`：产品层批准的模块词表
  - `recommended_modules`：执行/计划层使用的模块词表
- `ArchitectureDocument` 现在还可选挂上 `termination_contract`，把 `completed / review_completed`、canonical fields、polling fallback policy 与 source/evidence refs 收成一个 shared contract
- `ArchitectureModule.product_scope_refs` 现在会对“同名且直接可追溯”的模块写入显式产品 scope 引用
- `ProductExecutionMapping` 现在作为正式工件把：
  - `approved_product_modules`
  - `execution_modules`
  - `entries[]`
  - `uncovered_product_modules`
  收口成 Gate B 可审的 traceability 证据，而不是让 missions 层重复推断
- 显式 `module=` 仍保留单模块保守路径，默认则按 `option_memo.modules` 展开首批切片
- foundation planner 已支持混合模板：`library_package`（保守默认）、`backend_crud`、`cli_tool`、`contract_freeze`
- `cli_tool` 现在面向“空目录直接交付一个可运行 CLI 产品”：
  - 任务合同会把模块源码、测试、模块 docs、根 `README.md`、`USAGE.md`、`examples/`、`pyproject.toml`、`src/codemesh/__init__.py` 一起纳入产品 bundle
  - branch acceptance 会校验这些根级交付物，而不再只看模块子目录
- 选择器现在会把“共享定义 / 语义冻结 / 边界规则 / reviewer rule”这类需求识别成 `contract_freeze`，不再把它们压成通用 package slice 或 backend CRUD
- `contract_freeze` 合同会把任务编成：
  - freeze contract anchor
  - propagate contract through local surfaces
  - verify contract evidence
- planning 现在还会参考已批准 `architecture_document` 的 decomposition 信号自动纠偏模板；如果 Gate B 明确要求 contract-freeze，L4 不会再继续掉回通用模板
- module branch acceptance 不再只有 import smoke；现在会附带 module artifact probe，`contract_freeze` 任务还会追加 contract-language probe
- 当 `contract_freeze` 任务跨多个模块时，planner 会补一条 `cross-module contract alignment branch`
- planner 选择器已抽象为 `PlanTemplateSelector` 协议，当前默认实现是 `DeterministicPlanTemplateSelector`（规则法），可后续替换为 LLM selector
- 多模块 foundation plan 现在会从已批准的 `ArchitectureDocument` 派生 sibling `forbidden_paths`
- 非 verify 的实现类任务现在把模块测试目录一起纳入 `owned_paths`，让 `implement_test_document` 周期和真实 writable scope 对齐
- `verify` 类任务现在把模块文档路径纳入 `owned_paths`，让 docs 义务与执行围栏一致
- `TaskContextContract.approved_artifact_refs` 现在会把 `product_execution_mapping_ref` 一并收进最小上下文合同
- 当 `termination_contract` 存在时：
  - leaf acceptance 会改成模块局部责任，而不是复制 mission-level acceptance
  - task tree 会补一个显式 `cross-entry termination consistency branch`
  - `Traceability` 会继续透传 `termination_contract_ref`

校验语义：
- 构造期字段/结构错误通过 Pydantic `ValidationError` 暴露
- 任务图、依赖拓扑、重复 task_id 等业务错误通过 `PlanningError` 在 service 层暴露
