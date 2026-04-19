# CodeMesh TODO

## 0. 工作规则

这是当前唯一进度管理文档。

每轮推进顺序固定为：

1. 先看 `README.md`
2. 再看 `TODO.md`
3. 只按 `TODO.md` 当前优先级推进

禁止重新生长新的当前文档。

---

## 1. 当前现实

当前仓库已经有一些中下层骨架，也已经把组织蓝图正式收口，但距离最终目标还有明显差距。

### 已成立的部分

- `organization` 模块已经存在，`H0 + L1-L6` 七层组织树已成为正式 runtime 工件
- 组织蓝图现在也冻结了五条工程原则、按层选语言规则，以及更强的角色 `system_prompt_template`
- 每个关键角色都已定义：
  - `objective`
  - `optimization_target`
  - `primary_artifact`
  - `allowed_inputs`
  - `forbidden_behaviors`
  - `system_prompt_template`
- 组织蓝图已有读面：
  - `GET /meta/organization-blueprint`
  - `mission inspect <mission_id> organization-blueprint`
  - `inspect organization-blueprint`
- `missions / gates / planning / execution / qa / observability` 主干已经存在
- CLI / shell / TUI / HTTP API 已有基础入口
- 任务隔离、恢复、证据链、Gate 审批包已有工程骨架
- API 测试已按职责拆分，`repository QA` 的 `python_file_line_limit` blocker 已清除
- `decision` 模块已经切到目标 `L2` 角色树：
  - `product_strategist`
  - `jtbd_analyst`
  - `ux_flow_designer`
  - `business_risk_analyst`
  - `product_integrator`
- `decision` 目前能产出：
  - `mission_brief`
  - `product_document`
  - `viewpoint_cards`
  - `option_memo`
- Gate A `REVISE` 已支持增量重跑，脑暴 Markdown 读面也已存在
- `architecture` 模块已经存在，`ArchitectureDocument + ArchitectureViewpointCards` 已正式接入 mission 主链
- Gate B 已经成为真实的第二次 human approve 停点
- `Goal Brief` 已经改成 `Gate B approve` 之后才持久化
- `L3` 目标组织树现在已经补入 `Open-Source Leverage Analyst`，并把 `OSS Leverage Memo` 定成架构冻结前的强制工件
- `L1` 战略意图层现在已经接入 runtime，`StrategicIntent + StrategicViewpointCards` 会进入 mission artifact 主链、Gate A 审批包与 Markdown
- `Open-Source Leverage Analyst` 现在已经接入 live `L3` runtime，`OSS Leverage Memo` 会进入 mission artifact refs 与 Gate B 审批包

### 当前最核心的偏差

- 当前仓库还在“Builder 阶段”，不是已经完整成立的 CodeMesh 运行时
- `L3` 已经接入真实 AI 主线，`ArchitectureDocument` 也已吸收 `review_synthesis / approval_recommendation / review_risks`
- `L5` 已经有显式 `ModuleDeliveryBundle`，并且非通过 bundle 会自动写成 mission 级 `retry_with_guidance` 干预记录
- 高层读面现在也会吸收这类 send-back：`governance_summary.failures / failure-registry` 已开始承载标准化失败记录
- `L4 -> L3 -> L2` 机械审查链已经成立，但还缺少一条真实 AI 端到端 mission 去证明整条回卷链在实战中稳定成立
- `L6` 主线虽已开始走真实 AI，但最终闭环质量仍要在 `T9` 里通过整链验收来证明

---

## 2. 硬约束

从现在开始：

- [x] 当前真相源只剩 `README.md` 和 `TODO.md`
- [x] README 已明确当前身份是 `CodeMesh Builder`
- [x] 组织蓝图与角色合同已固化进代码
- [ ] 产品主线禁止 mock / stub / MOOC 替身
- [ ] 所有关键层改为真实 AI 调用

解释：

- mock / stub 可以继续存在于孤立单测里
- 但不能再被拿来证明产品能力已成立

---

## 3. 主线任务

### T0. 文档体系收口

目标：

