# CodeMesh 完整运行流程

## 一、命令行启动流程

### 1. 启动新任务

```bash
codemesh start --project-root /path/to/project "实现一个简单的用户认证功能"
```

**流程：**
1. 创建新 mission（任务）
2. 调用 DecisionService 生成决策包（Decision Bundle）
   - 如果 `CODEMESH_USE_LLM_DECISION=1`：调用 LLM 策略（Codex CLI）
   - 如果 LLM 失败或未启用：回退到 rule-based 策略
3. 生成 Mission Brief（任务简报）和 Option Memo（方案备忘录）
4. **自动弹出 Gate A 审批界面**
5. 进入交互式 shell，等待用户输入

### 2. Gate A - 方向审批

**显示内容：**
```
🚪 Gate A — 请审批方向

📄 完整报告已保存: .codemesh/missions/mission-xxx/docs/gate_a_review_markdown__mission-xxx.md

下一步操作：
  approve              - 批准方向，继续执行
  revise "your notes"  - 提出修改意见
  reject               - 拒绝方向
```

**用户操作：**

```bash
# 方式1：批准方向
codemesh:mission-xxx> approve

# 方式2：提出修改意见
codemesh:mission-xxx> revise "请使用 JWT 而不是 session"

# 方式3：拒绝方向
codemesh:mission-xxx> reject
```

### 3. 批准后 - 执行阶段

**批准后流程：**
1. PlanningService 生成任务树（Task Tree）
2. ExecutionService 按批次执行任务
3. 每个批次完成后显示进度：`[Batch 1/3] 2/2 completed`
4. 所有任务完成后，**自动弹出 Gate B 审批界面**

### 4. Gate B - 质量审批

**显示内容：**
```
🚪 Gate B — 请审批质量

📊 Branch Acceptance Report:
  ✅ 5 tasks completed
  ✅ All tests passed
  ⚠️  2 style violations

📊 Repository QA Report:
  ✅ ruff: passed
  ✅ mypy: passed
  ⚠️  file length: 2 files exceed 500 lines

下一步操作：
  approve              - 批准合并到主分支
  revise "your notes"  - 要求修改
  reject               - 拒绝合并
```

**用户操作：**
```bash
# 批准合并
codemesh:mission-xxx> approve

# 要求修改
codemesh:mission-xxx> revise "请修复 style violations"

# 拒绝合并
codemesh:mission-xxx> reject
```

## 二、常用命令

### 查看状态
```bash
codemesh:mission-xxx> status
```
显示当前 mission 的阶段、状态、操作统计等。

### 查看下一步操作
```bash
codemesh:mission-xxx> next
```
显示当前阶段允许的操作和建议。

### 查看任务树
```bash
codemesh:mission-xxx> inspect task_tree
```
显示完整的任务树结构，包括依赖关系。

### 查看 Gate 报告
```bash
# 查看 Gate A 报告
codemesh:mission-xxx> inspect gate-markdown

# 查看完整决策包
codemesh:mission-xxx> inspect gate_packet
```

### 查看执行报告
```bash
# 查看某个任务的执行报告
codemesh:mission-xxx> inspect report <task_id>

# 查看 QA 报告
codemesh:mission-xxx> inspect qa
codemesh:mission-xxx> inspect repository-qa
```

### 查看时间线
```bash
# 查看最近 40 条事件
codemesh:mission-xxx> watch

# 查看最近 100 条事件
codemesh:mission-xxx> watch 100

# 只看失败事件
codemesh:mission-xxx> watch failures
```

### 工作区管理
```bash
# 打开工作区（查看生成的代码）
codemesh:mission-xxx> open-workspace

# 恢复工作区（如果出错）
codemesh:mission-xxx> recover-workspace reset
```

### 退出
```bash
codemesh:mission-xxx> quit
# 或
codemesh:mission-xxx> exit
```

## 三、TUI 界面（图形化界面）

### 启动 TUI
```bash
# 方式1：恢复已存在的 mission
codemesh tui resume --mission-id mission-xxx

# 方式2：直接用 TUI 启动新任务
codemesh tui start --project-root /tmp/codemesh-demo "实现一个简单的用户认证功能"
```

