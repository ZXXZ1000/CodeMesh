# decision

职责：承载 `Product Strategist / JTBD Analyst / UX-Flow Designer / Business-Risk Analyst / Product Integrator` 的产品收敛编排接口，负责把原始任务描述收敛成可被后续 architecture / planning 消费的结构化产品产物。

输入：
- `raw_request`
- `coding_profile`
- `mission_brief`
- viewpoint 证据与风险卡片

输出：
- `mission_brief`
- `goal_brief`
- `product_document`
- viewpoint cards
- `option_memo`
- `decision_bundle`
- role-level system prompt templates

公共 API：
- `MissionBrief`
- `ProductDocument`
- `UserStory`
- `ViewpointCard`
- `ViewpointRole`
- `PromptContract`
- `PromptContractRole`
- `OptionMemo`
- `DecisionBundle`
- `DecisionService`
- `DecisionError`

边界：
- 这个模块只负责决策产物生成，不做真实外部调研、不做任务树拆分、不做执行与 QA。
- 构造期数据错误交给 Pydantic `ValidationError`，业务收敛错误由 `DecisionError` 表达。
- 其他模块只能通过 `codemesh.decision.__init__` 暴露的公共 API 访问本模块。

当前已落地：
- `raw_request -> mission_brief`
- `mission_brief -> viewpoint_cards`
- `cards -> option_memo`
- `build_bundle()` 一键收敛
- `ProductDocument` 现在不只是 scope 摘要，还会带：
  - `product_narrative`
  - `user_stories`
  让 Gate A 审批对象更像正式产品 brief，而不是 feature checklist
- 五角色 prompt contract：
  - `product_strategist / jtbd_analyst / ux_flow_designer / business_risk_analyst / product_integrator`
  - 字段固定为 `role / objective / allowed_inputs / forbidden_behaviors / required_output_schema / system_prompt_template / negative_example`
- `DecisionService.get_prompt_contracts()` 返回全部 contract
- `DecisionService.get_prompt_contract(role)` 返回单角色 contract，支持 enum 或字符串角色名
- `DecisionService.get_system_prompt(role)` 直接返回可给模型使用的角色 system prompt
- `GoalBrief` 现在除了 `goal / in_scope / acceptance_criteria / risk_boundaries` 之外，还会显式携带：
  - `approved_product_modules`
  - `execution_modules`
  - `module_traceability`
  - `product_execution_mapping_ref`
  让执行锚点不再只靠自然语言摘要，而是回链到 Gate B 的正式 traceability 工件
- 旧角色名 `strategist / scout / explorer / critic / decider` 仅作为兼容别名保留，不再是当前主语义
- `ViewpointCard` 已升级为“完整方案级”输出，不再只有一句摘要：
  - 保留兼容字段：`summary / recommendation / evidence / risks`
  - 新增人类可读字段：`position / proposal / implementation_path / critical_analysis / convergence_advice / response_markdown`
  - `collect_viewpoints()` 现在默认产出完整立场、实现路径、风险批判与收束建议

最小决定链：
1. `build_mission_brief(raw_request, coding_profile=None, revision_comments=())`
2. `collect_viewpoints(mission_brief, revision_comments=())`
3. `decide(mission_brief, cards, revision_comments=())`
4. `build_bundle(raw_request, coding_profile=None, revision_comments=())`

REVISE 语义：
- `revision_comments` 是增量历史，不会覆盖原始需求。
- 决策输入里会把最新 revise 置为最高优先级，同时保留历史 revise 作为背景约束。
- 这保证了 Gate A 多轮 revise 是“持续迭代重跑”而不是“每轮重置重写”。

校验语义：
- 空 request、关键视角缺失等业务错误通过 `DecisionError` 暴露
- prompt contract 属于静态协议层，不接真实 LLM，不改 `build_bundle()` 的现有收敛行为
- 运行时主线默认会把 `DecisionService` 装配到真实 AI 路径；直接 `DecisionService()` 仍保留规则模式，供测试和显式开发使用
