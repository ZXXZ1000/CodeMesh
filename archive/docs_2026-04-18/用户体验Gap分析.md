# CodeMesh 用户体验 Gap 分析：从当前实现到目标产品形态

> **目标**：逐项对比你描述的理想体验和当前代码实现，标注每个维度的差距等级和具体缺什么。

---

## 总览：三大体验维度 × 差距矩阵

| 体验维度 | 目标形态 | 当前实现 | Gap 等级 |
|---|---|---|---|
| **① 流式感知** | 角色逐个发言，逐行出现，系统"活起来" | 一次性返回完整 JSON/Markdown，无流式 | 🔴 **未开始** |
| **② System Prompt** | 每个角色有精雕的 prompt，产出真实多样的观点 | PromptContract 结构完善，但填充全是硬编码规则 | 🟡 **骨架就绪** |
| **③ TUI 交互层** | 像 Codex CLI 那样的渐进式、引导式体验 | 三栏布局 + 按钮 + 命令行，但全是静态刷新 | 🟡 **功能完成，体验未打磨** |

---

## 维度 ①：流式感知（最大 Gap）

### 目标体验

```
用户输入指令后：
→ Strategist 逐行输出观点（像 LLM 流式对话）
→ Scout 开始发言（带角色标签和图标）
→ Explorer 跟进
→ Critic 提出反对意见
→ Decider 收敛，给出最终推荐
→ 报告自动落盘，路径告诉用户
→ Gate A 审批提示弹出
```

### 当前代码实际做了什么

```python
# decision/service.py, line 662-676
def build_bundle(self, raw_request, ...):
    brief = self.build_mission_brief(raw_request, ...)      # 同步，规则生成
    cards = self.collect_viewpoints(brief, ...)              # 同步，规则生成
    memo = self.decide(brief, cards, ...)                    # 同步，规则生成
    return DecisionBundle(mission_brief=brief, cards=cards, option_memo=memo)
```

**完全同步、一次性返回、无流式接口。** `build_bundle()` 在内部按顺序调用三个方法，每个方法都是纯规则填充，返回完整对象。

### 具体 Gap

| 子项 | 目标 | 当前 | 差距 |
|---|---|---|---|
| **LLM 流式调用** | 每个角色用 streaming API 调用 LLM | 零 LLM 调用，全是规则模板 | 🔴 |
| **角色发言逐行渲染** | 终端逐行显示每个角色的输出 | Shell/TUI 都是 `json.dumps()` 一次性输出 | 🔴 |
| **角色切换视觉标记** | 🧠/🔭/🗺️/🔍 图标 + 角色名 + 过渡动画 | 无任何角色切换的视觉反馈 | 🔴 |
| **报告落盘 + 路径告知** | 自动保存 Markdown → 终端显示文件路径 | ArtifactStore 有落盘能力，但不主动告诉用户文件位置 | 🟡 |
| **Gate 审批弹出** | 决策结束后自动弹出 approve/revise/reject | Shell 需要用户手动 `status` → `approve` | 🟡 |

### 需要做什么

1. **引入 `AsyncDecisionStrategy` Protocol**
   ```python
   class AsyncDecisionStrategy(Protocol):
       async def stream_brief(self, raw_request: str, ...) -> AsyncIterator[str]: ...
       async def stream_viewpoint(self, role: ViewpointRole, brief: MissionBrief, ...) -> AsyncIterator[str]: ...
       async def stream_decision(self, brief: MissionBrief, cards: ..., ...) -> AsyncIterator[str]: ...
   ```

2. **实现 `GeminiDecisionStrategy`**
   - 用你已有的 Gemini API Key
   - 对每个 PromptContract 构建 system prompt + user prompt
   - 用 streaming API 返回
   - 收集完整输出后 parse 为 `ViewpointCard` / `OptionMemo`

3. **在 Shell/TUI 层实现流式渲染**
   - Shell: 逐 chunk 写入 `self.out`
   - TUI: Textual 的 `Static.update()` 逐行追加
   - 每个角色开始前输出 `🧠 Strategist 正在分析...` 等视觉标记

4. **决策完成后自动触发 Gate A 提示**
   - 无需用户手动 `status`，直接在输出末尾追加 Gate 选择

---

## 维度 ②：System Prompt 设计

### 目标体验

```
每个角色有自己的"人格"和"视角差异"：
- Strategist: 聚焦产品切片，关注"做什么不做什么"
- Scout: 聚焦技术约束，关注"怎么做不出事"
- Explorer: 聚焦扩展性，关注"将来怎么长"
- Critic: 聚焦风险拆台，关注"哪里会出问题"
- Decider: 收敛所有观点，给出最终判决
```

