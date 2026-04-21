# 开发者API说明文档

> 基础 health / debug / CLI 读面很多，这里只写当前前端产品化真正依赖的稳定接口。

统一前缀：

```text
/api/v1
```

## 1. Mission

### `POST /api/v1/missions`

创建一个 mission。当前语义是创建并进入主链，不承诺一步直达最终交付。

### `GET /api/v1/missions`

列出 mission 快照。

### `GET /api/v1/missions/{mission_id}`

读取单个 mission 快照。

### `GET /api/v1/missions/{mission_id}/stages`

前端 pipeline rail 的稳定读面。

返回主字段：

- `mission_id`
- `stages[]`
  - `stage`: `S0..S5`
  - `name`
  - `status`: `not_started|running|waiting_human_approval|completed|failed`
  - `main_artifact_id`
  - `approval_id`
  - `blocked_by`

### `GET /api/v1/missions/{mission_id}/stages/stream`

Pipeline rail 的 SSE 读面。

查询参数：

- `once` 可选：`true` 时只返回一帧 SSE 后结束

## 2. Approval

### `GET /api/v1/approvals`

统一审批收件箱。

查询参数：

- `status` 可选：`pending|approved|revision_requested|rejected`
- `mission_id` 可选：按 mission 过滤

返回主字段：

- `items[]`
  - `approval_id`
  - `mission_id`
  - `type`
  - `status`
  - `gate`
  - `stage`
  - `title`
  - `artifact_id`

### `GET /api/v1/approvals/{approval_id}`

统一审批详情。

当前 `approval_id` 采用：

```text
{mission_id}:{gate_name}
```

返回主字段：

- `approval_id`
- `mission_id`
- `type`
- `status`
- `gate`
- `stage`
- `title`
- `artifact_id`
- `artifact_type`
- `summary`
- `artifact_refs[]`
- `allowed_decisions[]`
- `checklist[]`

## 3. Artifact

### `GET /api/v1/missions/{mission_id}/artifact-library`

Artifact Library 的统一列表读面。

查询参数：

- `artifact_type` 可选：按 artifact 类型过滤

返回主字段：

- `mission_id`
- `items[]`
  - `artifact_id`
  - `mission_id`
  - `artifact_type`
  - `title`
  - `stage`
  - `lineage_id`
  - `lineage_version`
  - `status`: `current|superseded`
  - `produced_by`
  - `created_at`

### `GET /api/v1/missions/{mission_id}/artifact-library/stream`

Artifact Library 的 SSE 读面。

查询参数：

- `once` 可选：`true` 时只返回一帧 SSE 后结束

### `GET /api/v1/artifacts/{artifact_id}`

单个 artifact 详情读面。

返回主字段：

- `artifact_id`
- `mission_id`
- `artifact_type`
- `title`
- `lineage_id`
- `lineage_version`
- `current`
- `produced_by`
- `created_at`
- `content_format`: `json|markdown`
- `content`

### `GET /api/v1/artifacts/{artifact_id}/versions`

单个 artifact lineage 版本列表。

返回主字段：

- `artifact_id`
- `mission_id`
- `lineage_id`
- `versions[]`
  - `artifact_id`
  - `lineage_version`
  - `status`
  - `created_at`

### `GET /api/v1/artifacts/{artifact_id}/export`

导出 artifact 内容。

查询参数：

- `format`: `json|markdown`

### `GET /api/v1/artifacts/{artifact_id}/diff`

读取 artifact lineage 的 unified diff。

查询参数：

- `from_version` 可选
- `to_version` 可选

## 4. Planning

当前前台仍直接复用这些正式工件接口：

- `GET /api/v1/missions/{mission_id}/product-document`
- `GET /api/v1/missions/{mission_id}/architecture-document`
- `GET /api/v1/missions/{mission_id}/goal-brief`
- `GET /api/v1/missions/{mission_id}/task-tree`
- `GET /api/v1/missions/{mission_id}/task-contracts`
- `GET /api/v1/missions/{mission_id}/tasks/{task_id}`

这些已经够支撑：

- Product Approval Workspace
- Architecture Approval Workspace
- Goal Brief / Task Tree / Task Contract 面板

## 5. Execution

### `GET /api/v1/missions/{mission_id}/execution`

Execution Monitor 的统一摘要面。

返回主字段：

- `mission_id`
- `status`: `not_started|running|blocked|failed|completed`
- `summary`
- `total_tasks`
- `completed`
- `running`
- `blocked`
- `failed`
- `not_started`
  - `current_tasks[]`
  - `task_id`
  - `title`
  - `module`
  - `status`

### `GET /api/v1/missions/{mission_id}/execution/stream`

Execution Monitor 的 SSE 读面。

查询参数：

- `once` 可选：`true` 时只返回一帧 SSE 后结束

## 6. Review

### `GET /api/v1/missions/{mission_id}/reviews`

Review & Acceptance 的统一摘要面。

返回主字段：

- `mission_id`
- `status`: `passed|warning|blocked|failed`
- `final_decision`
- `items[]`
  - `review_id`
  - `type`
  - `status`
  - `title`
  - `summary`
  - `artifact_refs[]`

### `GET /api/v1/missions/{mission_id}/reviews/stream`

Review & Acceptance 的 SSE 读面。

查询参数：

- `once` 可选：`true` 时只返回一帧 SSE 后结束

### `GET /api/v1/missions/{mission_id}/strategic-validation`

战略验收摘要面。

返回主字段：

- `mission_id`
- `status`
- `final_decision`
- `verification_summary`
  - `all_task_contracts_satisfied`
  - `all_required_tests_present`
  - `all_required_docs_present`
- `validation_summary`
  - `matches_strategic_intent`
  - `matches_product_document`
  - `matches_architecture_document`
  - `mock_or_stub_detected`

## 7. Integrity

### `GET /api/v1/missions/{mission_id}/integrity`

用户可见的完整性摘要，不要求前端直接读 `runtime-health` 或 `operations`。

返回主字段：

- `mission_id`
- `real_ai_required`
- `mock_or_stub_detected`
- `silent_fallback_detected`
- `status`: `passed|warning|failed`
- `runtime_health_severity`
- `configured_executor_kind`
- `summary`
- `issues[]`

### `GET /api/v1/missions/{mission_id}/integrity/stream`

Integrity badge 的 SSE 读面。

查询参数：

- `once` 可选：`true` 时只返回一帧 SSE 后结束

## 8. Audit

### `GET /api/v1/missions/{mission_id}/timeline`

结构化历史事件。

### `GET /api/v1/missions/{mission_id}/events`

SSE 实时事件流。前端应优先消费它做增量刷新，而不是轮询 mission snapshot 猜状态。

查询参数：

- `once` 可选：`true` 时只返回当前 replay/snapshot 一帧后结束

## 9. 暂不建议前台直连的接口

下面这些仍然是运维/排障面：

- `/api/v1/missions/{mission_id}/operations*`
- `/api/v1/missions/{mission_id}/workspaces*`
- `/api/v1/missions/{mission_id}/patches/{task_id}`
- `/api/v1/missions/{mission_id}/runtime-health`
- `/api/v1/missions/{mission_id}/runtime-layout`

前端主工作台默认不要直接依赖它们，否则用户会看到一堆运行时噪音，而不是交付对象。
