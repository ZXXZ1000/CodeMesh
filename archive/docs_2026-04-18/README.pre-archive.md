# CodeMesh

## 真相源

日常对齐当前产品，只看这 3 份：

- [README.md](README.md)：一句话定位、当前现实、入口和使用方式
- [docs/产品文档.md](docs/产品文档.md)：v1 产品合同
- [TODO.md](TODO.md)：直到完成的唯一主线

如果你要回答“今天离 v1 完成还差多少”，再看 [docs/v1完成判定.md](docs/v1完成判定.md)。

除这 4 份外，其余文档默认视为参考材料、历史快照或设计草稿，不作为当前产品真相源。

## 1 分钟理解 CodeMesh

CodeMesh 要做的，不是“让一群 Agent 自由发挥写代码”，而是把目标文档、审批、任务合同、执行证据、恢复动作和最终验收，收成一条可追溯、可审计、可中断的本地工作流。

### 目标故事

Alice 是一个独立开发者。她对着终端输入：

```bash
codemesh start "给我的 API 加上用户认证"
```

15 秒后，终端显示了 4 个 AI 角色的讨论结论和一份方案摘要。
Alice 看了 30 秒，输入 `approve`。

系统把任务拆成 3 个合同，在隔离工作区里并行执行。
2 分钟后，Alice 看到了 3 份执行报告、2 个 patch diff、和 1 份 QA 报告。
她 approve 了 Gate B。代码被安全合并到她的主分支。

整个过程 Alice 没有写一行代码，但每一步都有结构化证据可审查。

这就是 CodeMesh 要收成的 v1 用户故事。

### 当前现实（2026-04-18）

- `Goal Brief / Gate A/B/C / task contract / workspace / patch / QA / operations` 已经是真实主干，不是 PPT。
- 默认决策链仍然是规则策略；只有显式设置 `CODEMESH_USE_LLM_DECISION=true`，Gate A 里的多角色讨论才会走 LLM。
- 默认执行器仍然是 `StubExecutor`；不传 `--executor-command` 时，主要验证闭环、证据链、工作区和恢复语义，不承诺真实代码改动。
- 要让目标工程真的被修改，必须显式接入外部执行器；当前正式接缝是 `codemesh.execution.codex_adapter` + `--executor-protocol codemesh_v1`。
- 当前唯一主线不是网页、多用户或 SaaS，而是把单用户、本地优先、CLI/TUI 的 mission 闭环彻底收稳。

## 快速开始

### 1. 安装

CodeMesh 是一个装在目标项目外部的工具。你先安装它，再把它指向你真正要改的工程。

```bash
git clone <your-fork-or-this-repo>
cd CodeMesh
uv tool install -e .
codemesh doctor
```

如果你要参与这个仓库本身的开发，而不只是使用 CLI，再额外执行：

```bash
uv sync --extra dev
```

`codemesh doctor` 是第一道真相检查。它会直接告诉你 `codex` 有没有装好、模型变量有没有配、`codex exec` 能不能真的跑起来。别靠猜。

### 2. 配置环境变量

最常用的 3 个环境变量如下：

| 变量 | 作用 | 默认行为 |
|---|---|---|
| `CODEMESH_USE_LLM_DECISION` | 是否让决策环使用 LLM 生成 `mission_brief / viewpoint_cards / option_memo` | 未设置时按 `false` 处理，走规则决策；支持 `true/false`、`1/0`、`yes/no`、`on/off` |
| `CODEMESH_CODEX_MODEL` | 指定 CodeMesh 调用 Codex 时使用的模型 | 未设置时，决策层默认 `gpt-5.4`；执行链路则回落到各自执行器默认值。想要结果稳定可复现，建议显式设置 |
| `CODEMESH_CODEX_BIN` | 指定 `codex` 可执行文件路径 | 默认值是 `codex`，即直接从 `PATH` 查找 |

一个最小可用配置示例：

```bash
export CODEMESH_USE_LLM_DECISION=true
export CODEMESH_CODEX_MODEL=gpt-5.4
export CODEMESH_CODEX_BIN=codex
```

如果你的 `codex` 不在系统 `PATH` 里，就把 `CODEMESH_CODEX_BIN` 指到绝对路径，别指望运行时替你猜。

### 3. 第一个任务

最短路径就是直接让它对一个真实项目开工：

```bash
codemesh start "给我的 API 加上用户认证" --project-root /absolute/path/to/your-project
```

你会经历这几个阶段：

1. CodeMesh 先生成方案摘要和 Gate A 审批包。
2. 你阅读后输入 `approve`，或者用 `revise <comments>` 要求重做方案。
3. 系统把任务拆成合同，在隔离工作区执行，并生成执行报告、QA 报告和 patch diff。
4. 你在 Gate B 审核交付证据，再决定是否合并。

如果你已经在目标工程目录里，也可以直接运行：

```bash
codemesh start "给我的 API 加上用户认证"
```

先说清楚默认行为：

- 不传 `--executor-command` 时，CodeMesh 会使用 `StubExecutor`。这条路径适合验收 Goal Brief、Gate、任务合同、证据链和恢复流程，不等于真实改码。
- 要接入真实执行链路，请显式传外部执行器，或者直接看 [端到端真实Codex调用测试流程](docs/端到端真实Codex调用测试流程.md)。

一个最小的真实 Codex 接法示例：

```bash
codemesh start "给我的 API 加上用户认证" \
  --project-root /absolute/path/to/your-project \
  --executor-command "uv run python -m codemesh.execution.codex_adapter" \
  --executor-protocol codemesh_v1
```

第一次跑时，建议你把重点放在这三件事上：

- 看 Gate A 摘要是否真的在解决你的问题，而不是瞎扩 scope。
- 看 Gate B 里的 `execution_report / qa_report / patch diff` 是否互相对得上。
- 任何不确定的地方，先运行 `next` 和 `inspect <artifact>`，不要盲批。

