# PROCESS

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
