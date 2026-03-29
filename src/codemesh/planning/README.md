# planning

职责：承载任务树、任务拆解、任务合同与分支级验收规划，把已批准的方向转成可执行的任务编排。

输入：
- 已批准的 `option_memo`
- 模块边界约束
- 代码/文件所有权规则

输出：
- `TaskTree`
- `TaskContract`
- `BranchAcceptance`

公共 API：
- `BranchAcceptance`
- `ExecutionProtocol`
- `FilesystemScope`
- `ImportPolicy`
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
- 强类型任务树模型
- 强类型任务合同模型
- `TaskContract.plan_template / template_reason` 可追溯字段
- merge policy 与 model tier
- branch acceptance 校验
- task tree 建树与拓扑排序
- foundation plan 的单模块 / 多模块生成
- 每模块 `bootstrap -> verify -> branch acceptance` 的固定首批切片
- foundation planner 已支持按模块列表生成多模块任务树与多份 TaskContract
- 显式 `module=` 仍保留单模块保守路径，默认则按 `option_memo.modules` 展开首批切片
- foundation planner 已支持混合模板：`library_package`（保守默认）、`backend_crud`、`cli_tool`
- planner 选择器已抽象为 `PlanTemplateSelector` 协议，当前默认实现是 `DeterministicPlanTemplateSelector`（规则法），可后续替换为 LLM selector

校验语义：
- 构造期字段/结构错误通过 Pydantic `ValidationError` 暴露
- 任务图、依赖拓扑、重复 task_id 等业务错误通过 `PlanningError` 在 service 层暴露