### 4. 常见问题排查

先记住一条：排查时先跑 `codemesh doctor`。这比你盯着报错猜半天有效得多。

**Codex CLI 未安装**

- 现象：`codemesh doctor` 提示 `Codex CLI: 未安装`，或者 `which codex` 找不到结果。
- 处理：

```bash
which codex
codemesh doctor
export CODEMESH_CODEX_BIN=/absolute/path/to/codex
```

- 如果你已经装了 `codex`，但不是标准路径，就显式设置 `CODEMESH_CODEX_BIN`。

**模型不支持**

- 现象：`codex exec` 失败，提示模型不存在、没有权限，或者当前账号不支持该模型。
- 处理：

```bash
export CODEMESH_CODEX_MODEL=<a-model-your-codex-account-actually-supports>
codex exec "echo test"
codemesh doctor
```

- 别把“默认值”当成“你一定可用”。模型是否可用，取决于你当前的 Codex CLI 版本、登录状态和账号权限。

**权限问题**

- 现象：无法写入 `project_root`、无法创建 `.codemesh/`、工作区创建失败，或者 `codex exec` 报权限错误。
- 处理：

```bash
ls -ld /absolute/path/to/your-project
test -w /absolute/path/to/your-project && echo writable
```

- 确保你对目标工程目录有读写权限。
- 确保 `project_root` 使用绝对路径，避免在错误目录下生成状态。
- 如果只是先验证链路是否通，先拿一个你自己完全可写的目录试跑，不要上来就怼只读目录或受限挂载盘。

**CodeMesh** 是一个合同驱动的 mission orchestration 系统。它把一句自然语言需求，转成 `Goal Brief -> Gate -> task contract -> execution evidence -> acceptance` 这条受控链路。默认路径先验证这条链路是否成立；接入真实执行器后，再把这条链路推向真实代码改动。

与 MetaGPT 等"让 Agent 自由协作"的路线不同，CodeMesh 假设 **Agent 不可信**——通过工件（Artifact）作为唯一协作媒介、TaskContract 作为执行围栏、三层 Gate 作为人类审批硬停点来保证产出质量。

## 当前目标（2026-04-18）

- 单用户、本地优先、CLI/TUI。
- 从 `Goal Brief` 开始，而不是从孤立 task 开始。
- 让 Gate A / Gate B / Gate C 变成真正可判断的产品面。
- 让默认真相源始终只有一条，不允许文档故事和运行时现实分裂。
- 让真实 Codex 路径成为官方可复演 happy path，而不是隐藏接缝。

如果你更关心“用户到底怎么用、路径怎么指定、状态/文档/代码分别落哪”，直接看 [运行时目录与CLI体验设计](docs/运行时目录与CLI体验设计.md)。
如果你更关心“终端界面应该长什么样、状态怎么同步、命令怎么交互”，直接看 [终端TUI交互设计](docs/终端TUI交互设计.md)。
如果你现在就要“真实调用 Codex + 走完整 human-in-loop”，直接看 [端到端真实Codex调用测试流程](docs/端到端真实Codex调用测试流程.md)。
如果你想直接看“目标、现状、完成判定”三件事怎么对齐，先看 [docs/v1完成判定.md](docs/v1完成判定.md)。
如果你更关心“这套系统为什么这样设计、背后的 AI coding 协作哲学是什么”，直接看 [CodeMesh 核心思想与协作方法论](CodeMesh%20核心思想与协作方法论.md)。

---

## 安装形态

CodeMesh 的产品定位是一个装在外面的工具，而不是塞进目标项目里的框架。

- `CodeMesh 本体`：独立安装的工具本身
- `project_root`：用户真正要构建或修改的目标工程
- `state_root`：围绕这个目标工程产生的 mission 状态、workspace、patch、事件与工件目录

当前推荐本地安装方式：

```bash
uv tool install -e .
```

安装后，典型使用方式是：

```bash
codemesh start "做一个用户管理服务" --project-root /path/to/my-service
```

如果你已经在目标工程目录里，也可以直接：

```bash
codemesh start "做一个用户管理服务"
```

## 开发与校验

CodeMesh 当前的本地开发与 CI 统一使用 `uv`。最小质量门禁已经收口成三条命令：

```bash
uv sync --extra dev
uv run ruff check src tests
uv run mypy src
PYTHONPATH=src uv run pytest -q
```

仓库同时附带了 `.github/workflows/ci.yml`，会在 `push / pull_request` 上自动执行这三类检查，避免“本地能跑、提交后漂掉”。

---

## 系统拓扑

`CodeMeshRuntime` 的主干结构如下。CLI 和 HTTP 只是不同入口，后端编排骨架不变。

```mermaid
flowchart LR
    User["Human / CLI / API"] --> API["api\n入口适配层"]
    API --> Orchestrator["missions\nOrchestrator / Pipeline"]

    Orchestrator --> MissionSvc["missions\nMissionService"]
    Orchestrator --> GateSvc["gates\nGateService"]
    Orchestrator --> Decision["decision\nDecisionService"]
    Orchestrator --> Planning["planning\nPlanningService"]
    Orchestrator --> Workflow["missions\nWorkflowService"]
    Orchestrator --> Governance["governance\nGovernanceService"]

    Workflow --> Execution["execution\nExecutionService"]
    Workflow --> QA["qa\nQAService"]

    MissionSvc --> Store["artifacts\nArtifactStore"]
    Decision --> Store
    Planning --> Store
    Execution --> Store
    QA --> Store
    Governance --> Store
```

**两个关键设计点**：

