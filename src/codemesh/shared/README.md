# shared

职责：承载跨模块复用的纯工具、基础设施适配层与通用类型模型。

输入：
- 被多个模块复用的稳定能力
- 通用配置与基础类型

输出：
- 可复用的纯函数工具
- 基础设施封装
- 通用 schema / type

公共 API 占位：
- `shared.lib`
- `shared.infra`
- `shared.types`

当前已落地：
- `StrictModel`
- `MutableStrictModel`
- `utc_now()`
- `TerminationContract`
- `TerminationKind`
- `TerminationSignal`
- `TerminationObservation`
