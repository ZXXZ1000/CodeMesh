# decision

职责：承载 Strategist、Scout、Explorer、Critic、Decider 的决策编排接口，负责把原始任务描述收敛成可被后续 planning 消费的结构化决策产物。

输入：
- `raw_request`
- `coding_profile`
- `mission_brief`
- viewpoint 证据与风险卡片

输出：
- `mission_brief`
- viewpoint cards
- `option_memo`
- `decision_bundle`

公共 API：
- `MissionBrief`
- `ViewpointCard`
- `ViewpointRole`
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