1. **Orchestrator 是调度器，不是状态容器**。它串联主流程的 Phase 转换，但不直接持有业务状态——状态全部在 Mission 模型和工件中。
2. **ArtifactStore 是系统底座**。所有关键节点的产出都是结构化工件，不是聊天痕迹。工件一旦锁定，任何节点都不能篡改。

---

## 工件数据流

系统的主数据流不是"消息聊天流"，而是"工件生产流"。每一步产出的工件，是下一步的唯一输入依据。

```mermaid
flowchart TD
    Request["raw_request"] --> Brief["mission_brief\n(含 coding_profile)"]
    Brief --> Cards["viewpoint_cards\n(Scout / Explorer / Critic)"]
    Brief --> Decider
    Cards --> Decider["Decider 收敛"]
    Decider --> Memo["option_memo"]

    Memo --> GateA["🚪 Gate A — 人类审批方向"]

    GateA -->|approve| Tree["task_tree"]
    Tree --> Contract["task_contract\n(含 scope / policy / protocol)"]

    Contract --> Exec["execution_report"]
    Contract --> QACheck["qa_report"]
    Exec --> QACheck
    Tree --> BranchReport["branch_acceptance_report"]
    QACheck --> Accept["acceptance_summary"]
    BranchReport --> Accept

    Accept --> GateB["🚪 Gate B — 人类审批交付"]

    GateB --> Gov["decision_log\nfailure_registry\nproposal"]
    Gov --> GateC["🚪 Gate C — 人类审批规则演进"]
```

**已落地的工件**：`mission_brief`、`option_memo`、`task_tree`、`task_contract`、`execution_report`、`qa_report`、`repository_qa_report`、`branch_acceptance_report`、`governance summary / decision_log / failure_registry / proposal`。

其中治理面最近补实了一条很关键的追溯链：`failure_registry` 不再只有失败摘要，当前已经会带回指到 `execution_report / qa_report` 的 `artifact_refs`，Gate C 审批和后续排障不用再靠人工猜证据来源。

**已落地但仍属最小形态**：mission snapshot / timeline 读取面、基于 timeline 的 SSE 编码输出、state-root 持久化、统一 `GatePacket` 审批包读面、最小 Gate 写入口、Gate C proposal 审批流、`CommandCodexExecutor/CodexCliExecutor` 外部执行接缝，以及按 `option_memo.modules` 或显式模块偏好生成的可配置 foundation plan。CLI/runtime 现在还额外支持显式选择外部执行协议：`raw_request` 兼容普通命令执行器，`codemesh_v1` 则走正式的 `codemesh.execution.v1` envelope。

这条主线最近又补实了三个产品级收口点：

- foundation workflow 产出的 `repository_qa_report` 已经是一等工件：它会写入 mission `artifact_refs.repository_qa_report_id`，进入 Gate B review package，也有独立只读接口，不用再从 acceptance summary 里反推仓库级验收结果。
- `GateBReviewPackage` 现在已经固定带 `gate_b_checklist`：其中 `requirement_coverage` 会把 `mission_brief.acceptance_criteria` 映射到执行/QA证据，`risk_assessment` 会汇总 `execution_report.unresolved_risks` 与失败的 repository checks，`documentation_check` 会覆盖任务合同文档以及根文档 `SDK使用说明.md` / `开发者API说明文档.md`。
- `build_runtime(..., repository_check_config=...)` 现在支持把仓库级命令检查注入 workflow / pipeline，例如显式跑 `ruff`、`mypy` 或自定义命令，并把 `command / exit_code / stdout / stderr` 收进结构化 QA 报告。
- `build_runtime(..., operation_exporter=...)` 现在支持挂接外部 observability exporter；若 `state_root` 同时存在，会与默认 JSONL exporter 并行 fan-out 导出。
- 对启用了 `task_branch` 隔离且最终成功合并的任务，系统会在安全条件成立时自动清理对应 workspace，并在 git worktree 场景下一并删除临时 task branch；失败、阻断、冲突任务则保留现场，方便人工排查。
- Gate A 的 `REVISE` 已经不是覆盖式改写：系统会把 revise comments 作为增量历史累积，按最新优先级重跑决策链，并生成新的 `brief/cards/memo :rev:<n>` 工件，旧版本继续保留。

**已占位待补实**：真实 Codex 默认 happy path、更稳定的外部 SDK、以及更完整的远端化产品面；这些属于当前收口尾项与下一轨，不应再和当前主线混写。

## Mission 读模型与事件流

CodeMesh 当前已经有一套最小但可用的 mission 读模型恢复链路，核心不是“前端自己拼状态”，而是直接消费后端已经收口好的 `MissionRecord + MissionEvent`：

