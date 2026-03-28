# observability PROCESS

## 本轮推进：trace summaries 与 trace tree 正式进入产品读面（2026-03-28）

- `observability` 现在不只提供 mission 级 summary，还提供 trace 级摘要和 trace tree。
- `TraceMetricsSummary` 回答“有哪些链路、根事件是什么、最新状态是什么”；`TraceTreeSummary` 回答“这条链路内部的 span 结构是什么”。
- 主线程已经把它们接进 `MissionControlService`、HTTP `/operations/traces`、CLI inspect、shell inspect 与 Textual TUI 主面板。

## 测试

- `PYTHONPATH=src .venv/bin/pytest tests/observability/test_service.py -q`
- 结果：`7 passed in 0.07s`

## 本轮补齐：mission 级 summary 正式进入产品读面（2026-03-28）

- `OperationMetricsSummary` 不再只是 store 内部帮助模型；主线程已经把它接进 `MissionControlService`、HTTP `operations/summary`、CLI inspect、shell 状态栏和 Textual TUI。
- mission / gate 事件流与 workflow task 轨迹现在开始共享同一套 trace_id 口径，至少能把“任务执行链”“分支验收链”“仓库级 QA 链”稳定聚成三类 trace。
- 这意味着 `observability` 模块现在已经不是“能存记录”，而是正式承担了 mission 健康摘要读面的职责。

## 本轮推进：trace 链与轻量 metrics 收口（2026-03-28）

- 在 `OperationRecord` 上补入 `trace_id / span_id / parent_span_id` 三个可选链路字段，保持旧 `operations` 读面兼容。
- `ObservabilityStore.append(...)` 现在支持显式传入 trace 字段，也支持只给 `parent_span_id` 自动继承父 trace，便于上层逐步接入而不需要一次性重写全部调用点。
- 新增 `ObservabilityStore.metrics_summary(...)`，提供 mission 级与 module 级的 `info/started/succeeded/failed/blocked` 计数，作为 v1 轻量 metrics 读面。
- `list_records(...)` 保持原样可用，并新增 `trace_id/span_id/parent_span_id` 过滤能力；`restore(...)` 对旧快照继续兼容。

## 本轮推进：结构化可观测记录基础模块（2026-03-28）

- 新增 `OperationRecord` / `OperationStatus`，把 `event/module/entity/verb/status/mission_id/task_id/gate_id/details` 固化为 v1 结构化运行记录模型。
- 新增 `ObservabilityStore`，支持 append / list / filter / latest_operation_id / restore，为主线程后续接入 mission/workflow/control 提供稳定底座。
- `observability` 现已被主线程接入 runtime / persistence / mission workflow / MissionControl / API / CLI：`operations` 读面不再只是模块占位，而是完整产品能力。
- 明确模块定位：它不是新的 timeline，也不直接接入 OTel；它是 timeline 旁边的排障证据链读模型。

## 测试

- `PYTHONPATH=src .venv/bin/pytest tests/observability/test_service.py -q`
- 覆盖：trace 链继承、metrics 汇总、restore/list 兼容
- `PYTHONPATH=src .venv/bin/pytest tests/observability/test_service.py -q`
- 结果：通过
- `PYTHONPATH=src .venv/bin/pytest -q`
- 全量结果：`201 passed in 2.52s`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 52 source files`

## 剩余风险

- 当前仍是 v1 轻量实现：虽然已经有 trace/span 字段和 metrics 汇总，但还没有真实 OTel exporter、持久化指标后端或跨进程 trace 传播协议。
- event -> operation 的映射已经在主流程里建立，但 adapter 级细粒度观测还没有完全接入。
