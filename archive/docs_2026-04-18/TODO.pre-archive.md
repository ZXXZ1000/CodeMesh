# CodeMesh TODO

## 目标

如果你要看“当前现实和完成判定如何对照”，先看 [docs/v1完成判定.md](docs/v1完成判定.md)。

CodeMesh 当前唯一目标，不是继续发明更大的系统，而是把下面这件事彻底做完：

> 让单个用户在本地终端里，围绕一个真实代码仓库，稳定完成一次 `需求 -> 决策 -> 拆解 -> 执行 -> 验收 -> 审批 -> 合并 -> 复盘` 闭环。

这条闭环不是从“task 开始”，而是从一份被批准的目标文档开始。网页、多用户、SaaS、组织权限、远端 TUI、长期记忆系统，都不属于这轮任务。

当前版本的最小真相源必须是：

- 一份简明 `Goal Brief`
- 明确的 `in scope / out of scope`
- 可验证的 `acceptance criteria`
- 一条逐层向上审批验收链，保证下层执行不会把上层目标带偏

---

## 完成定义

只有同时满足下面 9 条，才能说当前主任务完成：

1. 用户能用 `codemesh start` 或 `codemesh tui start` 在真实项目上发起 mission，并先看到一份可审批的目标文档。
2. Goal Brief、方案、任务合同、执行证据、最终验收之间存在明确追溯链，不出现“task 都完成了，但已经偏离原始目标”的情况。
3. Gate A / Gate B / Gate C 都能在终端里完成阅读、判断和决策，不需要用户先懂内部 artifact 命名。
4. 执行过程不是黑箱，用户能看到 task、workspace、patch、QA、trace、timeline 的真实状态。
5. 失败不会把 mission 打成不可恢复状态；workspace、任务分支、状态文件、事件流都有明确恢复路径。
6. `owned_paths`、merge policy、QA、branch acceptance 这些围栏必须体现为真实行为，而不是文档承诺。
7. shell、TUI、batch CLI、HTTP API 对同一 mission 的读写语义一致，不出现第二套真相源。
8. README、产品文档、SDK 文档、开发者 API 文档与真实实现一致，新用户可以按文档跑通一次闭环。
9. 仓库达到稳定校验基线：`ruff + mypy + pytest` 通过，且至少有一条真实 Codex human-in-loop 联调路径可复用。

---

## 当前现实

现在已经具备可用主干，但还没有到“任务完成，可以收工”的程度。

已经成立的部分：

- mission 持久化、Gate A/B/C、增量 `REVISE`、task contract、隔离 workspace、patch、QA、branch acceptance、operations 读面都已接上主干。
- shell 和 Textual TUI 都已可用，且已经不是空壳。
- `codemesh.execution.codex_adapter` 已经把真实 Codex 执行链路接入。
- `runtime-health`、`runtime-layout`、`operations-summary/diagnosis/traces/trace-tree` 已能支撑排障。
- `Goal Brief` 已经有正式运行时投影视图，并进入 Gate 与 CLI/TUI/API 读面。

当前仍然不能假装“已经产品完成”的部分：

- 默认决策链仍是规则策略；只有显式开启 `CODEMESH_USE_LLM_DECISION=true`，Gate A 里的多角色讨论才是真实 LLM 输出。
- 默认执行器仍是 `StubExecutor`；只有显式传 `--executor-command` 或走官方 E2E 脚本时，才会产出真实外部执行结果。
- 也就是说，当前主干已经能证明“目标文档、审批、任务合同、证据、恢复”这条链成立，但默认路径还不能充当官方真实改码 happy path。

真正还没完成的，不是“再加几个 agent”，而是下面四件事还没收死：

1. 目标文档是否已经成为真正的起点和最高真相源。
2. 真实 happy path 是否足够稳。
3. 失败和恢复路径是否真正闭环。
4. 审批与证据面是否已经产品化到新用户可直接决策。
5. 发布前的文档、门禁、联调、回归基线是否收口。

---

## 分层审批骨架

当前主线必须遵守下面这条分层结构。它不是设计建议，而是防止战略偏移的硬约束。