- `GET /api/v1/missions/{mission_id}/snapshot` 返回 `ArtifactPayloadResponse`，其中 `payload` 是完整 mission read model，包含 `mission_snapshot`、`acceptance_summary`、`governance_summary`、`artifact_refs`。前端恢复时应以它为全量重建源。
- `GET /api/v1/missions/{mission_id}/timeline` 返回结构化事件数组；每条事件都带 `mission_id`、`event_id`、`event_type`、`payload`、`created_at`，适合审计页、调试页和离线回放。
- `GET /api/v1/missions/{mission_id}/events` 现在会先做 timeline 回放，再在同一连接上继续推送该 mission 的新事件。未携带 `Last-Event-ID` 时先回放整条 timeline；携带合法游标时先回放 `event_id > cursor` 的增量；若游标非法、为负数或已经超出当前最新事件，则先返回单条 `mission:snapshot` 事件，`data` 中携带最新 mission 读模型和 `reason="gap_too_large"`，客户端应丢弃本地状态并用 snapshot 全量重建。
- `GET /api/v1/missions/{mission_id}/repository-qa-report` 直接返回当前 mission 的仓库级 QA 工件；交互 shell 的 `inspect repository_qa` / `repository-qa` / `repository_qa_report` 读取的是同一份工件。
- `GET /api/v1/missions/{mission_id}/operations` 直接返回结构化运行记录；它和 timeline 并行存在，面向排障和审计，而不是阶段流展示。现在还支持 `task_id / status_filter / module / trace_id / span_id / parent_span_id` 过滤。
- `GET /api/v1/missions/{mission_id}/runtime-health` 返回 mission 级运行时目录一致性诊断，覆盖 `state.json / operations.jsonl / artifacts / patch / workspace` 读面自检，并给出 `primary_inspect_selector` 与 `suggested_queries`。
- `GET /api/v1/missions/{mission_id}/runtime-layout` 返回运行时目录职责图（真相源/证据日志/派生工件/工作现场），明确哪些路径会影响恢复，哪些只是辅助诊断或执行现场。
- `GET /api/v1/missions/{mission_id}/operations/summary` 返回 mission 级轻量 observability 汇总，至少包含 `total/succeeded/failed/blocked`、`trace_count`、`distinct_task_count`、`module_summaries` 与 `diagnosis`；交互 shell、TUI 与 batch inspect 读取的是同一份摘要。
- `GET /api/v1/missions/{mission_id}/operations/diagnosis` 返回诊断视图（`severity / recommended_surface / reason / latest_failure_* / primary_inspect_selector / suggested_inspect_selectors`）；它当前是从 `operations-summary.payload.diagnosis` 提取出来的稳定只读面，不是另一套独立存储。
- `GET /api/v1/missions/{mission_id}/operations/traces` / `.../operations/traces/{trace_id}` 现在会返回 trace 级摘要和 span tree，可直接回答“哪条链路卡住了、根 span 是谁、子步骤有哪些”。
- batch CLI 的 inspect target 使用连字符：`operations`、`operations-summary`、`operations-diagnosis`、`operations-traces`、`operation-trace-tree --trace-id <trace_id>`；长期 shell 与 TUI 同时接受连字符与下划线形式，并已支持 `operations-diagnosis` / `operations_diagnosis`。
- `GET /api/v1/missions/{mission_id}/workspaces` / `.../workspaces/{task_id}` 当前已经能稳定表达 `active / retained / merged / merge_blocked / cleaned` 这些生命周期状态，metadata 还会额外暴露 `recovery_action / recovery_state / openable / retry_safe / cleanup_safe / manual_resolution_required / terminal / last_transition_at`，调用方不需要再靠“目录还在不在”猜任务现场。
- `repository_qa_report` 当前已有独立公共读面：HTTP `GET /api/v1/missions/{mission_id}/repository-qa-report`、Python `get_repository_qa_report()`、batch CLI `mission inspect <mission_id> repository-qa-report --json`，以及 shell/TUI 的 `inspect repository_qa` 系列 selector。

这里也别吹过头：当前 `/events` 已经是**进程内实时事件通道**，但还不是跨进程、可持久恢复、可水平扩展的事件总线。它已经足够支撑当前 CLI/TUI 的实时体验，不该再被表述成“只有静态回放”；但也不该被包装成完整消息基础设施。

---

## 三环与三门

CodeMesh 的协作结构是**三个环 + 三个门**。环是工作空间，门是人类审批断点。Gate 不属于任何一个环——它们是环与环之间的隔离层。

```mermaid
flowchart TB
    subgraph DecisionRing["决策环 — 方向收敛"]
        Raw["raw_request\n产品约束\ncoding_profile"]
        Strategist["Strategist"]
        Analysts["Scout / Explorer / Critic"]
        DeciderNode["Decider"]
        Raw --> Strategist --> Brief2["mission_brief"]
        Brief2 --> Analysts --> Cards2["viewpoint_cards"]
        Brief2 --> DeciderNode
        Cards2 --> DeciderNode --> Memo2["option_memo"]
    end

    Memo2 --> GateA2["🚪 Gate A\n人类确认方向"]

    subgraph ExecutionRing["执行环 — 合同交付"]
        GateA2 -->|approve| Planner["Planner / Router"]
        Planner --> Tree2["task_tree"]
        Tree2 --> Contract2["task_contract"]
        Contract2 --> Executor["Codex Executor"]
        Executor --> ExecReport2["execution_report"]
        Contract2 --> QA2["QA"]
        ExecReport2 --> QA2
        QA2 --> QAReport2["qa_report\nbranch_acceptance_report"]
    end

    QAReport2 --> GateB2["🚪 Gate B\n人类验收交付"]

    subgraph GovernanceRing["治理环 — 规则演进"]
        GateB2 --> Gov2["Governance"]
        Gov2 --> Artifacts2["decision_log\nfailure_registry\nproposal"]
    end

    Artifacts2 --> GateC2["🚪 Gate C\n人类审批规则升级"]
```

---

## 节点上下文矩阵

CodeMesh 的设计核心不是"多几个 Agent"，而是**每个节点的上下文边界必须清晰可校验**。以下矩阵定义了每个节点能看什么、不能碰什么、产出什么。