### 当前代码实际做了什么

**好消息**：`PROMPT_CONTRACTS` 已经为每个角色定义了完整的合同：

```python
# decision/service.py, lines 20-390
PROMPT_CONTRACTS: tuple[PromptContract, ...] = (
    PromptContract(
        role=PromptContractRole.STRATEGIST,
        objective="Reduce the raw request into a bounded first slice...",
        system_prompt_template="You are the Strategist. Your only job is to turn the request into a bounded first slice...",
        forbidden_behaviors=("Do not invent external research...", ...),
        required_output_schema=(
            PromptOutputField(field="summary", ...),
            PromptOutputField(field="position", ...),
            PromptOutputField(field="proposal", ...),
            ...
        ),
        ...
    ),
    # Scout, Explorer, Critic, Decider 同理，每个都有完整定义
)
```

**坏消息**：这些 PromptContract **完全没有被用来调用 LLM**。它们定义得很好，但 `collect_viewpoints()` 和 `decide()` 完全绕过了它们，用硬编码逻辑直接填充 `ViewpointCard` 和 `OptionMemo`。

### 具体 Gap

| 子项 | 目标 | 当前 | 差距 |
|---|---|---|---|
| **PromptContract 结构** | 每个角色有 system prompt + output schema | ✅ **已完成**（5 个角色全定义） | ✅ |
| **PromptContract → LLM 调用** | 用合同构建 prompt 并调 LLM | ❌ 完全未实现，合同是"死文档" | 🔴 |
| **角色输出多样性** | 同一个需求，4 个角色给出有差异的观点 | 4 个角色的输出高度雷同（同一套模板） | 🔴 |
| **正反面对比** | Strategist/Scout 偏正面，Critic 负责拆台 | Critic 的输出和 Strategist 几乎一样保守 | 🟡 |
| **Decider 收敛逻辑** | 综合 4 个角色输出做最终判决 | `_choose_recommended_option()` 是简单的字符串拼接 | 🟡 |
| **Revision 增量输入** | 人类 revise 后，重新带上 comments 走一遍 | `revision_comments` 在流转中被正确传递 | ✅ |

### 需要做什么

1. **实现 `PromptContract → prompt 构建器`**
   ```python
   def build_prompt_for_role(
       contract: PromptContract,
       brief: MissionBrief,
       revision_comments: tuple[str, ...],
   ) -> tuple[str, str]:
       """返回 (system_prompt, user_prompt)"""
       system = contract.system_prompt_template
       # 补充 forbidden_behaviors 作为 system prompt 的约束
       # 补充 required_output_schema 作为 JSON 输出指令
       user = f"Mission goal: {brief.goal}\n..."
       return system, user
   ```

2. **让 Critic 的 system prompt 更具对抗性**
   - 当前 Critic 的 `system_prompt_template` 过于温和
   - 需要加入明确的对抗指令："你的职责是找出其他角色方案中的致命缺陷"

3. **让 Decider 做真正的综合判决**
   - 集合 4 张 card 的 `response_markdown`
   - 让 LLM 做真实的 pros/cons 权衡
   - 输出推荐方案 + 否决方案 + 理由

---

## 维度 ③：TUI 交互层

### 目标体验

```
像 Codex CLI 那样：
1. 引导式——用户不需要学命令，系统自动通过上下文告诉你下一步
2. 渐进式——决策结束 → 自动显示任务树 → 自动进入执行 → 自动弹 Gate
3. 实时性——执行过程中看到进度条、状态变化
4. 文件可达——报告/diff/patch 文件路径直接可点击或可复制
```

### 当前 TUI 实际做了什么

基于 `app.py`（142 行）和 `presenter.py`（1190 行）的审查：

**布局**：三栏实现 ✅
```python
# app.py: 三栏 + 底部面板 + 按钮行 + 命令输入
with Horizontal(id="content"):
    yield Static(id="sidebar-pane")     # 左栏：状态 + timeline
    yield Static(id="main-pane")        # 主面板：工件查看
    yield Static(id="action-pane")      # 右栏：可用动作
with Vertical(id="bottom"):
    yield Static(id="output-pane")      # 输出区
    # 17 个硬编码按钮
    yield Input(...)                     # 命令输入
```

