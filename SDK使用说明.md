# SDK使用说明

> 当前真相源以 `README.md`、`TODO.md`、模块 `README/PROCESS` 为准。

这份文档只解释对外稳定入口，不展开内部 agent 私有推理或 orchestration 细节。

## 当前产品边界

CodeMesh 现在是一个面向本地代码库的 Mission Control 运行时。

用户输入：

- 一个模糊产品任务
- 一个目标代码库路径

系统输出：

- mission 主线状态
- Gate A / Gate B 审批工件
- Goal Brief / Task Tree / Task Contracts
- execution / review / integrity 摘要
- timeline / SSE 证据流

当前前端稳定对象已收口为八组：

1. `Mission`
2. `Approval`
3. `Artifact`
4. `Planning`
5. `Execution`
6. `Review`
7. `Audit`
8. `Integrity`

## Python 侧主入口

推荐直接从包公共面进入：

```python
from codemesh.app import build_runtime

runtime = build_runtime(project_root=".", state_root=".codemesh")
service = runtime.mission_control_service
```

当前稳定可读方法包括：

- `create_mission(...)`
- `get_mission(...)`
- `get_stage_statuses(...)`
- `list_approvals(...)`
- `get_approval(...)`
- `list_artifact_library(...)`
- `get_artifact_detail(...)`
- `get_artifact_versions(...)`
- `export_artifact(...)`
- `get_artifact_diff(...)`
- `get_product_document(...)`
- `get_architecture_document(...)`
- `get_goal_brief(...)`
- `get_task_tree(...)`
- `get_task_contracts(...)`
- `get_execution_summary(...)`
- `get_reviews_summary(...)`
- `get_strategic_validation(...)`
- `get_integrity_summary(...)`
- `get_timeline(...)`
- `subscribe_events(...)`

## CLI 入口

```bash
codemesh mission create "<requirement>" --project-root . --json
codemesh mission show <mission_id> --project-root . --json
codemesh mission gate-package <mission_id> gate_a --project-root . --json
codemesh mission inspect <mission_id> goal-brief --project-root . --json
codemesh mission inspect <mission_id> task-tree --project-root . --json
```

当前 CLI 更适合脚本化和调试；真正给前端看的稳定读面，以 HTTP API 为主。

## 前端观察 API

第一版稳定观察面如下：

- `GET /api/v1/missions/{mission_id}/stages`
- `GET /api/v1/missions/{mission_id}/stages/stream`
- `GET /api/v1/approvals`
- `GET /api/v1/approvals/{approval_id}`
- `GET /api/v1/missions/{mission_id}/artifact-library`
- `GET /api/v1/missions/{mission_id}/artifact-library/stream`
- `GET /api/v1/artifacts/{artifact_id}`
- `GET /api/v1/artifacts/{artifact_id}/versions`
- `GET /api/v1/artifacts/{artifact_id}/export`
- `GET /api/v1/artifacts/{artifact_id}/diff`
- `GET /api/v1/missions/{mission_id}/execution`
- `GET /api/v1/missions/{mission_id}/execution/stream`
- `GET /api/v1/missions/{mission_id}/reviews`
- `GET /api/v1/missions/{mission_id}/reviews/stream`
- `GET /api/v1/missions/{mission_id}/strategic-validation`
- `GET /api/v1/missions/{mission_id}/integrity`
- `GET /api/v1/missions/{mission_id}/integrity/stream`

这几个接口的目的很明确：

- 不让前端继续手拼 `phase / current_gate / artifact_refs`
- 不让前端直接读取 `runtime-health / operations / workspaces`
- 把产品工作台真正需要的对象变成稳定 schema

流式补充：

- mission 总线：`GET /api/v1/missions/{mission_id}/events`
- 面板级 stream：
  - `.../stages/stream`
  - `.../artifact-library/stream`
  - `.../execution/stream`
  - `.../reviews/stream`
  - `.../integrity/stream`
- 所有 stream route 支持 `?once=true`，用于单帧 SSE 预览和自动化测试

## 还不属于前台主工作台的接口

下面这些接口仍然有价值，但默认归到 debug / operator：

- `GET /api/v1/missions/{mission_id}/operations*`
- `GET /api/v1/missions/{mission_id}/workspaces*`
- `GET /api/v1/missions/{mission_id}/patches/{task_id}`
- `GET /api/v1/missions/{mission_id}/runtime-health`
- `GET /api/v1/missions/{mission_id}/runtime-layout`

原因很简单：它们描述的是执行现场和排障机制，不是用户主心智模型。

## 当前缺口

还没收口完的部分：

- execution evidence detail / task evidence wrapper 还没正式落地
- 第一版 Mission Control 前端装配面还没正式落地
- manual-stop / notification / approval action polish 还没补完
