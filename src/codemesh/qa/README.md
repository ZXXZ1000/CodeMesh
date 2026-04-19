# qa

职责：承载自动验收、分支验收、整体验收与失败回收判定，负责把执行结果转成可判定的 QA 结论。

输入：
- `execution_report`
- `task_contract`
- `branch_acceptance`

输出：
- `qa_report`
- `branch_acceptance_report`
- `module_delivery_bundle`
- `acceptance_note`

公共 API：
- `CheckResult`
- `CheckStatus`
- `QAReport`
- `QAStatus`
- `ModuleTaskDelivery`
- `ModuleDeliveryBundle`
- `AcceptanceSummary`
- `RepositoryCheckConfig`
- `RepositoryQAReport`
- `RepositoryCheckService`
- `QAService`

当前已落地：
- 执行报告到 QAReport 的最小转换
- `filesystem_scope` 围栏检查：越界改文件会被 QA 直接判 FAIL
- `process_doc_updated` 闭环检查：执行成功但未更新 `TaskContract.execution_protocol.process_doc_path`，会被 QA 直接判 FAIL
- 分支节点到 `BranchAcceptanceReport` 的真实 verify 执行：当所有 child QA 都 PASS 后，`branch_acceptance.acceptance_checks` 会作为命令逐条执行，而不是声明式直接 PASS
- 新增 `ModuleDeliveryBundle`：以 branch 为单位收口 child `execution / qa / branch_acceptance`，输出 `review_findings / send_back_guidance`
- 接受摘要生成
- repository-level 静态检查：测试文件 basename 唯一、禁止 `sys.path` 注入、`__init__.py` 必须声明 `__all__`
- 新增结构化 `RepositoryQAReport`，统一汇总 repository checks 的状态、摘要、检查明细与配置
- 新增可配置检查：Python 文件行数上限（默认 `2000`）与 `domain purity`（默认检查 `domain` 路径下的基础设施导入）
- 新增可选命令化检查：`RepositoryCommandCheck` 可执行 `ruff / mypy / pytest` 一类门禁，并把 `exit_code / stdout / stderr` 结构化挂回 `CheckResult`
- branch verify 现在同样会把 `command / working_directory / exit_code / stdout / stderr` 结构化挂回 `CheckResult`

接入建议：
- 主流程优先调用 `QAService.evaluate_repository(...)`，直接消费 `RepositoryQAReport`
- 若旧代码仍只接受 `tuple[CheckResult, ...]`，可以暂时继续调用 `run_repository_checks(...)`
- `RepositoryCheckConfig` 适合由 runtime 或 Constitution 注入，不要把上限和禁用导入硬编码到 workflow 里
- 命令化检查默认是可选能力；不配置 `command_checks` 时，现有静态检查语义保持不变
- `evaluate_branch_acceptance(...)` 现在支持可选 `working_directory`；不传时回落到当前进程工作目录
- branch verify 的命令按“前缀环境变量 + argv”方式解析，优先支持 `PYTHONPATH=src python -m pytest ...` 这一类可推导命令；child fail / blocked 仍会先短路，不会误执行分支命令
