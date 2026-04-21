# execution

职责：承载执行器抽象、执行循环、重试与升级策略，负责把单个任务合同落到代码实现上。

输入：
- `task_contract`
- 代码快照
- 上游摘要上下文

输出：
- `execution_report`
- retry 结果
- escalation 结果

公共 API：
- `AdapterFailureCategory`
- `ExecutorFailureKind`
- `ExecutionRequest`
- `ExecutionReport`
- `ExecutionStatus`
- `ExecutorMode`
- `RetryDirective`
- `CommandRetryPolicy`
- `ExecutionProtocolVersion`
- `CodexCliExecutionScope`
- `CodexCliRequestEnvelope`
- `CodexCliResponseEnvelope`
- `CodexExecutor`
- `UnavailableExecutor`
- `StubExecutor`
- `CommandCodexExecutor`
- `CodexCliExecutor`
- `codex_adapter.main`（`python -m codemesh.execution.codex_adapter`）
- `ExecutionService`
- `is_git_repository`
- `WorkspaceMode`
- `WorkspaceLifecycleStatus`
- `WorkspaceMergeBlockReason`
- `cleanup_task_workspace`
- `mark_task_workspace`
- `mark_task_workspace_merge_blocked`
- `merge_task_workspace`
- `prepare_task_workspace`
- `read_task_workspace_record`
- `write_task_patch`

当前已落地：
- 强类型执行请求与执行报告
- `executor_failure_kind` 机器可读错误分类
- `adapter_failure_category` 机器可读失败大类
- `adapter_retry_count` 机器可读 adapter 重试次数
- `command_timeout`：外部命令超时的稳定失败分类
- `docs_updated` / `unresolved_risks` 协议字段
- `UnavailableExecutor`
- `StubExecutor`
- `CommandCodexExecutor`
- `CodexCliExecutor`
- `codemesh.execution.codex_adapter`：可直接消费 `codemesh.execution.v1` envelope，并真实调用 `codex exec`
- `prepare_task_workspace()`：优先在 git 仓库上创建 task 级 worktree/branch，不可用时回退为目录复制模式，并写入工作区元数据
- `mark_task_workspace()` / `read_task_workspace_record()`：显式写入与读取 workspace 生命周期记录，不再让上层靠“目录还在不在”猜状态
- `WorkspaceRecoveryAction`：把 workspace 当前最合理的恢复动作显式化为稳定枚举
- `cleanup_task_workspace()`：安全清理 task workspace；copy 模式直接删目录，git worktree 模式优先走 `git worktree remove`，并可显式选择是否一并删除 task branch
- `write_task_patch()`：把工作区相对于 `project_root` 的 diff 写到 `.codemesh/patches/<mission>/<task>.patch`，并在提供 tracked scope 时只覆盖合同可见路径
- `ExecutionService.run()`
- `WorkspaceMergeConflictError`
- `merge_task_workspace()`

校验语义：
- 构造期字段不合法通过 Pydantic `ValidationError` 暴露
- 执行器返回错误任务结果等运行时问题通过 `ExecutionError` 在 service 层暴露
- `CommandCodexExecutor` 现在会把启动失败、超时、非零退出、空 stdout、坏 JSON、坏 envelope、坏 report payload 统一翻译成 `blocked` 报告，并稳定写入：
  - 细粒度：`executor_failure_kind`
  - 大类：`adapter_failure_category`
  - adapter 已执行的重试次数：`adapter_retry_count`
- `CommandCodexExecutor` 支持最小 retry policy：
  - `max_retries`
  - `retryable_exit_codes`
  - `retry_on_timeout`
  - `backoff_seconds`
- 默认配置保持兼容：
  - 不传新参数时，不会引入新的 adapter 内部重试
  - `command_timeout` 仍然保持 `retry_directive=retry`
  - 非零退出默认仍然保持 `blocked + escalate`
