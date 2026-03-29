# CodeMesh TODO

## 当前定位

- **阶段结论**：CodeMesh 现在已经不是 `Phase 1 完成，Phase 2 入口`，而是 **Phase 2 主干已成立，进入最后一层产品收口**。
- **产品形态收口**：当前唯一主线是**单用户 CLI/TUI 工作台**；网页、多用户、SaaS 不进入本轮交付范围。
- **当前已经可交付的边界**：本地可持久化 mission、Gate A/B/C、增量 `REVISE` 重收敛、真实 `branch_acceptance` verify、隔离 workspace / task branch merge、结构化 observability 读面、长期 shell、正式 Textual TUI 最小工作台，已经形成稳定主干。
- **当前还不是的东西**：还不是设计稿里那个“真实多 agent 决策环 + 原生 Codex 执行器 + 完整运行时目录物化”的终局形态；但这不影响单用户 CLI/TUI 主线交付。
- **当前本地校验基线（2026-03-29）**：`ruff check src tests` 通过；`mypy src` 通过；`PYTHONPATH=src pytest -q` 为 `349 passed`。
- **当前主线原则**：先收真实缺口，不继续扩接口表面。凡是不影响“本地可用、可排障、可恢复、可继续迭代”的设计领先项，单独挂到后面的非阻塞清单。

## 已经收掉的主轴

- [x] `MissionStateRepository` 与 `build_runtime(project_root=..., state_root=...)` 已落地，mission 状态、事件、operations、artifacts 已能跨进程恢复。
- [x] Gate A/B/C 已有统一 `GatePacket` 审批包，审批历史与允许动作已经产品化。
- [x] `REVISE` 已是“增量历史 + 最新优先级 + 决策链重跑”，不是覆盖旧结论。
- [x] `branch_acceptance` 已从声明式 gate 升级成真实 verify 合同执行，并进入 `ready_for_gate_b` 判定。
- [x] task workspace / patch / merge policy 已经进入真实实现，copy merge 与 git worktree merge 都有稳定主干。
- [x] workflow 已具备依赖批次调度；同批任务在隔离 workspace 且 `owned_paths` 不重叠时，可并发进入 worker phase；提交面仍串行收口。
- [x] observability 已形成 `operations / operations-summary / operations-diagnosis / operations-traces / operation-trace-tree` 五级读面。
- [x] 运行时目录一致性读面已落地 `runtime-health`（Python/HTTP/CLI/shell/TUI inspect 可读），可直接诊断 `state.json / operations.jsonl / artifacts / patch / workspace` 的一致性。
- [x] observability 已补 mission 级 JSONL 导出（`state_root/missions/<mission_id>/operations.jsonl`），导出失败不会打断主流程。
- [x] shell 与 Textual TUI 都已可用，TUI 已是 `sidebar + main panel + actions + output` 的 mission desk，而不是纯按钮壳。
- [x] 已提供“真实 codex + human-in-loop”端到端联调入口：`codemesh.execution.codex_adapter` + `scripts/e2e_human_loop.py`。
- [x] 根文档已同步到当前实现，特别是 trace 读面、workspace 恢复语义、TUI 主面板模式。
- [x] 根文档已统一回 `CodeMesh` 命名，并把阶段定位收口为“Phase 2 主干已成立，当前处于收口阶段”。
- [x] foundation planner 已升级到混合模板能力：`library_package / backend_crud / cli_tool`，支持 deterministic selector + 显式 `plan_template` 覆盖。
- [x] `plan_template` 已成为产品入口能力：HTTP `POST /missions` 与 CLI `start/auto/drive/create/tui start` 均可指定，并持久化为 mission `planning_template`。
- [x] 决策层已补结构化角色 Prompt Contract（含 `negative_example`），并暴露 `DecisionService.get_prompt_contracts()/get_prompt_contract(role)` 只读接口。

## 当前主线收口顺序