| 节点 | 代码映射 | 允许访问 | 禁止访问 | 产出 |
|---|---|---|---|---|
| **Strategist** | `decision.DecisionService` | `raw_request`、产品约束、`coding_profile` | `src/` 代码文件、`tests/`、`execution_report` | `mission_brief` |
| **Scout / Explorer / Critic** | `decision.DecisionService` | `mission_brief`、定向调研问题 | 其他角色的 cards、task_tree、execution_report | `viewpoint_cards` |
| **Decider** | `decision.DecisionService` | `mission_brief`、所有 `viewpoint_cards` | 直接修改 task_contract 或执行结果 | `option_memo` |
| **Planner / Router** | `planning.PlanningService` + `WorkflowService` | `option_memo`、验收标准、`coding_constitution` | 代码文件内容（只看目录结构和 module README） | `task_tree`、`task_contract` |
| **Codex Executor** | `execution.ExecutionService` | `task_contract`、`coding_profile`、`contract.filesystem_scope` 内代码、上游 `execution_report` 摘要 | `forbidden_paths` 内文件、其他 task 的 contract | `execution_report` |
| **QA** | `qa.QAService` | `task_contract`、`execution_report`、仓库级检查命令输出 | 修改合同、重新设计需求 | `qa_report`、`branch_acceptance_report` |
| **Human Gate** | `gates.GateService` | 审批包 / 验收包 / 提案包 | 直接写代码、跳过 Gate 改 Phase | `gate_decision` |
| **Governance** | `governance.GovernanceService` | `decision_log`、`failure_registry`、验收摘要 | 执行期对话细节、代码 diff | `proposal`、治理摘要 |

**为什么要这么严格？**

- Strategist 看到代码 diff 会被噪音污染，开始关心"这行该用 async 吗"而不是"产品方向对不对"。
- Executor 看到其他 task 的 contract 会"好心"帮忙改别人的模块，破坏隔离。
- QA 如果能改合同，就会倾向于降低标准来让自己通过，而不是诚实报告失败。

---

## 并发单元与边界控制

CodeMesh 的并发单位不是文件、函数或聊天回合，而是 **TaskContract**。

一份可执行的 TaskContract 至少包含：

| 字段 | 作用 |
|---|---|
| `goal` + `scope_description` | 做什么、不做什么 |
| `inputs` / `outputs` | 上下游工件依赖 |
| `filesystem_scope` | `owned_paths` / `readable_paths` / `forbidden_paths` |
| `import_policy` | 允许导入 / 禁止跨模块导入 / shared 策略 |
| `traceability` | 追溯到 `option_memo` 的哪条决策、`mission_brief` 的哪条验收标准 |

仓库级验收现在也不是“只做几条静态规则”。`RepositoryCheckConfig` 已经支持两类输入：

- 结构检查：基于 scoped python/init/test 文件集合做 `repository_scope`、`domain_purity`、`python_file_line_limit`、测试命名等规则化检查。
- 命令检查：通过 `command_working_directory + command_checks` 在目标工程上执行显式命令，并把 `exit_code / stdout / stderr` 作为结构化 QA 结果沉淀到 `repository_qa_report`。
| `execution_protocol` | 必须遵守"实现 → 测试 → 文档"闭环 |
| `merge_policy` | v1: task branch → merge 回 main；v2: isolated worktree |
| `model_tier` | v2: 指定执行器的模型档位 |

这意味着并发不是"谁先抢到文件谁改"，而是**每个执行单元在自己的围栏内完成任务，交付结构化报告，由 QA 验证合同是否满足后才允许合并**。

其中最关键的一条硬规则已经落地：`QAService` 现在会检查 `filesystem_scope_compliance`，执行报告一旦声明改动了 `owned_paths` 与声明文档之外的文件，QA 会直接判 FAIL。

当前 planner 的最小可配置语义已经落地：

- 默认情况下，`DecisionService` 会从需求里推导一组首批模块。
- 例如 `"Build a user service"` 当前会生成 `("app", "api")`，因此 foundation plan 会产出 2 个模块分支、4 个 task contract、2 个 branch acceptance 报告。
- 如果调用方显式传 `module="app"`，planner 会收敛回单模块、2 task + 1 branch 的保守路径。
- 如果调用方显式传 `modules=("app", "api")`，planner 会按给定顺序保留多模块切片；`create/start` 阶段写入的模块偏好也会持久化，后续 `gate/resume` 不会丢失。
- planner 现在有三种模板：`library_package`（保守默认）、`backend_crud`、`cli_tool`。不显式指定时会走确定性选择器（关键词规则）；显式传 `plan_template` 时会强制使用该模板。
- `module` 与 `modules` 是互斥入口：前者表达“强制单模块”，后者表达“固定多模块顺序”。
- 这个阶段仍然是“模块驱动的首批切片”，不是任意 DAG 编辑器；先把可用性做实，再继续放开自由度。

---

## 当前实现状态

当前代码不是“刚有入口的骨架”，而是“主流程已跑通、产品面正在收口”的状态。现在的重点是把读面、错误语义和交互面继续收硬，再逐步把节点解耦为真实多 Agent 执行单元。

| 设计角色 | 当前实现 | 状态 |
|---|---|---|
| Strategist / Scout / Explorer / Critic / Decider | 折叠在 `decision.DecisionService` | ✅ 骨架 |
| Planner / Router | `planning.PlanningService` + `WorkflowService` | ✅ 骨架 |
| Executor | `execution.ExecutionService` → `StubExecutor` / `CommandCodexExecutor` / `CodexCliExecutor` | ✅ seam + stub |
| QA | `qa.QAService`（含 execution checks + repository checks） | ✅ 骨架 |
| Governance | `governance.GovernanceService` | ✅ 骨架 |
| 系统组合根 | `app.build_runtime(project_root=..., state_root=..., operation_exporter=...)` | ✅ 可运行 |
| CLI 入口 | `api.cli.main` | ✅ 最小恢复式 CLI |
| HTTP/SSE 入口 | `api.create_app()` | ✅ 最小骨架 |

补充：`decision` 现在已提供五角色 `PromptContract`（含 `negative_example`），可作为后续真实 LLM 接入前的统一 prompt 协议基线。

**运行时入口**：