### L0. 目标层

- 产物：`Goal Brief`
- 作用：定义这次 mission 到底要解决什么、不解决什么、成功标准是什么
- 审批：人类批准
- 不通过时：禁止进入方案层

### L1. 方案层

- 产物：`option_memo / planning direction`
- 作用：把目标文档翻译成执行方案与影响面
- 审批：Gate A
- 不通过时：回退重做方案，不允许直接施工

### L2. 任务层

- 产物：`task_tree / task_contract`
- 作用：把方案拆成受边界约束的施工单
- 审批：系统先验，必要时人介入
- 不通过时：禁止执行，不能出现不服务于上层目标的孤儿任务

### L3. 交付层

- 产物：`execution_report / qa_report / patch / branch_acceptance / repository_qa_report`
- 作用：证明 task 真的完成，且没有破坏围栏
- 审批：系统先验，人类在 Gate B 看证据
- 不通过时：打回 task 层或进入恢复/干预路径

### L4. 最终验收层

- 产物：`acceptance_summary / Gate B review / Gate C proposal`
- 作用：把所有 task 结果重新映射回最初 Goal Brief，确认没有战略偏移
- 审批：人类最终拍板
- 不通过时：禁止把“局部成功”伪装成 mission 完成

每一层都必须回答同一个问题：

> 我这层的结果，是否仍然忠于上层已批准的目标文档？

---

## 主线原则

后续所有工作按这 6 条执行，不再偏航：

1. 先收口单用户本地 CLI/TUI 主线，不扩网页和多租户。
2. 先把目标文档做实，再推进方案、task 和执行。
3. 每层必须向上负责，不能只证明“我自己做完了”。
4. 先修真实断点，不继续堆接口表面。
5. 先保真相源，再谈更漂亮的目录物化。
6. 先让失败可恢复，再追求更强自治。
7. 先让人类能判断，再增加 agent 自由度。
8. 任何新增能力，都必须同时回答：用户为什么需要、失败时怎么恢复、测试怎么覆盖。

---

## 直到完成的 TODO

下面这 7 个里程碑是当前唯一主线。必须按顺序收，不要并行扩散。

### M0. 固化目标文档与逐层上卷验收协议

目标：

- 让 Goal Brief 成为 mission 的起点和最高真相源，而不是现在这样只作为一个“已有工件”存在。

必须完成：

- [ ] 固化 Goal Brief 的最小结构：
  - 要解决什么
  - 不解决什么
  - 成功标准是什么
  - 风险边界是什么
- [ ] 把 Gate A 明确绑定为“批准方案是否忠于 Goal Brief”，而不是泛泛审批方向。
- [ ] 给 task contract 增加或收实向上追溯要求：
  - 对应哪条 goal
  - 对应哪条 acceptance criteria
  - 为什么这个 task 存在
- [ ] 给 Gate B 增加“是否偏离原始目标文档”的最终核对面。
- [ ] 明确每层打回机制：
  - 目标层打回方案层
  - 方案层打回任务层
  - 交付层打回执行层
  - 最终验收层打回上层重新收敛

完成门槛：

- 系统不能在缺少被批准 Goal Brief 的情况下直接进入施工态。
- 任一 task 都能追溯到上层目标，而不是只追溯到局部实现。
- Gate B 的最终问题不再是“代码过没过”，而是“是否仍然忠于最初目标文档”。

### M1. 收稳真实 happy path

目标：

- 把“能跑通”收成“稳定可复现”。

必须完成：

- [ ] 用真实 `project_root` 做一条官方 happy path 样板：
  - 先生成并批准 Goal Brief
  - 创建 mission
  - Gate A approve
  - 自动执行任务树
  - 生成 execution report / QA / patch / acceptance
  - Gate B approve
  - 若有 proposal，完成 Gate C
  - mission 完成并可复查
- [ ] 固化一份对外可复用的 demo 路径：
  - 命令行步骤
  - 关键观察点
  - 失败时的最小排查动作
