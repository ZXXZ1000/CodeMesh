# PROCESS

## 本轮推进：Gate A/B 审批包补入战略锚点与 OSS leverage 工件（2026-04-19）

### 本轮完成内容

- `GateAReviewPackage` 现在会携带：
  - `strategic_intent`
  - `strategic_cards`
- `GateBReviewPackage` 现在会携带：
  - `oss_leverage_memo`
- Gate A Markdown 新增 `Strategic Anchor / Strategic Roles / Product Roles` 结构。
- Gate B Markdown 新增 `OSS Leverage Memo` 结构。

### 测试结果

- `uv run pytest tests/gates/test_models.py tests/missions/test_mission_control.py`
- `uv run ruff check src/codemesh/gates src/codemesh/missions/control.py`
- 结果：通过

## 本轮推进：Gate C 挂上 upward review chain（2026-04-19）

### 本轮完成内容

- `GateCReviewPackage` 现在新增 `upward_review_chain`。
- Gate C Markdown 不再只展示治理 proposal 和 failure registry，还会把：
  - `L4 verification`
  - `L3 validation`
  - `L2 validation`
  的当前结论直接渲染出来。
- 这一步把 Gate C 从“只看失败记录”推进成“能直接看到逐层回卷判断”。

### 测试结果

- `uv run pytest -q tests/missions/test_mission_control.py tests/api/test_cli.py`
- `uv run ruff check src/codemesh/gates src/codemesh/missions/control.py`
- 结果：通过

## 本轮推进：Gate B 收口为架构审批包（2026-04-19）

### 本轮完成内容

- `GateBReviewPackage` 已从“交付证据包”改为“架构审批包”。
- 当前 `Gate B` 正式字段包括：
  - `product_document`
  - `architecture_document`
  - `goal_brief_preview`
  - `cards`
  - `gate_b_checklist`
- checklist 也改为围绕架构质量收敛：
  - product/architecture 对齐
  - requirement coverage
  - architecture risk assessment
  - document completeness

### 测试结果

- `uv run pytest -q tests/gates/test_models.py tests/gates/test_gate_service.py tests/missions/test_mission_control.py`
- `uv run ruff check src/codemesh/gates tests/gates`
- 结果：通过

## 本轮推进：Gate A 审批包补入 ProductDocument（2026-04-19）

### 本轮完成内容

- `GateAReviewPackage` 已新增 `product_document` 字段。
- Gate A 现在允许“正式产品文档 + goal brief 投影 + 决策证据”并存，但主审批对象已经切到产品文档。
- 这一步先把审批包结构收口，为后续 T2 的架构文档审批层留出对称位置。

### 测试结果

- `uv run pytest -q tests/gates/test_models.py tests/gates/test_gate_service.py`
- 结果：通过

## 本轮推进：Gate C 审批包与动态 Markdown 对齐（2026-04-17）

### 本轮完成内容

- `GateCReviewPackage` 已补齐正式字段：`goal_brief / brief / acceptance / governance / decision_log / failure_registry / proposals`。
- `MissionControlService.get_gate_markdown()` 已支持 `GateName.GATE_C`，并基于当前治理读模型动态渲染 Gate C 页面。
- Gate A / Gate B / Gate C 的 Markdown 阅读结构已经收敛到同一套骨架：`Goal Brief / Current Conclusion / Why / Main Risks / Evidence / Consequences`。

### 测试结果

- `uv run pytest tests/gates/test_gate_service.py tests/missions/test_mission_control.py tests/api/test_app.py tests/api/test_cli.py tests/integration/test_e2e_journey.py`
- 结果：`137 passed`

### 阶段性判断

- Gate C 现在是正式读面，不再依赖临时 dict 拼接；但它的 Markdown 仍然是动态投影，不是独立持久化工件。

## 本轮推进：Gate B 结构化验收清单文档收口（2026-03-29）

### 本轮完成内容

- gates 模块文档已明确 `GateBReviewPackage` 现在固定带 `gate_b_checklist`，不是未来规划。
- `gate_b_checklist` 三块结构已写清楚：
  - `requirement_coverage`
  - `risk_assessment`
  - `documentation_check`
- 对外口径同步到根 README / SDK / API 文档，避免 Gate 审批包公开面与运行时实现漂移。

### 测试结果

- 本轮同步的是文档口径；对应仓库当前全量回归基线已记录为 `ruff + mypy + pytest` 全通过，`316 passed`。

### 阶段性判断

- Gate B 审批包现在不仅结构化存在，而且文档口径也终于承认了这件事。

## 本轮 P0-2 收口：统一 Gate 审批包（2026-03-28）

### 本轮完成内容

- 新增统一 `GatePacket` 协议，以及 `GateAReviewPackage / GateBReviewPackage / GateCReviewPackage` 三种审批包结构。
- `GateService` 现在除了状态流转，还负责把 mission 当前 gate 状态封装成 `GateSnapshot`，并组装成统一审批包。
- `MissionControlService` 新增 `get_gate_packet()`，把 Gate A/B/C 的审批输入收口为正式读面。
- HTTP 新增 `GET /api/v1/missions/{mission_id}/gates/{gate_name}`，CLI 新增 `codemesh mission gate-package`。
- 补齐 gates / missions / api / cli 相关测试。

### 实现说明

- 不重新设计一套审批系统，只把现有 `brief / cards / option_memo / acceptance / governance / proposals` 收口成正式协议。
- `GatePacket` 统一携带 `review_package`、`artifact_refs`、`decision_history`、`allowed_actions`，保证审批面既能直接展示，也保留追溯能力。
- Gate A/B/C 的差异只体现在 `review_package` 内容上，不再让上层入口各自拼一套临时 dict。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/gates/test_models.py tests/gates/test_gate_service.py tests/missions/test_mission_control.py tests/api/test_app.py tests/api/test_cli.py -q`，结果 `47 passed in 0.40s`。
- `PYTHONPATH=src python3 -m pytest -q`，结果 `101 passed in 0.46s`。

### 阶段性判断

- `P0-2 Gate A/B/C 审批包产品化` 已经从设计目标变成已落地协议。
- 现在前端或 CLI 已经可以直接消费统一审批包，而不是自己拼多份工件读面。

## 本轮完成内容

- 建立模块目录骨架。
- 创建 Gate 相关枚举和 `GateDecision` / `GateSnapshot` 模型。
- 在 `GateDecision` 上加了 revise 必须带 comments 的业务约束。
- 增加 `GateService`，把 gate 打开和决策收口成可注入服务。
- 补充模块 `README.md`、`PROCESS.md` 与 pytest 测试。

## 实现说明

- 先把最关键的人类写入动作约束固化在模型上。
- `GateService` 负责把 gate 从 `IDLE/WAITING` 推进到 `DECIDED`，避免上层自己拼状态迁移。

## 测试结果

- 通过测试覆盖 revise comments 约束、GateSnapshot 封装，以及 `GateService` 的状态流转。

## 阶段性判断

- 当前已经具备后续 Mission 状态机可直接消费的 Gate 领域模型。