```python
from codemesh.app import build_runtime
from codemesh.gates import GateAction, GateDecision, GateName

runtime = build_runtime(
    project_root=".",
    state_root=".codemesh",
)
runtime.mission_pipeline.run_demo("我需要一个用户管理服务")
runtime.mission_orchestrator.run_minimal_flow("我需要一个用户管理服务")
runtime.mission_control_service.create_and_run("我需要一个用户管理服务")

record = runtime.mission_control_service.create_mission(
    "我需要一个用户管理服务",
    modules=("app", "api"),
)
record = runtime.mission_control_service.decide_gate(
    record.mission_snapshot.mission_id,
    GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
)
record = runtime.mission_control_service.decide_gate(
    record.mission_snapshot.mission_id,
    GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
)
```

说明：`mission_pipeline.run_demo()` 现在也遵循和主 workflow 一致的完成条件。执行失败时它会把 mission 留在 `executing`；执行成功但带 unresolved risks 时，它会像主流程一样停在 `Gate C`，而不是偷偷直接完成。

**当前已落地的最小 HTTP 路由**：

- `GET /health`
- `GET /meta/public-api`
- `POST /api/v1/missions`
- `GET /api/v1/missions`
- `GET /api/v1/missions/{mission_id}`
- `GET /api/v1/missions/{mission_id}/gates/{gate_name}`
- `GET /api/v1/missions/{mission_id}/snapshot`
- `POST /api/v1/missions/{mission_id}/gates/{gate_name}/decision`
- `GET /api/v1/missions/{mission_id}/brief`
- `GET /api/v1/missions/{mission_id}/cards`
- `GET /api/v1/missions/{mission_id}/option-memo`
- `GET /api/v1/missions/{mission_id}/acceptance`
- `GET /api/v1/missions/{mission_id}/governance`
- `GET /api/v1/missions/{mission_id}/decision-log`
- `GET /api/v1/missions/{mission_id}/failure-registry`
- `GET /api/v1/missions/{mission_id}/proposals`
- `GET /api/v1/missions/{mission_id}/artifacts`
- `GET /api/v1/missions/{mission_id}/task-tree`
- `GET /api/v1/missions/{mission_id}/task-contracts`
- `GET /api/v1/missions/{mission_id}/execution-reports`
- `GET /api/v1/missions/{mission_id}/qa-reports`
- `GET /api/v1/missions/{mission_id}/branch-acceptance-reports`
- `GET /api/v1/missions/{mission_id}/repository-qa-report`
- `GET /api/v1/missions/{mission_id}/operations`
- `GET /api/v1/missions/{mission_id}/operations/summary`
- `GET /api/v1/missions/{mission_id}/operations/diagnosis`
- `GET /api/v1/missions/{mission_id}/operations/traces`
- `GET /api/v1/missions/{mission_id}/operations/traces/{trace_id}`
- `GET /api/v1/missions/{mission_id}/workspaces`
- `GET /api/v1/missions/{mission_id}/workspaces/{task_id}`
- `POST /api/v1/missions/{mission_id}/workspaces/{task_id}/recover`
- `GET /api/v1/missions/{mission_id}/patches/{task_id}`
- `GET /api/v1/missions/{mission_id}/timeline`
- `GET /api/v1/missions/{mission_id}/events`
- `POST /api/v1/missions/{mission_id}/proposals/{proposal_id}/decision`

说明：`branch-acceptance-reports` 会在 foundation workflow 跑完后返回分支级组合验收结果；在 Gate A 之前尚未形成任务树时则没有可返回的报告。
说明：`GET /api/v1/missions/{mission_id}/patches/{task_id}` 会返回指定任务的 patch 工件，不需要用户手工去 `.codemesh/patches/` 下翻文件。
说明：`GET /api/v1/missions/{mission_id}/gates/{gate_name}` 会直接返回统一 `GatePacket`，前端或 CLI 不需要再自己拼 `brief / option_memo / acceptance / governance / proposals`。
说明：`governance / decision-log / failure-registry / proposals` 是治理读面；当 Gate B 批准后发现 unresolved risks 生成了 proposal，mission 会停在 `Gate C`，等待 `POST /proposals/{proposal_id}/decision` 后才进入 completed。
说明：`proposal_id` 当前采用基于 `failure refs + unresolved risks` 推导的稳定内容 ID；同一组治理输入重复汇总不会漂移，风险集合变化时才会生成新的 proposal id。
说明：`snapshot` 是前端/客户端的全量重建源；`timeline` 是结构化审计读面；`events` 是“先回放、再持续推送”的 SSE 通道，支持 `Last-Event-ID` 增量回放和 snapshot fallback。

**当前已落地的最小 CLI 入口**：

- `codemesh start "Build a user service" --project-root .`
- `codemesh start "Build a user service" --project-root . --plan-template backend_crud`
- `codemesh resume <mission_id> --project-root .`
- `codemesh mission auto "Build a user service" --project-root . --json`
- `codemesh mission auto "Build a user service" --project-root . --plan-template cli_tool --json`
- `codemesh mission drive "Build a user service" --project-root . --gate-a approve --gate-b approve --json`
- `codemesh mission create "Build a user service" --project-root . --json`
- `codemesh mission gate <mission_id> gate_a approve --project-root . --json`
- `codemesh mission proposal <mission_id> <proposal_id> approve --project-root . --json`
- `codemesh mission gate-package <mission_id> gate_a --project-root . --json`
- `codemesh mission inspect <mission_id> operations --project-root . --json`
- `codemesh mission inspect <mission_id> operations-summary --project-root . --json`
- `codemesh mission inspect <mission_id> operations-diagnosis --project-root . --json`
- `codemesh mission inspect <mission_id> operations-traces --project-root . --json`
- `codemesh mission inspect <mission_id> operation-trace-tree --project-root . --trace-id <trace_id> --json`
- `codemesh mission inspect <mission_id> brainstorm-markdown --project-root .`
- `codemesh mission inspect <mission_id> gate-markdown --project-root .`
- `codemesh mission inspect <mission_id> repository-qa-report --project-root . --json`
- `codemesh mission inspect <mission_id> runtime-layout --project-root . --json`
- `codemesh mission inspect <mission_id> task-interventions --project-root . --json`
- `codemesh mission inspect <mission_id> workspaces --project-root . --json`
- `codemesh mission patch <mission_id> <task_id> --project-root . --json`
- `codemesh mission workspace <mission_id> <task_id> --project-root . --json`
- `codemesh mission workspace-recover <mission_id> <task_id> <retry|cleanup> --project-root . --json`
- `codemesh mission intervene <mission_id> <task_id> <manual_fix|retry_with_guidance|skip|abort_branch> --project-root . --json`
- `codemesh mission list --project-root . --json`
- `codemesh mission show <mission_id> --project-root . --json`
- `uv run python scripts/e2e_human_loop.py --requirement "..." --project-root /path/to/target --modules app api`

