# gates

职责：承载 Gate A / Gate B / Gate C 的审批模型、审批包聚合与决策写入口。

输入：
- 审批包
- 人类决策
- 可选的修订意见

输出：
- Gate decision artifact
- Gate 状态迁移

公共 API：
- `GatePacket`
- `GateAReviewPackage`
- `GateBReviewPackage`
- `GateCReviewPackage`
- `GateDecision`
- `GateSnapshot`
- `GateService`
- `GateName`
- `GateStatus`
- `GateAction`

当前已落地：
- `GatePacket`
- `GateAReviewPackage`
- `GateBReviewPackage`
- `GateBReviewPackage.gate_b_checklist`
- `GateCReviewPackage`
- `GateName`
- `GateStatus`
- `GateAction`
- `GateDecision`
- `GateSnapshot`
- `GateService`

当前模块边界：
- `gates.models` 负责 Gate 领域模型与统一审批包结构。
- `gates.service` 负责 Gate 生命周期变迁，以及从 Mission 读模型已准备好的内容构造成 `GatePacket`。
- `gates` 自己不直接读取 artifact store；审批包内容由上层 Mission 控制面准备，本模块只负责 Gate 语义和封装。
- Gate B 的结构化验收清单已落地为 `gate_b_checklist`，固定包含 `requirement_coverage / risk_assessment / documentation_check` 三块。
