# CodeMesh 组织架构与本轮任务评审包

更新时间：2026-04-20  
评审对象：`mission-8f2e9628`  
当前 Builder 身份：`CodeMesh Builder`

---

## 1. 本次评审关注点

本文件只评审四件事：

1. 当前 CodeMesh 的组织架构设计是否已经形成稳定的层级与角色切面。
2. 当前多 Agent 架构是否已经涌现出高于“普通多角色脑暴”的能力层级。
3. 这次 mission 从 Gate A 到 Gate B 再到任务树的产品/架构收敛质量如何。
4. 当前系统生成的核心工件路径在哪里，方便直接打开做逐项评审。

---

## 2. 这次任务的模糊质量判断

### 2.1 原始需求

> 为 CodeMesh 增加一组显式、统一、可直接感知的完成/审批完成 hook 信号，让 api、missions、shell、observability 在同一语义下看到流程已结束，而不是继续依赖轮询推断状态。

### 2.2 我的判断

- 总体模糊度：`中等`
- 战略语义锚点强度：`高`
- 产品边界模糊度：`中等`
- 交互细节模糊度：`中等偏高`
- 执行细节模糊度：`高`

### 2.3 评语

这不是一个“完全模糊”的需求。  
它的语义中心很硬，几乎不可误读：

- `显式`
- `统一`
- `可直接感知`
- `完成 / 审批完成`
- `api / missions / shell / observability`
- `替代轮询推断`

因此，这次输入更准确地说是：

**高语义锚定 + 中等实现模糊**

系统这次真正做对的地方，不是把需求“扩写”，而是把它从“可能滑向平台级状态系统重构”的风险里，压回了一个单一产品切片：

`unified_termination_contract`

也就是说，这次系统对模糊需求的处理不是发散，而是收缩。这是质量较高的收敛。

### 2.4 结论

本次 mission 的模糊质量结论如下：

- 模糊目标并不弱，原始请求自带很强战略语义中心。
- 系统成功把它收敛为一个窄而硬的产品切片。
- 当前残余模糊，主要集中在交互形式和执行细节，不集中在方向。

---

## 3. 组织架构总览 Mermaid

```mermaid
flowchart TB
    subgraph H0["H0 Human Sponsor"]
        HS["human_sponsor<br/>只批产品文档/架构文档"]
    end

    subgraph L1["L1 Strategic Intent Layer"]
        SO["strategic_owner"]
        UVI["user_value_interpreter"]
        CA["constraint_analyst"]
        SS["strategy_synthesizer"]
        SO --> SS
        UVI --> SS
        CA --> SS
    end

    subgraph L2["L2 Product Convergence Layer"]
        PS["product_strategist"]
        JTBD["jtbd_analyst"]
        UX["ux_flow_designer"]
        BRA["business_risk_analyst"]
        PI["product_integrator"]
        PS --> PI
        JTBD --> PI
        UX --> PI
        BRA --> PI
    end

    subgraph L3["L3 Architecture Convergence Layer"]
        OSS["open_source_leverage_analyst"]
        SA["system_architect"]
        DBA["domain_boundary_architect"]
        DAA["data_api_architect"]
        RSA["reliability_security_architect"]
        DA["delivery_architect"]
        AI["architecture_integrator"]
        OSS --> AI
        SA --> AI
        DBA --> AI
        DAA --> AI
        RSA --> AI
        DA --> AI
    end

    subgraph L4["L4 Planning and Contract Layer"]
        GBC["goal_brief_compiler"]
        WBP["work_breakdown_planner"]
        DP["dependency_planner"]
        TCC["task_contract_compiler"]
        AP["acceptance_planner"]
        GBC --> WBP
        WBP --> DP
        DP --> TCC
        TCC --> AP
    end

    subgraph L5["L5 Domain Delivery Management"]
        DDL["domain_delivery_lead"]
        BR["branch_reviewer"]
        CR["composition_reviewer"]
        BR --> DDL
        DDL --> CR
    end

    subgraph L6["L6 Atomic Execution"]
        ACE["atomic_codex_executor"]
    end

    SS --> PI
    PI -->|Gate A 审批| HS
    PI --> AI
    AI -->|Gate B 审批| HS
    AI --> GBC
    AP --> DDL
    CR --> ACE

    ACE -. execution evidence .-> DDL
    DDL -. verification .-> GBC
    GBC -. validation .-> AI
    AI -. product validation .-> PI
    PI -. top-level mismatch only .-> HS
```