- [ ] 校验 shell、TUI、batch CLI 对这条 happy path 的语义一致性。
- [ ] 校验真实 Codex 路径与 stub 路径的行为边界，明确哪些是产品承诺，哪些只是开发替身。

完成门槛：

- 新用户照文档走一次，能在 30 分钟内独立完成一条闭环。
- 这条闭环从 Goal Brief 开始，到最终验收重新映射回 Goal Brief 结束。
- 主路径上的 inspect/next/help/approve/revise 文案没有互相打架。
- 真实 Codex 路径不是“实验脚本”，而是正式联调入口。

### M2. 收死失败与恢复闭环

目标：

- 让失败变成可管理状态，而不是让用户自己猜目录和猜分支。

必须完成：

- [ ] 彻底梳理 workspace 生命周期：
  - 谁创建
  - 谁提交
  - 谁保留现场
  - 谁清理
  - 什么状态允许 retry / cleanup / manual resolution
- [ ] 收口 merge blocked 的全部分流：
  - `project_root_drifted`
  - `target_branch_mismatch`
  - owned path 越界
  - patch / QA / merge 冲突
- [ ] 用 CLI / shell / HTTP / TUI 全部打通 `workspace-recover` 路径，不允许只有 metadata 提示。
- [ ] 把任务干预动作真正产品化：
  - `retry_with_guidance`
  - `manual_fix`
  - `skip`
  - `abort_branch`
- [ ] 给每一类失败建立稳定机器语义，至少区分：
  - 执行器协议失败
  - 外部命令失败
  - 业务 blocked
  - QA fail
  - merge blocked

完成门槛：

- 用户不用看文件系统，也能判断当前任务是否还能继续、怎么继续。
- 任一 task 失败不会静默污染其他 task 的 workspace、branch、patch 和 gate 状态。
- 至少有一组集成测试专门覆盖失败恢复链路，而不是只测 happy path。

### M3. 收口审批与证据面

目标：

- 让 Gate 真正成为“决策面板”，不是对象浏览器。

必须完成：

- [ ] 把 Gate A / Gate B / Gate C 的阅读结构统一：
  - 当前结论
  - 为什么建议这样做
  - 主要风险
  - 对应证据
  - approve / revise / reject 的后果
- [ ] 把 Goal Brief 和 acceptance criteria 放到每层审批包的抬头位置，避免用户只看到局部结果。
- [ ] 明确 Gate B 的核心交付读面：
  - goal alignment
  - requirement coverage
  - execution summary
  - repository QA
  - branch acceptance
  - patch diff
  - remaining risk
- [ ] 把 diagnosis / traces / timeline 与 inspect 入口做机械映射，不让用户自己猜看哪里。
- [ ] 统一 `next` 在各阶段的引导语义：
  - 我在哪
  - 为什么停在这里
  - 当前最该看什么
  - 下一步最建议做什么

当前进度（2026-04-17）：

- 已落地：Gate A / Gate B / Gate C 的阅读结构已经统一到同一套骨架，`Goal Brief` 也已经前置到每层审批包抬头。
- 已落地：Gate C 现在是正式读模型，`GateCReviewPackage` 固定包含 `goal_brief / brief / acceptance / governance / decision_log / failure_registry / proposals`，Markdown 由控制层动态渲染。
- 仍待收口：`next` 引导语义，以及 `diagnosis / traces / timeline` 与 `inspect` 入口的机械映射。

完成门槛：

- 用户只看一个 Gate 页面，就能完成主要判断。
- 用户不需要先理解 artifact 类型，才知道要看哪份证据。
- 用户能直接判断“有没有战略偏移”，而不是只能判断“代码像不像完成了”。
- shell 与 TUI 的审批体验一致，差别只在展示，不在语义。

### M4. 收稳终端工作台体验

目标：

- 让终端成为稳定工作台，而不是“能用但需要懂内部结构”的工程界面。

必须完成：

- [ ] 统一 shell / TUI / batch CLI 的核心命令语义和术语：
  - mission
  - gate
  - workspace
  - intervention
  - proposal
  - recovery
  - patch
  - acceptance
