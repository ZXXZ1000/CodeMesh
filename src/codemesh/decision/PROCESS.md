# PROCESS

## 本轮推进：Gate A prompt 输出纪律与产品词表硬化（2026-04-21）

### 本轮完成内容

- 收紧 `Strategic Owner / User-Value Interpreter / Constraint Analyst / Strategy Synthesizer` 的 system prompt：
  - 标量字段必须是自然语言字符串
  - `response_markdown` 必须是真正的 markdown 字符串
  - 不再允许把字符串化列表、伪 JSON、转义换行混进战略工件
- 收紧 `JTBD Analyst / UX-Flow Designer / Business-Risk Analyst`：
  - JTBD 必须显式给出 `When ... I want ... so I can ...` 形式的 job story
  - UX flow 必须保持 5-7 个用户可观察步骤，并禁止 markdown 行数组
  - 风险输出只保留最高信号的 3-5 条
- `Product Integrator` 新增硬规则：
  - Gate A 的 `modules` 只能代表批准后的产品 surface
  - `registry / contract / selector / tests / docs / sync / mapping` 这类架构/交付词，不再直接落进 `option_memo.modules`
- `LlmDecisionStrategy` 新增输出归一化：
  - 标量文本会清洗字面 `\\n`
  - markdown 字段会把数组或转义文本还原成正常 markdown
  - 风险会去重
  - 产品模块会过滤显然属于架构机制而非产品 surface 的标签

### 测试结果

- 待本轮统一验证。

## 本轮推进：Gate A 抬到产品叙事与用户故事收敛（2026-04-21）

### 本轮完成内容

- `ProductDocument` 不再只是 scope/risk/deliverable 摘要，现已正式带上：
  - `product_narrative`
  - `user_stories`
- `ProductDocument.from_decision(...)` 会稳定合成三类故事：
  - primary value story
  - operator flow story
  - approval story
- `Product Strategist / JTBD Analyst / UX-Flow Designer / Product Integrator` 的 prompt contract 已进一步收紧：
  - 不准只写功能清单
  - 必须把用户触发、动机、结果和完整产品故事写明
  - 让 Gate A 审批对象更接近真正的产品 brief，而不是“可读性稍好的任务描述”

### 测试结果

- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev python -m pytest -q tests/decision/test_decision_service.py tests/decision/test_llm_strategy.py`
- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev ruff check src/codemesh/decision tests/decision/test_decision_service.py tests/decision/test_llm_strategy.py`
- 结果：通过

## 本轮推进：Gate A 产品模块只允许用户可感知 surface（2026-04-20）

### 本轮完成内容

- `Product Integrator` 的 system prompt 和 decider prompt 都补上了硬约束：
  - 产品模块必须优先绑定到用户请求里明确点名的 surface
  - 不得把 `gates / governance` 这类内部控制层冒充成产品层
  - 不得把 `completion_termination_semantics` 这类说明性概念词直接当模块名
- 这轮修改的目标不是“把文案写得更保守”，而是把 Gate A 的 scope 收敛回真正可审批的产品面。

### 测试结果

- `uv run pytest tests/decision/test_llm_strategy.py tests/missions/test_mission_control.py`
- `uv run ruff check src/codemesh/decision/service.py src/codemesh/decision/llm_strategy.py tests/decision/test_llm_strategy.py tests/missions/test_mission_control.py`
- 结果：通过

## 本轮推进：GoalBrief 显式挂上产品到执行 traceability（2026-04-19）

### 本轮完成内容

- `GoalBrief` 新增正式字段：
  - `approved_product_modules`
  - `execution_modules`
  - `module_traceability`
  - `product_execution_mapping_ref`
- 这让 Gate B approve 之后的执行锚点，能够直接回链到正式 `ProductExecutionMapping`，而不是只保留一份“可读但不可核验”的摘要。

### 测试结果

- 由 `tests/missions/test_mission_control.py`、`tests/missions/test_orchestrator.py`、`tests/planning/test_planning_service.py` 联合覆盖
- 结果：本轮回归验证

## 本轮推进：LLM 文本归一化补强，拦住字符串化列表污染（2026-04-19）

### 本轮完成内容