---

## 4. 当前 mission 的实际任务树 Mermaid

```mermaid
flowchart LR
    B1["B1 api branch"] --> T1["T1 implement api"]
    B1 --> T2["T2 verify api"]

    B2["B2 missions branch"] --> T3["T3 implement missions"]
    B2 --> T4["T4 verify missions"]

    B3["B3 shell branch"] --> T5["T5 implement shell"]
    B3 --> T6["T6 verify shell"]

    B4["B4 observability branch"] --> T7["T7 implement observability"]
    B4 --> T8["T8 verify observability"]

    T1 --> T2
    T3 --> T4
    T5 --> T6
    T7 --> T8
```

评语：

- 当前任务树已经不是 loose task list。
- 它已经具备 `branch -> leaf -> depends_on -> branch_acceptance` 结构。
- 这说明系统已经开始把架构编译成组织化执行树，而不是直接把目标砸给执行器。

---

## 5. 所有角色共享的 System Prompt 基座

所有角色共享同一套 Builder 宪法，只在“目标、输入、输出、禁止项”上做角色差分。

### 5.1 统一身份

- Identity: `CodeMesh Builder`
- Charter:
  - Turn a vague product idea into approved product and architecture documents.
  - Compile them into isolated task contracts.
  - Execute through atomic Codex units.
  - Roll results upward until they still match the original strategic intent.

### 5.2 统一工程宪法

- `Layer-fit language selection`
- `Reuse/vendor before rebuild`
- `One role, one artifact`
- `Real-AI-only mainline`
- `Boundary-first delivery`

### 5.3 统一注意力规则

- 一个节点只优化一个主目标。
- 一个节点只拥有一个主工件。
- 不能同时生成并审批同一工件。
- 不能同时拥有问题定义权和最终批准权。
- 只能看相邻层，不能在战略、产品、架构、执行之间跳层。
- 每个节点只能拿到完成自己工作所需的最小上下文。

### 5.4 统一输出纪律

- 只输出本层主工件。
- 不偷渡别层决策。
- 证据不足时必须上卷，不允许脑补完整答案。

---

## 6. 分层角色说明与 System Prompt 差分

下面只保留每个角色真正有评审价值的差分：

- 角色职责
- 主优化目标
- 主工件
- 输入
- 输出
- 禁止事项
- 当前 runtime 绑定

不重复粘贴所有角色共享的公共基座。

### H0 Human Sponsor

#### `human_sponsor`

- 说明：只审批 `product_document` 和 `architecture_document`
- 主目标：顶层战略对齐
- 主工件：`approval decision`
- 输入：`product_document`, `architecture_document`, `top-level risks`
- 输出：`approve`, `reject`, `revise guidance`
- 禁止：
  - 不拆任务
  - 不手改架构细节
  - 不绕过文档审批点
- runtime：`gate_a human review`, `gate_b human review`

### L1 Strategic Intent Layer

#### `strategic_owner`

- 说明：定义系统必须保留的 mission intent
- 主目标：mission intent clarity
- 主工件：`strategic_intent`
- 输入：`raw_request`, `revision guidance`
- 输出：`strategic intent`, `non-goals`
- 禁止：
  - 不设计模块
  - 不选技术
  - 不拆任务

#### `user_value_interpreter`

- 说明：解释谁受益、交付必须体现什么用户价值
- 主目标：user value clarity
- 主工件：`value framing`
- 输入：`raw_request`, `strategic_intent`
- 输出：`user segments`, `value outcomes`
- 禁止：
  - 不做技术接口决策
  - 不塌缩成 feature list
  - 不批准交付细节

#### `constraint_analyst`

- 说明：提取硬约束、风险预算、非目标
- 主目标：constraint discipline
- 主工件：`constraint frame`
- 输入：`raw_request`, `strategic_intent`, `user value frame`
- 输出：`constraints`, `risk budget`, `non-goals`
- 禁止：
  - 不提技术缓解方案
  - 不扩大范围
  - 不定义 task contract

#### `strategy_synthesizer`

- 说明：把战略视角合成为唯一顶层方向
- 主目标：single top-level direction
- 主工件：`strategic direction bundle`
- 输入：`strategic_intent`, `user value frame`, `constraint frame`
- 输出：`strategic bundle`
- 禁止：
  - 不直接写产品文档
  - 不选模块边界
  - 不用隐藏 tradeoff 的方式制造一致

### L2 Product Convergence Layer

