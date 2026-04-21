# CodeMesh 角色 Prompt 观察报告（2026-04-21）

## 1. 本次观察用了哪些真实数据

- `/private/tmp/codemesh-realrun3-fzlPUl/observation/01_gate_a_markdown.md`
- `/private/tmp/codemesh-realrun3-fzlPUl/observation/03_gate_b_markdown.md`
- `/private/tmp/codemesh-t9-mini-state/missions/mission-2c4aa485/state.json`
- `/private/tmp/codemesh-t9-mini-state/missions/mission-2c4aa485/docs/gate_a_review_markdown__mission-2c4aa485.md`
- `/private/tmp/codemesh-t9-mini-state/missions/mission-2c4aa485/docs/gate_b_review_markdown__mission-2c4aa485.md`
- `/private/tmp/codemesh-t9b-8mZw9J/state_run3/observation/02_gate_b_packet.json`
- `/private/tmp/codemesh-t9b-8mZw9J/state_run3/observation/03_upward_review_chain.json`
- 当前 prompt 定义：
  - `src/codemesh/decision/service.py`
  - `src/codemesh/decision/llm_strategy.py`
  - `src/codemesh/architecture/service.py`
  - `src/codemesh/architecture/llm_strategy.py`

## 2. 总判断

当前角色 prompt 的长处和短板都很明显。

长处：

- `L1/L2` 很擅长把模糊目标压成一个窄切片。
- `L3` 已经能提出像样的“退回理由”，不是只会附和。
- 风险意识、非目标控制、范围收缩整体是对的。

短板：

- 输出格式纪律不够硬，仍会出现：
  - 字符串化列表
  - 伪 JSON
  - `response_markdown` 里出现字面 `\n`
  - “数组的字符串”而不是自然语言
- `Gate A` 里“产品模块”和“架构模块”还没有切干净。
- `L3` 各角色的 schema 太像，导致角色之间容易重复，风险列表会膨胀。
- `integrator` 类角色还缺少显式 verdict 字段，导致“建议退回”和“最终结论 ready”可能打架。

一句话总结：

> CodeMesh 现在不是不会想，而是“会想对，但写出来的工件还不够干净，角色边界也还不够硬”。

## 3. 这次观察到的四个核心问题

### 3.1 格式纪律仍然太弱

在真实 Gate A 输出里，仍然出现了这些问题：

- `problem_statement` 是 `"['...']"` 这种字符串化列表
- `user_value` 是 `"['...']"` 这种字符串化列表
- `UX-Flow Designer` 直接返回“markdown 行数组”
- `Strategy Synthesizer` 的 `response_markdown` 出现字面 `\n`

这说明当前 prompt 只强调了“返回 JSON”，但没有把“每个字段应该长成什么样”说死。

### 3.2 Gate A 还会把产品切片写成架构切片

真实数据里，`ProductDocument.recommended_modules` 多次被写成：

- `canonical_selector_registry`
- `selector_semantic_contract`
- `verification_tests_and_docs_sync`

这类内容其实更像：

- 架构责任
- 实现边界
- 交付组件

而不是 Gate A 应批准的产品模块词表。

结果就是：

- Gate A 批准的是“概念责任项”
- Gate B deterministic builder 落成的是 `api / missions / tui`
- 二者自然错配

这不是单次偶发，而是职责边界还没在 prompt 里钉死。

### 3.3 L3 角色判断比工件综合更强，但 schema 太浅

观察数据里，`system_architect / domain_boundary_architect / data_api_architect / delivery_architect / architecture_integrator`
都已经指出：

- 当前三模块粗边界不够
- 应该拆成 8 个明确模块
- 不能直接批准

但最终 Gate B markdown 仍然写出了：

- `Architecture document ready for approval: yes`

这说明两个问题：

1. 角色本身判断不差
2. 角色输出对最终综合的约束还不够硬

原因之一是 `L3` 现在所有角色几乎都只返回：

- `summary`
- `recommendation`
- `evidence`
- `risks`
- `response_markdown`

这太宽了，不足以约束下游综合。

### 3.4 风险输出重复严重

真实 Gate B 工件里，`review_risks` 大量同义重说：

