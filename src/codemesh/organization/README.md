# organization

职责：把 CodeMesh 的六层组织操作系统固化成运行时可读的契约，而不是只停留在 README 叙事。

输入：
- 根战略锚点
- 用户批准的组织蓝图

输出：
- `OrganizationBlueprint`
- 层级合同
- 角色合同

公共 API：
- `OrganizationService`

当前已落地：
- `H0 + L1-L6` 全部进入结构化模型。
- 每层都带 `objective / focus / outputs / prohibited_scope / review_mode / daci / runtime_status`。
- 蓝图现在也带工程宪法与按层选语言规则。
- 每个关键角色都带 `objective / optimization_target / primary_artifact / allowed_inputs / forbidden_behaviors / system_prompt_template`。
- `system_prompt_template` 已升级成多段式系统提示，显式包含工程原则、输入边界、输出纪律与升级规则，而不再只是单句拼接。
- `L3` 目标组织树已补入 `Open-Source Leverage Analyst`，把 `OSS Leverage Memo` 冻结为架构冻结前的强制工件。
- 读面重点是“目标组织长什么样”与“当前 runtime 对齐到了哪里”，不冒充所有角色都已上线。
