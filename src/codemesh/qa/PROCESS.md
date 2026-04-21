# PROCESS

## 本轮推进：repository QA 改成 touched-scope fail，baseline debt pass-with-note（2026-04-21）

- `RepositoryCheckService.check_unique_test_basenames(...)` 现在区分两类重复：
  - touched scope 里的重复：`FAIL`
  - touched scope 之外的旧重复：`PASS`，但会明确标注 baseline debt note
- 这一步修的是门禁真相源，不是测试口径装饰。
- 旧行为会让：
  - `tests/app/test_app.py`
  - `tests/api/test_app.py`
  这类历史重复在任何 mission 里都变成硬阻断，哪怕本轮根本没碰这些文件。
- 新行为把仓库债务和本轮责任切开了，QA 终于开始围绕“这轮交付是否越界/退化”判断，而不是永远卡在历史遗留问题上。

### 测试结果

- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev python -m pytest -q tests/qa/test_repository_checks.py tests/qa/test_qa_service.py`
- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev ruff check src/codemesh/qa/repository_checks.py tests/qa/test_repository_checks.py`
- 结果：通过

## 本轮推进：原子执行必须留下 PROCESS.md 闭环证据（2026-04-19）

- `QAService.evaluate_execution(...)` 现在新增 `process_doc_updated` 检查。
- 语义很直接：
  - 执行成功但没有更新 `TaskContract.execution_protocol.process_doc_path`
  - 就不是成功交付，而是 `FAIL`
- 这一步把 `L6` 的“小闭环”从口头要求变成了机器围栏，防止“写了点代码但没留下周期证据”继续混进主线。

### 测试结果

- `uv run pytest -q tests/qa/test_qa_service.py tests/missions/test_mission_workflow.py`
- `uv run ruff check src/codemesh/qa/service.py tests/qa/test_qa_service.py tests/missions/test_mission_workflow.py`
- 结果：通过

## 本轮推进：L5 Module Delivery Bundle 显式化（2026-04-19）

- `qa` 模块新增：
  - `ModuleTaskDelivery`
  - `ModuleDeliveryBundle`
- `QAService` 新增 `compose_module_delivery_bundle(...)`，会按 branch 聚合：
  - child `TaskContract`
  - child `ExecutionReport`
  - child `QAReport`
  - `BranchAcceptanceReport`
- bundle 现在会明确给出：
  - `review_findings`
  - `send_back_guidance`
  - `blocked_reason`
- 这一步把 `L5` 从“只有 branch acceptance”推进到“有显式模块交付工件”，为上层不再直接消费叶子结果打底。

### 测试结果

- `uv run pytest -q tests/qa/test_qa_service.py tests/missions/test_mission_workflow.py tests/missions/test_mission_control.py`
- 结果：通过

### 阶段性判断

- `qa` 现在不只是在做叶子 verdict，也开始承担模块级组合审查职责。
- 但它还只是 `L5` 的工件与判定层；真正自动把 send-back 继续驱动回下层执行，仍然要靠后续 workflow/control 补完。

## 本轮推进：branch acceptance 落成真实 verify 执行（2026-03-28）

- `qa` 模块把 `evaluate_branch_acceptance(...)` 从“把 `acceptance_checks` 原样标成 PASS”升级成了真正执行命令的 verify 子层。
- 保持原有短路语义不变：
  - child QA report 缺失 -> `BLOCKED`
  - child 中存在 `BLOCKED` -> `BLOCKED`
  - child 中存在 `FAIL` -> `FAIL`
  - 只有 child 全部 `PASS` 才会开始执行 branch verify 命令
- branch verify 的命令结果现在结构化记录到 `CheckResult`：
  - `command`
  - `working_directory`
  - `exit_code`
  - `stdout`
  - `stderr`
- 命令执行目录做成了可控且可推导：
  - `evaluate_branch_acceptance(..., working_directory=...)` 可显式指定
  - 不传时默认回落到当前进程工作目录