- “canonical selector 没锁死会分叉”
- “Gate 边界不够硬会回流”
- “字符串化列表会影响可读性”
- “happy path 测试不够会失真”

同一个意思被不同角色反复说很多遍。

这会带来两个直接问题：

1. 工件看起来内容很多，但信息密度不高
2. 真正重要的 blocking risk 会被噪声淹没

## 4. 按角色的 prompt 改进建议

## 4.1 所有角色共用的 P0 改进

这是最优先的，因为它影响所有层。

建议给所有 LLM 角色增加统一输出纪律：

- 标量字段必须是自然语言字符串，不得返回：
  - JSON 字符串化数组
  - Python 列表字面量
  - 逐行数组
  - 双重转义 markdown
- 只有这些字段允许数组：
  - `implementation_path`
  - `evidence`
  - `risks`
  - 其他明确声明为 array 的字段
- `response_markdown` 必须是一个正常 markdown 字符串：
  - 允许真实换行
  - 不允许字面 `\n`
  - 不允许数组拼接 markdown
- `risks` 必须：
  - 去重
  - 只保留前 3-5 条
  - 不得把硬约束原样复制成风险
- 如果推荐 `revise` / `send back` / `not ready`：
  - `summary`
  - `recommendation`
  - `response_markdown`
  三者必须同向，不能一个说“不建议批准”，另一个又表现成 “ready”

## 4.2 L1 战略层

### `strategic_owner`

当前问题：

- 容易把“为什么做”写成“打算做什么”

建议补强：

- `mission_intent` 只能回答“为什么必须做”，不能写实现动作
- 必须显式写一个“不做它会怎样”的后果句

### `user_value_interpreter`

当前问题：

- 容易把用户价值写成列表，而不是一个清楚的价值承诺

建议补强：

- 强制输出一个单句 value promise
- 允许数组的只有 supporting bullets，不允许把主 value 写成列表字符串

### `constraint_analyst`

当前问题：

- 容易把约束和风险混写

建议补强：

- 强制区分：
  - `hard_constraints`
  - `non_goals`
  - `risk_budget`
- 不允许把“建议怎么做”写进约束字段

### `strategy_synthesizer`

当前问题：

- 最容易出现：
  - 双重转义 markdown
  - `user_value` 的字符串化列表
  - 把前面角色简单拼接

建议补强：

- 明确要求：
  - `goal` 是一句话
  - `mission_intent` 是一句话
  - `user_value` 是一句话
  - 其余 supporting fields 才能用数组
- 明确禁止“把 prior cards 逐条拷贝拼起来”
- 要求它输出一个真正可下传的战略锚，而不是汇编纪要

## 4.3 L2 产品层

### `product_strategist`

当前问题：

- 切片能力强，但会把产品批准面写得过像架构设计 brief

建议补强：

- 加一句硬规则：
  - Gate A 批准的是产品切片，不是实现组件图
- 必须回答：
  - 用户看到的是什么
  - 用户怎样进入
  - 为什么这就足够构成首个完整切片

### `jtbd_analyst`

当前问题：

- 真实输出里有价值，但仍会回到结构化列表和“句子堆”

建议补强：

- 强制用：
  - `When ... I want ... so I can ...`
  的 job story 形式生成至少 1 条核心 job
- 不允许只返回拆散的 trigger/outcome 列表

### `ux_flow_designer`

当前问题：

- 是本轮最明显的格式失控角色之一
- 直接返回了“markdown 行数组”

建议补强：

- 明确要求：
  - `response_markdown` 只能是一段正常 markdown
  - `implementation_path` 才能是数组
- 流程必须限制在 5-7 步内
- 每一步都必须是“用户可观察状态”，不能写成架构说明

### `business_risk_analyst`

当前问题：

- 容易和 `constraint_analyst`、`architecture` 风险重复

建议补强：

- 只输出“会导致这次审批失败的前 3-5 个风险”
- 不得重复：
  - 已在 `constraints` 明说的内容
  - 已在别的 role 中同义出现的风险
- 每个风险要带：
  - 失败后果
  - 审批卡点

### `product_integrator`

这是当前最需要改的 `L2` 角色。

当前问题：

- 仍然可能把：
  - `canonical_selector_registry`
  - `verification_tests_and_docs_sync`
  这种架构/交付责任项写成 Gate A 的 `recommended_modules`

