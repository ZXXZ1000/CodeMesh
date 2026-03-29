# 运行时目录与 CLI 体验设计

本文回答一个很实际的问题：用户真正使用 CodeMesh 时，要把什么路径交给系统，状态/记忆/工件/代码分别落在哪里，终端里第一眼看到什么。

目标不是再发明一个“概念层”，而是给后续 `真实 Codex Executor`、`交互式 CLI`、`隔离 worktree` 提供统一运行时协议。

---

## 设计原则

1. 用户只需要明确两类路径：
   - `project_root`：要被构建/修改的工程目录
   - `state_root`：CodeMesh 自己的状态与工件目录
2. 用户代码和 CodeMesh 自身状态分离存放。
3. 所有可恢复状态都必须落盘，不依赖进程内内存。
4. 人类可读文档和机器可恢复状态分开：
   - 机器恢复靠结构化 `json/yaml`
   - 人类审阅靠 `md`
5. 任务级隔离优先用独立 worktree / branch，而不是在主工程目录里直接乱改。

---

## 用户输入

### 最小必填

- `project_root`
  - 含义：本次 mission 要构建或修改的目标工程目录。
  - 建议默认值：当前 shell 所在目录。
  - 若目录不存在：
    - `create` 模式可创建新工程目录
    - `attach` 模式必须报错，不偷偷创建

- `state_root`
  - 含义：CodeMesh 的状态、工件、事件、工作区元数据目录。
  - 建议默认值：`<project_root>/.codemesh/`
  - 不再建议继续用仓库外的孤立 `.codemesh_state`，因为用户会丢上下文。

### 推荐命令形态

```bash
codemesh start "做一个用户管理服务" \
  --project-root /path/to/my-service \
  --state-root /path/to/my-service/.codemesh
```

如果用户已经 `cd` 到工程目录，推荐简化为：

```bash
codemesh start "做一个用户管理服务"
```

此时：
- `project_root = $PWD`
- `state_root = $PWD/.codemesh`

---

## 目录布局

建议统一采用下面这套目录协议。

```text
<project_root>/
├── src/ | app/ | ...                 # 用户代码
├── tests/                            # 用户测试
├── README.md                         # 用户项目文档
└── .codemesh/
    ├── missions/
    │   └── <mission_id>/
    │       ├── state.json            # 可恢复 mission 状态
    │       ├── timeline.jsonl        # 事件流审计
    │       ├── gate_a_packet.json
    │       ├── gate_b_packet.json
    │       ├── gate_c_packet.json
    │       ├── decision/
    │       │   ├── mission_brief.md
    │       │   ├── option_memo.md
    │       │   └── viewpoint_cards.json
    │       ├── planning/
    │       │   ├── task_tree.yaml
    │       │   └── task_contracts/
    │       │       └── <task_id>.yaml
    │       ├── execution/
    │       │   ├── reports/
    │       │   │   └── <task_id>.json
    │       │   ├── qa/
    │       │   │   └── <task_id>.json
    │       │   └── branch_acceptance/
    │       │       └── <branch_id>.json
    │       ├── governance/
    │       │   ├── decision_log.json
    │       │   ├── failure_registry.json
    │       │   └── proposals.json
    │       └── notes/
    │           └── mission_summary.md # 系统从 timeline 派生的只读摘要
    ├── workspaces/
    │   └── <mission_id>/
    │       └── <task_id>/            # task 级独立工作区 / worktree
    ├── patches/
    │   └── <mission_id>/
    │       └── <task_id>.patch
    ├── memory/
    │   ├── mission_index.json
    │   └── summaries/
    │       └── <mission_id>.json
    ├── logs/
    │   └── runtime.log
    └── tmp/
```

---

## 各类数据存放规则

### 1. 用户代码

- 存放位置：`project_root`
- 这是最终交付物目录。
- 用户永远应该把这里理解成“真正的代码库”。

### 2. 任务工作区

- 存放位置：`.codemesh/workspaces/<mission_id>/<task_id>/`
- 用途：子任务隔离执行。
- 推荐实现：
  - v1：拷贝目录或轻量镜像
  - v2：git worktree + task branch

`workspace` 和 `patch` 不是并列概念，而是产出链：

```text
workspace/<task_id>/ ──执行完成──> diff ──> patches/<task_id>.patch ──QA PASS──> merge 回 project_root
```

两种实现差异：
- v1：`workspace` 是 `project_root` 的目录副本，`patch` 来自目录 diff。
- v2：`workspace` 是 git worktree，`patch` 来自 git diff。

当前已经落地的自动 merge 前提：
- copy workspace：按 `owned_paths` 受控回写到 `project_root`
- git worktree：会把任务改动提交到 task branch，再尝试 merge 回 `target_branch`
- 但为了不偷偷改用户仓库状态，只有当 `project_root` 当前检出的分支就是 `target_branch` 时，才允许自动 git merge；否则直接阻断并上交给上层决策

### 3. 结构化状态

- 存放位置：`.codemesh/missions/<mission_id>/state.json`
- 用途：重启恢复的唯一真相源。
- 必含：
  - mission snapshot
  - gate history
  - artifact refs
  - governance summary
  - 当前 gate
  - 当前 phase

