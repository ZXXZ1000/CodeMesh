# PROCESS

## 本轮推进：Artifact Library + Review / Strategic Validation 读面收口（2026-04-21）

### 本轮完成内容

- HTTP 新增前端稳定读面：
  - `GET /api/v1/missions/{mission_id}/artifact-library`
  - `GET /api/v1/artifacts/{artifact_id}`
  - `GET /api/v1/artifacts/{artifact_id}/versions`
  - `GET /api/v1/artifacts/{artifact_id}/export?format=json|markdown`
  - `GET /api/v1/artifacts/{artifact_id}/diff`
  - `GET /api/v1/missions/{mission_id}/reviews`
  - `GET /api/v1/missions/{mission_id}/strategic-validation`
- `api.schemas` 新增 artifact/review typed schema：
  - `ArtifactLibraryResponse`
  - `ArtifactDetailResponse`
  - `ArtifactVersionsResponse`
  - `ArtifactExportResponse`
  - `ArtifactDiffResponse`
  - `MissionReviewsResponse`
  - `StrategicValidationResponse`
- 这一步把前端之前还得自己拼的三类事情收口成正式合同：
  - artifact 库与版本追踪
  - upward review + governance 聚合摘要
  - strategic validation 结果摘要

### 测试结果

- `uv run pytest tests/api/test_app_observation.py tests/api/test_app_missions.py tests/api/test_app_runtime.py tests/missions/test_mission_control_observation.py -q`
- `uv run ruff check src/codemesh/api src/codemesh/missions/control.py tests/api/test_app.py tests/api/test_app_observation.py tests/missions/test_mission_control_observation.py`
- 结果：通过（`39 passed`，ruff clean）

## 本轮推进：API 全路由真实响应测试 + observation stream sibling routes（2026-04-21）

### 本轮完成内容

- 新增 observation SSE sibling routes：
  - `GET /api/v1/missions/{mission_id}/stages/stream`
  - `GET /api/v1/missions/{mission_id}/artifact-library/stream`
  - `GET /api/v1/missions/{mission_id}/execution/stream`
  - `GET /api/v1/missions/{mission_id}/reviews/stream`
  - `GET /api/v1/missions/{mission_id}/integrity/stream`
- `GET /api/v1/missions/{mission_id}/events` 和上述 stream routes 现在都支持 `?once=true`：
  - 返回一帧合法 `text/event-stream` 响应后主动结束
  - 方便前端预览、合约测试和无长连环境下的 smoke 验证
- `tests/api/test_api.py` 不再是 stub，已经升级成全路由 smoke matrix：
  - 每条公开 API 路由都要有一条真实响应测试
  - 新增 route coverage 断言，后续加新路由不补测试会直接失败

### 测试结果

- `uv run pytest tests/api -q`
- `uv run ruff check src/codemesh/api tests/api`
- 结果：通过（`210 passed`，ruff clean）

## 本轮推进：前端观察 API 第一版 typed read model 收口（2026-04-21）

### 本轮完成内容

- HTTP 新增前端稳定读面：
  - `GET /api/v1/missions/{mission_id}/stages`
  - `GET /api/v1/approvals`
  - `GET /api/v1/approvals/{approval_id}`
  - `GET /api/v1/missions/{mission_id}/execution`
  - `GET /api/v1/missions/{mission_id}/integrity`
- `api.schemas` 新增了前端可消费的 typed schema：
  - `MissionStagesResponse`
  - `ApprovalListResponse`
  - `ApprovalDetailResponse`
  - `MissionExecutionSummaryResponse`
  - `MissionIntegrityResponse`
- 这一步的目标不是再暴露更多底层日志，而是让前端不必继续从 `phase / current_gate / artifact_refs / runtime-health` 自己拼产品对象。

### 测试结果

- `uv run pytest tests/api/test_app_observation.py tests/api/test_app_missions.py tests/api/test_app_runtime.py tests/missions/test_mission_control_observation.py -q`
- `uv run ruff check src/codemesh/api src/codemesh/missions/control.py tests/api/test_app.py tests/api/test_app_missions.py tests/api/test_app_observation.py tests/api/test_app_runtime.py tests/missions/test_mission_control_observation.py`
- 结果：通过（`35 passed`，ruff clean）

## 本轮推进：前端可见 API 面收口为 Mission Control 对象模型（2026-04-21）

### 本轮完成内容

- `api/README.md` 现在不再只罗列底层路由，而是明确区分：
  - 前端主工作台真正该看到的对象模型
  - 当前已有的底层后端基础
  - 仍需包装或重构的产品化读面
- 前端可见面已经正式收口为八组：
  - `Mission`
  - `Approval`
  - `Artifact`
  - `Planning`
  - `Execution`
  - `Review`
  - `Audit`
  - `Integrity`
- 同时把 `operations / workspaces / patches / codebase / diff / runtime-health` 明确降到了 debug / operator 视图，避免主 UI 被运行时细节污染。
- 这一步不是“写说明文档”，而是先把 API 的产品边界冻结下来，后面前端和 read-model 改造都按这份对象模型推进。

### 测试结果

- 文档与 TODO 收口，本轮未执行代码测试。

## 本轮推进：Gate Markdown audit 进入 HTTP / CLI / shell / TUI 正式读面（2026-04-21）

### 本轮完成内容

- HTTP 新增 `GET /api/v1/missions/{mission_id}/gates/{gate_name}/markdown?view=human|audit`。
- CLI `mission gate-package` 新增 `--markdown-view human|audit`，不再只会返回结构化 gate packet。
- CLI `mission inspect` 新增 `gate-markdown-audit` selector；shell 也同步新增同名 inspect 入口。
- 这一步的目的很直接：把 Gate 的人读版和审计版文档都变成正式产品面，而不是只留在 mission control 内部。

### 测试结果

- `UV_CACHE_DIR=/tmp/codemesh-uv-cache uv run pytest tests/api/test_app_missions.py tests/api/test_cli.py tests/tui/test_presenter.py tests/api/test_shell.py`
- `UV_CACHE_DIR=/tmp/codemesh-uv-cache uv run ruff check src/codemesh/api/app.py src/codemesh/api/cli.py src/codemesh/api/services.py src/codemesh/api/shell.py src/codemesh/tui/presenter.py tests/api/test_app.py tests/api/test_app_missions.py tests/api/test_cli.py tests/tui/test_presenter.py tests/api/test_shell.py`
- 结果：通过（123 passed，ruff clean）