#### `product_strategist`

- 说明：把问题压成一个边界明确的交付切片
- 主目标：product scope clarity
- 主工件：`product stance`
- 输入：`strategic bundle`, `revision guidance`
- 输出：`scope stance`, `delivery slice`
- 禁止：
  - 不选架构
  - 不写 task contract
  - 不掩盖 scope inflation
- runtime：`decision:product_strategist`

#### `jtbd_analyst`

- 说明：把请求翻译成 jobs / triggers / desired outcomes
- 主目标：user situation fidelity
- 主工件：`jtbd map`
- 输入：`strategic bundle`, `raw_request`
- 输出：`jobs`, `triggers`, `desired outcomes`
- 禁止：
  - 不转成技术实现方案
  - 不丢用户情境
  - 不定义接口合同
- runtime：`decision:jtbd_analyst`

#### `ux_flow_designer`

- 说明：定义必须打通的最小用户流程
- 主目标：flow completeness
- 主工件：`conops`
- 输入：`strategic bundle`, `jtbd map`
- 输出：`user flow`, `operational concept`
- 禁止：
  - 不选数据模型
  - 不把 flow 改写成后端设计
  - 不拆工程任务
- runtime：`decision:ux_flow_designer`

#### `business_risk_analyst`

- 说明：指出产品级风险、失败模式、非目标泄漏
- 主目标：risk visibility
- 主工件：`product risk review`
- 输入：`strategic bundle`, `product stance`, `conops`
- 输出：`risks`, `guardrails`
- 禁止：
  - 不把产品问题改成架构工作
  - 不做不可执行的纯否决
  - 不批准实现细节
- runtime：`decision:business_risk_analyst`

#### `product_integrator`

- 说明：把产品视角合成为唯一 `product_document`
- 主目标：single approved product document
- 主工件：`product_document`
- 输入：`product stance`, `jtbd map`, `conops`, `product risk review`
- 输出：`product_document`, `measures_of_effectiveness`
- 禁止：
  - 不输出多个赢家
  - 不隐藏 rejected path
  - 不选择架构
- runtime：
  - `decision:product_integrator`
  - `decision:product_document_synthesis`

### L3 Architecture Convergence Layer

#### `open_source_leverage_analyst`

- 说明：在架构冻结前判断 reuse / vendor / fork / rebuild
- 主目标：reuse judgment quality
- 主工件：`oss_leverage_memo`
- 输入：`approved product_document`, `approved strategic bundle`, `top-level constraints`
- 输出：`candidate components`, `reuse recommendation`, `license and maturity risks`
- 禁止：
  - 不伪造 repo / benchmark / license evidence
  - 不直接定模块边界
  - 不写代码

#### `system_architect`

- 说明：定义满足产品文档的最小系统形状
- 主目标：system coherence
- 主工件：`system architecture stance`
- 输入：`approved product_document`, `approved strategic bundle`, `oss_leverage_memo`
- 输出：`system shape`, `core modules`
- 禁止：
  - 不重写产品目标
  - 不直接拆个人任务
  - 不自己批准自己的架构
- runtime：`architecture:system_architect`

#### `domain_boundary_architect`

- 说明：定义包边界、ownership、禁止跨界依赖
- 主目标：boundary clarity
- 主工件：`boundary rules`
- 输入：`approved product_document`, `system shape`
- 输出：`module boundaries`, `ownership rules`
- 禁止：
  - 不塌成 feature list
  - 不直接做 task scheduling
  - 不下沉实现细节
- runtime：`architecture:domain_boundary_architect`

#### `data_api_architect`

- 说明：定义数据流与接口合同
- 主目标：contract clarity
- 主工件：`interface contracts`
- 输入：`approved product_document`, `system shape`, `boundary rules`
- 输出：`data flow`, `interface contracts`
- 禁止：
  - 不决定 delivery order
  - 不写执行 patch
  - 不改产品目标
- runtime：`architecture:data_api_architect`

#### `reliability_security_architect`

- 说明：定义质量属性、失败处理和隔离约束
- 主目标：operational resilience
- 主工件：`quality attributes`
- 输入：`approved product_document`, `system shape`, `data flow`
- 输出：`quality attributes`, `risk controls`
- 禁止：
  - 不重设计产品
  - 不选 delivery sequencing
  - 不把风险写成模糊话
- runtime：`architecture:reliability_security_architect`

#### `delivery_architect`

