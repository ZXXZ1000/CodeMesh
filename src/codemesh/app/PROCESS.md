# PROCESS

## 本轮推进：真实 LLM provider timeout 改成运行时可配（2026-04-20）

### 本轮完成

- `build_default_provider_chain()` 现在支持：
  - `CODEMESH_LLM_TIMEOUT_SECONDS`
  - `CODEMESH_CODEX_TIMEOUT_SECONDS`
  - `CODEMESH_GEMINI_TIMEOUT_SECONDS`
  - `CODEMESH_ANTHROPIC_TIMEOUT_SECONDS`
- 这不是为了“把慢模型永久放宽”，而是为了让 T9-E 这类真实长链测试不再被硬编码的 `300s` 机械打断。
- 优先级很直接：
  - provider-specific timeout
  - 通用 LLM timeout
  - 默认值 `300`

### 测试结果

- `uv run pytest -q tests/llm/test_fallback_provider.py`
- `uv run ruff check src/codemesh/llm/fallback_provider.py tests/llm/test_fallback_provider.py`

## 本轮推进：组合根默认切到真实执行链，禁止主线 stub 回退（2026-04-19）

### 本轮完成

- `build_runtime()` 新增 `execution_mode=env|real|disabled`。
- 默认 `env` 语义现在会装配真实执行链：当调用方没有显式传 `executor_command` 或 `executor` 时，组合根会默认挂上 `CodexCliExecutor(sys.executable -m codemesh.execution.codex_adapter)`。
- pytest 安全模式同步新增 `CODEMESH_USE_REAL_EXECUTION=false`，测试环境下不会误触发真实执行。
- 这一步把 execution 层和 decision/architecture 一样拉回了统一原则：
  - 主线默认真实
  - 测试/开发模式显式关闭
  - 不再靠隐式 stub 伪造完成

### 测试结果

- `uv run pytest -q tests/app/test_bootstrap.py tests/missions/test_mission_control.py tests/missions/test_mission_pipeline.py tests/missions/test_persistence.py`
- `uv run ruff check src/codemesh/app/bootstrap.py tests/app/test_bootstrap.py tests/conftest.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/app/bootstrap.py`
- 结果：通过

## 本轮推进：运行时主线默认切到真实 AI 架构（2026-04-19）

### 本轮完成

- `build_runtime()` 新增 `architecture_mode=env|llm|rule`，并把默认 `env` 语义设为“未设置环境变量时走真实 AI”。
- 当运行时进入 `llm` 模式时，组合根会装配 `LlmArchitectureStrategy(build_default_provider_chain())`，同时关闭 rule fallback，避免 Gate B 主线失败时静默退回假路径。
- pytest 安全模式同步增加 `CODEMESH_USE_LLM_ARCHITECTURE=false`，让回归测试继续固定在显式规则模式。

### 测试结果

- `uv run pytest -q tests/architecture/test_service.py tests/architecture/test_architecture_llm_strategy.py tests/app/test_bootstrap.py`
- `uv run pytest --import-mode=importlib -q tests/missions/test_mission_control.py tests/gates/test_gate_service.py tests/api/test_shell.py`
- `uv run ruff check src/codemesh/architecture src/codemesh/app/bootstrap.py tests/architecture/test_service.py tests/architecture/test_architecture_llm_strategy.py tests/app/test_bootstrap.py tests/conftest.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/architecture src/codemesh/app`
- 结果：通过

### 目标评估

- 组合根现在已经把“L3 架构角色主线默认是真实 AI，rule 只是显式测试/开发模式”这件事装配成了正式运行时行为。

## 本轮推进：组合根接入 ArchitectureService（2026-04-19）

### 本轮完成

- `build_runtime()` 现在会显式装配 `ArchitectureService(planning_service)`。
- `CodeMeshRuntime` 正式暴露 `architecture_service`。
- 这样组合根已经不只持有组织蓝图，也持有 `L3` 架构收敛层的实际运行时服务。

### 测试结果