说明：CLI 现在已经能通过 `--project-root` 绑定目标工程目录，并通过 `--state-root` 读写持久化 mission 状态；当 `--state-root` 未显式传入时，默认使用 `<project_root>/.codemesh`。它已经支持跨进程 `create → gate → proposal → gate-package → patch → show` 的最小续跑，也已经提供两条交互路径：`start / resume` 对应保守 shell，`tui start / tui resume` 对应正式 Textual 工作台最小版。
说明：当 `state_root` 存在时，runtime 还会派生 `workspace_root=<state_root>/workspaces` 和 `patch_root=<state_root>/patches`。foundation workflow 现在会按 `TaskContract.merge_policy.requires_isolated_workspace` 决定是否真的物化 task workspace；进入隔离工作区的任务才会生成 patch，并把工作区相对于 `project_root` 的 diff 回填到 `ExecutionReport.patch_*` 字段。copy workspace 会按 `owned_paths` 受控回写；git worktree 会尝试把 task branch merge 回 `target_branch`。workflow 当前采用“准备串行、同批 worker 可并发、提交串行”的策略：只有启用了隔离 workspace 且 `owned_paths` 不重叠的同批任务，才允许并发跑 executor；`merge / cleanup / task QA / artifact attach / branch acceptance / repository QA` 会统一回到主线程串行收口。若 workspace 创建后 `project_root` 在同一 `owned_paths` 上发生漂移，`project_root` 当前不在 `target_branch` 上，或者 git merge 失败，merge 都会被拒绝；默认 `conflict_policy=escalate` 时，任务会产出 `blocked + escalate` 的 `execution_report`、对应 `qa_report` 也会 blocked，mission 保持在 `executing`，不会进入 Gate B。若合同显式要求 `abort`，则会降成 `failed + abort`。
说明：`codemesh mission patch <mission_id> <task_id>` 会直接读取 patch 工件；非 `--json` 模式输出 unified diff 原文，`--json` 模式输出 `task_id / patch_path / patch_empty / patch_changed_files / content`。
说明：`codemesh mission workspace <mission_id> <task_id> --json` 与 Python 读面 `get_task_workspace()` 现在会统一返回 `task_id / workspace_path`，并在工作区存在 `.codemesh-workspace.json` 时附带 `metadata`；对应列表读面 `mission inspect <mission_id> workspaces --json` 会把 `active / retained / merged / merge_blocked / cleaned` 生命周期，以及 `recovery_action / recovery_state / openable / retry_safe / cleanup_safe / manual_resolution_required / terminal` 一起暴露出来。对于 `merge_blocked`，`project_root_drifted / target_branch_mismatch` 会被分类为 `retryable`，并在控制面给出 `recommended_action=retry_from_workspace`。
说明：`POST /api/v1/missions/{mission_id}/workspaces/{task_id}/recover`、`codemesh mission workspace-recover <mission_id> <task_id> <retry|cleanup> --json` 与 shell 的 `recover-workspace <task_id> <retry|cleanup> [comments...]` 现在共享同一套动作语义。成功返回会直接透出 `lifecycle_status / recommended_action / recovery_hint`，让用户立刻判断下一步是打开工作区、继续观察列表，还是重新生成现场。
说明：`POST /api/v1/missions/{mission_id}/tasks/{task_id}/intervene` 与 `codemesh mission intervene ...` 当前共享同一套受控语义：`retry_with_guidance -> retry`、`manual_fix -> git apply`、`skip/abort_branch -> cleanup`。其中 `skip/abort_branch` 现在会额外写入 mission 级 `intervention` 记录；`abort_branch` 会计算 `branch_task_id / waived_task_ids / blocked_task_ids`，并触发一次 Gate B 就绪重评估（满足条件时自动打开 `gate_b_pending`）。
说明：`codemesh mission inspect <mission_id> task-interventions --json` 与 `GET /api/v1/missions/{mission_id}/task-interventions` 会返回同一份干预历史；`GET /api/v1/missions/{mission_id}/tasks/{task_id}` 的聚合 payload 也会带该任务相关的 `task_interventions`。
说明：典型恢复流程分两类：当 workspace 处于 `retryable` 且 `retry_safe=true` 时，用 `retry` 把状态拉回 `active`，返回通常会给出 `recommended_action=open_workspace`；当 workspace 已 `merged` 且 `cleanup_safe=true` 时，用 `cleanup` 收口现场，返回会切换到 `lifecycle_status=cleaned` 并提示回到 workspace 列表继续判断。
说明：`codemesh mission inspect <mission_id> operations --json` 会返回结构化 `operations` 记录，适合排障、审计和后续 TUI 的任务详情侧栏；它不是 timeline 的别名，而是 module/entity/verb/status 维度的运行证据链。
说明：batch CLI 的 inspect selector 以连字符为准：`operations-summary`、`operations-diagnosis`、`operations-traces`、`operation-trace-tree`。其中 `operations-summary` 返回完整汇总并内嵌 `diagnosis`，`operations-diagnosis` 只返回诊断视图，`operations-traces` 返回 trace 级摘要，`operation-trace-tree --trace-id <trace>` 返回具体 span tree。长期 shell 和 TUI 同时接受连字符与下划线 selector。
说明：`codemesh start` / `codemesh resume` 会进入最小长期交互壳，当前支持 `status / next / inspect <artifact> / inspect targets / approve / revise <comments> / reject <comments> / approve-all / reject-all / watch [limit|mode] [limit|mode] / open-workspace <task_id> / recover-workspace <task_id> <retry|cleanup> [comments...] / intervene <task_id> <manual_fix|retry_with_guidance|skip|abort_branch> [payload...] / help(?) / quit`。`next` 会按当前 `phase/gate` 输出带原因的下一步动作列表；`watch` 默认 `mode=all`，也可用 `watch failures` 只看高风险事件，并输出 `timeline(mode=<mode>,last=N)`；只有 workspace 协议启用且对应任务工作区存在时，`open-workspace` 才会显示并返回真实路径；当存在可恢复现场时，`status` 会额外输出 `workspace_recovery: task[action]` 提示。现在 shell/TUI 报错会统一附带 `hint: run 'next' ...` 引导，避免用户卡在错误后不知道下一步。
说明：交互层新增了 Markdown 一等读面：`inspect brainstorm-markdown` 会输出脑暴讨论（含每个角色的 system prompt + 完整响应），`inspect gate-markdown` 会输出当前 Gate 的审批文档。对应文档在配置 `state_root` 时也会落盘到 `missions/<mission_id>/docs/`。
说明：`POST /api/v1/missions` 现在支持可选 `plan_template`（`backend_crud|cli_tool|library_package`）；它会持久化为 mission 的 `planning_template`，并在 Gate A 批准后自动用于 foundation 规划。
说明：`codemesh tui start "<requirement>" --project-root .` 与 `codemesh tui resume <mission_id> --project-root .` 现在已经可用；它们复用同一份 `MissionControlService` 读写面，但已经是三栏工作台而不是简单壳：左侧 `sidebar` 显示状态与近期时间线，中间 `main panel` 自动聚焦 gate/task/proposal 等当前最该看的工件，右侧 `actions` 显示允许动作，`next` 会输出带理由的下一步命令列表，`watch [limit|mode] [limit|mode]` 会切到 timeline watch mode，`back` 会回到默认主面板，`help` 按钮可直接展示当前命令和下一步建议。