- 当 timeout 或命中 `retryable_exit_codes` 时，adapter 会在本地重试；最终仍失败时，报告会保留最后一次失败分类，并通过 `adapter_retry_count` 暴露已经尝试过多少次重试
- `CommandCodexExecutor` 继续兼容“直接返回 `ExecutionReport` JSON”与“返回 envelope”的两种外部协议
- `CodexCliExecutor` 使用 `codemesh.execution.v1` 协议，通过 stdin/stdout 发送/接收 envelope，并显式携带结构化 `request + scope`
- `codemesh.execution.codex_adapter` 默认按 `contract + scope` 生成执行 prompt，调用 `codex exec`，并把变更按 `owned_paths + docs` 做围栏校验后回填 `ExecutionReport`
- `codemesh.execution.codex_adapter` 现在会先剥离 `VIRTUAL_ENV / UV_RUN_RECURSION_DEPTH / UV_PROJECT / UV_PROJECT_ENVIRONMENT / PYTHONPATH` 等上游 Python 环境噪声，再把 task workspace 快照到 `/tmp`，只在快照里通过 `uv run --project . --extra dev python -m pytest --import-mode=importlib -q` 运行声明测试，并显式把 snapshot `src/` 绑定到 `PYTHONPATH`、把 `UV_CACHE_DIR` 固定到 snapshot `.uv-cache/`；真实 task workspace 不再被测试副作用污染，也不再串回外层 editable install 或用户主目录缓存
- `build_execution_request()` 现在会在未显式传 mode 时按合同标题推断执行模式：`verify ...` -> `VERIFY`、`review ...` -> `REVIEW`、其余默认 `BUILD`
- `codemesh.execution.codex_adapter` 会对 `VERIFY` 模式追加专门约束：默认把实现源码视为只读，优先补 tests/docs 证据并尽快结束，不再把验证任务当成二次实现任务
- 如果 Codex 返回 0 但没有留下任何 `owned_paths` 或声明 docs 的改动，adapter 会判成 `failed + retry`，而不是把“零交付证据”误记成 succeeded
- 组合根与 CLI 现在都可以显式选择这两条协议：`executor_protocol=raw_request` 走 `CommandCodexExecutor`，`executor_protocol=codemesh_v1` 走 `CodexCliExecutor`
- 当主线没有真实执行器时，runtime 不再回退到 `StubExecutor`；上层会显式收到 `UnavailableExecutor` 产出的 `blocked + escalate`
- `StubExecutor` 成功态只补最小源码/文档骨架，不再伪造 `assert True` 测试文件污染 `tests/`
- 当 runtime 提供 `workspace_root` 时，workflow/pipeline 已经开始按 `TaskContract.merge_policy.requires_isolated_workspace` 决定是否真的物化 task workspace，再把 `ExecutionRequest.codebase_root` 指向该工作区
- 工作区元数据现在显式记录 `workspace_mode` 与 `git_ref`，因此上层能够分辨本次执行是 git worktree 还是复制回退
- copy 模式下不再复制整仓库，而是先以 `owned_paths + readable_paths + docs + tests + runtime files` 为起点，再按仓内 Python import 闭包补齐最小可见工作集
- git worktree 模式现在也会对同一组 `visible_paths` 应用 sparse-checkout；如果 sparse worktree 准备失败，则自动回退到 copy 缩域
- 这层 import 闭包展开只扩大读面，不扩大写面：`owned_paths` 仍然是唯一可回写 scope，execution 只是把同仓依赖读全，避免 task workspace 因缺少内部模块而机械失败
- 工作区记录现在还显式带 `lifecycle_status / workspace_exists / mergeable / merged_paths / finalized_reason / merge_block_reason / merge_block_detail`，因此 execution 本身就能表达“活跃 / 已合并 / merge 阻断保留现场 / 已清理”的状态迁移
- 工作区记录现在还会稳定补出 `recovery_action / openable / retry_safe / cleanup_safe / last_transition_at`，因此 execution 不只表达“状态是什么”，还开始表达“下一步安全动作是什么”
- 工作区记录现在还会补 `recovery_action / openable / retry_safe / cleanup_safe / last_transition_at`，因此 execution 不只知道“现在是什么状态”，还知道“下一步推荐怎么处理”
- cleanup 时会在 workspace 同级目录留下 tombstone 文件（`<task_id>.codemesh-workspace.finalized.json`），这样即使目录已删，上层仍能知道它是“清理过的 workspace”，不是“从未存在过”
- `cleanup_task_workspace()` 是幂等的：workspace 不存在时返回 `False`，不会因为重复清理把主流程打炸
- 当 runtime 同时提供 `patch_root` 时，只有进入隔离工作区的任务才会在执行后生成 patch，并把 `patch_path / patch_empty / patch_changed_files` 回填进 `ExecutionReport`
- patch 生成现在会读取 workspace 元数据里的 `visible_paths`，只对合同可见范围生成 diff；不会再把“未复制进缩域 workspace 的仓库其他文件”误判成删除
- 当隔离工作区准备 merge 回 `project_root` 时，当前实现会先校验 workspace 创建时记录的 `owned_paths` 快照；若 `project_root` 已漂移，则抛出 `WorkspaceMergeConflictError`
- copy 工作区模式下，merge 仍然是把 `owned_paths` 受控回写到 `project_root`
- git worktree 模式下，execution 会先检查 workspace 变更是否仍在 `owned_paths` 内，再把变更提交到 task branch，并尝试把该 branch merge 回 `target_branch`
- 当前 git 自动 merge 的前提是：`project_root` 当前检出的分支必须就是 `target_branch`；否则系统会拒绝自动 merge，交给上层走 `blocked + escalate` 或 `failed + abort`
- 对 git 仓库的 `task_branch` 策略，`merge_task_workspace()` 现在会走真实 git 路径：先检查工作区实际变更是否仍在 `owned_paths` 内，再把 task worktree 的改动提交到 task branch，并在 `project_root` 当前检出的 `target_branch` 上执行受控 `git merge --no-ff --no-edit`
- 如果目标工程当前不在 `target_branch`，或者 git merge 失败，execution 层会给出明确阻断，而不是偷偷切换分支或退回文件级覆盖
- merge 阻断不再只有异常字符串：当前会结构化记录 `project_root_drifted / out_of_scope_changes / target_branch_mismatch / git_merge_failed / invalid_metadata` 等原因，上层可以直接消费这些状态，而不需要解析异常文本