## 本轮推进：API / SSE completion hooks 收口为正式产品契约（2026-04-19）

### 本轮完成内容

- `api` 模块文档现在明确把 `/api/v1/missions/{mission_id}/timeline` 与 `/events` 定义为正式 completion / approval hook，而不是辅助日志流。
- 对外信号类型已冻结为：
  - `stage:started`
  - `stage:completed`
  - `artifact:ready`
  - `approval:requested`
  - `approval:resolved`
  - `mission:completed`
- 对外消费规则也已经收口：
  - 等阶段完成，消费 `stage:completed`
  - 等人工审批，消费 `approval:requested`
  - 等审批落定，消费 `approval:resolved`
  - 等 mission 真正结束，消费 `mission:completed`
- 这一步的意义不是“文档更完整”，而是后续产品和外部集成不必继续轮询 `snapshot.phase/current_gate` 猜状态，也不必靠 heartbeat 才能知道流程是否完成。

### 测试结果

- 文档变更；对应代码合同由 `tests/missions/test_mission_control.py` 覆盖 signal 语义。

## 本轮推进：公开 ProductExecutionMapping 读面并接入 shell 摘要（2026-04-19）

### 本轮完成内容

- API 新增 `GET /api/v1/missions/{mission_id}/product-execution-mapping`。
- CLI `mission inspect` 与 shell `inspect` 都新增 `product-execution-mapping` selector。
- shell 的 Gate B 架构摘要现在也会直接显示：
  - `Product-Execution Traceability`
  - `Uncovered Product Modules`
- 这让 Gate B 的 traceability 不再只藏在 markdown 长文里，而是成为标准只读接口和终端摘要的一部分。

### 测试结果

- `uv run pytest -q tests/api/test_app.py tests/api/test_app_missions.py`
- `uv run ruff check src/codemesh/api tests/api/test_app.py tests/api/test_app_missions.py`
- 结果：通过

## 本轮推进：Gate B 读面去假阳性并公开双模块语义（2026-04-19）

### 本轮完成内容

- shell / API 读面不再把 `architecture_document.recommended_modules` 误写成唯一“批准模块”。
- `architecture-document` / Gate B packet 现在会同时暴露：
  - `approved_product_modules`
  - `recommended_modules`
- Gate B `summary` 与 Markdown 结论都改成从 `gate_b_checklist` 推导 readiness，不再硬编码 ready。

### 测试结果

- `uv run pytest tests/api/test_shell.py tests/api/test_app_missions.py`
- `uv run ruff check src/codemesh/api/shell.py tests/api/test_shell.py tests/api/test_app_missions.py`
- 结果：通过

## 本轮推进：upward review chain 进入公开 API / CLI / shell / TUI（2026-04-19）

### 本轮完成内容

- API 新增 `GET /api/v1/missions/{mission_id}/upward-review-chain`。
- CLI `mission inspect` 新增 `upward-review-chain` selector。
- shell / TUI 也已同步补齐同名 inspect 读面。
- 这意味着 `L4 / L3 / L2` 的机械重审结果已经不再只藏在 `MissionControlService` 内部，而是成为正式公开协议。

### 测试结果

- `uv run pytest -q tests/api/test_app_missions.py tests/api/test_cli.py tests/api/test_shell.py tests/tui/test_presenter.py`
- `uv run ruff check src/codemesh/api src/codemesh/tui tests/api/test_app_missions.py tests/api/test_cli.py tests/api/test_shell.py tests/tui/test_presenter.py`
- 结果：通过

## 本轮推进：CLI runtime 读面不再把“未配置执行器”伪装成 stub（2026-04-19）

### 本轮完成内容

- CLI mission payload 的 `runtime.executor` 读面已经不再把 `default_executor is None` 标成 `stub`。
- 当前语义改为：
  - `external_command`
  - `disabled`
  - `unconfigured`
- 这一步没有改 payload schema，但修掉了一个很糟糕的认知错误：以前只要没配执行器，CLI 就会暗示底层有 stub happy path；现在它会如实告诉调用方当前运行时根本没有真实执行器。

### 测试结果

- `uv run pytest -q tests/api/test_cli.py tests/api/test_shell.py tests/api/test_contract_baseline.py`
- `uv run ruff check src/codemesh/api/cli.py tests/api/test_cli.py tests/api/test_shell.py tests/api/test_contract_baseline.py`
- 结果：通过

## 本轮推进：拆分超长 API 测试文件，清除 repository QA 行数阻塞（2026-04-19）

### 本轮完成内容

- 原先承载全部 API 路由断言的 `tests/api/test_app.py` 已拆成：
  - `tests/api/test_app.py`（仅保留 `FakeMissionService / FakeRuntime` 支撑层）
  - `tests/api/test_app_missions.py`
  - `tests/api/test_app_workspace.py`
  - `tests/api/test_app_governance.py`
  - `tests/api/test_app_runtime.py`
- 这次拆分直接消除了 `repository QA` 的 `python_file_line_limit` 失败源，不再让默认 happy path 因测试文件超长停在 `executing`。
- API 测试边界现在也更清楚：基础 mission 读面、workspace/intervention、governance/operations、runtime/SSE 被分到独立文件，后续继续扩展时不需要再往单文件里硬塞。

### 测试结果

- `uv run pytest -q tests/api/test_app_missions.py tests/api/test_app_workspace.py tests/api/test_app_governance.py tests/api/test_app_runtime.py`
- `uv run pytest -q tests/missions/test_mission_control.py tests/gates/test_gate_service.py`
- `uv run pytest -q tests/qa/test_repository_checks.py tests/qa/test_qa_service.py`
- `uv run ruff check tests/api/test_app.py tests/api/test_app_missions.py tests/api/test_app_workspace.py tests/api/test_app_governance.py tests/api/test_app_runtime.py`
- 结果：通过