**刷新机制**：全量替换 ❌
```python
# app.py line 126-135
def _refresh_view(self, *, output: str):
    view = self._presenter.build_view()   # 每次重新构建整个视图
    self.query_one("#sidebar-pane").update(view.sidebar_text)  # 全量替换
    self.query_one("#main-pane").update(...)                    # 全量替换
    self.query_one("#action-pane").update(view.actions_text)    # 全量替换
    self.query_one("#output-pane").update(output)               # 全量替换
```

### 具体 Gap

| 子项 | 目标 | 当前 | 差距 |
|---|---|---|---|
| **三栏布局** | Sidebar + Main + Actions | ✅ 已实现 | ✅ |
| **命令系统** | 完整的动词 + 参数（30+ 命令） | ✅ 已实现，命令体系完整 | ✅ |
| **按 phase 自动切换主面板** | Gate A → 显示审批包，Executing → 显示任务树 | ✅ `_default_inspect_args()` 已实现 | ✅ |
| **`next` 引导** | 告诉用户"当前应该做什么" | ✅ `_next_action_items()` 已实现 | ✅ |
| **上下文感知的动作过滤** | Gate A 时只显示 approve/revise/reject | ✅ `_build_actions_text()` 已根据 phase 过滤 | ✅ |
| **流式渲染** | 主面板逐行更新 | ❌ 全量替换 `Static.update()` | 🔴 |
| **进度条** | 执行中任务显示 `████░░░░` | ❌ 无进度展示 | 🔴 |
| **批次可视化** | 并行 batch 1/2/3 的执行过程 | ❌ 无批次视觉分层 | 🔴 |
| **角色流式发言** | 🧠 Strategist → 🔭 Scout → ... | ❌ 无角色切换动画 | 🔴 |
| **文件路径可达** | 报告/patch 路径直接展示、可点击 | ❌ 路径埋在 JSON 里 | 🟡 |
| **CSS 样式** | 颜色、边框、高亮、状态色 | 极简 CSS：只有 border + padding | 🟡 |
| **Markdown 渲染** | brainstorm/gate 报告用 rich Markdown 渲染 | brainstorm-markdown 返回原始 Markdown 文本，未用 rich 渲染 | 🟡 |
| **按钮动态显示/隐藏** | Gate A 时没有 approve-all，执行中没有 approve | ❌ 17 个按钮永久显示 | 🟡 |
| **watch 全屏模式** | watch 时隐藏左右栏，进入 timeline 全屏 | watch 只改 main panel 内容，布局不变 | 🟡 |
| **错误提示一致性** | 错误有颜色标记、建议动作 | ✅ 有 `hint` 提示，但无颜色 | 🟡 |
| **SSE 事件推送** | 后端推事件 → 前端增量更新 | 设计文档定义了 SSE 协议，但 TUI 用 poll 拉取 | 🟡 |

---

## 维度 ④：任务树可视化（你特别提到的）

### 目标体验

```
任务树是人类可感知的，不是黑箱：
- 树形结构渲染，不是 JSON dump
- 每个节点显示：状态/scope/依赖/测试结果
- 分支间独立性可视化
- branch PM 验收结果逐层展示
```

### 当前实现

```python
# presenter.py line 590-592
elif selector == "task_tree":
    title = "Task Tree"
    payload = self._service.get_task_tree(self.mission_id)
# 最终输出：json.dumps(payload, indent=2)
```

**任务树直接 dump 成 JSON，无任何树形渲染。**

### 具体 Gap

| 子项 | 目标 | 当前 | 差距 |
|---|---|---|---|
| **树形渲染** | `├── T-auth-domain [PASS]` 风格 | JSON dump | 🔴 |
| **节点状态色** | PASS=绿/RUNNING=黄/FAIL=红 | 无颜色 | 🔴 |
| **作用域可见** | 每个节点显示 owned_paths | 埋在 JSON 里 | 🔴 |
| **依赖箭头** | `depends: T-auth-init` 显式展示 | 埋在 JSON 里 | 🟡 |
| **Branch 分组** | 按 branch 分组展示 | 无 branch 分组视觉 | 🟡 |
| **Branch 验收状态** | Branch PM 验收结果行 | 有 branch acceptance 逻辑，但无专门渲染 | 🟡 |

---

## 维度 ⑤：执行过程可视化

### 目标体验

```
执行开始后：
- Batch 1: T-auth-init ████████ ✅ / T-api-init ████████ ✅
- Batch 2: T-auth-domain ██████░░ 🔄 执行中...
  → [流式显示 codex 操作 -> 生成代码 -> 跑测试]
- 完成后：每个任务的 changed files / test results / workspace merge 状态
```

### 当前实现