- `LlmDecisionStrategy` 现在会把 `"['a', 'b']"` 这类字符串化列表识别为真实序列。
- `summary / recommendation / implementation_path / evidence / risks` 都会先做归一化，再进入 `ViewpointCard` 与后续 `ProductDocument` 合成。
- 这次修复直接拦住了 Gate A / Gate B 文档中把列表字符串原样写进去的污染路径。

### 测试结果

- `uv run pytest tests/decision/test_llm_strategy.py`
- `uv run ruff check src/codemesh/decision/llm_strategy.py tests/decision/test_llm_strategy.py`
- 结果：通过

## 本轮推进：L1 Strategic Intent 接入 decision 与 Gate A 主链（2026-04-19）

### 本轮完成内容

- `DecisionBundle` 现在固定带 `strategic_intent + strategic_cards`，不再只从 `MissionBrief` 起步。
- `StrategicIntent / StrategicViewpointCards` 已接入 mission artifact 主链；`create_mission()` 与 Gate A `REVISE` 重跑都会持久化这组工件。
- Gate A Markdown 现在新增 `Strategic Anchor`，并直接展示 `L1` 角色的 system prompt 与响应证据。
- `LlmDecisionStrategy.build_bundle_stream()` 已先完成 `L1 -> L2` 顺序收敛，再继续产出原有流式 `L2` 角色事件。

### 测试结果

- `uv run pytest tests/decision/test_decision_service.py tests/decision/test_llm_strategy.py`
- `uv run ruff check src/codemesh/decision tests/decision`
- 结果：通过

## 本轮推进：L2 角色树从旧脑暴角色迁移到目标产品角色（2026-04-19）

### 本轮完成内容

- `decision` 模块已经不再围绕 `strategist / scout / explorer / critic / decider` 组织主语义，而是正式切到：
  - `product_strategist`
  - `jtbd_analyst`
  - `ux_flow_designer`
  - `business_risk_analyst`
  - `product_integrator`
- 规则路径与 LLM 路径都已同步迁移，`ViewpointRole / PromptContractRole / ProductDocument` 合成逻辑也已一起收口。
- 旧角色名仍保留为兼容别名，避免已有读面、历史状态或人工调用入口直接断裂。
- Gate A Markdown、shell streaming 和组织蓝图现在都已经直接显示目标 `L2` 角色名。

### 测试结果

- `uv run pytest -q tests/decision/test_decision_service.py tests/decision/test_llm_strategy.py tests/integration/test_e2e_journey.py`
- `uv run ruff check src/codemesh/decision src/codemesh/shell/streaming.py tests/decision/test_decision_service.py tests/decision/test_llm_strategy.py tests/integration/test_e2e_journey.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/decision`
- 结果：通过

## 本轮推进：运行时主线默认真实 AI，rule path 降级为显式测试模式（2026-04-19）

### 本轮完成内容

- `DecisionService` 新增 `allow_rule_fallback`，让调用方可以明确选择“LLM 失败时直接报错”还是“允许规则兜底”。
- 运行时组合根已经默认按真实 AI 装配决策层，并关闭静默 fallback。
- 这意味着产品主线上的 `strategist / scout / explorer / critic / decider` 现在都会走真实 AI；rule path 只保留给 pytest 和显式开发模式。

### 测试结果

- `uv run pytest -q tests/decision/test_decision_service.py tests/decision/test_llm_strategy.py tests/integration/test_e2e_journey.py`
- `uv run ruff check src/codemesh/decision/service.py src/codemesh/decision/llm_strategy.py tests/decision/test_decision_service.py tests/decision/test_llm_strategy.py`
- 结果：通过

## 本轮推进：ProductDocument 正式落入决策主链（2026-04-19）

### 本轮完成内容

- 新增正式 `ProductDocument` 工件与 `ProductViewpoint` 结构，不再让 Gate A 只围绕 `brief + cards + option_memo` 这组散装中间态工作。
- `DecisionBundle` 现在固定带 `product_document`，规则路径与 LLM 路径都会在 `mission_brief / cards / option_memo` 收敛后生成统一产品文档。
- `ProductDocument` 当前先由已有决策工件合成，保证主工件先成立，再继续推进“全部真实 AI 调用”的下一步。
- LLM / rule 两条决策实现都已同步，避免新工件只在单一路径出现。

