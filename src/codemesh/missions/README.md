# missions

职责：承载 Mission 的领域模型、状态机与快照逻辑，负责把原始需求与后续阶段性工件串成单一主线。

输入：
- 原始需求
- gate 决策
- 任务树与执行回传事件
- ArtifactStore 中的 mission 级工件

输出：
- Mission snapshot
- Mission timeline events
- Phase 迁移结果
- 对外可读的 Mission 级工件引用
- 可被 API 直接消费的 mission read model

公共 API：
- `Mission`
- `MissionEvent`
- `MissionEventStore`
- `MissionSnapshot`
- `MissionArtifactRefs`
- `MissionRecord`
- `RuntimeHealthReport`
- `MissionService`
- `MissionWorkflowService`
- `MissionPipelineService`
- `MissionOrchestrator`
- `MissionControlService`
- `build_execution_batches`

当前已落地：
- `MissionPhase`
- `MissionStatus`
- `Mission`
- `MissionEvent`
- `MissionEventStore`
- `MissionSnapshot`
- `MissionArtifactRefs`
- `MissionRecord`
- `RuntimeHealthReport`
- `MissionService`
- `MissionWorkflowService`
- `MissionPipelineService`
- `MissionOrchestrator`
- `MissionControlService`
- `build_execution_batches`

说明：
- 最新真相：
  - `Gate B` 已经不再代表“交付批准”，而是 `ArchitectureDocument` 的第二次人工批准停点。
  - `GoalBrief` 现在是 `Gate B approve` 之后才落地的正式执行锚点。
  - post-execution 的风险与 proposal 继续走 `Gate C / governance`。
