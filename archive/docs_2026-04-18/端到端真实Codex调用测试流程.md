# 端到端真实 Codex 调用测试流程

本文给你一条可以直接跑的测试路径：真实调用 `codex`、指定 `project_root`、走完整 Gate 审批、并在目标工程产出代码与文档。

## 1. 先决条件

- 你已经在本机安装并可执行 `codex`（`codex --help` 可用）。
- `CodeMesh` 仓库依赖已安装（推荐 `uv sync`）。
- 你在目标目录有读写权限。

## 2. 一条命令启动 E2E（带 Human-in-the-loop）

在 `CodeMesh` 根目录执行：

```bash
uv run python scripts/e2e_human_loop.py \
  --requirement "做一个最小用户管理服务，包含创建和查询" \
  --project-root /absolute/path/to/target-project \
  --modules app api
```

说明：

- 脚本会自动调用 `codemesh mission create` 创建 mission。
- 然后在 `gate_a / gate_b / gate_c` 暂停，逐次提示你输入 `approve/revise/reject`。
- Gate A 批准后，执行器会走：
  - `--executor-command "uv run python -m codemesh.execution.codex_adapter"`
  - `--executor-protocol codemesh_v1`
- 也就是会把正式 `codemesh.execution.v1` envelope 交给 `codex` 执行。

## 3. 你会看到的交互节奏

1. 创建 Mission（停在 Gate A）。
2. 展示 Gate A 审批包摘要（推荐方案、模块等）。
3. 你选择：
   - `approve`：进入规划和执行。
   - `revise`：携带意见重跑决策，再回到 Gate A。
   - `reject`：任务终止。
4. 执行后到 Gate B，展示覆盖/风险摘要。
5. 你在 Gate B 再次审批。
6. 如有治理提案，进入 Gate C 逐条审批。
7. 输出最终 mission 状态、文档产出路径、运行时真相源。

## 4. 产物落盘位置

- 目标代码与文档：`project_root`（你指定的目录）
- 运行时状态：`state_root`（默认 `<project_root>/.codemesh`）
  - `missions/<mission_id>/state.json`
  - `missions/<mission_id>/operations.jsonl`
  - `patches/`
  - `workspaces/`

## 5. 常用继续命令

```bash
uv run codemesh resume <mission_id> \
  --project-root /absolute/path/to/target-project \
  --state-root /absolute/path/to/target-project/.codemesh \
  --executor-command "uv run python -m codemesh.execution.codex_adapter" \
  --executor-protocol codemesh_v1
```

```bash
uv run codemesh mission inspect <mission_id> runtime-layout \
  --project-root /absolute/path/to/target-project \
  --json
```

## 6. `codex` 适配器可选环境变量

- `CODEMESH_CODEX_BIN`：自定义 codex 二进制路径（默认 `codex`）
- `CODEMESH_CODEX_MODEL`：指定模型
- `CODEMESH_CODEX_EXTRA_FLAGS`：额外传给 `codex exec` 的参数
- `CODEMESH_CODEX_UNSAFE=1`：启用 `--dangerously-bypass-approvals-and-sandbox`
- `CODEMESH_EXECUTOR_SKIP_TESTS=1`：跳过适配器内的测试执行（仅调试时建议）