### 阶段性判断

- repository QA 的真实 blocker 已经清掉，当前默认链路不再因为测试文件行数上限失真。
- 下一阶段不该再浪费在测试文件承载问题上，而应该继续推进 `failure-registry -> L4/L3/L2` 的机械消费链。

## 本轮推进：L5 module bundle 与自动 send-back 进入公开 API 读面（2026-04-19）

### 本轮完成内容

- API 新增 `GET /api/v1/missions/{mission_id}/module-delivery-bundles`，把 `MissionControlService.get_module_delivery_bundles()` 正式暴露给 HTTP / CLI / shell / TUI。
- `GET /api/v1/missions/{mission_id}/tasks/{task_id}` 的聚合详情现在会在 branch 节点上附带 `module_delivery_bundle`，避免调用方自己拼装 `branch_acceptance + child deliveries + task_interventions`。
- `retry_with_guidance` 现在也被文档明确为 mission 级干预语义，而不只是 workspace retry 的别名。
- `failure-registry` 现在也会承接 automatic send-back 生成的标准失败记录，API 调用方不再只能消费 bundle 私有结构。

### 测试结果

- `uv run pytest -q tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py tests/tui/test_presenter.py`
- 结果：通过

### 阶段性判断

- API 现在已经能把 `L5` 的模块审核结果和自动 send-back 上下文完整暴露出来。
- 但它目前仍然只是读面与干预入口，尚未替上层节点自动做下一轮计划/验证动作。

## 本轮推进：Gate B shell 读面对齐架构审批语义（2026-04-19）

### 本轮完成内容

- `InteractiveMissionShell` 的 Gate B 提示不再伪装成“执行完成 / 验收交付”。
- 当前 Gate B 已改成真实架构审批停点，所以 shell 现在展示：
  - `架构摘要`
  - `架构审查清单`
  - `Architecture Roles`
  - `Gate B — 请审批架构`
- 这一步把交互读面重新对齐到了当前 mission 状态机，避免人类在第二次 approve 时看到上一版的交付验收文案。

### 测试结果

- `uv run pytest -q tests/api/test_app.py tests/shell/test_streaming.py tests/tui/test_presenter.py tests/integration/test_e2e_journey.py`
- `uv run ruff check src/codemesh/api/shell.py tests/api/test_app.py tests/shell/test_streaming.py tests/tui/test_presenter.py tests/integration/test_e2e_journey.py`
- `XDG_CACHE_HOME=/tmp/codemesh-cache uv run mypy src/codemesh/api`
- 结果：通过

## 本轮推进：组织蓝图对外读面接入（2026-04-19）

### 本轮完成内容

- API 新增 `GET /meta/organization-blueprint`。
- CLI `mission inspect` 新增 `organization-blueprint` selector。
- shell / TUI 的 inspect selector 也已补齐 `organization-blueprint`。
- 这样组织树、角色合同、审批链和当前 runtime gap 可以直接从系统里读，不需要再人工翻 README 验证。

### 测试结果

- `uv run pytest -q tests/api/test_app.py tests/api/test_cli.py tests/tui/test_presenter.py`
- `uv run ruff check src/codemesh/api src/codemesh/tui tests/api/test_app.py tests/api/test_cli.py tests/tui/test_presenter.py`
- 结果：通过

## 本轮推进：ArchitectureDocument 对外读面接入（2026-04-19）

### 本轮完成内容

- API 新增 `GET /api/v1/missions/{mission_id}/architecture-document`。
- CLI `mission inspect` 新增 `architecture-document` selector。
- shell / TUI 的 inspect selector 也已补齐 `architecture-document`。
- 这样第二层主工件不再只能藏在 mission 内部状态里，人和上层节点都能直接读取它。

### 测试结果

- `uv run pytest -q tests/api/test_app.py tests/api/test_cli.py tests/tui/test_presenter.py`
- `uv run ruff check src/codemesh/api src/codemesh/tui tests/api/test_app.py tests/api/test_cli.py tests/tui/test_presenter.py`
- 结果：通过

## 本轮推进：ProductDocument 对外读面接入（2026-04-19）

### 本轮完成内容

- API 新增 `GET /api/v1/missions/{mission_id}/product-document`，让 Gate A 主工件可以单独读取，不必再从 gate packet 或 markdown 里拆。
- CLI `mission inspect` 新增 `product-document` selector。
- shell / TUI 的 inspect selector 也已补齐 `product-document`，主读面与内部工件命名保持一致。

### 测试结果

- `uv run pytest -q tests/api/test_app.py tests/api/test_cli.py tests/tui/test_presenter.py`
- `uv run ruff check src/codemesh/api/services.py src/codemesh/api/app.py src/codemesh/api/cli.py src/codemesh/api/shell.py src/codemesh/tui/presenter.py tests/api/test_app.py tests/api/test_cli.py tests/tui/test_presenter.py`
- 结果：通过

## 本轮推进：Gate C 审批包对外文档收口（2026-04-17）

### 本轮完成内容

- `api` 模块 README 与项目级 API 文档已同步 Gate C 的正式协议形状。
- `GET /api/v1/missions/{mission_id}/gates/{gate_name}` 现在在文档里明确说明：`gate_c` 对应 `GateCReviewPackage`，字段包含 `goal_brief / brief / acceptance / governance / decision_log / failure_registry / proposals`。
- 文档同时明确 Gate C 的 Markdown 是动态渲染读面，不是单独持久化 artifact。

### 测试结果

- `uv run pytest tests/gates/test_gate_service.py tests/missions/test_mission_control.py tests/api/test_app.py tests/api/test_cli.py tests/integration/test_e2e_journey.py`
- 结果：`137 passed`

### 阶段性判断

- API 对 Gate C 的对外说法现在和运行时行为对齐了，不再让调用方误以为它只是一个空的治理摘要壳。

## 本轮推进：start 首屏自动弹出 Gate A 审批提示（2026-03-31）

### 本轮完成内容

