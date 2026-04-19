# Architecture Guardrails

这份文档记录本轮正式采纳并落到代码里的几条硬约束。

## 1. Task Contract 是唯一 worker 任务包

`TaskContract` 不再只是标题和路径集合。当前它已经显式包含：

- `scope_description`
- `filesystem_scope`
- `import_policy`
- `traceability`
- `execution_protocol`
- `model_tier`
- `merge_policy`

这意味着 worker 拿到的是可执行合同，而不是一句自然语言任务。

## 2. Execution Report 是唯一 worker 完成报告

`ExecutionReport` 当前除了执行结果，还会记录：

- `changed_files`
- `tests_run`
- `docs_updated`
- `unresolved_risks`

这样编排层和 QA 层都能分清“做了什么”和“还没解决什么”。

## 3. Merge Policy 先于并发执行

当前骨架已把 merge policy 类型化为：

- `task_branch`
- `isolated_worktree`

v1 默认 `task_branch -> merge to main -> conflict escalate`。在真实 Codex 接入前，先把协议固定住，避免并发和 retry 直接污染共享工作区。

## 4. ValidationError 和 DomainError 分层

- Pydantic 构造期错误：统一暴露为 `ValidationError`
- service 层业务错误：通过 `PlanningError`、`ExecutionError`、`QAError` 暴露

不要在 model validator 里再混用 domain error。

## 5. Repository QA Checks 必须自动化

当前已落地 3 条 repository-level 检查：

- `test_module_uniqueness`
- `no_syspath_injection`
- `init_exports_check`

它们对应的是这轮真实踩出来的集成问题，而不是理论补丁。

## 6. Model Tier 进入合同，但执行器暂不消费

`TaskContract.model_tier` 已存在，用于为未来真实 Codex 执行器预留能力分层。

当前阶段它只进入合同，不在 runtime 做调度。