### 测试结果

- `uv run pytest -q tests/decision/test_decision_service.py tests/decision/test_llm_strategy.py`
- `uv run ruff check src/codemesh/decision/models.py src/codemesh/decision/service.py src/codemesh/decision/llm_strategy.py tests/decision/test_decision_service.py tests/decision/test_llm_strategy.py`
- 结果：通过

## 本轮推进：完整方案级角色输出与 system prompt（2026-03-29）

### 本轮完成内容

- `ViewpointCard` 从“短摘要卡片”升级为“完整方案级卡片”，保留旧字段兼容，同时新增：
  - `position`
  - `proposal`
  - `implementation_path`
  - `critical_analysis`
  - `convergence_advice`
  - `response_markdown`
- `PromptContract` 新增 `system_prompt_template`，不再只是 schema 契约，也能直接作为角色 system prompt 读面。
- `DecisionService` 新增 `get_system_prompt(role)`，支持按角色读取可复用 prompt。
- `collect_viewpoints()` 已改成完整论证输出：
  - 每个角色都会产出立场
  - 完整方案
  - 有序实现路径
  - 风险批判
  - 收束建议
  - Markdown 版本的人类可读回复
- revise 仍然保持“最新意见最高优先级，历史 revise 继续保留”的增量语义。

### 测试结果

- `uv run pytest tests/decision/test_decision_service.py -q`
- 结果：通过。

### 阶段性判断

- `decision` 模块现在不再只是给机器看的薄卡片，它已经具备“可给模型复用的角色 prompt + 可给人直接审阅的完整角色结论”两层能力。

## 本轮推进：角色 Prompt Contract 协议层（2026-03-29）

### 本轮完成内容

- 为 `Strategist / Scout / Explorer / Critic / Decider` 新增结构化 `PromptContract` 协议，字段固定为：
  - `role`
  - `objective`
  - `allowed_inputs`
  - `forbidden_behaviors`
  - `required_output_schema`
  - `negative_example`
- `DecisionService` 新增只读接口：
  - `get_prompt_contracts()`
  - `get_prompt_contract(role)`
- 每个角色至少包含一条明确 `negative_example`，用于约束反例输出，而不是只写正向目标。
- `build_bundle()` 主链保持兼容，没有接入真实 LLM，也没有改变现有 `mission_brief/cards/option_memo` 的生成行为。

### 测试结果

- `uv run ruff check src/codemesh/decision tests/decision`
- 结果：`All checks passed!`
- `uv run mypy src/codemesh/decision`
- 结果：`Success: no issues found in 3 source files`
- `PYTHONPATH=src uv run pytest -q tests/decision`
- 结果：`9 passed in 0.45s`

## 本轮推进：Gate A revise 增量重跑语义（2026-03-28）

### 本轮完成内容

- `DecisionService` 现在支持 `revision_comments` 输入，并在决策链中把“最新 revise”作为最高优先级约束，同时保留历史 revise。
- `build_bundle()`、`build_mission_brief()`、`collect_viewpoints()`、`decide()` 已统一支持 revise 增量输入。
- 补齐测试：验证 revise 指导会进入约束与 memo；并验证“最新 revise 优先于历史 revise”的输出顺序。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/decision/test_decision_service.py -q`
- 结果：通过。

### 阶段性判断

- 决策环现在已经具备“人类 revise 增量参与并影响重跑结论”的基础能力，不再是只记录 comments。

## 本轮完成内容

- 创建 `MissionBrief`、`ViewpointCard`、`OptionMemo`、`DecisionBundle` 等强类型模型。
- 创建 `DecisionService`，完成 request -> brief -> cards -> option memo 的最小闭环。
- 补充模块 `README.md`、`PROCESS.md` 与 pytest 测试。

## 实现说明

- 决策环暂时不做真实外部调研，而是先把结构化产出链打通。
- 缺失关键视角卡片时在 service 层拒绝收敛，避免“少一半证据就拍板”。

## 测试结果

- `PYTHONPATH=src python3 -m pytest tests/decision -q` 通过，结果 `3 passed`。

## 阶段性判断

- `decision` 已经从空壳升级为可被 `missions` 和 `api` 直接消费的业务模块。
