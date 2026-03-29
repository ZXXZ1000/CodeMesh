# 终端 TUI 交互设计

本文定义 CodeMesh 的正式终端交互面。目标不是把 CLI 做成“聊天壳”，而是做成一个 **mission control desk**：

- 看 mission 当前处于哪个 phase / gate
- 审阅当前 gate 对应的工件包
- 观察任务树、执行报告、QA、治理提案
- 在需要的时候提交 `approve / revise / reject / proposal decision`

它会参考 Codex CLI 的长期会话体验，但主对象不是聊天消息，而是 `Mission / GatePacket / TaskTree / Artifact / Proposal`。

---

## 设计目标

1. 默认进入长期交互壳，而不是一次性吐 JSON 然后退出。
2. 用户第一眼看到的是 mission 状态，不是聊天记录。
3. 所有关键操作都可从终端完成：
   - 创建 mission
   - 审批 Gate
   - 查看工件
   - 查看事件流
   - 跳转 task workspace
4. TUI 自己不维护独立状态真相源，只消费：
   - `/snapshot`
   - `/events`
   - 必要时的按需拉取接口（如 `/gates/{gate}`、`/task-tree`）

---

## 入口命令

### 长期交互入口

```bash
codemesh start "做一个用户管理服务" \
  --project-root /path/to/my-service \
  --state-root /path/to/my-service/.codemesh
```

### 恢复既有 mission

```bash
codemesh resume <mission_id> \
  --project-root /path/to/my-service \
  --state-root /path/to/my-service/.codemesh
```

### 兼容保留的 batch 命令

- `mission create`
- `mission gate`
- `mission proposal`
- `mission gate-package`
- `mission list`
- `mission show`

batch 命令继续服务脚本化和调试，TUI 是默认的人类主工作台。

---

## 页面布局

```mermaid
flowchart LR
    Header["Header\nproject_root | state_root | mission_id | phase | current_gate | status"]
    Sidebar["Left Sidebar\nMission Timeline\nTask Tree\nProgress"]
    Main["Main Panel\nActive Gate Packet / Artifact Viewer"]
    Action["Right Panel\nGate Actions / Inspect / Watch / Status"]
    Footer["Footer Command Bar\n:start :status :inspect brief :approve :watch :quit"]

    Header --> Sidebar
    Header --> Main
    Header --> Action
    Sidebar --> Footer
    Main --> Footer
    Action --> Footer
```

### 建议布局

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ CodeMesh  project=/repo  state=/repo/.codemesh  mission=...  Gate A Pending │
├───────────────────────┬──────────────────────────────────┬───────────────────┤
│ Timeline / Progress   │ Active Artifact / Gate Packet   │ Actions           │
│                       │                                  │                   │
│ • mission:created     │ brief / option_memo / cards     │ approve           │
│ • decision:converged  │ 或 task_tree / qa / proposal    │ revise            │
│ • gate:pending        │                                  │ reject            │
│                       │                                  │ inspect <name>    │
│ Task Tree             │                                  │ watch             │
│ T-0 root              │                                  │ open-workspace*   │
│ ├─ T-1 pass           │                                  │ status            │
│ └─ T-2 running        │                                  │                   │
├───────────────────────┴──────────────────────────────────┴───────────────────┤
│ :inspect memo   :approve   :watch   :status   :help   :quit                  │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 面板职责

### 1. Header

始终显示：
- `project_root`
- `state_root`
- `mission_id`
- `phase`
- `current_gate`
- `mission status`

用途：
- 让用户永远知道自己在操作哪个工程、哪个 mission。

### 2. Left Sidebar

默认双区块：
- `Mission Timeline`
- `Task Tree / Progress`

职责：
- 告诉用户“发生了什么”
- 告诉用户“还有哪些任务没完”

### 3. Main Panel

主阅读区，不显示聊天，而显示“当前最该审的对象”。

按 phase 自动切换：

- `gate_a_pending`
  - 默认显示 `GatePacket(review_package=brief + option_memo + cards)`