- `build_execution_batches(contracts)` 是 `missions` 层独立的依赖批次调度帮助函数。它只消费 `TaskContract.depends_on`，输出稳定排序的批次结构 `((contract_a, contract_b), (contract_c,), ...)`，供上层 workflow 在“同批可并行、跨批必须等待”这条规则下自行决定是否并发执行。
- 这个调度函数故意不做真实并发、线程池、工作区物化或 merge 策略，只回答“这一刻哪些任务 ready”。这样上层把执行引擎、workspace 生命周期、QA 围栏接进来时，不会把调度规则和副作用耦在一起。
- 坏输入不会被静默吞掉：缺失依赖会抛 `MissingTaskDependencyError`，环依赖会抛 `CircularTaskDependencyError`，重复 task id 会抛 `DuplicateTaskContractError`。
- `MissionService` 负责 phase / gate 状态迁移。
- `MissionWorkflowService` 负责 foundation 级 planning/execution/qa 子流程。
- `MissionWorkflowService` 现在会按 `TaskContract.merge_policy.requires_isolated_workspace` 决定是否进入 task workspace，并把 patch 产出绑定到隔离执行路径。
- `MissionWorkflowService` 现在已经正式消费依赖批次调度：`prepare workspace` 保持串行，worker phase 只在“启用了隔离 workspace 且同批 `owned_paths` 不重叠”时并发执行，`merge / cleanup / task QA / artifact attach / branch acceptance / repository QA` 一律回到主线程串行提交。
- 当合同直接依赖 branch 节点时，workflow 会先把 branch 展开成叶子依赖用于粗粒度 batching，但真正的放行条件仍然是 branch 的 `COMPOSED_PASS`。也就是说，下游任务不会因为“子叶都跑完了”就越过 branch barrier。
- `MissionWorkflowService` 在隔离工作区 merge 被拒绝时，会按 `conflict_policy` 把任务转成受控结果：默认 `blocked + escalate`，显式 `abort` 时才是 `failed + abort`。无论哪种策略，mission 都会保留在 `executing`，不会再因为未处理异常把整条流程炸掉。
- `MissionOrchestrator` 负责最小主流程编排。
- `MissionPipelineService.run_demo()` 现在也遵循同一套执行完成语义：失败时停在 `executing`，成功但带 unresolved risks 时停在 `gate_c`，不再伪造 completed。
- `MissionControlService` 负责两种控制面：`create_and_run()` 的全自动最小主流程，以及 `create_mission()/decide_gate()` 的分阶段 gate 驱动流程。
- `MissionControlService` 现在支持 `module` 与 `modules` 两类模块偏好入口，并把显式偏好持久化到 `MissionRecord.planning_modules`，供后续跨进程 `gate / resume` 继续使用。
- `MissionControlService` 现在支持 Gate A 的增量 revise 重跑：每次 `REVISE` 都会累积历史 comments，并触发一次新的 `brief/cards/option_memo` 收敛；最新结论会前移到 `artifact_refs`，历史版本仍保留在 `artifact_ids`。
- `MissionControlService` 现在还会把 Gate A / Gate B 的人类审阅主文档落成 Markdown artifact：Gate A 文档聚合 `brief + cards + option_memo + revise guidance`，Gate B 文档聚合 `product_document + architecture_document + goal_brief_preview + architecture cards + gate_b_checklist`。
- `MissionControlService` 现在还会把 `product_execution_mapping` 和 `architecture_document / gate_b_markdown` 一起写入 `MissionArtifactRefs`，Gate B 不再靠临时词表差集判断 traceability。
- Gate A 的 Markdown 工件遵循同一套 revise 版本化规则：当前引用写入 `artifact_refs.gate_a_markdown_id`，历史版本继续保留在 `mission.artifact_ids`，因此 human in loop 可以既看“最新结论”，也追溯“上一次怎么改过来的”。
- `MissionControlService` 当前已经能查询 `brief/cards/option_memo/acceptance/governance/decision_log/failure_registry/proposals`，以及 `artifact_refs/task_tree/task_contracts/execution_reports/qa_reports/branch_acceptance_reports/module_delivery_bundles/task_interventions`，并提供统一 `get_gate_packet()` 审批包读面。
- `MissionControlService` 现在也能查询 `product_document / architecture_document / product_execution_mapping` 三层 Gate B 主工件；后两者在 Gate A 通过后落地，并对旧 mission 提供兼容性回填。
- Gate B approve 之后写出的正式 `GoalBrief` 现在也会显式挂上：
  - `approved_product_modules`
  - `execution_modules`
  - `module_traceability`
  - `product_execution_mapping_ref`
  下游 `TaskContract` 会继续把这条映射链带进 `traceability / context_contract`。
- Gate B checklist 现在会显式区分：
  - 产品批准模块词表是否被架构包保留
  - 执行模块与产品模块之间是否有显式 traceability