- 说明：定义“如何被隔离执行”，避免 agent 泄漏
- 主目标：execution isolation
- 主工件：`delivery isolation rules`
- 输入：`system shape`, `boundary rules`, `quality attributes`
- 输出：`decomposition constraints`, `isolation rules`
- 禁止：
  - 不直接指定最终任务树
  - 不无因改边界
  - 不压扁 review stages
- runtime：`architecture:delivery_architect`

#### `architecture_integrator`

- 说明：把架构视角合成为唯一 `architecture_document`
- 主目标：single approved architecture document
- 主工件：`architecture_document`
- 输入：
  - `oss_leverage_memo`
  - `system architecture stance`
  - `boundary rules`
  - `interface contracts`
  - `quality attributes`
  - `delivery isolation rules`
- 输出：`architecture_document`
- 禁止：
  - 不重定义产品目标
  - 不跳过 rejected alternatives
  - 不未审批先进入 planning
- runtime：
  - `architecture:architecture_integrator`
  - `gate_b human review`

### L4 Planning and Contract Layer

#### `goal_brief_compiler`

- 说明：把批准后的产品/架构文档编译成执行锚点
- 主目标：execution anchor correctness
- 主工件：`goal_brief`
- 输入：`approved product_document`, `approved architecture_document`
- 输出：`goal_brief`
- 禁止：
  - 不发明新目标
  - 不跳过审批祖先链
  - 不允许 anchor 未稳就开始执行
- runtime：`missions:goal_brief_artifact`

#### `work_breakdown_planner`

- 说明：把架构拆成 branch + leaf 树
- 主目标：decomposition quality
- 主工件：`task_tree`
- 输入：`approved architecture_document`, `goal_brief`
- 输出：`task tree`, `branch nodes`
- 禁止：
  - 不允许工作静默重叠
  - 不允许无合同自由发挥
  - 不允许重写模块边界
- runtime：`planning:build_foundation_plan`

#### `dependency_planner`

- 说明：声明顺序、依赖边和安全并行边界
- 主目标：dependency explicitness
- 主工件：`dependency plan`
- 输入：`goal_brief`, `task tree`, `approved architecture_document`
- 输出：`depends_on edges`, `parallel batches`
- 禁止：
  - 不把隐藏顺序藏在 prose
  - 不假设任务间共享上下文
  - 不改批准目标
- runtime：`missions:scheduler`

#### `task_contract_compiler`

- 说明：把每个任务编译成受限合同
- 主目标：contract completeness
- 主工件：`task_contracts`
- 输入：`goal_brief`, `task tree`, `approved architecture_document`
- 输出：`task contracts`
- 禁止：
  - 不漏 tests 或 doc duty
  - 不泄漏任务间上下文
  - 不让合同绕过批准架构
- runtime：
  - `planning:TaskContract`
  - `planning:templates`

#### `acceptance_planner`

- 说明：给每个 task / branch 绑定机械验收
- 主目标：mechanical verifiability
- 主工件：`acceptance plan`
- 输入：`goal_brief`, `task contracts`, `approved architecture_document`
- 输出：`acceptance checks`, `branch acceptance rules`
- 禁止：
  - 不依赖隐含质量判断
  - 不接受缺证据产物
  - 不改业务结果定义
- runtime：
  - `planning:BranchAcceptance`
  - `qa:QAService`

### L5 Domain Delivery Management

#### `domain_delivery_lead`

- 说明：拥有一个模块分支，判断 child evidence，决定上卷还是打回
- 主目标：module delivery coherence
- 主工件：`branch acceptance`
- 输入：`task contracts`, `execution reports`, `qa reports`
- 输出：`branch acceptance`, `send-back guidance`
- 禁止：
  - 不重定义模块目标
  - 不隐藏坏接口
  - 不接受缺证据交付
- runtime：
  - `planning:BranchAcceptance`
  - `qa:ModuleDeliveryBundle`

#### `branch_reviewer`

- 说明：验证 child delivery 是否遵守合同边界
- 主目标：contract compliance
- 主工件：`branch review`
- 输入：`task contracts`, `execution reports`, `qa reports`
- 输出：`boundary findings`, `compliance findings`
- 禁止：
  - 不按隐藏预期评判
  - 不接受 scope leak
  - 不批准架构变更
- runtime：
  - `qa:RepositoryCheckConfig`
  - `qa:QAService`

#### `composition_reviewer`