其中：
- `POST /api/v1/missions` 当前语义是“创建 mission，并停在 Gate A pending”
- `POST /api/v1/missions/{mission_id}/gates/{gate_name}/decision` 当前已可把 mission 从 Gate A 推进到规划/执行/分支验收，再从 Gate B 推进到完成态
- `Gate A` 的 `REVISE` 当前语义是“增量历史 + 最新优先级 + 决策链重跑”，会产出新版本 `brief/cards/memo` 并重新进入 Gate A，而不是覆盖旧结论

---

## 模块目录

```
src/codemesh/
├── app/            组合根与运行时装配
├── artifacts/      工件 Schema 与工件存储
├── missions/       Mission 状态机、快照与主流程编排
├── gates/          Gate 决策模型与服务
├── decision/       决策环（Strategist / Scout / Explorer / Critic / Decider）
├── planning/       任务树、任务合同与 branch acceptance
├── execution/      执行环（ExecutionService + Executor 接口）
├── qa/             验收（QAService + repository checks）
├── governance/     治理环（决策日志、失败记录、提案）
├── api/            HTTP/SSE 适配层
├── shared/         共享纯工具、类型与基础设施
│   ├── infra/      基础设施适配（LLM client、事件发布）
│   ├── lib/        纯函数工具（严守三模块复用门槛）
│   └── types/      通用数据结构与校验模型
└── __init__.py

tests/              模块级测试（与 src/codemesh/ 结构镜像）
```

各模块的局部职责说明见各自目录下的 `README.md`。

---

## 核心约束

### 架构约束

- **工件是唯一协作媒介**。跨节点通信只通过结构化工件，不依赖隐式聊天记忆。
- **模块是上下文边界**。公共 API 只从 `__init__.py` 暴露，禁止深层导入。
- **Executor 只在围栏内工作**。`filesystem_scope` 和 `import_policy` 是硬约束，QA 自动检查。
- **QA 判定合同是否满足，不替设计层擦屁股**。QA 不能降低标准或修改合同。
- **Gate 是不可跳过的人类断点**。任何绕过 Gate 修改 Phase 状态的行为都是系统 Bug。
- **并发只发生在安全边界内**。当前仅允许“隔离 workspace + `owned_paths` 不重叠”的同批任务并发 worker phase；merge、QA、branch acceptance、repository QA 继续串行收口。
- **Merge policy 先于激进并发落地**。先把 task branch / isolated worktree 生命周期、branch barrier 和证据链做实，再扩更强的并发编排。
- **ValidationError 与 DomainError 必须分层**。数据结构校验 → Pydantic；业务规则校验 → Service 层 DomainError。

### 工程纪律

- 代码变更必须同步补测试。
- 每个模块维护 `README.md`（职责 / API / 数据流）和 `PROCESS.md`（实现记录）。
- 外部接口变更必须同步更新 `SDK使用说明.md` 与 `开发者API说明文档.md`。
- Repository-level QA checks（文件长度、裸 except、domain purity、测试命名唯一性）必须自动化。

更多硬约束见 [docs/ARCHITECTURE_GUARDRAILS.md](docs/ARCHITECTURE_GUARDRAILS.md)。

---

## 本地运行

```bash
cd CodeMesh
uv sync --extra dev
PYTHONPATH=src .venv/bin/pytest -q
.venv/bin/mypy src
```