建议补强：

- 显式区分两类东西：
  - `approved_product_surfaces`
  - `architecture_hints`
- Gate A 的 `modules` 字段只允许写：
  - 用户可感知 surface
  - 请求中点名的 repo/product surface
- 如果 revise comments 提到了实现责任项：
  - 可以进入 `rationale`
  - 可以进入 `architecture_hints`
  - 不能进入 `recommended_modules`
- 加一句硬规则：
  - “Do not turn product approval vocabulary into architecture decomposition vocabulary.”

## 4.4 L3 架构层

当前不是“角色不行”，而是“角色 schema 太弱”。

### `open_source_leverage_analyst`

当前问题：

- 基本能守边界，但仍容易复述产品文档

建议补强：

- 强制输出：
  - `decision_class`: `reuse | vendor | fork | rebuild | no_candidate`
  - `why_not_others`
  - `blocking_unknowns`
- 若没有候选，直接输出 `no_candidate`
- 不要再复述整个产品范围

### `system_architect`

当前问题：

- 能指出问题，但输出不够结构化

建议补强：

- 不只给 prose recommendation
- 额外输出：
  - `proposed_module_vocabulary`
  - `module_graph_summary`
  - `blocking_mismatches`

### `domain_boundary_architect`

当前问题：

- 判断正确，但没有被强制产出可下游消费的边界表

建议补强：

- 额外输出：
  - `boundary_table`
  - `owned_paths_expectation`
  - `forbidden_crossings`
  - `needs_send_back: yes/no`

### `data_api_architect`

当前问题：

- 很会说“要有契约”，但当前 schema 没逼它把契约写清

建议补强：

- 额外输出：
  - `interface_contracts_required`
  - `semantic_fields_required`
  - `fallback_source_rules`
  - `error_semantics`

### `reliability_security_architect`

当前问题：

- 容易把产品风险和质量属性混在一起

建议补强：

- 强制区分：
  - `quality_gates`
  - `failure_modes`
  - `observability_requirements`
  - `do_not_regress_rules`

### `delivery_architect`

当前问题：

- 知道该怎么拆，但没有被要求产出“能直接转 task contract”的结构

建议补强：

- 额外输出：
  - `required_branches`
  - `leaf_pattern`
  - `scope_contract_requirements`
  - `rollback_requirements`

### `architecture_integrator`

这是当前最关键的 `L3` 角色。

当前问题：

- 它其实已经知道“不该批准”
- 但系统最后仍能写出 `ready for approval: yes`

建议补强：

- 强制输出 machine-readable verdict：
  - `approval_verdict: approve | revise | reject`
  - `blocking_items`
  - `must_fix_before_freeze`
- 要求 `summary` 与 `approval_verdict` 一致
- 明确禁止：
  - “前面说要退回，最后 recommendation 看起来像可批准”

## 5. 这次最值得立刻做的 prompt 修改优先级

### P0

1. 加全局格式纪律  
2. 给 `product_integrator` 增加“产品模块 != 架构模块”硬规则  
3. 给 `architecture_integrator` 增加显式 verdict 字段  

### P1

4. 给 `ux_flow_designer` 增加“禁止 markdown 行数组 / 伪列表”规则  
5. 给 `strategy_synthesizer` 增加“标量字段必须是单句自然语言”的规则  
6. 给所有风险角色加 top-N 去重限制  

### P2

7. 把 `L3` 各角色从通用 `summary/recommendation/evidence/risks` 升级成 role-specific schema  
8. 给 `open_source_leverage_analyst` 增加 `no_candidate` 正式输出分支  

## 6. 我的结论

当前不是要“大改脑子”，而是要做两件事：

1. 把角色输出格式收紧，杜绝伪 JSON / 字符串化列表 / 双重转义 markdown  
2. 把 `Gate A` 的产品批准词表和 `Gate B` 的架构冻结词表彻底分开  

只要这两件事做好，当前这套多角色系统的质量会立刻上一个台阶。

因为从真实数据看，很多角色其实已经能看出问题了；真正拖后腿的是：

- 输出工件不够干净
- 角色职责边界还不够硬
- 综合 verdict 还没有被结构化锁死