- 命令解析采用“前缀环境变量 + argv”模型，优先覆盖 `PYTHONPATH=src python -m pytest ...` 这类验收命令，同时保留“命令根本起不来 -> BLOCKED”的语义。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/qa/test_qa_service.py -q`
- 结果：`15 passed in 0.19s`
- `.venv/bin/ruff check src/codemesh/qa tests/qa/test_qa_service.py`
- 结果：待本轮收尾后复验
- `.venv/bin/mypy src/codemesh/qa`
- 结果：`Success: no issues found in 4 source files`

### 阶段性判断

- `branch_acceptance` 现在终于不是“声明式 release gate”了，而是 QA 子层里的真实 verify 行为。
- 这一步没有动 workflow/control/planning，属于纯 QA 增量扩展；主线程后续只需要把更精确的 `project_root/workspace_root` 工作目录传进来，就能把分支级验收真正收口。

## 本轮推进：repository QA 命令化检查（2026-03-28）

- `qa` 模块在不破坏现有 `evaluate_repository(...)` 接口的前提下，新增了可选 `RepositoryCommandCheck`。
- `RepositoryCheckConfig` 现在可以注入 `command_checks` 与 `command_working_directory`，让 repo QA 在静态规则之外，额外执行 `ruff / mypy / pytest` 一类命令门禁。
- `CheckResult` 现在能结构化承载 `command / exit_code / stdout / stderr`，命令失败和命令启动失败不再被压扁成一行字符串。
- 报告总状态现在区分 `pass / fail / blocked`：命令启动失败会得到 `blocked`，普通非零退出则得到 `fail`。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/qa/test_qa_service.py -q`
- 结果：待本轮集成后由主线程统一验收

### 阶段性判断

- `qa` 模块现在已经具备“结构规则 + 命令门禁”双轨能力，主线程后续只需要把工作目录和命令配置接入 workflow 即可。

## 本轮补强：QA 测试断言与 lint 收口（2026-03-28）

- 收整 `tests/qa/test_qa_service.py` 的长行断言和合同构造文字，避免 QA 自己的回归测试继续靠一行塞满信息。
- QA 规则与行为未变，这一轮纯粹是在把护栏测试本身收成更稳定、更可读的形状。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `PYTHONPATH=src .venv/bin/pytest tests/qa/test_qa_service.py -q`
- 结果：通过
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`170 passed in 3.61s`

### 阶段性判断

- `qa` 模块这轮没有扩规则，而是把现有规则的回归表达收口了。

## 本轮推进：repository QA 结构化与可配置化（2026-03-28）

- `qa` 模块新增 `RepositoryCheckConfig` 与 `RepositoryQAReport`，把 repository-level 检查从“零散的 tuple[CheckResult, ...]”升级为可序列化的聚合报告。
- `RepositoryCheckService` 新增两项可配置检查：
  - `python_file_line_limit`，默认上限 `2000`
  - `domain_purity`，默认检查路径片段包含 `domain` 的文件，禁止导入基础设施依赖
- `QAService` 新增 `evaluate_repository(...)` 统一入口；旧的 `run_repository_checks(...)` 仍保留兼容，继续返回 `tuple[CheckResult, ...]`。

## 实现说明

- 这一步的重点不是往主流程里硬塞更多规则，而是先把 `qa` 自己的输出做成稳定协议。
- `RepositoryQAReport` 现在带有：
  - 总体状态 `status`
  - 面向人读的 `summary`
  - 机器可读的 `checks`
  - `checked_at`
  - 当次生效的 `RepositoryCheckConfig`
- `domain_purity` 没有被写死成和当前仓库强绑定的路径规则，而是做成了可配置参数，避免将来主流程接入时又被迫返工。

## 测试结果

- `PYTHONPATH=src python3 -m pytest tests/qa -q`
- 结果：`15 passed in 0.17s`

## 阶段性判断

- `qa` 现在已经不只是“把执行状态翻译成人类可读结论”，而是具备了更稳定的 repository-level 验证协议。
- 主线程后续只需要把 `QAService.evaluate_repository(...)` 接到 workflow/control，就能把这些规则真正纳入 Gate B 或 acceptance 汇总。
- 仍然存在的风险：当前 `domain_purity` 依赖路径片段和导入行文本匹配，足够做 v1 机械护栏，但还不是 AST 级静态分析。