- [ ] 把 TUI 主面板继续收成稳定模式：
  - 默认焦点
  - `watch`
  - `back`
  - `inspect`
  - `open-workspace`
  - proposal decision
- [ ] 统一错误提示与下一步引导，不允许失败后只吐异常。
- [ ] 收口长任务可读性：
  - timeline 模式
  - failures 过滤
  - 当前 phase / gate / task 聚焦

完成门槛：

- 新用户进入任意 phase，10 秒内知道自己在哪。
- 新用户进入任意 phase，15 秒内知道下一步该干什么。
- CLI / shell / TUI 不出现第四套交互协议。

### M5. 收紧发布前工程门禁

目标：

- 把“主干很强”收成“可持续发布”。

必须完成：

- [ ] 把当前校验基线固定为发布门禁：
  - `uv run ruff check src tests`
  - `uv run mypy src`
  - `PYTHONPATH=src uv run pytest -q`
- [ ] 清掉当前已暴露的 lint/风格漂移，不接受“测试绿但门禁红”。
- [ ] 补齐对外接口回归：
  - CLI 命令层
  - HTTP API 读写层
  - shell/TUI 关键交互层
- [ ] 至少保留一条真实 Codex E2E 联调说明和回归路径。
- [ ] 确认 `__init__.py` 导出、README 示例、SDK/API 文档口径一致。

完成门槛：

- 仓库在干净环境下能稳定通过全量门禁。
- 对外承诺的入口不存在“文档里有，代码里不稳”的情况。
- 发布前不再依赖项目作者口头解释才能使用。

### M6. 文档收口并宣布 v1 完成

目标：

- 让文档成为真相源，而不是历史残留堆。

必须完成：

- [ ] README 只保留当前产品主线，不再混入未来研究项。
- [ ] `docs/产品文档.md`、`SDK使用说明.md`、`开发者API说明文档.md` 与当前实现逐项对齐。
- [ ] 把设计领先但不阻塞主线的内容明确迁到“下一轨”，不继续污染当前 TODO。
- [ ] 补一份“如何判断 CodeMesh 已经完成 v1”的验收文档。
- [ ] 做一次从 README 出发的新人冷启动走查，按真实路径修正文档。

完成门槛：

- 团队内部谈当前目标时，只需要看 README + 产品文档 + TODO。
- 未来增强项有位置可放，但不再和当前交付目标混写。
- 能明确宣布：v1 已完成；后续工作进入 v2 研究轨道，而不是继续假装都属于当前收口。

---

## 当前阻塞清单

这些是现在最值得优先消灭的真阻塞：

1. Goal Brief 还没有被正式升格为 mission 起点和最高真相源。
2. `happy path` 还缺一条官方、可复演、可回归的真实样板，尤其缺默认之外的真实 Codex 主路径口径。
3. 失败恢复虽然有接口，但产品闭环还不够硬，仍有“知道机制的人能救，不知道的人会卡住”的风险。
4. Gate 证据面和终端第一屏虽然已有主干，但仍然偏工程视角，不够“目标对齐视角”。
5. 文档里仍然混有“当前目标”和“未来终局”，容易让开发继续扩散。
6. 当前工作树处于活跃开发态，门禁不应该再被风格问题拖住。

---

## 明确不做

在当前主任务完成前，下面这些一律不进入主线：

- [ ] 多用户协作、账号体系、组织空间、权限系统
- [ ] SaaS 化租户隔离与计费
- [ ] 网页 Dashboard
- [ ] 远端 TUI 客户端化
- [ ] 长期 memory 系统物化
- [ ] “更多 agent” 作为核心卖点的扩张
- [ ] 只改概念命名、不解决真实用户问题的文档翻修

这些不是永远不做，而是现在做了只会把主任务拖死。

---

## 完成后再开的下一轨

只有当上面 6 个里程碑都完成，才允许重启下面这些方向：

1. 真实多 agent 决策环深化
2. Codex 原生执行器深化
3. 运行时目录协议进一步物化
4. 稳定外部 SDK 与版本治理
5. 服务化、多用户、权限、租户边界

如果当前主线还没完成，就不要再把这些研究项混进“本轮 TODO”。