- 只保留 `README.md` 和 `TODO.md` 作为当前文档
- 明确“当前执行者是 Builder，不是运行时本体”
- 让根文档口径与当前实现现状一致

完成标准：

- [x] 根文档与 `docs/` 文档已归档
- [x] `README.md` 已重写为战略锚点
- [x] `TODO.md` 已重写为进度文档
- [x] 仓库内面对外口径不再引用旧当前文档
- [x] README 已区分 Builder 身份与运行时目标
- [x] TODO 已对齐当前实现，而不是把目标架构误写成当前能力

### T1. 组织操作系统固化

目标：

- 把七层组织树、关键角色、注意力窗口、DACI、审批与回卷链收口成正式 runtime 工件

当前基线：

- 根 README 已冻结组织蓝图
- `OrganizationBlueprint` / `OrganizationLayer` / `OrganizationRole` 已落地
- API / CLI / shell / TUI 已可直接读取组织蓝图

完成标准：

- [x] `H0 + L1-L6` 已成为正式模型，而不是散文描述
- [x] 每个关键角色都有明确合同
- [x] 组织蓝图有统一读面
- [x] 文档与代码都承认“当前哪些层已实现，哪些层未实现”

### T2. 产品收敛层角色迁移

目标：

- 把当前旧五角色产品收敛主线，迁移到目标 `L2` 角色树

当前基线：

- 已有 `mission_brief / viewpoint_cards / option_memo`
- 已有目标五角色 prompt contract
- 已新增正式 `ProductDocument` 主工件
- Gate A 已把产品文档作为主审批对象
- CLI / TUI / API 已可单独读取 `ProductDocument`
- 当前 runtime 已直接对齐 `L2` 目标角色树；旧角色名只作为兼容别名保留

完成标准：

- [x] `Product Strategist / JTBD Analyst / UX-Flow Designer / Business-Risk Analyst / Product Integrator` 成为真实 runtime 角色
- [x] 每个 `L2` 角色都走真实 AI 调用
- [x] 输出正式 `ProductDocument`
- [x] Gate A 的主要审批对象是产品文档
- [x] 人类可在产品文档层做第一次 approve
- [x] revise 会触发整轮产品收敛重跑

### T3. 架构收敛层真实化

目标：

- 把“批准后的产品文档 -> 完整架构文档”做成真实 `L3` 架构层

当前基线：

- 已新增独立 `architecture` 模块与 `ArchitectureDocument`
- Gate A 通过后会先进入 `architecting -> gate_b_pending`
- CLI / TUI / API 已可单独读取 `ArchitectureDocument`
- `Gate BReviewPackage` 已改为架构审批包
- task contract traceability 已写入 `architecture_document_ref / goal_brief_ref`
- `OSS Leverage Memo` 已进入 live `L3` runtime，并作为 Gate B 审批包正式输入
- 当前剩余差距是：虽然 `ArchitectureDocument` 已吸收 L3 综合结果，但这些综合结论还没有进一步反向影响更细粒度的模块/接口收敛逻辑

完成标准：

- [x] `Open-Source Leverage Analyst / System Architect / Domain Boundary Architect / Data-API Architect / Reliability-Security Architect / Delivery Architect / Architecture Integrator` 成为真实 runtime 角色
- [x] 每个 `L3` 角色都走真实 AI 调用
- [x] 输出完整 `ArchitectureDocument`
- [x] 人类可在架构文档层做第二次 approve
- [x] revise 会触发整轮架构收敛重跑
- [x] `ArchitectureDocument` 正文综合吸收 L3 角色输出，而不是只把它们作为审查证据

### T4. Goal Brief 升格

目标：

- 把 `Goal Brief` 升格为两次批准后的最高执行锚点

当前基线：

- `GoalBrief` 类型、artifact schema、读面与 traceability 已存在
- 当前已经改为 `Gate B approve` 之后持久化，不再直接从 `MissionBrief` 提前投影

完成标准：

- [x] `Goal Brief` 来源于“产品文档批准 + 架构文档批准”
- [x] 没有批准过的 `Goal Brief`，系统不能进入任务拆解
- [x] `Goal Brief` 明确约束任务树、执行、上卷审核