- `InteractiveMissionShell` 新增受控的首屏 Gate 提示能力，但只由 `start` 入口开启，不影响 `resume` 的既有行为。
- 当 mission 在 `Gate A` 等待审批时，shell 在首屏状态摘要后会直接输出审批块：
  - 明确提示当前进入 `Gate A` 审批；
  - 直接显示 markdown 审批报告路径；
  - 明确列出 `approve / revise / reject` 三个下一步动作。
- 报告路径不再要求用户自己推断：
  - 优先根据 `artifact_refs.gate_a_markdown_id` 还原 docs 路径；
  - 如果 `state_root` 位于 `project_root` 下，输出相对路径；
  - 否则保留绝对路径，避免错误“美化”。

### 测试结果

- `UV_CACHE_DIR=/tmp/codemesh-uv-cache uv run ruff check src tests`
- 结果：`All checks passed!`
- `UV_CACHE_DIR=/tmp/codemesh-uv-cache uv run mypy src`
- 结果：`Success: no issues found in 75 source files`
- `PYTHONPATH=src uv run pytest -q tests/api/test_shell.py`
- 结果：通过（33 passed）

### 阶段性判断

- `start` 现在不再把用户扔进一个“知道有 gate 但不知道下一步怎么做”的半成品壳层，而是把 Gate A 的审批动作、证据位置和下一步路径一次说清楚。

## 本轮推进：Markdown inspect 读面（2026-03-29）

### 本轮完成内容

- shell `inspect` 新增 `brainstorm-markdown` 与 `gate-markdown` selector。
- 这两个 selector 优先走 mission service 的 markdown 读面；service 未提供时，返回可读错误并提示 `inspect targets`。
- 输出不再 JSON 字符串化，而是直接原样展示 markdown，方便 human in loop 审批时直接阅读。

### 测试结果

- `PYTHONPATH=src uv run pytest -q tests/api/test_shell.py`
- 结果：通过

### 阶段性判断

- shell 现在已经能把“给机器看的 artifact”与“给人看的审阅文档”分成两条清晰读面，不再强迫用户从 JSON 里自己拼故事。

## 本轮推进：doctor 文本输出补齐真相源提示（2026-03-29）

### 本轮完成内容

- `mission doctor` 在非 JSON 模式下新增 `truth=<source_of_truth_keys>` 输出。
- 诊断命令现在同时回答两件事：
  - 运行时健康度（`severity/summary`）
  - 恢复真相源（例如 `truth=state_json`）

### 测试结果

- `PYTHONPATH=src uv run pytest -q tests/api/test_cli.py`
- 结果：通过

### 阶段性判断

- CLI 排障从“只知道坏没坏”升级到“知道坏没坏 + 知道该信哪份状态”。

## 本轮推进：shell `watch failures` 过滤模式（2026-03-29）

### 本轮完成内容

- `watch` 命令升级为双参数格式：`watch [limit|mode] [limit|mode]`。
- 新增 `mode=failures`，可只回放高风险 timeline 事件。
- 输出头从 `timeline(last=N)` 升级为 `timeline(mode=<mode>,last=N)`，便于复现与排障沟通。

### 测试结果

- `PYTHONPATH=src uv run pytest -q tests/api/test_shell.py`
- 结果：通过

### 阶段性判断

- shell 的长时间线回放从“全量刷屏”升级到“可按风险过滤”，更适合执行期排障。

## 本轮推进：shell 报错统一附带 next/help 引导（2026-03-29）

### 本轮完成内容

- `InteractiveMissionShell.run()` 的异常输出统一增加引导行：
  - `hint: run 'next' for guided actions or 'help' for full commands`
- 与 `next` 命令形成闭环：用户在错误态下可直接回到系统给出的下一步动作路径。

### 测试结果

- `PYTHONPATH=src uv run pytest -q tests/api/test_shell.py`
- 结果：通过

### 阶段性判断

- shell 的错误反馈从“只告知失败”升级为“告知失败 + 给出下一步”。

## 本轮推进：runtime-layout 目录职责读面（2026-03-29）

### 本轮完成内容

- API 新增路由：`GET /api/v1/missions/{mission_id}/runtime-layout`，直接返回运行时目录职责图。
- batch CLI `mission inspect` 新增 target：`runtime-layout`。
- shell/TUI inspect selector 新增：`runtime-layout`（兼容 `runtime_layout`）。
- `MissionApiService` 协议新增 `get_runtime_layout(mission_id)`，确保适配层契约完整。

### 测试结果

- `PYTHONPATH=src uv run pytest -q tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py tests/tui/test_presenter.py`
- 结果：通过

### 阶段性判断

- API 侧不再只告诉用户“有问题”，还告诉用户“哪些路径是恢复真相源，哪些只是辅助证据或执行现场”。

## 本轮推进：shell `next` 导航命令（2026-03-29）

### 本轮完成内容

- `InteractiveMissionShell` 新增 `next` 命令：
  - 输出 `next_phase / next_gate`；
  - 输出带理由的动作序列，而不是只给命令名。
- `help` 与可用命令集合同步纳入 `next`，并保持 `status` 的 `next_actions` 与 `next` 命令一致。
- 动作推导在 gate/执行/治理三个状态下都给出可解释导航，包含 workspace 恢复动作提示。

### 测试结果

- `PYTHONPATH=src uv run pytest -q tests/api/test_shell.py`
- 结果：通过

### 阶段性判断

- shell 入口从“有命令提示”提升到“可解释导航”，更接近单用户产品的日常使用体验。

## 本轮推进：runtime-health API/CLI/shell/TUI 入口对齐（2026-03-29）

### 本轮完成内容

- API 新增路由：`GET /api/v1/missions/{mission_id}/runtime-health`，统一返回 mission 级运行时一致性诊断。
- batch CLI `mission inspect` 新增 target：`runtime-health`。
- batch CLI 新增 `mission doctor [mission_id] [--fail-on-critical]`：
  - 可一次读取一条或全部 mission 的 runtime health；
  - `--fail-on-critical` 支持脚本化守门。
- 交互 shell 新增 selector：`inspect runtime-health`（兼容 `runtime_health`）。
- Textual presenter 新增 selector：`inspect runtime-health`，并可作为主面板稳定焦点。
- `MissionApiService` 协议新增 `get_runtime_health(mission_id)`，保证适配层接口契约完整。

