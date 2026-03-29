# observability PROCESS

## 本轮推进：execution diagnosis 细分 adapter timeout / retry / failure（2026-03-29）

- `ObservabilityStore.metrics_summary(...).diagnosis` 现在会优先读取 execution 记录里的稳定 adapter 字段：
  - `adapter_failure_category`
  - `executor_failure_kind`
  - `retry_directive`
  - `adapter_retry_count`
  - `adapter_attempt_count`
  - `adapter_timeout_seconds`
- diagnosis 不再只给 `Execution task/workspace is the active blocker.` 这种泛化结论；现在会细分：
  - timeout：明确指出 timeout 秒数，以及是否已经耗尽本地 retry
  - retry exhausted：明确指出尝试总数和最终 failure category
  - adapter start failure / protocol failure / non-zero exit：给出更具体前缀，再拼接原始 `blocked_reason`
- 保持兼容：
  - 没有 adapter 语义字段的老 execution 记录，仍然回落到原来的 generic diagnosis
  - repository QA / governance / generic QA 的 surface 优先级没有改

## 测试

- `PYTHONPATH=src .venv/bin/pytest -q tests/execution/test_execution_service.py tests/observability/test_service.py`
- 结果：`41 passed in 0.77s`
- `.venv/bin/ruff check src/codemesh/execution src/codemesh/observability tests/execution/test_execution_service.py tests/observability/test_service.py`
- 结果：通过

## 本轮推进：exporter 外送接缝与 OTel-like 适配层（2026-03-29）

- 在不引入 `opentelemetry` 依赖的前提下，补齐 exporter 外送接缝：
  - `CompositeOperationExporter` 负责多 exporter fan-out
  - `CallbackOperationExporter` 输出结构化 `OperationExportPayload`
  - `OTelLikeOperationExporter` 输出 `event_name + attributes`，给后续 tracing/logging adapter 直接复用
- 明确 `OperationRecord -> attributes` 映射规则，统一产出 `codemesh.event / codemesh.module / codemesh.entity / codemesh.verb / codemesh.status / codemesh.trace.id / codemesh.span.id / codemesh.parent_span.id` 等键。
- `details` 统一按外送友好规则收口：标量直接透传，序列归一成 tuple，复杂结构序列化为 JSON 字符串，避免 callback 端自己猜类型。
- `ObservabilityStore.append(...)` 的 best-effort 语义保持不变：store 继续吞掉 exporter 异常；同时 composite 在子 exporter 维度继续 fan-out，不因单个 sink 失败中止后续 sink。
- 本轮仅扩展 observability 模块内部导出能力，没有修改 HTTP/CLI/SDK 对外契约，因此根目录 `SDK使用说明.md` 与 `开发者API说明文档.md` 未调整。

## 测试

- `.venv/bin/ruff check src/codemesh/observability tests/observability/test_service.py`
- 结果：`All checks passed!`
- `.venv/bin/mypy src`
- 结果：未通过，当前仓库已有阻塞点在 `src/codemesh/missions/workflow.py:497`：`Item "None" of "Any | None" has no attribute "value"`，不在本轮允许修改范围内
- `PYTHONPATH=src .venv/bin/pytest -q tests/observability/test_service.py`
- 结果：`18 passed in 0.13s`

## 本轮推进：mission 级 JSONL exporter（2026-03-29）

- 新增 `OperationRecordExporter` 抽象与 `JsonlOperationExporter` 实现，把导出能力从 store 内部逻辑中拆开，避免把文件 IO 污染到查询/聚合路径。
- `ObservabilityStore.append(...)` 现在在内存追加成功后，best-effort 调用 exporter；即使导出抛异常，也不会影响 append 返回、后续 list/query、或 mission 主流程。
- `build_runtime(..., state_root=...)` 自动装配 `JsonlOperationExporter(state_root / "missions")`，默认导出到 `state_root/missions/<mission_id>/operations.jsonl`。
- `restore(...)` 保持纯恢复语义，不重放 exporter；重启恢复后继续 append 时不会把旧记录重复写一遍。

## 测试

- `PYTHONPATH=src .venv/bin/pytest -q tests/observability`
- 覆盖：JSONL 成功导出、exporter 异常隔离、restore 后续追加不重复、runtime 自动注入导出路径
- 结果：`14 passed in 0.13s`
- `.venv/bin/mypy src`
- 结果：`Success: no issues found in 57 source files`
- `.venv/bin/ruff check src/codemesh/observability src/codemesh/app/bootstrap.py tests/observability`
- 结果：`All checks passed!`
- `.venv/bin/ruff check src tests`
- 结果：未通过，阻塞点在仓库现有改动 `src/codemesh/missions/control.py:1` 的 import 排序，不在本轮允许修改范围内。

## 本轮推进：mission summary 加入 explainability diagnosis（2026-03-29）

- `OperationMetricsSummary` 新增 `diagnosis` 只读摘要，字段包含 `severity / recommended_surface / reason / latest_failure_event / latest_trace_id / latest_task_id`。
- 诊断由 `ObservabilityStore.metrics_summary(...)` 自动计算，不引入新持久化层，也不改已有 summary 计数字段。
- 本轮规则按“先看最值钱的证据面”收口：
  - repository QA 非成功优先推荐 `repository_qa_report`
  - execution task/workspace 非成功优先推荐 `operation_trace_tree`
  - governance 非成功优先推荐 `governance`
  - 其他 QA 非成功回落到 `execution_reports`
  - 无失败或阻断时回落到 `timeline`
- 严重度规则保持简单可预测：
  - 只要出现 `failed`，就是 `critical`
  - 否则只要出现 `blocked`，就是 `warning`
  - 否则是 `healthy`

## 测试

- `PYTHONPATH=src .venv/bin/pytest -q tests/observability/test_service.py`
- 结果：`10 passed in 0.09s`
- `.venv/bin/ruff check src/codemesh/observability tests/observability/test_service.py`
- 结果：`All checks passed!`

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