### T5. 任务树与合同隔离

目标：

- 基于批准后的 `Goal Brief` 自动生成严格隔离的任务树

当前基线：

- `TaskTree / TaskContract / BranchAcceptance` 主干已存在
- 现在 `TaskContract.traceability` 已显式挂上 `product_document_ref / architecture_document_ref / goal_brief_ref`
- `TaskContract.context_contract` 现在会从 `depends_on + traceability` 自动收口：
  - 只暴露 `dependency_task_ids`
  - 只暴露批准后的 `approved_artifact_refs`
  - 强制 `forbid_peer_chat_context = true`
- `TaskContract.inputs` 现在只允许引用：
  - 已声明的 `depends_on`
  - `traceability` 中批准过的 artifact refs
- Codex 执行 prompt 已显式暴露这份结构化上下文合同，不再默许 peer chat / 隐式共享上下文
- 多模块任务合同现在会从批准后的 `ArchitectureDocument` 导出 sibling `forbidden_paths`
- `verify` 类任务的 docs 义务已回收到自己的 `owned_paths`，不再自相矛盾
- 隔离 workspace 已开始按合同可见范围缩域：
  - copy 模式只物化 `owned_paths + readable_paths + docs + tests + runtime files`
  - git worktree 模式会对同一组 `visible_paths` 应用 sparse-checkout；失败时回退到 copy 缩域
- patch 生成已收口到 workspace `visible_paths`，不会再把缩域外文件误判成删除

完成标准：

- [x] 每个 task 都有明确上游目标追溯
- [x] 每个 task 都有 owned paths / read scope / forbidden scope
- [x] 每个 task 都有测试与文档义务
- [x] task 之间不能通过隐式上下文互相污染

### T6. 领域交付管理层真实化

目标：

- 把 `L5` 的 branch review / composition review 做成真实中层管理节点

当前基线：

- `BranchAcceptance` 模型已存在
- `ModuleDeliveryBundle` 已进入 runtime：会按 branch 聚合 child `execution / qa / branch_acceptance` 证据，并给出 `review_findings / send_back_guidance`
- `MissionWorkflowService` 已开始在 `BranchAcceptanceReport` 之后显式生成模块级 bundle，再把它挂进 mission artifact refs
- 非通过 bundle 现在会自动写成 mission 级 `retry_with_guidance` 干预记录
- `module-delivery-bundles`、branch `task details` 与 `failure-registry` 读面已经能直接暴露 `L5` bundle 结果

完成标准：

- [x] 子节点结果会先被 `L5` 审核，而不是直接上卷
- [x] `L5` 可以基于证据自动打回
- [x] `L5` 可以产出 `Module Delivery Bundle`

### T7. 原子 Codex 执行真实化

目标：

- 把 `L6` 原子执行单元收紧成真实 `code + test + doc + evidence` 小闭环

当前基线：

- execution 主干已存在
- `MissionControl / MissionOrchestrator / MissionPipeline` 主线已不再回退到 `StubExecutor`
- 运行时组合根新增 `execution_mode=env|real|disabled`
  - 默认 `env` 语义：未显式关闭时走真实执行链
  - `disabled` 时不会伪造成功，而是显式产出 `blocked`
- 当前仍未完成的差距，不再是“默认还会偷偷 stub”，而是“真实执行主线虽然接通了，但原子闭环质量还要继续收紧”
- 原子执行的隔离边界已进一步收紧：
  - workspace 已按合同可见范围缩域（copy + git worktree sparse-checkout）
  - patch / merge 已按 `managed_paths` 与 `visible_paths` 收口
  - CLI 持久化 patch 读面已对齐真实 contract scope
- `QAService` 现在会把 `process_doc_path` 当成强制闭环证据：
  - 成功执行若未更新 `PROCESS.md`，会直接判 `FAIL`
  - 这让“写代码但不记录周期”不能再伪装成成功交付
- `MissionControlService.get_upward_review_chain()` 已经开始机械消费原子交付结果，`L6` 结果不再只停在叶子和 bundle

完成标准：