**TUI 功能：**
- 实时显示任务执行进度
- 可视化任务树
- 交互式 Gate 审批
- 实时日志流
- 操作统计图表

**TUI 操作：**
- `Tab` / `Shift+Tab`：切换焦点
- `Enter`：确认操作
- `Esc`：返回上一级
- `q`：退出

## 四、完整流程图

```
用户输入请求
    ↓
codemesh start "任务描述"
    ↓
DecisionService 生成决策包
    ├─ LLM 策略（Codex CLI）
    └─ 回退：rule-based 策略
    ↓
生成 Mission Brief + Option Memo
    ↓
【Gate A - 方向审批】自动弹出
    ├─ approve → 继续
    ├─ revise → 重新生成决策包
    └─ reject → 终止
    ↓
PlanningService 生成任务树
    ↓
ExecutionService 批次执行
    ├─ Batch 1: 独立任务并行执行
    ├─ Batch 2: 依赖 Batch 1 的任务
    └─ Batch N: 最终任务
    ↓
每个任务完成后生成报告
    ├─ ExecutionReport（执行报告）
    └─ QAReport（质量报告）
    ↓
所有任务完成
    ↓
【Gate B - 质量审批】自动弹出
    ├─ Branch Acceptance Report
    └─ Repository QA Report
    ↓
    ├─ approve → 合并到主分支
    ├─ revise → 修改后重新执行
    └─ reject → 终止
    ↓
任务完成
```

## 五、关键概念

### 1. Mission（任务）
一个完整的开发任务，从需求到交付的完整生命周期。

### 2. Gate（门控）
- **Gate A**：方向审批，确保技术方案正确
- **Gate B**：质量审批，确保代码质量达标

### 3. Decision Bundle（决策包）
包含：
- Mission Brief：任务简报（目标、约束、交付物）
- Viewpoint Cards：多视角分析（Strategist、Scout、Explorer、Critic）
- Option Memo：最终方案决策

### 4. Task Tree（任务树）
将 mission 拆解成可执行的任务树，包含依赖关系。

### 5. Batch Execution（批次执行）
按依赖关系分批执行任务，同批次内的任务并行执行。

### 6. Workspace（工作区）
隔离的 git worktree，用于执行任务，避免污染主分支。

## 六、环境变量配置

### 启用 LLM 决策
```bash
export CODEMESH_USE_LLM_DECISION=1
```

### 配置 Codex 模型
```bash
export CODEMESH_CODEX_MODEL=gpt-5.4
```

### 配置 Codex CLI 路径
```bash
export CODEMESH_CODEX_BIN=/path/to/codex
```

## 七、文件结构

```
project_root/
└── .codemesh/
    └── missions/
        └── mission-xxx/
            ├── docs/
            │   ├── gate_a_review_markdown__mission-xxx.md
            │   └── gate_b_review_markdown__mission-xxx.md
            ├── artifacts/
            │   ├── mission_brief.json
            │   ├── option_memo.json
            │   └── task_tree.json
            ├── reports/
            │   ├── execution_report_<task_id>.json
            │   └── qa_report_<task_id>.json
            └── workspace/
                └── (隔离的代码工作区)
```

## 八、常见问题

### Q: 如何查看 Gate A 的完整报告？
```bash
codemesh:mission-xxx> inspect gate-markdown
```
或直接查看文件：`.codemesh/missions/mission-xxx/docs/gate_a_review_markdown__mission-xxx.md`

### Q: 如何在命令行输入 revise 意见？
```bash
codemesh:mission-xxx> revise "请使用 JWT 而不是 session，并添加 refresh token 机制"
```

### Q: 如何启动 TUI 界面？
```bash
codemesh tui --mission-id mission-xxx
```

### Q: 如何查看任务执行进度？
```bash
codemesh:mission-xxx> watch
```
实时显示任务执行事件流。

### Q: 如果任务执行失败怎么办？
1. 查看失败原因：`inspect report <task_id>`
2. 查看时间线：`watch failures`
3. 手动干预：`intervene <task_id> retry`
4. 或在 Gate B 时 revise 要求修改