- `uv run pytest -q tests/app/test_bootstrap.py tests/missions/test_orchestrator.py`
- `uv run ruff check src/codemesh/app/bootstrap.py tests/app/test_bootstrap.py tests/missions/test_orchestrator.py`
- 结果：通过

## 本轮推进：组合根接入 OrganizationService（2026-04-19）

### 本轮完成

- `build_runtime()` 现在会显式装配 `OrganizationService`。
- `CodeMeshRuntime` 正式暴露 `organization_service`，组织蓝图不再只是根 README 里的文字，而是运行时对象。
- 这样后续 `L1-L6` 角色接线时，组合根已经有一份稳定的组织真相源可供 API/CLI/TUI 与控制层读取。

### 测试结果

- `uv run pytest -q tests/app/test_bootstrap.py tests/integration/test_e2e_journey.py`
- `uv run ruff check src/codemesh/app tests/app/test_bootstrap.py tests/integration/test_e2e_journey.py`
- 结果：通过

## 本轮推进：运行时主线默认切到真实 AI 决策（2026-04-19）

### 本轮完成

- `build_runtime()` 新增 `decision_mode=env|llm|rule`，并把默认 `env` 语义改成“未设置环境变量时走真实 AI”。
- 当运行时进入 `llm` 模式时，会装配 `LlmDecisionStrategy(build_default_provider_chain())`，同时关闭 rule fallback，避免主线失败时静默退回假路径。
- `CODEMESH_USE_LLM_DECISION=false` 现在只保留给测试和显式开发模式；pytest 也已默认固定在这个安全模式下，防止回归测试随机漂移。

### 测试结果

- `uv run pytest -q tests/app/test_bootstrap.py tests/diagnostics/test_doctor.py tests/integration/test_e2e_journey.py`
- `uv run ruff check src/codemesh/app/bootstrap.py src/codemesh/diagnostics/doctor.py tests/app/test_bootstrap.py tests/integration/test_e2e_journey.py`
- 结果：通过

### 目标评估

- 组合根现在已经把“真实 AI 是产品主线，rule 只是显式测试模式”这件事装配成了默认行为。

## 本轮补充：组合根接入 repository QA 配置（2026-03-28）

### 本轮完成

- `build_runtime()` 现在显式支持 `repository_check_config`，并把同一份仓库级 QA 配置同时注入 `MissionWorkflowService` 与 `MissionPipelineService`。
- 这意味着组合根已经开始承担“仓库级验收怎么跑”的装配责任，而不是把检查命令散落在 CLI、测试脚本或 workflow 调用方里。
- 根 README、SDK 和开发者 API 文档也同步补齐了这条公共配置路径，避免外部调用方只知道有 `QAService`，却不知道该把真实命令检查从哪里注入。

### 测试结果

- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 49 source files`
- `PYTHONPATH=src .venv/bin/pytest tests/app/test_bootstrap.py tests/missions/test_mission_workflow.py -q`
- 结果：通过
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`178 passed in 2.14s`

### 目标评估

- `app` 组合根现在已经不只负责“把执行器接进来”，也开始负责“把仓库级 QA 装配成一个真实可运行的系统行为”。

## 本轮补充：组合根可显式选择执行协议（2026-03-28）

### 本轮完成

- `build_runtime()` 新增 `executor_protocol`，组合根不再把“外部执行器一定是 raw request 协议”写死。
- 当传入 `executor_command` 时，组合根现在会按 `executor_protocol` 选择 `CommandCodexExecutor` 或 `CodexCliExecutor`。
- `ExecutorProtocol` 作为公共 API 一起导出，调用方不再需要猜字符串魔法值。
- 同步补齐 `httpx` dev 依赖，确保 FastAPI `TestClient` 全量回归能在标准开发环境里直接跑通。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/app/test_bootstrap.py tests/api/test_cli.py -q`
- 结果：`30 passed in 1.05s`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 49 source files`

### 目标评估

- `app` 组合根现在已经开始管理“外部执行器怎么接”这件真正属于装配层的责任，而不是把协议分歧散落在 CLI 或测试脚本里。

## 本轮补充：pipeline 回到统一执行语义（2026-03-28）

### 本轮完成

- `build_runtime()` 现在会把默认执行器同时注入 `MissionControlService` 和 `MissionPipelineService`。
- `MissionPipelineService.run_demo()` 不再把失败或 unresolved risks 伪装成 completed。
- demo pipeline 现在也会 obey `merge_policy`、工作区 patch/merge、以及 `Gate B / Gate C` 停点语义。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/missions/test_mission_pipeline.py tests/app/test_bootstrap.py -q`
- 结果：`6 passed in 0.12s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`142 passed in 1.54s`

### 目标评估

- `app` 组合根不再只把“主控制流”接上真实执行器，demo pipeline 也回到了同一条运行时协议上。

## 本轮补充：project_root 进入组合根（2026-03-28）

### 本轮完成

- `build_runtime()` 升级为 `build_runtime(project_root=..., state_root=...)`。
- `CodeMeshRuntime` 新增 `project_root` 与 `state_root` 字段，外部适配层不必再各自猜路径。
- `MissionWorkflowService` 和 `MissionPipelineService` 会把 `project_root` 继续传给 `ExecutionRequest.codebase_root`，执行器终于能拿到真实工程目录。

### 实现方式

- 不把 `project_root` 偷偷塞在 CLI 私有逻辑里，而是提升为组合根正式参数。
- `state_root` 仍保持可选，避免破坏纯内存 runtime 的旧调用方式。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/app/test_bootstrap.py tests/api/test_cli.py tests/execution/test_execution_service.py tests/missions/test_mission_workflow.py tests/missions/test_mission_control.py -q`，结果 `35 passed in 0.34s`。

### 目标评估

- `app` 模块现在明确掌管“我在操作哪个工程、我把状态写到哪里”这两个运行时根目录，不再只负责“有没有持久化”。

## 本轮 P0-1 收口：持久化组合根（2026-03-28）

### 本轮完成

- `build_runtime()` 升级为 `build_runtime(state_root=...)`。
- 组合根现在会按需装配 `MissionStateRepository`，并把它注入 `MissionControlService`。
- `CodeMeshRuntime` 新增 `state_repository` 字段，CLI 与 Python 调用方都能共享同一套状态根目录。

### 实现方式

- 持久化不是偷偷放到 API/CLI 层，而是作为组合根显式配置项接入。
- `state_root` 未传入时，runtime 仍保持纯内存最小形态，避免破坏现有调用方式。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/app/test_bootstrap.py tests/missions/test_persistence.py -q`，结果 `3 passed in 0.10s`。
- `PYTHONPATH=src python3 -m pytest -q`，结果 `101 passed in 0.46s`。

### 目标评估

- `app` 模块现在不只是骨架装配器，也承担了“内存态 / 可恢复态”两种 runtime 形态的显式切换。

## 本轮完成

- 创建 `app` 模块。
- 提供最小运行时对象 `CodeMeshRuntime`。
- 提供装配函数 `build_runtime()`。
- 将 `GateService` 纳入组合根装配。
- 将 `PlanningService`、`ExecutionService`、`QAService`、`MissionWorkflowService` 纳入组合根装配。
- 将 `DecisionService`、`GovernanceService`、`MissionOrchestrator`、`MissionPipelineService` 纳入组合根装配。
- 将 `MissionControlService` 纳入组合根装配，作为当前 API/CLI 消费的最小 mission 后端。

## 实现方式

- 不在导入时初始化全局对象。
- 用显式函数负责装配，避免隐式副作用。
- 把 `mission_control_service` 暴露在 `CodeMeshRuntime` 上，统一外部适配层的读取入口。

## 测试结果

- 通过运行时装配测试验证核心服务会被正确注入。
- `PYTHONPATH=src python3 -m pytest tests/app tests/api tests/missions -q` 通过，结果 `24 passed`。

## 目标评估

- 当前 `app` 已满足骨架阶段职责：作为组合根而不是业务层。