- [x] 原子执行单元默认不是 stub
- [x] 执行时上下文被压到对应模块和文件边界
- [x] 每个原子执行单元完成 `code + test + doc` 小闭环
- [x] 局部交付结果可被父节点机械消费

### T8. 逐层向上审核链

目标：

- 建立真正的父子节点回传与自动打回机制

当前基线：

- `L6 -> L5` 的证据聚合已经落在 `ModuleDeliveryBundle`
- `L5 -> mission read model` 的第一段自动打回已经成立：非通过 bundle 会变成 `retry_with_guidance` 干预记录，并发出 `module:sent_back`
- 上层现在已经可以通过 `task-interventions / module-delivery-bundles / task details / failure-registry` 读取这段回卷结果
- `MissionControlService.get_upward_review_chain()` 现已建立结构化 `L4 / L3 / L2` 审查链：
  - `L4 Planning/Contract Layer` 做 verification
  - `L3 Architecture Layer` 做 validation
  - `L2 Product Layer` 以 `GoalBrief + ProductDocument + AcceptanceSummary` 判断是否仍忠于最初目标
- Gate C 审批包和 Markdown 读面已直接挂上这条 upward review chain
- API / CLI / shell / TUI 已新增 `upward-review-chain` 读面

完成标准：

- [x] `L6 -> L5 -> L4 -> L3 -> L2` 回卷链真实成立
- [x] 低层先做 verification
- [x] 高层再做 validation
- [x] 顶层判断标准是“是否忠于最初战略目标”

### T9. 主线验收

目标：

- 用真实 AI 调用跑通一条完整端到端主线

完成标准：

- [ ] 用户输入模糊产品构思
- [ ] 系统产出 `Strategic Intent`
- [ ] 系统产出完整 `ProductDocument` 并等待 human approve
- [ ] 系统产出完整 `ArchitectureDocument` 并等待 human approve
- [ ] 系统产出 `Goal Brief`
- [ ] 系统自动生成隔离任务树
- [ ] 原子执行单元真实执行
- [ ] 结果逐层向上审核回传
- [ ] 最终交付满足最初战略目标

---

## 4. 当前优先级

当前只能按下面顺序推进，不准并行扩散：

1. `T9` 主线验收

说明：

- `T0` 和 `T1` 已完成，组织蓝图现在是正式 runtime 真相源
- `T2` 已完成，`decision` 主线已经直接对齐目标 `L2` 角色树
- `T3` 已完成，L3 真实 AI 架构收敛与文档正文综合都已接入主线
- `T4` 已完成，`Goal Brief` 已经收口到两次批准之后
- `T5` 已完成，任务树与合同的显式隔离已经收口
- `T6` 已完成，`L5 ModuleDeliveryBundle` 与自动 send-back 已进入公开读面
- `T7` 已完成，原子执行闭环现在会对 `PROCESS.md` 证据 fail-closed
- `T8` 已完成，`L4 -> L3 -> L2` 逐层机械审查链已经进入 Gate C 与公开读面
- 进入 `T9` 之前的收尾已经完成：工程原则、语言选择规则、组织 prompt 合同、`L1 StrategicIntent` 运行时接线、`L3 OSS Leverage Memo` 运行时接线和 runtime 自述都已重新对齐
- 当前最大的缺口只剩 `T9`，也就是用真实 AI 调用把整条主线跑穿
- 不允许再回到“先写一堆平行文档，再猜主线”的状态

---

## 5. 禁止事项

当前主线完成前，禁止：

- [ ] 把 stub / mock 路径包装成已完成能力
- [ ] 再新增新的当前产品文档
- [ ] 跳过产品文档 approve 或架构文档 approve
- [ ] 让底层执行单元承担战略判断
- [ ] 让任务节点互相隐式引用上下文
- [ ] 把 Builder 身份写成运行时已成立能力
- [ ] 扩网页、多用户、SaaS 方向

---

## 6. 每轮检查

每一轮结束时只检查三件事：

1. 这轮是否让系统更接近最终战略锚点
2. 这轮是否让主线更真实，而不是更像 demo
3. 这轮是否让上下层边界更清晰，而不是更混