1. `P2-1` 并发 worktree 生命周期与冲突恢复
2. `P2-2` 可观测性深化与错误语义产品化
3. `P2-3` 正式 Textual TUI 从“最小工作台”收成“稳定工作台”

## P2 当前必须收口

### P2-1 并发 worktree 生命周期与冲突恢复

- [x] 把现有隔离执行主干继续推进到“长生命周期可恢复”的终局，而不是停留在“已经能跑”。
- 当前实现：`MissionWorkflowService` 已按 `merge_policy.requires_isolated_workspace` 物化 task workspace；copy workspace 会按 `owned_paths` 目录级 merge；git 仓库上的 `task_branch` 策略会把任务改动提交到 task branch，并在 `project_root` 当前检出的 `target_branch` 上执行真实 `git merge`。workspace 元数据与 tombstone 已稳定给出 `lifecycle_status / recovery_action / recovery_state / openable / retry_safe / cleanup_safe / manual_resolution_required / terminal / last_transition_at`，主流程与控制面已经能稳定区分 `active / retained / merged / merge_blocked / cleaned`，以及 `live / retryable / manual_intervention / cleanup_ready / finalized`。`merge_blocked` 现在还会按冲突原因自动分流：`project_root_drifted / target_branch_mismatch` 走可重试路径，其余原因走人工介入路径。
- 真正还缺的第一件事：把并发批次下的 worktree 生命周期补成“谁创建、谁提交、谁保留现场、谁清理”的机械规则，而不是只有局部函数能判断。
- 真正还缺的第二件事：把 merge 失败后的降级路径补全，包括批次级冲突降级、长生命周期 worker 的回收策略、以及“项目根目录已漂移”后的恢复动作。
- 已收口：`merge_blocked` 之后的人工/自动恢复动作已经有正式接口，不再只有 metadata 提示（HTTP `POST /api/v1/missions/{mission_id}/workspaces/{task_id}/recover`、CLI `mission workspace-recover`、shell `recover-workspace`）。
- 验收标准：执行器只能写 `owned_paths`，越界修改会被 merge 或 QA 明确拒绝。
- 验收标准：并发批次中一个 task 的失败不会静默污染其他 task 的 workspace、branch 或 patch。
- 验收标准：`merge_policy` 必须体现为真实执行行为，不是文档字段。
- 验收标准：成功任务自动 cleanup，失败/blocked/冲突任务保留现场，这条策略要有直接测试覆盖。
- 验收标准：调用方不需要靠“目录还在不在”猜状态；workspace 生命周期必须完全从读面可见。

### P2-2 可观测性深化与错误语义产品化

- [x] 把现有 trace/metrics 读面继续推进到“长期排障真的够用”，而不是只有漂亮的读接口。
- 当前实现：`repository_qa_report` 已是一等工件，并接入 Gate B review package、CLI inspect 与 HTTP `GET /api/v1/missions/{mission_id}/repository-qa-report`；workflow / control 事件已补齐 `task:execution_completed`、`task:qa_verdict`、`branch:composed_*`、`repository:qa_verdict`、`workspace:lifecycle` 等高信号事件，并统一补 `_event_context`。`observability` 模块已经提供 `operations / summary / diagnosis / traces / trace tree`，覆盖 execution、QA、workspace prepare/merge/cleanup 的结构化记录，并补上 mission 级 JSONL 导出。execution 协议层也已经引入 `executor_failure_kind`（含 `command_timeout`）。
- 已收口动作：
  - [x] 给 `recommended_surface -> inspect selector` 建立机械映射和回归测试，避免 diagnosis 推荐面和真实入口漂掉。
  - [x] 把 adapter 级超时、重试、失败分类做深，不再只停留在 workflow / executor 层。
  - [x] 在现有 JSONL exporter 之外补 OTel/exporter 对接口径，形成可外送的 trace/metrics 日志面。
  - [x] `build_runtime(..., operation_exporter=...)` 已支持外部 exporter 注入；若 `state_root` 同时存在，会与 JSONL exporter 并行 fan-out。
