# artifacts

`artifacts` 是 CodeMesh 的工件层，负责定义所有跨环节流转的数据结构，以及一个最小的内存工件仓库。

## 职责

- 提供经过 Pydantic 校验的工件 schema。
- 提供统一的 `ArtifactEnvelope` 包装层，承载 `artifact_id`、`produced_by`、`immutable_after` 等元数据。
- 提供最小可运行的 `ArtifactStore`，用于进程内保存、读取、锁定和快照工件。

## 输入

- 上游模块产出的结构化工件。
- 任务执行环、决策环、治理环写入的工件数据。

## 输出

- 经过校验的工件模型。
- 只读快照。
- 锁定后的工件记录。

## 公共 API

- `ArtifactEnvelope`
- `ArtifactRecord`
- `CodingProfile`
- `ExecutionReportArtifact`
- `MissionBriefArtifact`
- `TaskContractArtifact`
- `QAReportArtifact`
- `ArtifactStore`
- `ArtifactNotFoundError`
- `ArtifactLockedError`

## 使用边界

- 当前实现只提供内存存储，不负责持久化。
- 工件一旦进入上层流程，后续是否可改由上层的门控与锁定语义决定。
- 这个模块不应该直接依赖业务编排层。
- `task_contract` 与 `execution_report` artifact 已同步记录任务边界、merge strategy、文档更新和残留风险等协议字段。
