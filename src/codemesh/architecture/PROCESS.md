# architecture / PROCESS

## 2026-04-21

- 修正 Gate B integrator 审批态的真实落盘问题：
  - `LlmArchitectureStrategy` 现在会把 integrator 的自然语言批准态补归一化为结构化 verdict
  - `blocking_items / must_fix_before_freeze` 若是 `None. ...`、`No blocking items ...` 这类语义空值，不再误记为阻塞项
- `MissionControl` 的 Gate B readiness 现在也做语义级兜底：
  - 先看结构化字段
  - 再看 `approval_recommendation / decision_rationale / response_markdown`
  - 这样旧工件在明确写了批准、且无真实阻塞时，不会再被文档检查假阴性卡住
- 本轮目标不是放松门禁，而是消灭“文案批准、结构未批准”的状态分裂
- 本轮验证：
  - 待本轮 targeted tests 与 mission 回归

- Gate B prompt contract 继续收硬，不再只要求 `summary / recommendation / evidence / risks`：
  - `Open-Source Leverage Analyst` 增加 `decision_class / why_not_others / blocking_unknowns`
  - `System Architect` 增加 `proposed_module_vocabulary / module_graph_summary / blocking_mismatches`
  - `Domain Boundary Architect` 增加 `boundary_table / owned_paths_expectation / forbidden_crossings / needs_send_back`
  - `Data/API Architect` 增加 `interface_contracts_required / semantic_fields_required / fallback_source_rules / error_semantics`
  - `Reliability/Security Architect` 增加 `quality_gates / failure_modes / observability_requirements / do_not_regress_rules`
  - `Delivery Architect` 增加 `required_branches / leaf_pattern / scope_contract_requirements / rollback_requirements`
  - `Architecture Integrator` 增加 `approval_verdict / blocking_items / must_fix_before_freeze`
- `ArchitectureViewpointCard` 现在可正式承接：
  - `approval_verdict`
  - `blocking_items`
  - `must_fix_before_freeze`
- `LlmArchitectureStrategy` 新增输出纪律与归一化：
  - 去掉字符串化列表
  - 去掉字面 `\\n`
  - markdown 数组收口为正常 markdown
  - integrator verdict 现在可被结构化解析并回写到 Gate B 文档综合
- `ArchitectureService` 综合层现在会把 integrator 的 verdict、blocking items、must-fix 项显式吸收到：
  - `approval_recommendation`
  - `review_synthesis`
  - `review_risks`
  - `decision_rationale`

- 本轮验证：
  - 待本轮统一验证。

## 2026-04-21

- Gate B 进一步从“结构正确”收口到“审批语言干净且具硬约束”：
  - `ArchitectureDocument` 新增 `architecture_invariants`
  - invariants 会显式写出：
    - approved product modules 是冻结 scope 词表
    - execution modules 必须可追溯回产品模块
    - cross-module coordination 只能走显式接口与批准工件
    - planning 必须拆成 isolated leaf contracts
- `LlmArchitectureStrategy` prompt 现在明确禁止 compiler-like 脏词和重复风险堆叠。
- `ArchitectureService` 的文档综合会主动去重，并清洗：
  - `planning template anchor: ...`
  - `repo_grounded_product_scope_selection`
  这类不该出现在人类审批包里的内部锚点词。
- 这轮修的不是“文案润色”，而是让 Gate B 输出更像正式架构审批文档，而不是中间编译日志。

- 本轮验证：
  - `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev python -m pytest -q tests/architecture/test_service.py tests/planning/test_planning_service.py`
  - `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev ruff check src/codemesh/architecture src/codemesh/planning tests/architecture/test_service.py tests/planning/test_planning_service.py`
  - 结果：通过

## 2026-04-20

- Gate B 对统一终止语义不再只靠散文描述。
- `ArchitectureDocument` 现在可选挂上 canonical `termination_contract`，明确：
  - `completed / review_completed` 的关系
  - canonical fields
  - polling fallback policy
  - source / evidence refs
- `ArchitectureService` 的 Gate B 读面综合也同步吸收这层语义：
  - 架构正文会展示 termination contract
  - Data/API 与 Delivery 角色卡片会明确这不是普通模块图，而是带 shared runtime contract 的架构收敛
- 本轮验证：
  - `uv run pytest tests/architecture/test_service.py tests/planning/test_planning_service.py tests/missions/test_mission_control.py`
  - 结果：通过

## 2026-04-19

- Gate B 的“产品模块 -> 执行模块” traceability 现在已由下游 `ProductExecutionMapping` 工件正式承接。
- `architecture` 层继续负责冻结：
  - `approved_product_modules`
  - `recommended_modules`
  - `module_responsibilities`
  下游再把这些结构收口成可审批的 mapping artifact，而不是在这里偷做执行决策。