### 测试结果

- `PYTHONPATH=src uv run pytest -q tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py tests/tui/test_presenter.py`
- 结果：通过

### 阶段性判断

- API 侧现在不只有执行/观测读面，也具备“运行时目录一致性诊断”这条排障入口，CLI/shell/TUI 都复用同一协议，不再各自发明检查逻辑。

## 本轮推进：CLI/Shell 命令发现性与错误提示收口（2026-03-29）

### 本轮完成内容

- `InteractiveMissionShell` 增加命令发现增强：
  - 新增 `inspect targets`，可直接列出支持的 inspect selector。
  - `help` 增加 `next_actions` 提示，状态页也输出 `next_actions`，减少“下一步做什么”的认知成本。
  - 支持 `?` 作为 `help` 别名。
  - `watch [limit]` 支持可选最近事件条数，时间线输出增加 `timeline(last=N)` 头部并做 payload 截断，长任务回放可读性更稳。
- 错误可恢复性增强：
  - 未知命令增加“did you mean ...”最近匹配提示，并统一提示 `type 'help' for commands`。
  - 未知 inspect selector 增加最近匹配提示，并统一引导 `inspect targets`。
- 不改 API 协议面，不引入新的 REST 路由；本轮完全是 shell 交互体验收口。

### 测试结果

- `uv run ruff check src tests`
- 结果：`All checks passed!`
- `uv run mypy src`
- 结果：`Success: no issues found in 59 source files`
- `PYTHONPATH=src uv run pytest -q tests/api/test_shell.py`
- 结果：通过（新增回归覆盖 `inspect targets`、命令建议、selector 建议、`watch [limit]`）

### 阶段性判断

- shell 入口从“能用命令”提升到“可探索、可纠错、可引导”，与 P3-1 的单用户 CLI/TUI 收口方向一致。

## 本轮推进：`abort_branch` 分支终止传播接入任务干预（2026-03-29）

### 本轮完成内容

- `invoke_task_intervention(...)` 在 `skip/abort_branch` 路径新增 mission 级干预记录接缝：
  - 先执行 workspace `cleanup` 恢复动作；
  - 再尝试调用 `mission_control_service.record_task_intervention(...)`；
  - 响应新增 `payload.intervention`，统一暴露 `branch_task_id / waived_task_ids / blocked_task_ids / ready_for_gate_b / gate_b_opened`。
- 新增 `GET /api/v1/missions/{mission_id}/task-interventions`，并把任务聚合读面 `GET /tasks/{task_id}` 补上 `task_interventions` 关联视图，方便控制台按任务回看终止传播历史。
- HTTP / batch CLI / shell 三个入口继续复用同一 helper，无新增分叉语义。
- API 假服务与回归测试同步补齐：
  - `test_app.py` 的 `skip/abort_branch` 断言新增 `intervention` 结构；
  - `test_cli.py`、`test_shell.py` 的干预输出断言同步到新字段。

### 测试结果

- `PYTHONPATH=src uv run pytest -q tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py`
- 结果：通过

### 阶段性判断

- `api` 模块的任务干预协议已经从“仅 workspace 动作”升级到“workspace 动作 + mission 级分支终止语义透出”，后续网页工作台可以直接消费 `payload.intervention` 做状态联动。

## 本轮推进：plan_template 产品入口打通（2026-03-29）

### 本轮完成内容

- API `MissionCreateRequest` 新增 `plan_template`（`backend_crud|cli_tool|library_package|contract_freeze`）并由 schema 直接校验非法值。
- `POST /api/v1/missions` 会把 `plan_template` 透传到 mission 控制面，形成持久化的 `planning_template` 偏好。
- CLI `start / auto / drive / create / tui start` 全部新增 `--plan-template` 参数并贯通到运行时服务。
- 默认兼容行为保持不变：不传时仍由 planner 的 deterministic selector 自动选择模板。

### 测试结果

- `PYTHONPATH=src uv run pytest -q tests/api/test_app.py tests/api/test_cli.py`
- 结果：通过

### 阶段性判断

- api 模块现在已经把“混合规划模板能力”提升为可直接被用户操作的产品入口，而不是仅在 planning 内部可见。

## 本轮推进：task intervene 四动作语义补齐（2026-03-29）

### 本轮完成内容

- `POST /api/v1/missions/{mission_id}/tasks/{task_id}/intervene` 现在不再把 `skip/abort_branch` 直接拒绝为 `409`。
- 干预语义从路由层下沉到 `api.services.invoke_task_intervention(...)`，HTTP / batch CLI / 交互 shell 复用同一套规则，避免多入口漂移。
- 当前映射语义：
  - `retry_with_guidance` -> `invoke_workspace_recovery(..., action=\"retry\")`
  - `manual_fix` -> `git apply`（非 git 仓库或空补丁都会返回受控 `409`）
  - `skip` -> `invoke_workspace_recovery(..., action=\"cleanup\")`，返回 `result=task_skipped`
  - `abort_branch` -> `invoke_workspace_recovery(..., action=\"cleanup\")`，返回 `result=branch_abort_recorded`
- CLI 新增 `mission intervene ...`；shell 新增 `intervene ...` 命令，统一接入同一 helper。
- API 测试新增 `skip/abort_branch` 两条回归用例，固定了响应载荷中的 `result` 与 `workspace` 生命周期字段。
- CLI/shell 相关测试口径同步到当前真实流程（Gate A 后可进 `gate_b_pending`，happy path 可直接 completed），避免继续被旧语义误导。

### 测试结果

- `uv run ruff check src tests`
- 结果：通过
- `PYTHONPATH=src uv run pytest -q tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py`
- 结果：通过

### 阶段性判断

- `api` 模块在任务干预面已经从“半可用”升级到“动作完备的受控接口”，后续重点从“有没有动作”转向“branch 级状态机传播是否足够完整”。

## 本轮推进：trace 树与更完整 TUI 交互入口（2026-03-28）

### 本轮完成内容

