# PROCESS

## 本轮推进：Gate A revise 增量重跑语义（2026-03-28）

### 本轮完成内容

- `DecisionService` 现在支持 `revision_comments` 输入，并在决策链中把“最新 revise”作为最高优先级约束，同时保留历史 revise。
- `build_bundle()`、`build_mission_brief()`、`collect_viewpoints()`、`decide()` 已统一支持 revise 增量输入。
- 补齐测试：验证 revise 指导会进入约束与 memo；并验证“最新 revise 优先于历史 revise”的输出顺序。

### 测试结果

- `PYTHONPATH=src python3 -m pytest tests/decision/test_decision_service.py -q`
- 结果：通过。

### 阶段性判断

- 决策环现在已经具备“人类 revise 增量参与并影响重跑结论”的基础能力，不再是只记录 comments。

## 本轮完成内容

- 创建 `MissionBrief`、`ViewpointCard`、`OptionMemo`、`DecisionBundle` 等强类型模型。
- 创建 `DecisionService`，完成 request -> brief -> cards -> option memo 的最小闭环。
- 补充模块 `README.md`、`PROCESS.md` 与 pytest 测试。

## 实现说明

- 决策环暂时不做真实外部调研，而是先把结构化产出链打通。
- 缺失关键视角卡片时在 service 层拒绝收敛，避免“少一半证据就拍板”。

## 测试结果

- `PYTHONPATH=src python3 -m pytest tests/decision -q` 通过，结果 `3 passed`。

## 阶段性判断

- `decision` 已经从空壳升级为可被 `missions` 和 `api` 直接消费的业务模块。
