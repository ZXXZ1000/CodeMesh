# planning

职责：承载任务树、任务拆解、任务合同与分支级验收规划，把已批准的方向转成可执行的任务编排。

输入：
- 已批准的 `product_document`
- 已批准后的最小 `architecture_document` 生成输入
- 模块边界约束
- 代码/文件所有权规则

输出：
- `ArchitectureDocument`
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
- `DeterministicPlanTemplateSelector`
- `SharedModulePolicy`
- `TaskContract`
- `TaskNode`
- `TaskNodeType`
- `TaskTree`
- `Traceability`

当前已落地：
- 最小 `ArchitectureDocument` 模型与生成逻辑
- 强类型任务树模型
- 强类型任务合同模型
- `TaskContract.plan_template / template_reason` 可追溯字段
- merge policy 与 model tier
- branch acceptance 校验
- task tree 建树与拓扑排序
- foundation plan 的单模块 / 多模块生成
- 每模块 `bootstrap -> verify -> branch acceptance` 的固定首批切片
- foundation planner 已支持按模块列表生成多模块任务树与多份 TaskContract
- `TaskContract.traceability` 已可回链到 `architecture_document_ref`
- `TaskContract.traceability` 现在也会显式记录 `product_document_ref`
- `ArchitectureDocument` 现在显式区分：
  - `approved_product_modules`：产品层批准的模块词表
  - `recommended_modules`：执行/计划层使用的模块词表
- 显式 `module=` 仍保留单模块保守路径，默认则按 `option_memo.modules` 展开首批切片
- foundation planner 已支持混合模板：`library_package`（保守默认）、`backend_crud`、`cli_tool`
- planner 选择器已抽象为 `PlanTemplateSelector` 协议，当前默认实现是 `DeterministicPlanTemplateSelector`（规则法），可后续替换为 LLM selector
- 多模块 foundation plan 现在会从已批准的 `ArchitectureDocument` 派生 sibling `forbidden_paths`
- `verify` 类任务现在把模块文档路径纳入 `owned_paths`，让 docs 义务与执行围栏一致

校验语义：
- 构造期字段/结构错误通过 Pydantic `ValidationError` 暴露
- 任务图、依赖拓扑、重复 task_id 等业务错误通过 `PlanningError` 在 service 层暴露
