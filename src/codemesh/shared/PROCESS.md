# PROCESS

## 2026-04-20（Codex runtime 隔离配置改为 copy，修掉 temp workspace 首跳阻断）

- 这轮修的不是 prompt，也不是 Gate B 规则，而是 Codex runtime seed 的文件语义：
  - 旧实现把 `auth.json` / `config.toml` 通过 symlink 挂到真实 `~/.codex`
  - 当 execution worker 在 `/private/tmp/.../workspaces/...` 这种新 workspace 启动时，Codex CLI 会尝试把 trusted project state 写回 `config.toml`
  - 结果 runtime 虽然声明了隔离 `CODEX_HOME`，但实际仍会写真实 home，从而在 B-only probe 的 `T1` 首跳直接 blocked
- 处理方式保持最小：
  - `shared.infra.codex_runtime` 改为复制 seed 文件，不再 symlink 到真实 `~/.codex`
  - 这样 Codex 对 temp workspace 的 trusted-project 写入只会落到 runtime 临时目录，不会再回写真实用户配置
- 补了一条直接针对这个坑的单测：
  - 断言 runtime 里的 `auth.json` / `config.toml` 都是 copy，不是 symlink
  - 断言 runtime 内修改 `config.toml` 不会污染源 `~/.codex`

## 测试结果

- `uv run pytest -q tests/execution/test_codex_runtime.py tests/execution/test_codex_adapter.py tests/diagnostics/test_doctor.py`
- `uv run ruff check src/codemesh/shared/infra/codex_runtime.py tests/execution/test_codex_runtime.py tests/execution/test_codex_adapter.py tests/diagnostics/test_doctor.py`

## 本轮推进：shared termination schema 落地（2026-04-20）

## 本轮完成内容

- `shared.types` 新增 termination family：
  - `TerminationContract`
  - `TerminationKind`
  - `TerminationSignal`
  - `TerminationObservation`
- 这次没有把 termination contract 做成新的产品模块，而是把它收在 shared type 层，作为：
  - 架构工件的权威 schema
  - planning traceability 的显式引用目标
  - api / missions / shell / observability 共享的同一语义源

## 测试结果

- `python3 -m py_compile src/codemesh/shared/types/termination.py`
- 上层回归：`uv run pytest tests/planning/test_planning_service.py tests/architecture/test_service.py`
- 结果：通过

## 本轮完成内容

- 建立模块目录骨架。
- 创建 `__init__.py`、`README.md` 与 `PROCESS.md`。
- 增加 `shared.types.base`，提供严格模型基类与统一 UTC 时间函数。

## 实现说明

- `shared` 当前只承载稳定、低耦合的通用能力。
- 先落最基础的 `StrictModel` / `MutableStrictModel`，避免各模块重复定义。

## 测试结果

- 通过上层模块测试间接覆盖。

## 阶段性判断

- 当前满足基础共享层目标，后续不应把业务逻辑塞进这里。