- 验收标准：`qa_report`、`branch_acceptance_report`、`decision_log`、`failure_registry`、`operations` 之间能互相追溯，不靠人工猜入口。
- 验收标准：executor 协议错误、外部命令失败、业务 blocked、QA fail 四类问题有稳定且可区分的机器语义。
- 验收标准：adapter 级超时、重试、失败分类边界明确，不把 IO 偶发失败伪装成领域成功。
- 验收标准：关键主流程具备统一事件命名、结构化日志与失败上下文。

### P2-3 正式 Textual TUI 继续向设计稿收敛

- [x] 在不改后端协议的前提下，把正式 Textual TUI 从“最小工作台”推进到“稳定工作台”。
- 当前实现：Textual TUI 已是三栏 mission desk；左栏显示状态与近期 timeline，中栏默认聚焦当前最该看的 gate/task/proposal，右栏显示当前动作，底部保留命令输出与输入。`watch` 已是主面板模式，`back` 可回到默认焦点，`missions / switch <mission_id>` 已进入 presenter 语义。
- 已收口动作：
  - [x] proposal / workspace / repository QA / trace tree 都已进入主面板聚焦与 actions 快捷入口。
  - [x] Textual 交互测试已扩展到主面板模式切换、按钮语义、错误反馈与 workspace recovery 路径。
  - [x] `watch` / `back` 已形成 overlay + 恢复上一个焦点的稳定语义，不再只是文本替换。
  - [x] 保持双入口策略：`start / resume = shell`、`tui start / tui resume = Textual`。当前文档口径已与实现对齐，后续若改默认入口再单独提案。
- 验收标准：TUI 继续消费同一份 mission read model / inspect / events，不自造第二套状态真相源。
- 验收标准：主面板默认聚焦、`watch`、`back`、`inspect`、proposal 决策与 `open-workspace` 的模式切换可预测、可测试。
- 验收标准：CLI / shell / TUI 命令语义保持兼容，不发明第四套交互协议。

## P3 设计领先但不阻塞当前主线

### P3-1 CLI/TUI 产品面补齐

- [x] 把 [产品文档.md](docs/产品文档.md) 里已经定义、但当前还没完全落地的 CLI/TUI 产品面补齐。
- 当前差距：HTTP 已有 mission、gate、proposal、task-tree、task 聚合读面、acceptance、decision-log、failure-registry、repository QA、operations、workspaces、patches、events、codebase、diff、task intervene、mission delete 等主轴；`tasks/{task_id}/intervene` 的 `skip/abort_branch` 已补齐 mission 级 `intervention` 记录、分支终止传播和 Gate B 重评估。剩余差距集中在交互一致性（命令发现性、默认聚焦策略、错误提示统一、长任务输出可读性）与文档口径完全同步。
- 已收口：shell/TUI 已新增 `next` 导航命令（TUI 同步 `Next` 按钮），现在会基于 `phase/gate` 输出带理由的下一步动作，不再只靠用户自己推断。
- 已收口：shell/TUI 错误反馈已统一附带 `hint: run 'next' ...`，用户在失败态可以直接回到引导路径。
- 已收口：`watch` 已支持 `mode=failures` 过滤（`watch [limit|mode] [limit|mode]`），长任务回放可直接聚焦高风险事件。
- 为什么它不阻塞当前主线：当前本地可用链路已经能靠 CLI / shell / TUI + 现有 HTTP 跑通；这些缺口主要影响“好用程度”，不阻塞“可用闭环”。
- 验收标准：产品文档里承诺的 CLI/TUI 高价值能力要么落地，要么明确降级/延后；不允许继续处于“看起来有设计、实际上没有实现”的状态。

### P3-2 运行时目录协议物化