- API 适配层现在不只暴露 `operations/summary`，还正式暴露 `GET /api/v1/missions/{mission_id}/operations/traces` 与 `.../operations/traces/{trace_id}`。
- batch CLI `mission inspect` 新增 `operations-traces` 与 `operation-trace-tree --trace-id <trace_id>` 读面；shell 与 TUI 也已对齐相同语义。
- Textual TUI 已不再只是“按钮触发命令”：适配层现在支撑 `missions / switch <mission_id> / back` 这类工作台级交互，并允许主面板围绕当前 mission 焦点切换。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/api/test_cli.py tests/api/test_app.py tests/api/test_shell.py tests/tui/test_presenter.py tests/tui/test_cli_tui.py -q`
- 结果：`67 passed in 2.57s`

### 阶段性判断

- `api` 模块现在已经不只是把主流程暴露出来，而是开始承担“用户如何读 trace、如何在工作台里切 mission、如何按同一协议看 shell/TUI/HTTP”这层真正的产品入口职责。

## 本轮推进：正式 TUI / operations summary / gate 入口错误收口（2026-03-28）

### 本轮完成内容

- CLI 正式暴露 `codemesh tui start` / `codemesh tui resume`，`api` 适配层现在已经同时承载 batch、保守 shell 和正式 Textual TUI 三条入口。
- `mission inspect <mission_id> operations-summary` 与 `GET /api/v1/missions/{mission_id}/operations/summary` 已对齐同一份 mission 级 observability 摘要。
- shell 状态面与 TUI presenter 都开始直接显示 `operations total/succeeded/failed/blocked`，不再要求调用方先下钻全量 `operations`。
- `mission gate` 入口现在会先校验 mission 当前等待的 gate，错误情况返回受控 CLI 错误，而不是把内部状态机异常直接抛给用户。
- CLI/shell 回归口径已经更新到真实主流程语义：`stub executor + 空 target project` 默认只推进到 `executing / active`，不会再伪装完成。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/api/test_cli.py tests/api/test_shell.py tests/tui/test_presenter.py tests/tui/test_cli_tui.py -q`
- 结果：`34 passed in 1.45s`

### 阶段性判断

- `api` 模块现在终于把“最小交互壳”和“正式 TUI”分成了两条清晰产品线，同时把 observability summary 和 gate 错误语义都拉到了用户真正能看到的入口上。

## 本轮推进：observability summary 与 trace 过滤读面（2026-03-28）

### 本轮完成内容

- HTTP `GET /api/v1/missions/{mission_id}/operations` 现在支持 `trace_id / span_id / parent_span_id` 过滤，不再只能按 `task/status/module` 粗筛。
- HTTP 新增 `GET /api/v1/missions/{mission_id}/operations/summary`，把 mission 级 observability 汇总正式暴露成公共读面。
- shell / batch CLI / 最小 TUI 的 inspect 语义与这条读面保持一致：`inspect operations_summary` / `mission inspect <mission_id> operations-summary` 读取的是同一份摘要。

### 测试结果

- 待主线程统一与 API / persistence 回归一并验收

### 阶段性判断

- `api` 模块现在终于能同时回答两类问题：`operations` 用来看“发生了什么”，`operations/summary` 用来看“整体健康度怎样”。

## 本轮补充：正式 Textual TUI 最小入口（2026-03-28）

### 本轮完成内容

- `cli.py` 新增 `codemesh tui start "<requirement>" ...` 与 `codemesh tui resume <mission_id> ...` 两个正式入口。
- 新入口通过 `_launch_textual_ui()` 懒加载 `codemesh.tui`，避免普通 batch CLI 和旧 shell 被迫在导入阶段绑定 `textual`。
- 适配层文档已经显式区分：旧 `start / resume` 是纯文本 shell，新 `tui start / resume` 是正式 Textual mission desk。

### 测试结果

- 新增 `tests/tui/test_presenter.py` 与 `tests/tui/test_cli_tui.py`。
- 目标是先把 TUI presenter/state 与 CLI 装配层测住，不要求测试环境真的启动完整 Textual event loop。

### 阶段性判断

- `api` 模块现在已经具备“旧 shell 保守保留、新 Textual TUI 作为正式工作台入口”的双轨适配能力，后续前端体验演进不再需要反复改动底层 mission 协议。

## 本轮推进：workspace 生命周期正式进入 API / CLI 读面（2026-03-28）

### 本轮完成内容

- HTTP 新增 `GET /api/v1/missions/{mission_id}/workspaces` 与 `GET /api/v1/missions/{mission_id}/workspaces/{task_id}`，workspace 生命周期第一次成为正式公共读面，而不是 execution 目录里的私有实现细节。
- CLI `mission inspect <mission_id> workspaces` 已接到同一条读面；shell 也新增 `inspect workspaces`，并会把 `workspace_tasks` 显示成 `task_id(status)`，不再只列裸 task id。
- `open-workspace` 的可见性语义收硬：只有存在可打开的活跃工作区时才显示；如果 mission 下只有 cleaned tombstone，shell 不会再暴露一个注定报错的命令。
- 对应补齐 `test_app.py / test_cli.py / test_shell.py` 与 `test_mission_control.py` 回归，验证 API/CLI/shell 与 mission 读面一致。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/missions/test_mission_control.py tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py -q`
- 结果：`73 passed in 1.34s`
- `.venv/bin/ruff check src/codemesh/missions/control.py src/codemesh/api/app.py src/codemesh/api/cli.py src/codemesh/api/services.py src/codemesh/api/shell.py tests/missions/test_mission_control.py tests/api/test_app.py tests/api/test_cli.py tests/api/test_shell.py`
- 结果：`All checks passed!`

### 阶段性判断

- `api` 模块现在终于能稳定表达“工作区还活着、已经清理、还是只剩 tombstone”这些产品语义，后续 TUI 不需要再靠目录探测和异常字符串猜状态。

## 本轮推进：repository QA 专用读面与 shell inspect 收口（2026-03-28）

### 本轮完成内容

- HTTP 新增 `GET /api/v1/missions/{mission_id}/repository-qa-report`，API 适配层不再要求调用端从 acceptance 或 artifacts 聚合里自己翻仓库级 QA 结果。
- CLI / interactive shell 的 `inspect repository_qa` 已切到这条统一读面；Gate A 通过后，用户可以直接在长期会话里查看仓库级 QA summary，而不是看一堆 task QA 自己拼结论。
- `mission workspace` 的 JSON 读面现在也开始携带可选 `metadata`，只要工作区内存在 `.codemesh-workspace.json`，CLI/API 消费方就不必再自己下钻文件系统解析生命周期信息。
- 同步补齐 `test_app.py`、`test_shell.py` 的回归，验证 Gate A approve 后的 inspect 路径和 API 读面保持一致。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/api/test_app.py tests/api/test_shell.py -q`
- 结果：通过
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`178 passed in 2.14s`

