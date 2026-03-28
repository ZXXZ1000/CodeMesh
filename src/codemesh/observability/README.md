# observability

## 职责

- 提供 CodeMesh 运行期的结构化可观测记录。
- 与 `missions.timeline` 并行存在：`timeline` 面向产品阶段流，`observability` 面向排障与审计。
- 不直接承担事件总线或 tracing SDK 角色；v1 提供轻量的结构化记录存储、trace 链字段与内存级 metrics 汇总。

## 公共 API

- `ObservabilityStore.append(...)`：追加一条结构化运行记录。
- `ObservabilityStore.list_records(...)`：按 `mission_id` 查询，并可按 `task_id/status/module` 过滤。
- `ObservabilityStore.latest_operation_id(...)`：返回当前 mission 的最新操作序号。
- `ObservabilityStore.metrics_summary(...)`：返回 mission 级轻量 metrics 汇总，便于上层做 success/fail/blocked 与模块维度统计。
- `ObservabilityStore.trace_summaries(...)`：返回 trace 级摘要，便于快速定位哪条链路卡住、根事件是什么、最后停在哪。
- `ObservabilityStore.trace_tree(...)`：返回单条 trace 的 span tree，便于按 `parent_span_id` 直接查看层级关系。
- `ObservabilityStore.restore(...)`：从持久化记录恢复。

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

## Trace 与 Metrics 语义

- `trace_id`：同一条执行链路的逻辑关联键；调用方可显式传入，也可只传 `parent_span_id` 让 store 自动继承父 trace。
- `span_id`：当前操作节点标识；默认自动生成。
- `parent_span_id`：父操作节点标识；用于把 planning/execution/qa 等步骤串成树。
- `metrics_summary`：只做内存级聚合，不引入额外基础设施；当前输出：
  - mission 级 `total/info/started/succeeded/failed/blocked`
  - 按模块拆分的同维度计数
- `trace_summaries`：在 mission 级 metrics 之外，再提供 trace 级 `root_event / latest_status / task_ids / module_summaries`
- `trace_tree`：把同一 trace 下的 spans 显式整理成 `child_span_ids` 树，不要求调用方自己扫全量 operations 回推结构

## 兼容性

- 现有 `operations` 读面保持兼容：旧调用继续只依赖 `event/status/details/...` 即可。
- 新增 trace 字段全部为可选字段；恢复旧快照时缺失这些字段不会失败。
- metrics 汇总是新增只读能力，不改变 `list_records(...)` 的返回形态。

## 与 timeline 的关系

- `timeline`：面向产品态，回答“系统做到哪了”。
- `observability`：面向运维态，回答“系统为什么这样做、链路怎么串起来、哪里失败、证据是什么”。
- 二者可以记录同一动作，但粒度不必相同。
