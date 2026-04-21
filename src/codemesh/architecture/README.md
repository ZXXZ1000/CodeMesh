# architecture

L3 架构收敛层的运行时载体。

当前职责：

- 冻结 `System Architect / Domain Boundary Architect / Data-API Architect / Reliability-Security Architect / Delivery Architect / Architecture Integrator`
- 输出结构化 `ArchitectureBundle`
- 用真实 AI 执行六个 `L3` 架构角色
- 让 `ArchitectureDocument` 正文直接吸收 `review_synthesis / approval_recommendation / review_risks`
- 让 `ArchitectureDocument` 同时保留 `approved_product_modules` 与 `recommended_modules`，避免把产品批准模块和执行模块混成一个词表
- 让 `ArchitectureDocument` 显式带上 `architecture_invariants`，把 Gate B 的硬约束写成正式审批语言
- 当任务需要统一终止语义时，让 `ArchitectureDocument` 继续挂上 canonical `termination_contract`，而不是把 `completed / review_completed` 散落到各模块局部解释里
- 下游 Gate B 现已把这两套词表进一步收口成正式 `ProductExecutionMapping` 工件，不再只做临时差集判断
- 让 Gate B 审核对象从“交付结果”收口为“架构文档 + 架构视角证据”

当前边界：

- 不负责任务拆解
- 不负责执行
- 不负责治理 proposal
- 当前 `ArchitectureDocument` 仍由 deterministic contract builder 提供结构骨架；AI 角色输出已写回正文综合，但还没有进一步反向影响更细粒度的模块/接口收敛逻辑
- Gate B 若发现 `approved_product_modules` 与执行模块缺少显式 traceability，应明确报 partial，而不是口头放行
- Gate B 角色输出会主动清洗 compiler-like 内部词和重复风险，避免审批包退化成中间编译日志

公共入口：

- `ArchitectureService`
- `LlmArchitectureStrategy`