- `executing / gate_b_pending`
  - 默认显示 `task_tree`
  - 可切到 `execution_reports / qa_reports / branch_acceptance_reports`
- `governing / gate_c`
  - 默认显示 `proposals`
  - 可切到 `decision_log / failure_registry`

### 4. Right Action Panel

显示当前上下文允许的动作：

- Gate A / Gate B：
  - `approve`
  - `revise`
  - `reject`
- Gate C：
  - `approve <proposal_id>`
  - `reject <proposal_id>`
  - `approve-all`
  - `reject-all`
- 非 gate 等待态：
  - `inspect`
  - `watch`
  - `status`
  - `open-workspace`（仅在 workspace 协议启用时显示）

补充规则：

- 如果 Gate C 只有 1 个 pending proposal，`approve` / `reject` 可以省略 `<proposal_id>`，默认作用于唯一提案。
- 如果 workspace 协议尚未启用，右栏和 command bar 都不应显示 `open-workspace`。

### 5. Footer Command Bar

统一命令入口，避免用户在不同页面学不同热键。

---

## 命令语义

### 核心命令

- `start "<requirement>"`
  - 创建 mission 并进入交互壳
- `resume <mission_id>`
  - 重新进入既有 mission
- `status`
  - 显示 mission 当前 phase/gate/总体进度
- `inspect targets`
  - 列出所有支持的 inspect selector，作为命令发现入口
- `watch [limit]`
  - 进入全屏 timeline 跟随模式，可选限制最近事件条数
- `inspect brief|memo|cards|task_tree|contract <task_id>|report <task_id>|qa <task_id>|proposal <id>`
  - 打开对应工件
- `approve`
  - 对当前 Gate A/B 提交 approve；若 Gate C 只有一个 pending proposal，也可作为该 proposal 的快捷批准
- `revise <comments>`
  - 对当前 Gate A/B 提交 revise
- `reject <comments>`
  - 对当前 Gate A/B 提交 reject；若 Gate C 只有一个 pending proposal，也可作为该 proposal 的快捷拒绝
- `approve <proposal_id>`
  - 批准指定 proposal
- `reject <proposal_id>`
  - 拒绝指定 proposal
- `approve-all`
  - 批准当前 Gate C 下全部 pending proposals
- `reject-all`
  - 拒绝当前 Gate C 下全部 pending proposals
- `open-workspace <task_id>`
  - 输出或打开对应 task 的 workspace 路径
- `missions`
  - 查看当前 `state_root` 下的 mission 列表
- `switch <mission_id>`
  - 切换到另一个 mission
- `quit`
  - 退出 TUI，不删除任何状态
- `help` / `?`
  - 输出当前会话命令清单与下一步建议动作

### 命令原则

1. `approve / revise / reject` 只对“当前等待的 gate”生效。
2. Gate C 的决策对象是 proposal，不是抽象 gate；因此多 proposal 场景必须显式指定 `<proposal_id>` 或使用 `approve-all / reject-all`。
3. `watch [limit]` 进入全屏 timeline 模式，`Esc` 或 `:back` 返回三栏工作台。
4. `open-workspace` 只有在 workspace 协议真的启用时才出现，不能给用户一个注定报错的假动作。
5. `inspect` 是只读命令，不改变状态。
6. 任何写操作执行前，右栏应明确显示目标 gate、目标 proposal（若有）与影响范围。

---

## 状态切换

```mermaid
stateDiagram-v2
    [*] --> CreatingMission
    CreatingMission --> GateAPending
    GateAPending --> PlanningExecuting: approve
    GateAPending --> RevisingDecision: revise
    GateAPending --> MissionRejected: reject

    RevisingDecision --> GateAPending

    PlanningExecuting --> GateBPending: all tasks passed + branch composed pass
    PlanningExecuting --> Blocked: execution blocked

    Blocked --> PlanningExecuting: retry/resume
    Blocked --> MissionRejected: abort

    GateBPending --> Governing: approve and proposal exists
    GateBPending --> MissionCompleted: approve and no proposal
    GateBPending --> PlanningExecuting: revise
    GateBPending --> MissionRejected: reject

    Governing --> MissionCompleted: approve all proposals
    Governing --> MissionCompleted: reject all proposals

    MissionCompleted --> [*]
    MissionRejected --> [*]
```

