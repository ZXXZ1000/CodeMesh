# PROCESS

## 本轮推进：automatic send-back 接入标准 failure registry（2026-04-19）

### 本轮完成内容

- `MissionControlService` 现在会把非通过 `ModuleDeliveryBundle` 机械翻译成标准 `FailureRecord`。
- 这些 failure 会进入 `governance_summary.failures`，并通过现有 `get_governance()/get_failure_registry()` 读面暴露出来。
- 失败记录会同时挂上 `module_delivery_bundle` 与 `branch_acceptance_report` 的 `artifact_refs`，便于上层从统一失败模型回到具体证据。

### 阶段性判断

- governance 现在开始承接执行期的模块级打回结果，而不再只在最终 Gate C 才看 execution unresolved risks。
- 但这仍然只是失败模型的上卷，不代表已经完成更高层的自动重排、自动重审或人工审批触发。

## 本轮推进：proposal_id 稳定化（2026-03-28）

### 本轮完成内容

- `GovernanceService.build_proposal_from_failures()` 不再返回固定的 `proposal-001`。
- proposal id 现在由 `failure refs + unresolved risks` 推导而来：同输入稳定、输入变化敏感。
- 这保证了多次 summarize / 持久化恢复 / 重放场景不会凭空换 proposal 标识。

### 实现说明

- proposal id 应该是治理输入的函数，不应该是 demo 用的常量。
- 这一步故意保持简单：只做稳定内容 ID，不引入全局递增序列或额外存储层。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/governance/test_governance_service.py tests/missions/test_mission_control.py -q`
- 结果：`23 passed in 0.20s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`142 passed in 1.54s`

### 阶段性判断

- `governance` 模块现在产出的 proposal 更接近真实产品协议，而不是示例数据。

## 本轮推进：failure registry 接回工件证据（2026-03-28）

### 本轮完成内容

- `FailureRecord` 新增 `artifact_refs`，不再只有 `source / summary / unresolved_risks`。
- `GovernanceService.record_failure()` 现在支持记录 failure 对应的 artifact id。
- `MissionControlService` 在 Gate B 后汇总治理失败时，会把 `execution_report / qa_report` 一起挂进 failure registry。
- 补齐 governance service 与 mission control 回归，保证 Gate C 审批包里的 failure 能直接回指证据。

### 实现说明

- 治理不是写一句“这里失败过”，而是要能回答“失败证据在哪”。
- 这一步仍然保持最小模型：只复用已有 artifact id，不引入新的索引层或二次存储。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/governance/test_governance_service.py tests/missions/test_mission_control.py -q`
- 结果：`23 passed in 0.20s`
- `PYTHONPATH=src python3 -m pytest -q`
- 全量结果：`142 passed in 1.54s`

### 阶段性判断

- `governance` 模块现在不只会生成 proposal，也开始具备真正可审计的失败追溯能力。

## 本轮完成内容

- 创建 `DecisionLogEntry`、`FailureRecord`、`GovernanceProposal`、`GovernanceSummary` 等强类型模型。
- 创建 `GovernanceService`，提供决策记录、失败记录和提案摘要生成。
- 补充模块 `README.md`、`PROCESS.md` 与 pytest 测试。
- 补充治理层测试骨架，围绕 mission 暴露 `governance_summary`、proposal summary 回归、以及 Gate C 产品面缺口做保护。

## 实现说明

- 治理环当前先做成纯内存汇总，不引入持久化和复杂规则引擎。
- 只要出现 unresolved risks，就可以生成一份最小治理提案，供后续 Gate C 使用。
- `tests/governance/test_governance_service.py` 现在额外覆盖：
  - `summarize()` 保留传入的 decisions/failures，不在汇总时丢字段。
  - 多 failure 的 unresolved risks 会去重并稳定排序，避免 proposal recommendation 回归成脏串接。
  - 没有 unresolved risks 时不应凭空生成 proposal。
- `tests/missions/test_mission_control.py` 现在额外覆盖：
  - Gate B 完成后，`MissionRecord.governance_summary` 能被 `get_mission()` 读回。
  - 在 mission 未等待 `Gate C` 时，直接提交 `Gate C` 决策必须失败，防止伪造治理审批流。
- `tests/api/test_app.py` 现在额外覆盖：
  - `/api/v1/missions/{mission_id}/snapshot` 已经能带出 `governance_summary.proposals`。
  - `/api/v1/missions/{mission_id}/governance|decision-log|failure-registry|proposals` 已能直接读取治理面。
  - `POST /api/v1/missions/{mission_id}/proposals/{proposal_id}/decision` 已能推进最小 Gate C happy path，并拒绝 `revise`。

## 测试结果

- `PYTHONPATH=src python3 -m pytest tests/governance/test_governance_service.py tests/missions/test_mission_control.py tests/api/test_app.py -q`
- 结果：`33 passed`
- 说明：
  - 已实现能力全部直接通过，原来的 `xfail` 已收回为正式保护。

## 阶段性判断

- `governance` 已从空壳升级为可生成治理摘要的业务模块。
- 当前 `governance` 已不再只是摘要生成器，而是最小 Gate C 产品面的一部分；proposal 可读、可决策、可推动 mission 完成。