- Gate B packet `summary` 与 Markdown `Current Conclusion` 现在都从 checklist 推导，不再写死 “ready for approval: yes”。
- `MissionControlService.get_organization_blueprint()` 现在也已成为正式静态读面；它不依赖 mission 状态，返回 Builder 当前冻结的组织蓝图与角色合同树。
- `MissionControlService.get_brainstorm_markdown()` / `get_gate_markdown()` 提供 Markdown 一等读面；Gate C 会基于当前治理读模型动态渲染，调用方不需要先读 JSON 再自己拼人类可读摘要。
- `MissionControlService` 新增 `record_task_intervention()` 与 `get_task_interventions()`：`skip / abort_branch / retry_with_guidance` 都已进入正式 mission 级干预语义；其中非通过的 `ModuleDeliveryBundle` 还会自动刷新为 `retry_with_guidance` 干预记录，并发出 `module:sent_back` timeline 事件。
- 同一批 automatic send-back 现在还会被机械翻译成 `governance_summary.failures` 里的标准 `FailureRecord`，让更高层不必继续消费 bundle 私有结构就能读取失败语义。
- `MissionControlService` 现在还会暴露 `workspace_protocol_enabled()/list_task_workspaces()/get_task_workspace()`，让 CLI/TUI 可以在不越界读 execution 内部目录结构的前提下，读取真实任务工作区生命周期并打开活跃工作区。
- `MissionControlService.get_upward_review_chain()` 已成为正式读面：会把 `L5 ModuleDeliveryBundle` 继续上卷成 `L4 verification / L3 validation / L2 validation` 三层结构化判断。
- `MissionControlService.get_runtime_health()` 已作为 mission 级诊断读面公开，统一检查 `state.json / operations.jsonl / artifacts / patch / workspace` 一致性，并返回结构化建议动作。
- `list_task_workspaces()` 不再只返回“目录还在”的条目；已 cleanup 的 workspace tombstone 现在也会进入同一读面，调用方可以明确看到 `workspace_exists / lifecycle_status / mergeable / finalized_reason / merge_block_reason`，而不是靠目录是否存在猜测状态。
- `MissionControlService` 现在写入治理失败记录时，会把 `execution_report / qa_report` 的 artifact id 一起挂进 `failure_registry.artifact_refs`，Gate C 不再只看到脱离上下文的失败摘要。
- `MissionControlService` 暴露的 `proposal_id` 现在是稳定内容 ID：同一组 `failure refs + unresolved risks` 重复汇总时不会无意义变号。
- `MissionControlService.get_mission()` 返回 `MissionRecord`，这也是 API `/snapshot` 的后端来源；它不只是一个 `MissionSnapshot`，还带着验收、治理和工件引用视图。
- `MissionControlService.get_gate_packet()` 返回 `GatePacket`，是 API `/gates/{gate_name}` 和 CLI `gate-package` 的后端来源。
- `MissionControlService.get_timeline()` 返回按 `event_id` 排序的 `MissionEvent` 元组，支撑 API `/timeline` 与 `/events`。
- timeline 事件现在会在 payload 里带 `_event_context`，至少统一暴露 `namespace / entity / verb / trace_id`，主流程关键事件还会补 `phase / current_gate / status / task_id / artifact_id`，因此 timeline 开始具备稳定的排障证据链，而不只是字符串日志。
- `MissionEventStore` 按 mission 维护单调递增的 `event_id`，让 API 层可以实现 `Last-Event-ID` 增量回放，以及在游标失效时退化到 snapshot fallback。
- timeline / SSE 现在也是正式 completion hook。关键完成与审批信号固定为：
  - `stage:started`
  - `stage:completed`
  - `artifact:ready`
  - `approval:requested`
  - `approval:resolved`
  - `mission:completed`
- 调用方不应该再靠 `phase / current_gate` 反推“有没有完成”，而应该直接消费 signal payload 中稳定存在的：
  - `summary`
  - `artifact_refs`
  - `next_action`
  - `requires_human`
  - `inspect_target`
  - `api_path`
  以及信号专属字段：`stage_id / stage_kind / gate_id / action / artifact_kind`。
- 正式判定规则也已写死：
  - 阶段完成，以 `stage:completed` 为准。
  - 审批待处理，以 `approval:requested` 为准。
  - 审批已落定，以 `approval:resolved` 为准。
  - mission 真正结束，以 `mission:completed` 为准。
- Gate A 通过后的主流程现在还会额外发出 `workspace:lifecycle` 事件，把 task workspace 的 `lifecycle_status / workspace_exists / mergeable / merge_block_reason` 接进同一条 timeline，前端不需要再单独猜 execution 私有目录状态。
- `MissionWorkflowService` 现在会在叶子任务 QA 通过后，以 `codebase_root` 作为 verify 工作目录执行真实 `branch_acceptance` 命令，生成 `branch_acceptance_report`；`ready_for_gate_b` 绑定到这个真实分支级组合验收，而不是只看叶子结果。
- `MissionWorkflowService` 现在还会执行 scoped repository QA（基于当前 TaskContract 路径集合），写出 `repository_qa_report`，并把结果纳入 `ready_for_gate_b` 判定。
- `MissionControlService` 现在也负责最小 Gate C 审批流：Gate B 批准后若 governance summary 里存在 proposal，则 mission 停在 `gate_c`；调用 `decide_proposal()` 后才会真正完成。