### 阶段性判断

- `api` 模块现在对“仓库级 QA 是一个独立产品对象”这件事终于表述清楚了，前端、CLI、shell 都不必再各自做二次拼装。

## 本轮推进：API 测试契约与 lint 收口（2026-03-28）

### 本轮完成内容

- 收整 `tests/api` 的长行断言、CLI patch 路径计算和 shell 交互用例，避免测试文件本身继续漂成“能跑但很难维护”的状态。
- `test_shell.py` 去掉了 `__import__("json")` 这类临时写法，统一改回显式导入和更短的测试名。
- `test_app.py / test_cli.py / test_contract_baseline.py` 通过局部变量和分段断言把读模型约束写清楚，`ruff` 不再靠忽略规则硬撑。

### 测试结果

- `.venv/bin/ruff check src tests`
- 结果：`All checks passed!`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`170 passed in 3.61s`

### 阶段性判断

- `api` 模块这轮没有新增接口，但把“公共契约测试本身也要可读、可维护”这件事补硬了。

## 本轮推进：CLI 正式暴露 executor protocol（2026-03-28）

### 本轮完成内容

- `mission auto / drive / gate` 现在正式支持 `--executor-protocol raw_request|codemesh_v1`。
- `raw_request` 保持对普通外部命令执行器的兼容；`codemesh_v1` 则把 CLI/runtime 真正接到 `CodexCliExecutor`，不再只是代码里有类、用户却用不到。
- mission payload 现在会回显 `runtime.executor_protocol`，方便 CLI/TUI 和人工排查确认当前会话到底走的是哪条执行协议。
- 同步补齐了根 README、SDK 文档和开发者 API 文档，避免公共口径继续停留在“只有 `--executor-command`，没有协议选择”的旧状态。

### 测试结果

- `PYTHONPATH=src .venv/bin/pytest tests/api/test_cli.py -q`
- 结果：`24 passed in 0.74s`
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`167 passed in 3.20s`

### 阶段性判断

- `api` 模块现在不只是把外部执行器“勉强接进来”，而是开始稳定表达“外部执行器按什么协议吃任务”的产品语义。

## 本轮推进：workspace 打开动作与外置工具口径收口（2026-03-28）

### 本轮完成内容

- 最小长期交互壳现在已经把 `open-workspace <task_id>` 接到真实 workspace 协议。
- shell help / status 会根据 runtime 是否启用 workspace 协议决定是否暴露这个动作，不再给用户一个注定报错的假命令。
- 根 README、SDK 文档、开发者 API 文档同步补齐了 `CodeMesh 本体 vs target project vs state_root` 的产品边界，以及当前自动 merge 的真实前提。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/api/test_shell.py tests/api/test_cli.py -q`
- 结果：`23 passed in 0.49s`

### 阶段性判断

- `api` 模块现在对外暴露的长期交互语义，已经和运行时目录协议真正接上了。
- CLI 不再只是“能看状态、能批 Gate”，也能跳到真实任务工作区做人工核查。

## 本轮推进：CLI/API 多模块入口与坏输入校验收口（2026-03-28）

### 本轮完成内容

- `mission create/auto/drive/start` 现在都支持 `--modules ...`，不再只有单个 `--module`。
- CLI 在入口层新增互斥校验：`--module` 与 `--modules` 不能同时传入。
- HTTP `POST /api/v1/missions` 现在支持 `modules` 字段，并对 `module + modules` 冲突返回 `422`。
- API/CLI 文档同步补齐了显式模块偏好与持久化语义。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/api/test_cli.py tests/api/test_app.py tests/api/test_shell.py -q`
- 结果：`40 passed in 0.74s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`133 passed in 11.87s`

### 阶段性判断

- `api` 模块现在不只是“把多模块能力暴露出去”，还开始在入口层主动拒绝冲突语义，避免把坏输入留给更深层服务猜测。

## 本轮推进：`/events` 升级为进程内实时分发（2026-03-28）

### 本轮完成内容

- `api` 层把 `MissionControlService.subscribe_events()` 接进了 `/api/v1/missions/{mission_id}/events`。
- `/events` 现在不再只返回请求时刻的静态 timeline，而是会先 replay，再继续推送 live events。
- 保留了原有 `Last-Event-ID` 回放与 snapshot fallback 语义，不破坏已冻结的公共契约。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/missions/test_events.py tests/api/test_app.py tests/api/test_contract_baseline.py -q`
- 结果：`26 passed in 0.42s`

### 阶段性判断

- `api` 模块现在已经具备当前产品面所需的最小实时事件通道，不再只是“把 timeline 序列化成 SSE 文本”。

## 本轮推进：最小长期交互式 CLI shell（2026-03-28）

### 本轮完成内容

- 新增 `codemesh start "<requirement>"` 与 `codemesh resume <mission_id>`，API 适配层不再只有 batch mission driver，也开始承载长期会话入口。
- 新增 `InteractiveMissionShell`，当前支持 `status / inspect <artifact> / approve / revise <comments> / reject <comments> / approve-all / reject-all / watch / quit`。
- 交互壳默认消费现有 `MissionControlService.get_*` 读面和 Gate 决策写面，没有再发明第二套前端状态协议。
- 补齐 shell/CLI 回归测试，验证 start/resume、Gate A/B 推进、brief/gate_packet inspect。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/api/test_shell.py tests/api/test_cli.py tests/api/test_app.py -q`
- 结果：`33 passed in 0.48s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`118 passed in 0.70s`

### 阶段性判断