### TUI 行为要求

- 到达 `Gate A / Gate B / Gate C` 时：
  - UI 自动切换到对应 Gate 审批视图
  - 右栏动作切换为该 Gate 的 allowed actions
  - command bar 提示当前可执行命令

- 从非 gate 状态切到 gate 状态时：
  - 主面板自动聚焦 `gate_packet`
  - 不要求用户手动 `inspect gate_packet`

- 进入 `watch` 时：
  - 主面板切换为全屏 timeline 流
  - 左右栏暂时隐藏
  - `Esc` 或 `:back` 返回之前的三栏布局和聚焦对象

---

## `/snapshot + /events` 终端客户端同步协议

TUI 绝不能把自己的内存状态当真相源。  
它应该完全服从后端的 read model 和事件流。

### 同步原则

1. 首次进入 mission：
   - 先 `GET /api/v1/missions/{mission_id}/snapshot`
   - 用 snapshot 全量初始化 UI
2. 然后订阅：
   - `GET /api/v1/missions/{mission_id}/events`
3. 后续更新：
   - UI 仅通过事件增量更新本地视图
4. 一旦游标丢失或 gap 过大：
   - 服务端发送 `mission:snapshot`
   - UI 丢弃本地派生状态，重新以 snapshot 全量重建

### 同步时序

```mermaid
sequenceDiagram
    participant UI as TUI
    participant API as CodeMesh API

    UI->>API: GET /missions/{id}/snapshot
    API-->>UI: MissionRecord snapshot
    UI->>UI: render full state

    UI->>API: GET /missions/{id}/events (Last-Event-ID = latest)
    API-->>UI: SSE events...
    UI->>UI: apply incremental updates

    API-->>UI: event: mission:snapshot (gap_too_large)
    UI->>UI: discard derived state
    UI->>UI: re-render from snapshot payload
```

### UI 本地状态分层

- `server_state`
  - 最近一次 snapshot + 已应用事件后的结果
- `view_state`
  - 当前选中的 panel / artifact / scroll position
- `input_state`
  - command bar 当前输入文本

规则：
- 只有 `view_state` 和 `input_state` 可以纯客户端维护
- `server_state` 只能由 `/snapshot + /events` 推导

---

## 与当前实现的关系

当前已经有：
- `GET /api/v1/missions/{mission_id}/snapshot`
- `GET /api/v1/missions/{mission_id}/timeline`
- `GET /api/v1/missions/{mission_id}/events`
- `GET /api/v1/missions/{mission_id}/gates/{gate_name}`
- batch CLI：`mission create / gate / proposal / gate-package / inspect / patch / workspace / workspace-recover / intervene / list / show`
- 长期交互壳：`start / resume`
- 正式 Textual 工作台：`tui start / tui resume`
- `watch/back`、proposal 决策、workspace 恢复等主流程动作

仍在持续深化：
- TUI 读面与交互细节的可用性打磨（信息密度、默认聚焦、错误提示一致性）
- 终端渲染性能与长任务场景下的体验优化

所以这份文档的定位是：
- **当前 CLI/TUI 产品形态的正式交互契约**
- **后续体验迭代的验收基线**

---

## 推荐技术实现

- 渲染层：`textual`
- 富文本与 diff/表格：`rich`
- 同步模型：
  - 首次 `snapshot`
  - 后续 `events`
  - 必要时按需拉取 `gate-packet / task-tree / reports`

实现顺序建议：

1. 先做 `start / resume`
2. 再做三栏布局
3. 再做 command bar
4. 再把 `open-workspace` 接到真实 workspace 协议
5. 最后才做花哨动画和快捷键

不要反过来。  
先做“好看”，最后通常只会得到一个漂亮但不可靠的壳。