这里不再单独维护 `snapshot.json`。  
原因很简单：`state.json` 已经是真相源；API/CLI 需要的 snapshot 应该从 `state.json + artifact store` 实时组装，而不是在磁盘上维护第二份几乎相同的状态副本。

### 4. 审计事件

- 存放位置：`.codemesh/missions/<mission_id>/timeline.jsonl`
- 用途：审计、回放、CLI watch、SSE 恢复。
- 每行一条事件，禁止覆盖写。

### 5. 人类工作文档

- 存放位置：`.codemesh/missions/<mission_id>/decision/*.md`、`notes/mission_summary.md`
- 用途：让人类看得懂，而不是给恢复逻辑吃。
- 原则：人类文档不参与状态恢复，但要能从 `state.json` 追溯到它们。
- `mission_summary.md` 不是人类手写日志，而是系统从 `state.json + timeline.jsonl` 自动生成的只读摘要。

### 6. 记忆

- 存放位置：`.codemesh/memory/`
- 用途：存 mission 级摘要，不存原始全文。
- 当前定位：`v3+ 占位`。Phase 2 不实现跨 mission 长期记忆，只保留目录协议。
- 建议只保留：
  - mission 摘要
  - 失败模式摘要
  - proposal 归纳结果

### 7. patch 与执行报告

- patch：`.codemesh/patches/<mission_id>/<task_id>.patch`
- execution report：`.codemesh/missions/<mission_id>/execution/reports/<task_id>.json`
- 原则：
  - patch 是“改了什么”
  - report 是“为什么这么改、测试如何、风险是什么”

---

## 用户直接看到什么

CodeMesh CLI 不该让用户面对一堆散命令和原始 JSON。默认体验应该是一块长期存在的工作台。

### 启动后第一屏

```text
CodeMesh Mission Console
project: /path/to/my-service
state:   /path/to/my-service/.codemesh
mission: mission-20260328-001

Phase: Gate A Pending
Summary: mission brief and option memo are ready for approval

Artifacts
  [1] brief
  [2] option_memo
  [3] cards
  [4] gate_packet

Actions
  approve
  revise
  reject
  inspect <artifact>
  status
  events
  exit
```

说明：
- 如果当前是 Gate C 且存在多个 pending proposals，动作区应显示 `approve <proposal_id> / reject <proposal_id> / approve-all / reject-all`，而不是模糊的 `approve / reject`。
- `open-workspace <task_id>` 只有在 workspace 协议已经启用时才应该显示；未启用时不应给出这个动作。

### 交互式体验要求

- `start`
  - 创建 mission，进入长期交互壳
- `status`
  - 查看当前 phase / gate / task 进度
- `inspect brief|memo|task_tree|gate_packet|qa|proposal`
  - 浏览关键工件
- `approve / revise / reject`
  - 对当前 Gate A/B 提交决策
- `approve <proposal_id> / reject <proposal_id>`
  - 对当前 Gate C 的指定 proposal 提交决策
- `approve-all / reject-all`
  - 对当前 Gate C 的全部 pending proposals 提交批量决策
- `watch [limit]`
  - 切到全屏 timeline 跟随模式，可选限制最近事件条数
- `open-workspace <task_id>`
  - 打开某个 task 的工作区路径（仅 workspace 协议启用时显示）

### 非交互式体验要求

保留当前 batch 风格命令，作为脚本接口：

- `mission create`
- `mission gate`
- `mission proposal`
- `mission gate-package`
- `mission list`
- `mission show`

---

## 与当前实现的对应关系

当前已经落地：

- `MissionStateRepository`
- `build_runtime(project_root=..., state_root=...)`
- `MissionControlService.get_gate_packet()`
- `MissionControlService.get_patch()`
- `GET /api/v1/missions/{mission_id}/gates/{gate_name}`
- `GET /api/v1/missions/{mission_id}/patches/{task_id}`
- `codemesh mission gate-package ...`
- `codemesh mission patch ...`
- `timeline / events / snapshot` 最小恢复链路
- `workspace_root=<state_root>/workspaces`
- workflow / pipeline 现在会把任务执行物化到 `.codemesh/workspaces/<mission>/<task>/`
- `patch_root=<state_root>/patches`
- workflow / pipeline 现在会把工作区相对于 `project_root` 的 diff 写到 `.codemesh/patches/<mission>/<task>.patch`
- CLI mission payload 会回显 `runtime.workspace_root`
- CLI mission payload 会回显 `runtime.patch_root`
- patch 工件现在可直接通过 MissionControl / HTTP / CLI 读取，不需要用户手工翻目录
- 长期交互壳：`codemesh start / codemesh resume`
- 正式 Textual 工作台：`codemesh tui start / codemesh tui resume`

当前还没有落地：
- 真实 Codex executor 的 patch 回传与文件围栏映射

所以这份设计的定位是：

- **当前实现的上位约束**
- **下一步做真实执行器与 workspace/patch 围栏协议收口的路径约束**

---

## 实施顺序建议

1. 让 `CommandCodexExecutor` 真正消费 patch 回传，并与 `ExecutionReport.patch_*` 对齐
2. 再引入 task workspace / worktree 的更强隔离模式
3. 再持续完善交互式 CLI/TUI 的信息密度和稳定性

不要反过来。  
先把 TUI 做漂亮，再回头补路径协议，只会把状态和工作区搞成一团糟。