- `api` 模块现在已经从“纯 batch driver”推进到“batch + 最小长期交互壳”并存。
- 这一步先把交互语义做实，后续再替换成更完整的 Textual/TUI，不会把产品绑死在 UI 框架选型上。

## 本轮推进：patch 工件正式接入 API 公共面（2026-03-28）

### 本轮完成内容

- `MissionControlService.get_patch()` 已被 API 适配层正式消费。
- HTTP 新增 `GET /api/v1/missions/{mission_id}/patches/{task_id}`。
- CLI 新增 `codemesh mission patch <mission_id> <task_id>`，非 `--json` 模式直接输出 unified diff 原文。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/api/test_cli.py tests/api/test_app.py -q`
- 结果：`30 passed in 0.37s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`118 passed in 0.70s`

### 阶段性判断

- patch 已经不再是 execution 层私有文件，而是 `api` 模块承诺暴露的正式 artifact 读面。

## 本轮 P0-2 收口：统一 Gate 审批包（2026-03-28）

### 本轮完成内容

- 新增 `GET /api/v1/missions/{mission_id}/gates/{gate_name}`，把 Gate A/B/C 审批输入收口成统一 `GatePacket` 读面。
- CLI 新增 `codemesh mission gate-package <mission_id> <gate_name>`，命令行也能直接读取审批包。
- 同步 `api` 模块 README 与项目级 API 文档，避免继续让调用端自己拼审批输入。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/api/test_app.py tests/api/test_cli.py -q`，结果 `24 passed in 0.34s`。
- `PYTHONPATH=src python3 -m pytest -q`，结果 `101 passed in 0.46s`。

### 阶段性判断

- `api` 模块现在已经同时暴露 Gate 决策写入口和 Gate 审批包读入口，前后端协议更对称了。

## 本轮治理与 Gate C 收口（2026-03-28）

### 本轮完成内容

- 同步 `api` 模块文档到当前治理产品面，补齐 `/governance`、`/decision-log`、`/failure-registry`、`/proposals`、`/proposals/{proposal_id}/decision`。
- 收口 Gate C 语义：Gate B 后若 governance proposal 存在，则 mission 停在 `gate_c`，proposal 决策完成后才 completed。

### 测试结果

- `PYTHONPATH=src python3 -m pytest -q`
- 结果：`82 passed in 0.34s`

## 本轮文档同步（2026-03-28）

### 本轮完成内容

- 同步 `api` 模块 README 与项目级 API 文档，补齐 `/api/v1/missions/{mission_id}/snapshot`、`/timeline`、`/events` 三条路由说明。
- 记录 `/events` 的 `Last-Event-ID` 语义：合法游标走增量回放，非法/负数/越界游标退化为 `mission:snapshot` fallback。
- 明确当前 `/events` 是“把已有 timeline 编码为 SSE”的最小能力，不把它写成常驻实时推送总线。
- 本轮只改文档，不修改 `api` 模块代码。

### 实现说明

- 文档依据来自 `src/codemesh/api/app.py` 的路由定义、`src/codemesh/api/schemas.py` 的 response schema，以及 `tests/api/test_app.py` 对 snapshot/timeline/events 的行为断言。
- 文案中特别保留了当前真实边界：`snapshot` 返回 `ArtifactPayloadResponse` 包裹的 mission read model，`timeline` 返回结构化事件数组，`events` 返回 SSE 帧并在需要时触发 snapshot fallback。

### 测试结果

- 测试命令：`PYTHONPATH=src python3 -m pytest -q`
- 说明：当前主流程已验证通过，结果 `82 passed in 0.34s`。

### 阶段性判断

- `api` 模块文档现在已经能准确描述 mission 恢复链路，不再把 SSE 能力写虚。

## 本轮完成内容

- 创建 `create_app()` 并提供最小 FastAPI 适配层。
- 创建 `main()`，提供单进程 CLI mission driver。
- 落地 `GET /health` 与 `GET /meta/public-api` 两个只读接口。
- 增加 mission 路由骨架：创建、列表、详情与关键工件只读查询。
- 增加 Gate 决策路由：`POST /api/v1/missions/{mission_id}/gates/{gate_name}/decision`。
- 扩展 mission artifact 查询面，补齐 `artifacts/task-tree/task-contracts/execution-reports/qa-reports/branch-acceptance-reports`。
- 增加 `MissionApiService` 协议和 API request/response schema。
- 补充模块 `README.md`、`PROCESS.md` 与 pytest 测试。
- 把 mission 依赖入口收口到 `runtime.mission_control_service`，只允许通过 runtime 读写 mission 控制面。
- 补上 runtime 缺失 `mission_control_service` 时的 `503` 语义，以及 runtime 查询 miss 时的 `404` 语义。

## 实现说明

- 当前 API 层只暴露静态和轻量元信息，不绑定 mission 编排细节。
- 通过 `runtime.mission_control_service` + 轻量协议隔离业务逻辑，避免把 mission 编排塞进路由。
- `create_app()` 默认接入 `build_runtime()` 产出的 `mission_control_service`；测试通过 fake runtime 替换后端，而不是给路由直接塞业务服务。
- `main()` 则把同一套 `MissionControlService` 包成单进程 driver，避免在无持久化阶段伪装出跨进程 CLI 状态。
- 对真实 runtime 而言，`POST /api/v1/missions` 当前语义是创建 mission 并停在 `Gate A pending`；全自动跑到底仍由 `create_and_run()` 保留在内部服务层。
- 先把“可被调用”和“可被测试”的适配层打通，再继续接更细的 Gate/SSE 交互状态。

## 测试结果

- `PYTHONPATH=src python3 -m pytest tests/api -q` 通过，结果 `13 passed`。
- 覆盖 health/public-api、mission 创建、列表、详情、gate 决策、artifact 查询、CLI auto/drive、404，以及默认 runtime wiring。
- 本轮新增 fake runtime 场景，验证 API 的业务读写都只经过 `runtime.mission_control_service`。

## 阶段性判断

- `api` 已经从静态入口升级为同时承载 REST 骨架和最小 CLI driver 的适配层。
- 现在的 `api` 模块足以支撑最小 CLI/前端做 mission 查询、工件审计和基础 Gate 审批。