- 修正 Gate B 架构语义漂移：
  - `ArchitectureDocument` 现在区分 `approved_product_modules` 与 `recommended_modules`
  - 架构角色卡片不再把执行模块误写成唯一批准模块
- `LlmArchitectureStrategy` prompt 现在会明确要求：
  - 把 `approved_product_modules` 视为冻结的产品 scope anchor
  - 把 `recommended_modules` 视为执行分解
  - 若两者缺少 traceability，必须指出而不是默认放行
- 架构侧 LLM 解析新增字符串化列表归一化，避免 `['a', 'b']` 这种脏字符串直接污染角色结论。
- 本轮验证：
  - `uv run pytest tests/architecture/test_architecture_llm_strategy.py tests/architecture/test_service.py`
  - `uv run ruff check src/codemesh/architecture tests/architecture`
  - 结果：通过

## 2026-04-19

- `Open-Source Leverage Analyst` 已从组织蓝图进入 live `L3` runtime。
- `ArchitectureBundle` 现在固定带 `oss_leverage_memo`，`ArchitectureService` 与 `LlmArchitectureStrategy` 都会先收敛这份工件，再继续构建 `ArchitectureDocument + cards`。
- 架构角色集合已扩成 7 个，Gate B 审批包与相关测试也同步对齐。
- 本轮验证：
  - `uv run pytest tests/architecture/test_service.py tests/architecture/test_architecture_llm_strategy.py`
  - `uv run ruff check src/codemesh/architecture tests/architecture`
  - 结果：通过

## 2026-04-19

- 新增 `LlmArchitectureStrategy`，让 `System Architect / Domain Boundary Architect / Data-API Architect / Reliability-Security Architect / Delivery Architect / Architecture Integrator` 六个 `L3` 角色走真实 AI 调用。
- `ArchitectureService` 现在支持 `strategy` 注入与 `allow_rule_fallback`，主线可以 fail-closed，测试模式仍可显式退回规则收敛。
- `ArchitectureDocument` 继续由 `PlanningService.build_architecture_document()` 提供稳定结构骨架。
- `ArchitectureService` 新增文档综合层，把 `L3` 角色输出写回 `ArchitectureDocument.review_synthesis / approval_recommendation / review_risks`，同时把 `Architecture Integrator` 的结论写入 `decision_rationale`。
- Gate B 读面和风险汇总也已改为直接消费 `ArchitectureDocument` 的正文综合结果，而不只是旁挂 cards。
- 新增测试覆盖：
  - `tests/architecture/test_service.py`
  - `tests/architecture/test_architecture_llm_strategy.py`
- 本轮验证：
  - `uv run ruff check src/codemesh/architecture src/codemesh/app/bootstrap.py tests/architecture/test_service.py tests/architecture/test_architecture_llm_strategy.py tests/app/test_bootstrap.py tests/conftest.py`
  - `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/architecture src/codemesh/app`
  - `uv run pytest -q tests/architecture/test_service.py tests/architecture/test_architecture_llm_strategy.py tests/app/test_bootstrap.py`
  - `uv run pytest --import-mode=importlib -q tests/missions/test_mission_control.py tests/gates/test_gate_service.py tests/api/test_shell.py`
  - 结果：通过

- 新增 `architecture` 模块，作为 `L3` 架构收敛层的正式运行时载体。
- 增加 `ArchitectureRole / ArchitecturePromptContract / ArchitectureViewpointCard / ArchitectureBundle`。
- 增加 `ArchitectureService`，用于从批准后的 `ProductDocument` 生成：
  - `ArchitectureDocument`
  - 架构角色视角卡片
- 当时该模块先走规则化收敛；当前主线已补上真实 AI 角色执行，但正文综合仍保持 deterministic。

## 2026-04-20

- 收口 `L3` 风险语义：
  - `Architecture Integrator` 不再把 `product_document.key_risks / option_memo.risks` 原样抄进自己的 `risks`，避免 `ArchitectureDocument.review_risks` 退化成产品风险的重复副本。
  - 当前 integrator 风险改成 Gate B 真正需要的架构整合风险：映射漂移、未审接口变更、未冻结模块图提前进入 planning。
- 这次改动的目的不是“润色文案”，而是让 `ArchitectureDocument.review_risks` 更像架构审批语义，而不是产品/决策层的重复摘要。
- 本轮验证：
  - `uv run pytest tests/architecture/test_service.py tests/missions/test_mission_control.py -q`
  - `uv run ruff check src/codemesh/architecture/service.py src/codemesh/missions/control.py tests/missions/test_mission_control.py`
  - 结果：通过
