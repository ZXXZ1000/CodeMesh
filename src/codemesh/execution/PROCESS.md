# PROCESS

## 2026-04-21（StubExecutor 与 branch acceptance / touched-scope QA 对齐）

- 这轮不是放宽 stub，而是让 stub 在隔离测试里至少兑现它自己声称的交付面：
  - 对 owned test 目录会物化真实 branch-level test evidence 文件
  - 对显式 owned test 文件会直接创建对应文件
- `changed_files` 也不再粗暴回报整目录，而是尽量落到具体 Python 文件：
  - source leaf 指向具体 `__init__.py`
  - verify leaf 指向具体 test file
- 这样 repository QA 在 touched-scope 模式下，才能判断“本轮到底动了哪些 Python 文件”，不再把整仓 baseline debt 误算到当前 mission 头上。

## Verification

- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev python -m pytest -q tests/execution/test_execution_service.py tests/missions/test_mission_workflow.py tests/qa/test_repository_checks.py`
- `UV_CACHE_DIR=/tmp/uv-cache uv run --project /Users/zhaoxiang/工作/Play/CodeMesh --extra dev ruff check src/codemesh/execution/service.py src/codemesh/missions/workflow.py src/codemesh/qa/repository_checks.py tests/execution/test_execution_service.py tests/missions/test_mission_workflow.py tests/qa/test_repository_checks.py`
- 结果：通过

## 2026-04-20（workspace visible scope 补齐仓内 Python 依赖闭包）

- 这轮把 B-only 真实执行里的下一个硬阻断钉死了：
  - `T1` 已经过了
  - `T2` 不再死在 sandbox 或 scope guard
  - 但隔离 workspace 只复制 `owned_paths + readable_paths + docs + tests` 时，`qa` 模块内部 import 到 `codemesh.execution.models` 会直接炸
- 问题不在合同写面，而在读面太窄：
  - task 明明只写 `src/codemesh/qa/` 和 `tests/qa/`
  - 但执行与测试需要读取同仓依赖链
  - 如果工作区看不到这些内部模块，Codex 即使写对代码也会被环境机械打回
- 这次修的是 `workspace.py` 的 visible-path 构造逻辑，而不是放宽 merge scope：
  - 先从 `owned_paths + readable_paths + docs + tests` 建初始集合
  - 再扫描这些 Python 文件的仓内 import
  - 把解析到的内部模块按模块边界补进 `visible_paths`
  - 递归直到可见依赖闭包稳定
- 关键约束没变：
  - 只扩大读面，不扩大写面
  - `owned_paths` 仍然是唯一 merge / scope guard 真相源
  - 目标是修掉“读不到同仓依赖”的机械失败，而不是让原子节点跨模块写代码
- 这轮还补了一条直指真故障的回归：
  - 构造最小 `qa -> execution` import 链
  - `prepare_task_workspace()` 之后直接在隔离工作区里验证 `import codemesh.qa`
  - 明确锁住 `src/codemesh/execution/` 会被自动补进 `visible_paths`

## Verification

- `uv run pytest -q tests/execution/test_workspace.py`
- `uv run pytest -q tests/execution/test_execution_service.py tests/missions/test_mission_workflow.py`
- `uv run ruff check src/codemesh/execution/workspace.py tests/execution/test_workspace.py`

## 2026-04-20（隔离验证测试，真正切到临时快照执行）

- B-only 真实 execution 这轮把新的首阻断点踩实了：
  - `CODEX_HOME` 隔离修好后，`T1` 已经能真正进入 Codex 执行
  - 但它随后被 scope guard 拦下，不是因为 qa 代码越界，而是因为工作区里多了 `.codemesh-workspace.json` 和 `src/codemesh/app/*`
- 这两个噪声来源不一样：
  - `.codemesh-workspace.json` 是平台元数据，本来就不该计入合同变更
  - `src/codemesh/app/*` 不是业务越界，而是 `tests/qa` 里 `StubExecutor` 测试在当前 workspace 下运行后生成的副作用文件
- 这轮把 execution 语义收紧成三条硬规则：
  - `codex_adapter` prompt 明确禁止 worker 自行执行声明测试，测试只由 CodeMesh 后置验证负责
  - `_run_declared_tests()` 现在会把当前 task workspace 快照到 `/tmp`，只在快照里运行声明测试；真实 task workspace 不再被测试阶段写入再回滚
  - 测试子进程会显式绑定 snapshot `src/` 到 `PYTHONPATH`，并把 `UV_PROJECT_ENVIRONMENT=.venv`、`UV_CACHE_DIR=<snapshot>/.uv-cache` 固定在 snapshot 内，避免 `uv` 再串回外层 editable install、父虚拟环境或用户家目录缓存
- 同时把 subprocess 环境里的 `VIRTUAL_ENV / UV_RUN_RECURSION_DEPTH / UV_PROJECT / UV_PROJECT_ENVIRONMENT / PYTHONPATH` 等上游 Python 现场剥掉，避免 workspace 内的 `uv run` 又串回外层仓库环境。
- 现在如果 Codex 退出 0，但没有写入任何 `owned_paths` 也没有更新声明 docs，execution 会直接判 `failed + retry`，不再把“零交付证据”误记成 succeeded。
- 同时把默认测试命令改成 `uv run --project . --extra dev python -m pytest --import-mode=importlib -q`，不再假设执行器当前 Python 环境天然带 `pytest`，也不再允许 pytest 通过旧 editable 路径偷看真实仓库源码
- 顺手把 workspace 元数据排除出 changed-path 围栏，避免 `.codemesh-workspace.json` 再制造假阳性

## Verification

- `uv run pytest -q tests/execution/test_codex_adapter.py tests/execution/test_codex_runtime.py tests/diagnostics/test_doctor.py`
- `uv run ruff check src/codemesh/execution/codex_adapter.py src/codemesh/shared/infra/codex_runtime.py tests/execution/test_codex_adapter.py tests/execution/test_codex_runtime.py tests/diagnostics/test_doctor.py`

## 2026-04-20（verify 合同显式切到 VERIFY 模式）

- 这轮不是改 planner，而是把执行语义补回组织设计：
  - `verify ...` 合同不该再伪装成 `build`
  - 上层的 verify 叶子任务仍然会调用真实 Codex，但 prompt 必须明确告诉它这是验证，不是二次开发
- 这次收了两处：
  - `build_execution_request()` 在未显式指定 mode 时，会按合同标题推断 `build / verify / review`
  - `codex_adapter.build_codex_prompt()` 对 `VERIFY` 模式追加更窄的约束：实现源码默认只读，优先补测试/文档证据，不得重新打开产品或架构决策
- 直接效果很明确：
  - `qa` 的 `T1 implement` 真实短回放成功
  - 基于 `T1` 成果的 `T2 verify` 直接短回放也成功，且只改 docs，不再重新发明实现
  - 这说明之前整链拖在 `T2`，不是测试环境又坏了，而是 verify 合同一直被当成 build 发给了原子 executor

## Verification

- `uv run pytest -q tests/execution/test_execution_service.py tests/execution/test_codex_adapter.py tests/missions/test_mission_workflow.py`
- `uv run ruff check src/codemesh/execution/service.py src/codemesh/execution/__init__.py src/codemesh/execution/codex_adapter.py tests/execution/test_execution_service.py tests/execution/test_codex_adapter.py`

## 2026-04-19（StubExecutor 停止生成垃圾测试文件）

- 这次修的不是测试表现，而是执行层的错误默认值：
  - 旧 `StubExecutor` 只要合同把 `tests/` 放进 owned scope，就会自动写出 `def test_stub_execution_placeholder(): assert True`
  - 结果就是仓库里不断长出 `test_*_mission_*` 垃圾文件，既污染 `git status`，也污染 pytest 收集面
- 处理方式很直接：
  - `StubExecutor` 现在只补测试目录骨架，不再物化任何占位测试文件
  - 即使合同显式声明某个测试文件路径，也只创建父目录，不伪造测试内容
- 这让 stub 重新回到它该有的位置：只为隔离单测提供最小脚手架，不假装“测试已经存在”。

## Verification

- `uv run pytest -q tests/execution/test_execution_service.py`
- `uv run ruff check src/codemesh/execution/service.py tests/execution/test_execution_service.py`

## 2026-04-19（StubExecutor 成功态默认补齐 PROCESS 交付证据）

- 这轮没有放宽 `StubExecutor`，反而把它的成功语义继续收紧到测试隔离层也必须像真实交付：
  - 若调用方没有显式传 `docs_updated`
  - 成功态默认至少会回报 `TaskContract.execution_protocol.process_doc_path`
- 原因很简单：`qa` 现在把 `PROCESS.md` 当成强制闭环证据，测试夹具也不能继续伪装成“只改代码就算成功”。

## Verification

- `uv run pytest -q tests/execution/test_execution_service.py tests/qa/test_qa_service.py tests/missions/test_mission_workflow.py`
- 结果：通过

## 2026-04-19（主线默认 fail-closed，不再隐式回退 StubExecutor）

- execution 模块新增 `UnavailableExecutor`：
  - 没有真实执行器时直接产出结构化 `blocked`
  - `retry_directive=escalate`
  - `blocked_reason` 会明确要求调用方配置 `executor` 或 `executor_command`
- 这次没有再给 `StubExecutor` 扩权限，反而把它的职责压回测试隔离层：
  - `StubExecutor` 仍然允许在孤立单测里显式使用
  - 但 `MissionControl / MissionOrchestrator / MissionPipeline` 主链不再偷偷 fallback 到它
- 这让 `T7` 里“默认不是 stub”第一次变成真实代码语义，而不是文档承诺。

## Verification

- `uv run pytest -q tests/execution/test_execution_service.py tests/missions/test_mission_control.py tests/missions/test_mission_pipeline.py tests/missions/test_persistence.py`
- `uv run ruff check src/codemesh/execution src/codemesh/missions`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/execution src/codemesh/missions`

## 2026-04-19（Codex prompt 显式消费结构化上下文合同）

- `codex_adapter.build_codex_prompt()` 现在会把 `TaskContract.context_contract` 明确写进 prompt：
  - `dependency_task_ids`
  - `approved_artifact_refs`
  - `peer chat context is forbidden`
- 这一步不是改文案，而是把 execution worker 的允许上下文机械化：
  - 不再默许“上个任务刚才聊过什么”
  - 不再默许“看到 traceability 就自己猜哪些 artifact 可以读”
- `parse_execution_envelope()` 维持原有兼容，但执行提示面已经切到显式合同语义。

## Verification

- `uv run pytest -q tests/execution/test_codex_adapter.py tests/execution/test_execution_service.py tests/api/test_contract_baseline.py`
- `uv run ruff check src/codemesh/execution/codex_adapter.py tests/execution/test_codex_adapter.py tests/execution/test_execution_service.py tests/api/test_contract_baseline.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/execution/codex_adapter.py`

## 2026-04-19（patch 生成收口到合同可见 scope）

- workspace 缩域之后，旧 `write_task_patch()` 仍然按整仓库做 diff，这会把“没复制进 task workspace 的其他文件”误判成删除。
- 结果不是小问题：
  - `patch_changed_files` 会冒出越界路径；
  - QA 会把这些假删除判成 `changed files escaped allowed scope`；
  - 后续依赖任务被阻断，branch acceptance 也会被连带卡死。
- 这轮把问题修回 execution 语义，而不是在 QA 里放宽围栏：
  - `write_task_patch()` 新增 tracked scope 能力；
  - workflow / pipeline 在生成 patch 时读取 workspace 元数据里的 `visible_paths`；
  - patch 只覆盖合同可见路径，不再把缩域外文件当作删除。
- 顺手把真实 git 仓库路径也补齐：
  - `git worktree` 准备完成后，现在会立刻对 `visible_paths` 应用 sparse-checkout；
  - 如果 sparse worktree 准备失败，会显式清理 worktree / branch，再回退到 copy 缩域，而不是继续把整仓暴露给原子节点。
- 顺手收口一条 CLI 回归：
  - 旧测试靠修改 `src/app.py` 验证 patch 落盘，但这本来就不在默认 contract scope 里；
  - 现已改成修改 `src/codemesh/app/__init__.py`，让公共读面和真实执行围栏一致。

## Verification

- `uv run pytest -q tests/execution/test_patches.py tests/execution/test_workspace.py tests/missions/test_mission_workflow.py`
- `uv run pytest -q tests/missions/test_mission_control.py`
- `uv run pytest --import-mode=importlib -q tests/app/test_bootstrap.py tests/api/test_app.py tests/api/test_cli.py`
- `uv run ruff check src/codemesh/execution src/codemesh/missions tests/execution/test_patches.py tests/execution/test_workspace.py tests/missions/test_mission_workflow.py tests/api/test_cli.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/execution src/codemesh/missions`

## 2026-04-01（修正 StubExecutor 与 branch acceptance 契约错位）

- 全测里真正挂掉的不是 CLI 命令分发，而是默认 `StubExecutor` 和 branch acceptance import smoke 的契约脱节：
  - planner 默认会生成 `PYTHONPATH=src python3 -c "import codemesh.<module>"` 的分支烟测；
  - 但旧 `StubExecutor` 只返回成功报告，不在 `codebase_root` 物化任何包骨架，导致空项目上的默认 happy path 永远卡死在 `executing`。
- 这次没有在 CLI 层打补丁，也没有回退 branch acceptance 的真实验证，而是把问题修回执行器语义：
  - 成功态 `StubExecutor` 现在会在 `codebase_root` 最小物化 `src/codemesh/__init__.py`、模块 `__init__.py`、测试占位文件，以及合同声明的 `README.md / PROCESS.md`。
  - 这样 stub happy path 至少能满足它自己声称完成的最小包面，不再让 Gate B 烟测变成必败局。
- 补齐回归测试，明确验证 stub 成功执行后会落出最小可导入包面。

## Verification

- `PYTHONPATH=src .venv/bin/pytest -q tests/execution/test_execution_service.py`
- `PYTHONPATH=src .venv/bin/pytest -q tests/api/test_cli.py::test_cli_auto_command_surfaces_completed_payload_for_default_happy_path tests/api/test_cli.py::test_cli_drive_command_completes_when_gate_a_and_gate_b_are_approved tests/api/test_cli.py::test_cli_drive_command_prompts_through_gate_b_and_finishes_happy_path tests/api/test_cli.py::test_cli_create_and_gate_commands_resume_persisted_mission tests/api/test_shell.py::test_interactive_start_shell_advances_to_gate_b_pending_after_gate_a_approval`
- `PYTHONPATH=src .venv/bin/pytest -q`

## 本轮推进：真实 Codex 适配器与 E2E 人工审批脚本（2026-03-29）

### 本轮完成内容

- 新增 `codemesh.execution.codex_adapter`：
  - 输入：`codemesh.execution.v1` envelope（兼容原始 `ExecutionRequest`）
  - 执行：真实调用 `codex exec`
  - 输出：结构化 `CodexCliResponseEnvelope(report=ExecutionReport)`
- 适配器新增硬约束与收口语义：
  - 基于 `owned_paths + docs` 的写入围栏校验
  - 越界修改会直接产出 `blocked + escalate`
  - 默认执行声明测试目标；测试失败产出 `failed + retry`
  - 错误分类统一落到 `adapter_failure_category / executor_failure_kind`
- 新增端到端脚本 `scripts/e2e_human_loop.py`：
  - 指定 `project_root / state_root`
  - 自动创建 mission
  - 在 `Gate A/B/C` 逐次停顿并等待人类输入 `approve/revise/reject`
  - Gate A 批准后走 `--executor-command "uv run python -m codemesh.execution.codex_adapter" --executor-protocol codemesh_v1`
  - 结束后输出 mission 状态、文档产出和 runtime 真相源摘要

### 实现说明

- 适配器目标不是替代 `CommandCodexExecutor`，而是提供可直接落地的“真实 Codex 执行单元”。
- 这次优先做“可跑通 + 可审计 + 可阻断”，而不是一次性塞进完整多 agent 决策生成。
- 脚本以 Gate 人工输入为主轴，确保你能真实体验 human-in-loop，而不是只跑 `auto`。

### 测试结果

- `uv run ruff check src/codemesh/execution/codex_adapter.py tests/execution/test_codex_adapter.py` 通过
- `uv run mypy src/codemesh/execution/codex_adapter.py` 通过
- `PYTHONPATH=src uv run pytest -q tests/execution/test_codex_adapter.py` 通过（`6 passed`）

### 阶段性判断

- CodeMesh 现在已经具备“真实 codex 调用 + 人工 Gate 审批 + 产物落盘”的最小端到端测试路径。
- 下一步重点是把该路径在更复杂目标工程下继续做稳（更强的测试执行策略与诊断提示），而不是再扩新概念层。

## 本轮推进：adapter attempts / timeout 机器语义补硬（2026-03-29）

### 本轮完成内容

- `ExecutionReport` 补齐两类稳定 adapter 机器语义：
  - `adapter_attempt_count`：adapter 实际总尝试次数，包含第一次执行
  - `adapter_timeout_seconds`：adapter 生效的 timeout 秒数；未知时保持 `None`
- `CommandCodexExecutor` 现在会在成功和阻断两条路径统一回填 adapter 语义：
  - 成功报告也会带 `adapter_attempt_count`
  - 配置了 `timeout_seconds` 时，成功/失败报告都会带 `adapter_timeout_seconds`
  - 既有 `adapter_retry_count` 继续表示“重试了多少次”，没有改语义
- 保持兼容：
  - 旧字段 `adapter_retry_count / adapter_failure_category / retry_directive / blocked_reason / executor_failure_kind` 保持原样
  - timeout 仍然是 `blocked + retry`
  - non-retryable 非零退出仍然是 `blocked + escalate`
  - 新字段允许为空，避免强迫所有非 command adapter 一次性跟进
- 补齐 execution 回归：
  - 单次成功携带 attempts/timeout
  - timeout / start failure / protocol / exit non-zero 都携带 attempts
  - retry exhausted 会把 `adapter_retry_count` 和 `adapter_attempt_count` 同时锁死
  - “重试后最终成功” 现在有显式覆盖

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest -q tests/execution/test_execution_service.py tests/observability/test_service.py`
- 结果：`41 passed in 0.77s`
- `.venv/bin/ruff check src/codemesh/execution src/codemesh/observability tests/execution/test_execution_service.py tests/observability/test_service.py`
- 结果：通过

### 阶段性判断

- 这轮解决的是“adapter 到底尝试了几次、超时阈值是多少”这两个原来只能靠文本猜的问题。
- 关键点不是多加字段，而是让成功和失败都能被上层机械消费，不再只在 blocked 路径里有机器语义。

## 本轮推进：execution adapter 可靠性收口（2026-03-29）

### 本轮完成内容

- `ExecutionReport` 新增两类 adapter 级机器可读字段：
  - `adapter_failure_category`：把失败收口为 `start_failed / timeout / exit_nonzero / protocol`
  - `adapter_retry_count`：稳定记录 adapter 已执行的重试次数
- 新增 `CommandRetryPolicy`，但没有强推上层改接口；`CommandCodexExecutor` 直接暴露最小可用参数：
  - `max_retries`
  - `retryable_exit_codes`
  - `retry_on_timeout`
  - `backoff_seconds`
- `CommandCodexExecutor` 内部现在有真正的 adapter 重试循环：
  - timeout 可按 `retry_on_timeout` 重试
  - 非零退出可按 `retryable_exit_codes` 重试
  - 启动失败与协议失败不重试，直接阻断
- 保持向后兼容：
  - 不传新参数时，不新增任何 adapter 内部重试
  - timeout 仍然保持 `blocked + retry`
  - 非零退出默认仍然保持 `blocked + escalate`
- 补齐 execution 回归：
  - timeout 触发 retry 后仍失败
  - retryable 非零退出会重试
  - non-retryable 非零退出不会重试
  - 默认配置保持旧行为

### 测试结果

- `.venv/bin/ruff check src/codemesh/execution tests/execution/test_execution_service.py`
- 结果：`All checks passed!`
- `PYTHONPATH=src .venv/bin/pytest -q tests/execution/test_execution_service.py`
- 结果：`19 passed in 0.72s`
- `.venv/bin/mypy src`
- 结果：失败，报错位于 `src/codemesh/missions/workflow.py:497`

### 阶段性判断

- 这轮真正补完的是 adapter 自己的失败闭环，不再把“要不要重试”和“最后怎么坏的”都丢给上层猜。
- `mypy src` 没有全绿，但问题出在 `missions/workflow.py`，而且不在本轮允许修改的边界内；execution 模块本身的 lint 与回归已经通过。

## 本轮推进：执行器超时分类与重试语义（2026-03-29）

### 本轮完成内容

- `ExecutorFailureKind` 新增 `command_timeout`，execution 不再把超时混在一般外部命令失败里。
- `CommandCodexExecutor` 新增可选 `timeout_seconds`，直接透传到 `subprocess.run(...)`，没有引入额外抽象层。
- 单独捕获 `subprocess.TimeoutExpired`，并稳定翻译成：
  - `status=blocked`
  - `executor_failure_kind=command_timeout`
  - `retry_directive=retry`
- 其余既有失败路径保持原语义：启动失败、非零退出、空 stdout、坏 JSON、坏 envelope、坏 payload 仍然是 `blocked + escalate`。
- 新增真实超时回归，用一个真的会 sleep 的子进程验证 timeout 分支，而不是伪造异常对象。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest -q tests/execution/test_execution_service.py`
- 结果：`15 passed in 0.46s`
- `.venv/bin/ruff check src/codemesh/execution tests/execution/test_execution_service.py`
- 结果：`All checks passed!`

### 阶段性判断

- 这轮补的是失败语义，不是新框架。超时现在终于是一个可被 workflow 机械消费的稳定类别，而不是继续让上层解析自然语言。
- 更关键的是，重试语义只对超时放开，没有顺手改坏其他外部命令失败的既有回归。

## 本轮推进：workspace recovery action 正式落地（2026-03-29）

### 本轮完成内容

- 新增 `execute_workspace_recovery_action(...)`，把恢复流程从“读状态”提升到“执行动作”。
- 新增 `WorkspaceRecoveryCommand` 与 `WorkspaceRecoveryError`，恢复动作的输入与失败语义不再靠自由字符串约定。
- `retry` 动作正式收口：
  - 仅允许 `merge_blocked` 且 `merge_block_reason` 为可重试原因
  - 重试前会刷新需要的 metadata（例如 `project_root_drifted` 下的 `base_snapshot`）
  - 实际执行 `merge_task_workspace(...)`，不是只改 metadata
- `cleanup` 动作正式收口：
  - 仅允许 `cleanup_safe` 或终态场景
  - 不安全状态会明确报错，拒绝误清理
- 对外导出补齐：`WorkspaceRecoveryCommand / WorkspaceRecoveryError / execute_workspace_recovery_action` 已加入 execution 公共导出面。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/execution/test_workspace.py -q`
- 结果：通过
- `.venv/bin/mypy src/codemesh/execution`
- 结果：通过

### 阶段性判断

- execution 层的恢复能力从“元数据建议”变成“可执行动作”，为控制面和 CLI/TUI 的恢复闭环提供了稳定底座。

## 本轮推进：merge_blocked 恢复分流（2026-03-28）

### 本轮完成内容

- `workspace._derive_workspace_recovery_fields()` 现在会基于 `merge_block_reason` 做恢复分流，不再把所有 `merge_blocked` 都落成 `manual_intervention`。
- 新增策略：
  - `project_root_drifted / target_branch_mismatch` -> `recovery_action=retry`、`recovery_state=retryable`、`retry_safe=true`
  - `invalid_metadata / out_of_scope_changes / git_merge_failed / unknown` -> `manual_resolution`
- 保持兼容：旧 metadata 继续通过 `read_task_workspace_record()` 自动补齐字段；没有 `merge_block_reason` 的历史记录仍默认走人工介入。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/execution/test_workspace.py -q`
- 结果：通过
- `.venv/bin/mypy src/codemesh/execution/workspace.py`
- 结果：通过

### 阶段性判断

- execution 层现在终于能回答 P2-1 的关键问题：`merge_blocked` 的下一步到底是“重试”还是“人工处理”。

## 本轮推进：workspace 恢复分类补硬（2026-03-28）

### 本轮完成内容

- 在既有 `recovery_action` 之上新增 `WorkspaceRecoveryState`，把 workspace 的恢复语义进一步收成 `live / retryable / manual_intervention / cleanup_ready / finalized` 五类，调用方不必再直接拿 `lifecycle_status` 做流程翻译。
- metadata / tombstone 额外补出 `manual_resolution_required` 与 `terminal`，让 `merge_blocked / cleaned` 这类状态可以被更机械地消费，而不是继续靠字符串约定。
- 保持完全向后兼容：历史 metadata 通过 `read_task_workspace_record()` 回填新字段，不要求迁移旧 state。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/execution/test_workspace.py -q`
- 结果：`14 passed in 0.11s`
- `.venv/bin/mypy src/codemesh/execution`
- 结果：`Success: no issues found in 6 source files`

### 阶段性判断

- 这轮补的不是新流程，而是把“恢复动作”和“恢复状态”拆开：前者回答下一步建议做什么，后者回答当前现场属于哪一类恢复语义。
- 这样 execution 上层即使不接 CLI / API，也能稳定判断一个 workspace 是还能继续开、可以直接重试、必须人工介入、已经可清理，还是已经彻底终态。

## 本轮推进：workspace 恢复语义显式化（2026-03-28）

### 本轮完成内容

- workspace metadata / tombstone 现在会稳定补出 `recovery_action / openable / retry_safe / cleanup_safe / last_transition_at`，不再只告诉上层“状态是什么”，而会额外告诉上层“下一步安全动作是什么”。
- 这条恢复语义对 `active / retained / merged / merge_blocked / cleaned` 五类状态都给出了机械化输出，避免 shell / TUI / HTTP 继续把 lifecycle 当自由文本解释。
- execution 导出面同步补出 `WorkspaceRecoveryAction`，让上层无需硬编码字符串枚举。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/execution/test_workspace.py -q`
- 结果：`14 passed in 0.10s`

### 阶段性判断

- execution 这一轮补的是“恢复语义”，不是再包一层新 git 抽象。这样上层终于能稳定回答“现场该留、该开、该重试还是该清理”，而不是继续把复杂度丢给人猜。

## 本轮推进：workspace 生命周期补上恢复语义（2026-03-28）

- `workspace` metadata / tombstone 现在不只记录生命周期状态，还会补 `recovery_action / openable / retry_safe / cleanup_safe / last_transition_at`，上层终于可以机械判断“该打开、该重试、该人工解决，还是已经可以安全清理”。
- 这轮保持了完全向后兼容：`read_task_workspace_record()` 会对旧 metadata 自动补齐这些字段，不要求历史 state 迁移。
- 对应单测已补：初始化 metadata、merge blocked、merged、cleaned tombstone、legacy metadata 回填都已覆盖。

## 本轮推进：workspace merge 阻断原因结构化（2026-03-28）

### 本轮完成内容

- `WorkspaceLifecycleStatus` 从最小的 `active / merged / cleaned` 扩成了可区分 `merge_blocked` 的读模型，execution 不再把“保留现场”混成普通异常。
- 新增 `WorkspaceMergeBlockReason` 与 `mark_task_workspace_merge_blocked()`，把 `project_root_drifted / out_of_scope_changes / target_branch_mismatch / git_merge_failed / invalid_metadata` 这类失败原因结构化写回 workspace 记录。
- `prepare_task_workspace()` / `merge_task_workspace()` / `cleanup_task_workspace()` 产出的元数据现在统一带 `mergeable / merge_block_reason / merge_block_detail`，上层终于能机械回答“还能不能 merge、为什么不能 merge、最终为什么结束”。
- 对应 execution 回归已补齐：stale workspace、git merge 失败、目标分支不匹配、手工标记 merge_blocked、cleanup tombstone 都会验证新的生命周期字段。

### 测试结果

- `.venv/bin/ruff check src/codemesh/execution tests/execution/test_workspace.py`
- 结果：`All checks passed!`
- `.venv/bin/mypy src/codemesh/execution`
- 结果：`Success: no issues found in 6 source files`
- `PYTHONPATH=src .venv/bin/pytest tests/execution/test_workspace.py -q`
- 结果：`13 passed in 0.11s`

### 阶段性判断

- execution 模块现在不只是“知道 merge 失败了”，而是能稳定表达“为什么失败、工作区该保留还是已收尾、后续还能不能继续 merge”。
- 这一步补完后，上层 mission/control 与未来 TUI 都可以消费同一份机械状态，不必继续解析异常文本猜语义。

## 本轮推进：executor 错误语义结构化（2026-03-28）

### 本轮完成内容

- `ExecutionReport` 新增 `executor_failure_kind`，把启动失败、非零退出、空 stdout、坏 JSON、坏 envelope、坏 report payload 从纯文本 `blocked_reason` 提升成机器可读分类。
- `CodexCliRequestEnvelope.scope` 从松散 dict 收成 `CodexCliExecutionScope`，JSON 形状保持兼容，但协议类型不再靠调用方自己猜键名。
- `CommandCodexExecutor` 现在会尽量把协议错误翻译成受控 `blocked + escalate`，而不是把空 stdout、坏 JSON 一路往上抛。
- 补齐 execution 回归，覆盖启动失败、非零退出、空 stdout、坏 JSON、坏 envelope、cwd 传递与结构化 scope 传递。

### 测试结果

- `.venv/bin/ruff check src/codemesh/execution tests/execution/test_execution_service.py`
- 结果：`All checks passed!`
- `.venv/bin/mypy src/codemesh/execution`
- 结果：`Success: no issues found in 6 source files`
- `PYTHONPATH=src .venv/bin/pytest -q tests/execution/test_execution_service.py`
- 结果：`14 passed in 0.22s`

### 阶段性判断

- `execution` 模块现在开始稳定表达“外部执行器到底怎么坏了”，而不是只留下自然语言错误。
- 这一步是接真实 Codex executor 前必须先补硬的协议底座。

## 本轮推进：workspace 生命周期显式化（2026-03-28）

### 本轮完成内容

- `workspace` 元数据现在显式记录 `lifecycle_status / workspace_exists / merged_paths / finalized_reason`，不再让上层靠“目录还在不在”猜工作区状态。
- 新增 `mark_task_workspace()` 与 `read_task_workspace_record()`，execution 自己就能把 workspace 标成 `active / merged / cleaned`，并读取当前记录。
- `merge_task_workspace()` 成功后会把 workspace 标成 `merged`；`cleanup_task_workspace()` 清理前会先写 tombstone，再删除目录，因此 cleanup 后仍可知道它是一个已经收尾的 workspace。
- `merge_task_workspace()` 现在还会拒绝重复 merge 一个已完成生命周期的 workspace，避免同一工作区被二次合并。

### 测试结果

- `.venv/bin/ruff check src/codemesh/execution tests/execution/test_workspace.py`
- 结果：`All checks passed!`
- `PYTHONPATH=src .venv/bin/pytest -q tests/execution/test_workspace.py`
- 结果：`12 passed in 0.09s`

### 阶段性判断

- `execution` 模块这轮真正补硬的不是“怎么删目录”，而是“workspace 自己如何表达生命周期”。
- 这样后续不论是 workflow 自动 cleanup，还是正式 TUI 展示 task 状态，都有了稳定、可读、可测试的底层记录。

## 本轮推进：workspace cleanup 升格为公共 API（2026-03-28）

### 本轮完成内容

- 把原本藏在 `prepare_task_workspace()` 内部的私有清理逻辑提升成正式 `cleanup_task_workspace()` API。
- 新 API 统一收口 copy workspace 和 git worktree 两种清理路径：copy 直接删目录，git worktree 优先走 `git worktree remove --force`，并可通过 `drop_branch=True` 显式决定是否顺带删除 task branch。
- 这条清理能力是幂等的：workspace 已不存在时直接返回 `False`，不会把上层生命周期管理拖进异常分支。
- `prepare_task_workspace()` 在复用同名工作区时，也已改为调用这条公共 API，不再维护一套私有清理分支。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/execution/test_workspace.py -q`
- 结果：待主线程集成验收

### 阶段性判断

- `execution` 模块现在不只会“创建/合并工作区”，也开始明确承担“如何安全收尾工作区”的职责。
- 剩余风险不在 cleanup API 本身，而在上层 workflow 何时调用、失败后保留多久、以及是否在 merge 成功后自动 drop branch 的产品策略。

## 本轮推进：execution 测试与仓库级 lint 收口（2026-03-28）

### 本轮完成内容

- 收整 `tests/execution/test_execution_service.py` 与 `tests/execution/test_workspace.py` 的长行、git stub 断言和路径变量组织。
- execution 行为本身没有变化，但测试现在更明确地区分了 copy workspace、git worktree 和 merge 冲突三类路径。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `PYTHONPATH=src .venv/bin/pytest tests/execution/test_execution_service.py tests/execution/test_workspace.py -q`
- 结果：通过
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`170 passed in 3.61s`

### 阶段性判断

- `execution` 模块现在不只是功能测试存在，测试文件本身的工程质量也被收口到了可持续维护的状态。

## 本轮推进：正式执行协议进入公共运行时（2026-03-28）

### 本轮完成内容

- `CodexCliExecutor` 不再只是 execution 模块里的一个备用类；CLI/runtime 现在已经能通过 `executor_protocol=codemesh_v1` 真实选中它。
- `raw_request` 与 `codemesh_v1` 两条外部执行协议现在都被产品面承认，组合根、CLI、SDK 文档口径一致。
- `httpx` dev 依赖同步补齐，execution 与 API 的全量集成回归终于能在同一套开发依赖下跑通。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/execution/test_execution_service.py tests/api/test_cli.py tests/app/test_bootstrap.py -q`
- 结果：`31 passed in 1.04s`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 49 source files`

### 阶段性判断

- execution 模块现在已经不只是“协议定义好了”，而是“协议已经被上层产品入口真实消费”。

## 本轮推进：git worktree 真正进入 merge 流程（2026-03-28）

### 本轮完成内容

- `merge_task_workspace()` 现在会先读取工作区元数据；复制型 workspace 继续走目录级回写，而 git worktree 会走真实 git merge 路径。
- git worktree merge 前会检查工作区实际改动是否仍然落在 `owned_paths` 内，避免“合同声明只管一块，branch 却顺手改一片”。
- 如果工作区里存在已修改内容，会先在 task branch 上 `git add -A -- <owned_paths>` 并提交，再在 `project_root` 当前检出的 `target_branch` 上执行 `git merge --no-ff --no-edit <task-branch>`。
- 如果目标工程当前分支不是 `target_branch`，或 merge 失败，执行层会抛 `WorkspaceMergeConflictError`，交给上层 workflow 翻译成 `blocked + escalate` 或 `failed + abort`。
- 新增 execution 单测，覆盖 git worktree merge 成功路径、“目标分支未检出”阻断路径，以及 git merge 失败后的 `merge --abort`。

### 实现说明

- 这里故意没有偷偷帮用户切换 `project_root` 当前分支。CodeMesh 是外置工具，不该在目标工程里做隐式分支跳转。
- v1 的务实策略是：`task_branch` 真正用 git 来合并，但要求 `project_root` 当前已经在目标分支上；否则就明确阻断，等上层或人类决策。
- 这样做比继续“假装是 task branch、实际仍然拷文件”更诚实，也更符合我们对外的产品口径。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/execution/test_workspace.py -q`
- 结果：`8 passed in 0.16s`
- `PYTHONPATH=src python3 -m pytest tests/missions/test_mission_workflow.py tests/api/test_cli.py tests/api/test_shell.py -q`
- 结果：`29 passed in 1.05s`

### 阶段性判断

- execution 模块现在终于把 `task_branch` 从“只负责建 worktree 的名字”推进成了“真实 git merge 行为”。
- 剩余缺口不再是 merge 有没有发生，而是更完整的并发调度、分支生命周期清理和 observability 展示。

## 本轮推进：Codex CLI 协议与 git-aware 工作区（2026-03-28）

### 本轮完成内容

- 新增 `CodexCliExecutor`，把 execution 对外协议正式化为 `codemesh.execution.v1`。
- `CommandCodexExecutor` 保持兼容：外部命令既可以直接返回 `ExecutionReport`，也可以返回带 `report` 的 envelope。
- `prepare_task_workspace()` 现在会先检查 `project_root` 是否为 git 仓库；如果是，并且策略允许，就创建 task 级 git worktree/branch；否则自动回退到目录复制模式。
- 工作区元数据补充了 `workspace_mode` 与 `git_ref`，让上层能知道本次隔离执行到底走了哪条路径。
- 补齐 execution 单测，覆盖 Codex CLI envelope、包裹式响应、git repo 检测，以及 git worktree 路径。

### 实现说明

- 这里先把“真实 Codex 执行器协议”和“真实 git-aware 隔离执行单元”做成 execution 模块自己的稳定接口，不把复杂度泄漏到上层。
- git worktree 这一步是“能用则用，不能用就回退”，因为 target project 不一定总是 git 仓库；执行器不应该因为仓库形态不同就直接瘫掉。
- merge 仍然保持现有的受控行为，不在这一步引入更复杂的 git merge 决策逻辑。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/execution -q`
- 结果：`15 passed in 0.34s`

### 阶段性判断

- execution 模块现在已经不只是“有个通用 command adapter”，而是有了面向 Codex 的正式协议与面向 git 的隔离执行单元。
- 剩余风险主要在上层接入：workflow/pipeline 还没有根据 `workspace_mode` 做更细的 observability 呈现，也还没把 git worktree 的清理/冲突处理提升成更完整的产品策略。

## 本轮推进：workspace merge 冲突受控化（2026-03-28）

### 本轮完成内容

- `prepare_task_workspace()` 现在会把合同里的 `owned_paths` 一起写进工作区元数据，避免 merge 冲突检测脱离 TaskContract。
- `merge_task_workspace()` 保持拒绝 stale workspace 的硬边界；但上层 workflow 不再把这个异常裸抛出去。
- 默认 `conflict_policy=escalate` 时，冲突会被翻译成 `blocked + escalate`；显式 `abort` 时则转成 `failed + abort`。
- 新增 stale workspace 单测，验证项目根目录漂移后 merge 会被拒绝。

### 实现说明

- 冲突本身不是 bug，静默覆盖才是 bug。
- `execution` 模块只负责给出明确的冲突信号与工作区元数据，不偷做上层 phase/gate 决策。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/execution/test_workspace.py tests/missions/test_mission_workflow.py -q`
- 结果：`14 passed in 0.28s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`142 passed in 1.54s`

### 阶段性判断

- `execution` 模块现在不只是“生成工作区和 patch”，也开始稳定地表达 merge 冲突。
- 下一步真正该做的是把目录级 merge 继续推进成 task branch / isolated worktree，而不是再包装一层新名字。

## 本轮推进：`merge_policy` 开始驱动执行隔离（2026-03-28）

### 本轮完成内容

- `prepare_task_workspace()` 现在会把 `merge_strategy / target_branch / branch_name` 写进工作区元数据，不再只有 mission/task 标识。
- `MissionWorkflowService.execute_foundation()` 已经开始按 `TaskContract.merge_policy.requires_isolated_workspace` 决定是否真的物化 task workspace。
- 只有进入隔离工作区的任务才会生成 patch 元数据；关闭隔离时，workflow 会直接使用 `project_root`，并跳过 patch 回填。
- 补齐 workspace 元数据测试，以及“关闭隔离后退回 project_root”的 workflow 回归测试。

### 实现说明

- 这一步还不是完整的 branch/worktree merge 系统，但它已经让 `merge_policy` 真正开始影响执行路径，而不再只是合同里的漂亮字段。
- 先把“进不进隔离工作区”做成可观测行为，比空谈更复杂的 merge 抽象有价值。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/execution/test_workspace.py tests/missions/test_mission_workflow.py -q`
- 结果：`11 passed in 0.12s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`136 passed in 10.36s`

### 阶段性判断

- `execution` 模块现在已经让 `merge_policy` 真实参与执行隔离，而不是只参与合同展示。
- 下一步要继续做的，不是再写一层模型，而是把 branch/worktree 策略推进到真正的合并与冲突处理。

## 本轮 P0-1 收口：外部命令执行器接缝（2026-03-28）

### 本轮完成内容

- 新增 `CommandCodexExecutor`，把真实执行器接入从“概念”推进为正式协议。
- 约定 `ExecutionRequest` 通过 stdin 输入，`ExecutionReport` 通过 stdout JSON 返回。
- 补齐外部命令成功返回与非零退出的测试。

### 实现说明

- `CommandCodexExecutor` 不关心具体外部命令是不是 Codex，只负责收口协议边界。
- 启动失败或外部命令非零退出时，统一产出 `blocked + escalate` 的 `ExecutionReport`，不让上层自己猜退出语义。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/execution/test_execution_service.py -q`，结果 `6 passed in 0.08s`。
- `PYTHONPATH=src python3 -m pytest -q`，结果 `101 passed in 0.46s`。

### 阶段性判断

- `execution` 模块已经不只有 stub，也具备了接真实执行器的正式协议缝。

## 本轮完成内容

- 创建 `ExecutionRequest`、`ExecutionReport`、`ExecutorMode`、`RetryDirective` 等强类型模型。
- 创建 `CodexExecutor` 协议、`StubExecutor` 和 `ExecutionService`。
- 补充 `docs_updated`、`unresolved_risks` 字段，覆盖 worker 完成报告的缺失部分。
- 补充模块 `README.md`、`PROCESS.md` 与 pytest 测试。

## 实现说明

- `ExecutionRequest` 把 task contract 与执行模式绑定起来。
- `ExecutionReport` 收口执行状态、改动文件、测试目标与重试指令。
- `ExecutionReport` 同时记录本轮更新文档和残留风险，避免 worker “绿了就走”。
- `StubExecutor` 让这一层在真实 Codex 对接前也能被端到端测试。
- 明确构造期校验通过 `ValidationError` 暴露，执行器运行时错误通过 `ExecutionError` 暴露。

## 测试结果

- `PYTHONPATH=src python3 -m pytest tests/execution -q` 通过，结果 `4 passed`。

## 阶段性判断

- `execution` 已经脱离纯占位，能够为 `qa` 提供稳定输入。