执行是 `MissionWorkflowService._run_execution_loop()` 内部的同步循环。**没有任何向前端推送执行进度的机制。** Shell/TUI 只能在执行完成后通过 `inspect reports` 看结果。

### 具体 Gap

| 子项 | 目标 | 当前 | 差距 |
|---|---|---|---|
| **执行进度推送** | 任务开始/完成/失败时推事件 | timeline 有 event 记录，但无实时推送 | 🟡 |
| **进度条** | `████░░░░` 实时进度 | 无 | 🔴 |
| **流式执行日志** | codex 操作过程逐行显示 | codex adapter 内部 subprocess 输出未暴露 | 🔴 |
| **并行 batch 可视化** | "Batch 1 完成 → Batch 2 开始" | 批次调度存在但对用户不可见 | 🔴 |
| **changed files 摘要** | 每个任务列出改了哪些文件 | 有 diff/patch 接口，但无主动展示 | 🟡 |
| **test results 内联** | `tests: 3/3 passed` | 有 QA 报告，但需手动 inspect | 🟡 |

---

## 优先级排序：哪些先做

按"对用户第一印象影响力"排序：

### Tier 1：让用户看到"真的在工作"（最高优先级）

| # | Gap | 做什么 | 预计工作量 |
|---|---|---|---|
| 1 | LLM 接入决策环 | 用 Gemini API 实现 `LlmDecisionStrategy`，复用现有 `PromptContract` | 2-3 天 |
| 2 | 流式输出到 Shell | 在 Shell 层接收 async generator，逐行写入终端 | 1-2 天 |
| 3 | 角色切换视觉标记 | 每个角色发言前输出 `🧠 Strategist:` 等标记 | 0.5 天 |
| 4 | 决策完成后自动弹 Gate 提示 | 输出末尾追加 `[approve] [revise] [reject]` | 0.5 天 |
| 5 | 报告落盘路径告知 | 决策完成后输出 `📄 报告已保存: .codemesh/xxx/gate_a_review.md` | 0.5 天 |

### Tier 2：让任务树和执行过程"看得见"

| # | Gap | 做什么 | 预计工作量 |
|---|---|---|---|
| 6 | 任务树树形渲染 | 用 `rich.tree.Tree` 渲染代替 JSON dump | 1 天 |
| 7 | 任务节点状态色 | PASS/RUNNING/FAIL 用 rich 着色 | 0.5 天 |
| 8 | 执行批次可视化 | 在 Shell 输出中标记 `[Batch 1] / [Batch 2]` | 1 天 |
| 9 | LLM 接入执行器 | 用 Gemini API 实现 `GeminiCodeExecutor`，真实生成代码 | 3-4 天 |

### Tier 3：TUI 打磨

| # | Gap | 做什么 | 预计工作量 |
|---|---|---|---|
| 10 | CSS 样式深化 | 颜色系统、状态色、高亮、面板间距 | 1 天 |
| 11 | Markdown 渲染 | brainstorm/gate 报告用 `rich.markdown` 渲染 | 0.5 天 |
| 12 | 按钮动态显示 | 根据当前 phase/gate 动态隐藏不相关按钮 | 1 天 |
| 13 | watch 全屏模式 | watch 时隐藏左右栏 | 0.5 天 |
| 14 | 进度条 | 执行中任务显示 rich `Progress` | 1 天 |
| 15 | SSE 事件推送 | TUI 订阅 SSE 而非 poll | 2 天 |

---

## 核心结论

你说得对——**接 AI 很容易，真正需要打磨的是 system prompt、流式感知、和 TUI 交互层**。

当前的 gap 可以这样归类：

```
已经做好的（不用动的）：
  ✅ 三栏布局
  ✅ 命令体系（30+ 命令）
  ✅ Phase 感知的自动聚焦
  ✅ Next 引导系统
  ✅ PromptContract 结构定义
  ✅ ArtifactStore 落盘能力
  ✅ Revision 流转链路

需要"接上真水"的（骨架在但内容空的）：
  🟡 PromptContract → 真实 LLM 调用
  🟡 报告落盘 → 路径主动告知用户
  🟡 Gate 审批 → 自动弹出而非等用户查

完全需要新建的：
  🔴 流式输出协议（async generator → 终端逐行渲染）
  🔴 角色切换视觉体验
  🔴 任务树树形渲染
  🔴 执行批次可视化
  🔴 进度条
```

用一句话总结：**管道铺好了，命令系统完善了，但管道里流的还是"冷数据"而不是"活着的流"——用户感知到的是一个静态的 JSON 查看器，而不是一个活着的工作台。**