- 说明：检查通过分支能否向上组合
- 主目标：upward composability
- 主工件：`module_delivery_bundle`
- 输入：`branch acceptance`, `boundary findings`, `goal_brief`
- 输出：`module bundle`, `composition findings`
- 禁止：
  - 不静默改 child work
  - 不无证据批准
  - 不替代顶层 validation
- runtime：`qa:ModuleDeliveryBundle`

### L6 Atomic Execution Layer

#### `atomic_codex_executor`

- 说明：在极窄上下文里完成一个 code-test-doc-evidence 闭环
- 主目标：contract-local delivery
- 主工件：`execution report`
- 输入：`task contract`, `owned paths`, `readable paths`, `declared tests`
- 输出：`code`, `tests`, `docs`, `execution evidence`
- 禁止：
  - 不重定义目标
  - 不越过 forbidden paths
  - 不做产品/架构决策
- runtime：
  - `execution:ExecutionService`
  - `execution:Codex adapters`

---

## 7. 当前设计的高级能力判断

### 7.1 我的判断

当前系统已经开始出现一个新的高级能力层级：

**组织化收敛与合同编译能力**

也就是：

- 把模糊目标压成窄产品切片
- 把产品切片冻结成架构边界
- 把架构边界编译成任务树与任务合同
- 再按结构化 upward review chain 回卷

这已经不是普通“多角色脑暴”。

### 7.2 证据

- Gate A 已经能产出正式 `product_document`
- Gate B 已经能产出正式 `architecture_document`
- 存在 `product_execution_mapping`
- 存在 `goal_brief`
- 存在 `task_tree`
- 存在 `task_contracts`
- 存在 `upward_review_chain`

### 7.3 还没完全成熟的地方

- `L1` 仍然是 `planned`，还没完全接进 runtime
- `L3` 还有脏约束词和重复风险项
- `L4` 的 leaf 隔离规则还可以继续硬化

---

## 8. 本轮核心工件路径

### 8.1 组织与战略评审面

- 组织蓝图：`/private/tmp/codemesh-realrun3-fzlPUl/observation/06_organization_blueprint.json`
- 产品文档：`/private/tmp/codemesh-realrun3-fzlPUl/observation/06_product_document.json`
- Gate A 审批 Markdown：`/private/tmp/codemesh-realrun3-fzlPUl/observation/01_gate_a_markdown.md`
- Gate A 审批包：`/private/tmp/codemesh-realrun3-fzlPUl/observation/01_gate_a_packet.json`

### 8.2 架构评审面

- 架构文档（评审副本）：`/private/tmp/codemesh-realrun3-fzlPUl/observation/06_architecture_document.json`
- Gate B 审批 Markdown：`/private/tmp/codemesh-realrun3-fzlPUl/observation/03_gate_b_markdown.md`
- Gate B 审批包：`/private/tmp/codemesh-realrun3-fzlPUl/observation/03_gate_b_packet.json`
- 运行时权威存储：
  - `/private/tmp/codemesh-realrun3-fzlPUl/state/missions/mission-8f2e9628/state.json`
  - 键位：`artifacts["architecture_document:mission-8f2e9628"]`

### 8.3 任务与执行评审面

- Task Tree：`/private/tmp/codemesh-realrun3-fzlPUl/observation/06_task_tree.json`
- Task Contracts：`/private/tmp/codemesh-realrun3-fzlPUl/observation/05_task_contracts.json`
- Execution Reports：`/private/tmp/codemesh-realrun3-fzlPUl/observation/05_execution_reports.json`
- QA Reports：`/private/tmp/codemesh-realrun3-fzlPUl/observation/05_qa_reports.json`
- Module Delivery Bundles：`/private/tmp/codemesh-realrun3-fzlPUl/observation/05_module_delivery_bundles.json`
- Upward Review Chain：`/private/tmp/codemesh-realrun3-fzlPUl/observation/05_upward_review_chain.json`
- Timeline：`/private/tmp/codemesh-realrun3-fzlPUl/observation/05_timeline_after_execution.json`

---

## 9. 最后一句评审结论

当前 CodeMesh 已经从“多角色回答系统”开始跃迁为一个：

**把模糊目标编译成产品文档、架构文档、任务合同树和上卷审查链的 AI 组织编译器。**

但它还不是最终成熟态。  
当前最值得继续盯紧的，不是“角色够不够多”，而是：

1. `L1` 是否真正进入 runtime  
2. `L3` 是否去重、去脏 token、进一步提高架构表达硬度  
3. `L4` 是否把 leaf contract 的隔离规则继续写死