- [ ] 决定是否把 [运行时目录与CLI体验设计.md](docs/运行时目录与CLI体验设计.md) 中更细的目录协议彻底物化。
- 当前差距：实际已经稳定落地的是 `state_root/missions/<mission_id>/state.json`、`workspaces/`、`patches/`，并新增了 `runtime-health` 读面用于一致性诊断；但设计稿中的 `timeline.jsonl`、`gate_a_packet.json`、`decision/`、`planning/`、`execution/`、`governance/`、`notes/mission_summary.md`、`memory/` 等目录/文件并没有完全物化成独立文件层。
- 已收口：新增 `runtime-layout` 读面（HTTP/CLI/shell/TUI 同步），可以机械区分 `state.json` 真相源、`operations.jsonl` 证据日志、`patch/workspace` 派生现场与 `memory` 占位目录。
- 已收口：`mission doctor` 非 JSON 输出已补 `truth=<source_of_truth_keys>`，命令行排障可直接看到恢复真相源提示。
- 为什么它不阻塞当前主线：当前恢复真相源已经足够，过早把所有工件都拆成磁盘文件，容易引入第二套一致性问题。
- 当前边界：`memory/` 继续视为 `v3+` 占位，不在当前收口阶段扩成跨 mission 长期记忆系统。
- 验收标准：如果继续推进，就要明确哪些目录是“真相源”，哪些只是派生缓存；不允许出现多份几乎相同但不知谁为准的持久化副本。

### P3-3 终端 TUI 远端客户端化（冻结研究项）

- [ ] 决定是否把 TUI 从当前的 in-process mission desk，推进成真正基于 `/snapshot + /events` 的远端客户端。
- 当前状态：该项已明确不进入当前产品收口范围。当前主线只做本地单用户 CLI/TUI。
- 为什么冻结：本地开发与自举阶段，in-process TUI 更稳、更容易调试，也更符合当前“单用户工具”定位。
- 未来重启条件：只有当产品目标从“本地单用户工具”升级为“多端客户端”时才重启。

### P3-4 真实多 agent 决策环与 Codex 原生接入

- [ ] 把 [多智能体架构.md](docs/多智能体架构.md) 中领先于当前实现的那一层单独追踪，而不是让它继续混入当前主线 TODO。
- 当前差距：当前 `DecisionService` 仍是规则化/启发式决策服务，不是真正的 `Strategist / Scout / Explorer / Critic / Decider` 多 agent 研究环；当前 `CodexCliExecutor` 也是正式协议接缝，不是“内建、原生、可调度多个 Codex 子执行单元”的最终形态。`coding_constitution`、Import Linter 合同、治理提案自动沉淀进运行时规则，这些也还主要停留在设计层。
- 为什么它不阻塞当前主线：当前目标是把“本地可用的任务驱动决策 + 编排 + 执行 + 验收框架”收稳，不是一次性做完整 AI 组织系统。
- 验收标准：如果启动这条线，必须把“真实调研”“真实多 agent 角色隔离”“真实 Codex 执行器”“Constitution 硬注入”作为一组整体推进，不能只落一个表面角色名。

## P4 后续产品化

### P4-1 稳定外部 SDK 与版本治理

- [ ] 在 P2/P3 主干收稳后，再发布真正可承诺兼容性的独立 SDK 入口。
- 验收标准：存在明确安装方式、初始化方式、mission 发起接口、Gate 决策接口、读模型查询接口与版本策略。
- 验收标准：公共面以 `__init__.py` 导出为准，文档示例与实际可导入 API 一致。
- 验收标准：SDK 版本治理遵循 SemVer，弃用项有过渡期，不拿用户做试验。

### P4-2 部署、权限与租户边界（独立产品线）

- [ ] 仅在未来目标明确切换到多用户/服务化时，再推进部署形态、身份权限与租户隔离。
- 当前边界：本轮交付不包含账号、组织、租户、SaaS 计费等内容。
- 未来重启条件：若转入服务化产品线，需以独立 ADR 明确数据模型与迁移策略，避免反向污染当前单用户 CLI/TUI 内核。
