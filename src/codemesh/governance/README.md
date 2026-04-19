# governance

职责：承载 decision log、failure registry 与规则/技能提案，负责从运行经验中提炼可升级的治理工件。

输入：
- 决策记录
- 失败记录
- 运行异常模式

输出：
- `skill_proposal`
- `rule_proposal`
- 治理摘要

公共 API：
- `DecisionLogEntry`
- `FailureRecord`
- `GovernanceProposal`
- `GovernanceSummary`
- `ProposalStatus`
- `ProposalType`
- `GovernanceService`
- `GovernanceError`

当前已落地：
- decision log 记录
- failure record 记录
- 从 unresolved risks 生成治理提案摘要
- proposal 决策状态（pending / approved / rejected）
- failure record 到 `execution_report / qa_report` 的 `artifact_refs` 追溯链
- mission 执行期的 automatic send-back 现在也会被翻译成标准 failure record，供高层统一读取
- proposal id 采用基于 `failure refs + unresolved risks` 推导的稳定内容 ID

校验语义：
- 空 summary 等业务输入错误通过 `GovernanceError` 暴露
- proposal 只允许 `approve / reject`，不允许 `revise`
- failure registry 现在不只存一句摘要；调用方可以顺着 `artifact_refs` 回到真正的执行与 QA 证据
- proposal id 应被调用方视为不透明标识，而不是递增编号
