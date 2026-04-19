# architecture / PROCESS

## 2026-04-19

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
