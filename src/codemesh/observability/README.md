# observability

## 职责

- 提供 CodeMesh 运行期的结构化可观测记录。
- 与 `missions.timeline` 并行存在：`timeline` 面向产品阶段流，`observability` 面向排障与审计。
- 不直接承担事件总线或 tracing SDK 角色；v1 提供轻量的结构化记录存储、trace 链字段与内存级 metrics 汇总。

## 公共 API

- `ObservabilityStore.append(...)`：追加一条结构化运行记录。
- `ObservabilityStore.list_records(...)`：按 `mission_id` 查询，并可按 `task_id/status/module` 过滤。
- `ObservabilityStore.latest_operation_id(...)`：返回当前 mission 的最新操作序号。
- `ObservabilityStore.metrics_summary(...)`：返回 mission 级轻量 metrics 汇总，便于上层做 success/fail/blocked 与模块维度统计，并自动附带机器可读 `diagnosis`。
- `ObservabilityStore.trace_summaries(...)`：返回 trace 级摘要，便于快速定位哪条链路卡住、根事件是什么、最后停在哪。
- `ObservabilityStore.trace_tree(...)`：返回单条 trace 的 span tree，便于按 `parent_span_id` 直接查看层级关系。
- `ObservabilityStore.restore(...)`：从持久化记录恢复。
- `OperationRecordExporter.export(...)`：结构化记录导出抽象，供组合根按环境注入。
- `JsonlOperationExporter(root_dir)`：把记录按 `mission_id` 分流导出到 JSON Lines 文件。
- `CompositeOperationExporter(exporters)`：把同一条记录 fan-out 到多个 exporter，单个 exporter 失败不会阻断其他 exporter。
- `CallbackOperationExporter(callback)`：把 `OperationRecord` 转成结构化 payload 后回调，便于接外部 adapter。
- `OTelLikeOperationExporter(callback)`：把 `event_name + attributes` 以 OTel 风格回调暴露出来，但模块本身不依赖 `opentelemetry`。

## 输入输出契约

- 输入：`mission_id / module / entity / verb / status / details`，可选附带 `trace_id / span_id / parent_span_id`。
- 输出：不可变 `OperationRecord`，字段固定包含：
  - `event`
  - `module`
  - `entity`
  - `verb`
  - `status`
  - `mission_id`
  - `task_id`
  - `gate_id`
  - `trace_id`
  - `span_id`
  - `parent_span_id`
  - `created_at`
  - `details`
- 导出：若注入 exporter，`append(...)` 在内存追加成功后以 best-effort 方式调用 `export(record)`；导出失败不会中断主流程，也不会改变 `list_records(...)` / `restore(...)` 行为。

## 导出语义

- `JsonlOperationExporter` 采用 mission 级分流：`<root_dir>/<mission_id>/operations.jsonl`
- 每行一条 `OperationRecord` 的 JSON 序列化结果，适合流式追记、外部 tail、离线分析。
- `CompositeOperationExporter` 负责 fan-out；它在 exporter 维度做 best-effort 隔离，保证某个外送 sink 挂掉时，其他 sink 仍然会收到当前记录。
- `CallbackOperationExporter` 输出 `OperationExportPayload`，其中包含：
  - `event_name`：固定等于 `record.event`
  - `attributes`：适合外送系统消费的扁平键值
  - `record`：原始 `OperationRecord` 的深拷贝
- `OTelLikeOperationExporter` 只是把 `event_name + attributes` 回调出去，留给组合根在外部接 `span.add_event(...)`、日志桥接或其他 tracing SDK。
- `build_runtime(..., state_root=...)` 会自动装配 `JsonlOperationExporter(state_root / "missions")`，因此默认导出路径是 `state_root/missions/<mission_id>/operations.jsonl`。
- `restore(...)` 不会重放 exporter；恢复后的后续 `append(...)` 继续按当前 `operation_id` 递增追加，避免把旧记录重复导出一遍。

## OTel-like 属性映射

- 事件名：`record.event`
- 核心 attributes：
  - `codemesh.event`
  - `codemesh.mission.id`
  - `codemesh.operation.id`
  - `codemesh.module`
  - `codemesh.entity`
  - `codemesh.verb`
  - `codemesh.status`
  - `codemesh.created_at`
- 可选上下文字段：
  - `codemesh.task.id`
  - `codemesh.gate.id`
  - `codemesh.trace.id`
  - `codemesh.span.id`
  - `codemesh.parent_span.id`
- `details` 映射规则：
  - 标量值直接透传
  - `list/tuple` 规范化为 tuple
  - 复杂结构（如 dict）序列化为 JSON 字符串
  - `None` 跳过，不生成 attribute

## Trace 与 Metrics 语义

- `trace_id`：同一条执行链路的逻辑关联键；调用方可显式传入，也可只传 `parent_span_id` 让 store 自动继承父 trace。
- `span_id`：当前操作节点标识；默认自动生成。
- `parent_span_id`：父操作节点标识；用于把 planning/execution/qa 等步骤串成树。
- `metrics_summary`：只做内存级聚合，不引入额外基础设施；当前输出：
  - mission 级 `total/info/started/succeeded/failed/blocked`
  - 按模块拆分的同维度计数
  - `diagnosis`
    - `severity`：`healthy / warning / critical`
    - `recommended_surface`：`timeline / repository_qa_report / execution_reports / operation_trace_tree / governance`
    - `reason`：当前推荐判断的解释文本
    - `latest_failure_event / latest_trace_id / latest_task_id`：当前诊断规则选中的最新异常上下文
- `trace_summaries`：在 mission 级 metrics 之外，再提供 trace 级 `root_event / latest_status / task_ids / module_summaries`
- `trace_tree`：把同一 trace 下的 spans 显式整理成 `child_span_ids` 树，不要求调用方自己扫全量 operations 回推结构

## Diagnosis 规则

- 诊断由 `ObservabilityStore.metrics_summary(...)` 自动计算，不需要调用方额外拼装。
- 严重度只看当前筛选范围内的总体健康度：
  - 只要出现 `failed`，`severity=critical`
  - 否则只要出现 `blocked`，`severity=warning`
  - 否则 `severity=healthy`
- 推荐读面按优先级选择，目标不是“最后一条失败日志”，而是“最应该先看的证据面”：
  - `qa.repository.evaluate` 非成功：优先 `repository_qa_report`
  - `execution.task.*` 或 `execution.workspace.*` 非成功：优先 `operation_trace_tree`
  - `governance.*` 非成功：优先 `governance`
  - 其他 `qa.*` 非成功：回落到 `execution_reports`
  - 没有失败或阻断：回落到 `timeline`

## 兼容性

- 现有 `operations` 读面保持兼容：旧调用继续只依赖 `event/status/details/...` 即可。
- 新增 trace 字段全部为可选字段；恢复旧快照时缺失这些字段不会失败。
- `diagnosis` 作为 `OperationMetricsSummary` 的新增只读字段挂在 summary 旁边，不改已有计数字段语义。
- metrics 汇总是新增只读能力，不改变 `list_records(...)` 的返回形态。
- `ObservabilityStore.__init__` 仅新增可选 `exporter` 参数；旧调用不传参时行为保持纯内存模式不变。

## 与 timeline 的关系

- `timeline`：面向产品态，回答“系统做到哪了”。
- `observability`：面向运维态，回答“系统为什么这样做、链路怎么串起来、哪里失败、证据是什么”。
- 二者可以记录同一动作，但粒度不必相同。
