# CodeMesh Code Navigation Map

> 高信息密度代码导航图，用于 AI 快速定位符号定义

---

## 核心入口

```
src/codemesh/__init__.py
├── CodeMeshRuntime [L4] - 运行时根类
├── build_runtime() [L4] - 运行时工厂
└── __version__ [L5] - 版本号
```

---

## 1. Missions - 任务编排核心

### 1.1 领域模型

```
src/codemesh/missions/models.py
├── MissionStatus [L15-19] - ACTIVE|COMPLETED|REJECTED
├── MissionPhase [L21-31] - UNDERSTANDING→DECIDING→GATE_A_PENDING→PLANNING→EXECUTING→GATE_B_PENDING→GOVERNING
├── Mission [L33-43] - 任务实体
├── MissionSnapshot [L45-54] - 任务快照
├── MissionArtifactRefs [L56-68] - 工件引用集合
├── TaskInterventionRecord [L70-79] - 任务干预记录
└── MissionRecord [L81-90] - 任务记录聚合
```

### 1.2 状态机服务

```
src/codemesh/missions/service.py
├── MissionTransitionError [L14] - 状态转换错误
└── MissionService [L18-180]
    ├── create_mission(raw_request) [L25-35] → Mission - 创建任务
    ├── start_deciding(mission) [L37-42] → Mission - 进入决策
    ├── open_gate(mission, gate_name) [L44-52] → Mission - 开启门控
    ├── apply_gate_decision(mission, decision) [L54-85] → Mission - 应用门控决策
    ├── start_planning(mission) [L87-92] → Mission - 开始规划
    ├── start_execution(mission) [L94-99] → Mission - 开始执行
    ├── mark_delivery_ready(mission) [L101-109] → Mission - 标记交付就绪
    ├── start_governing(mission) [L111-119] → Mission - 开始治理
    ├── close_governance(mission) [L121-129] → Mission - 关闭治理
    ├── attach_artifact(mission, artifact_id) [L131-139] → Mission - 添加工件
    ├── snapshot(mission) [L141-154] → MissionSnapshot - 生成快照
    └── _advance_phase(mission, target_phase) [L156-180] → Mission - 推进阶段
```

### 1.3 工作流服务

```
src/codemesh/missions/workflow.py [L1-1226]
├── MissionWorkflowSummary [L54-65] - 工作流结果
├── ContractExecutionOutcome [L67-71] - 合同执行结果
├── PreparedContractExecution [L73-81] - 预处理上下文
├── WorkerExecutionOutcome [L83-86] - Worker执行结果
└── MissionWorkflowService [L92-1226]
    ├── __init__(...) [L93-125]
    ├── plan_foundation(...) [L130-169] → MissionWorkflowSummary
    ├── execute_foundation(...) [L171-500+] → MissionWorkflowSummary
    └── _put_artifact() [L1200+] - 工件存储
```

### 1.4 调度器

```
src/codemesh/missions/scheduler.py
├── build_execution_batches(contracts) [L1-80] → tuple[tuple[TaskContract, ...], ...]
├── MissingTaskDependencyError [L82] - 缺失依赖错误
├── CircularTaskDependencyError [L85] - 循环依赖错误
└── DuplicateTaskContractError [L88] - 重复任务错误
```

---

## 2. Execution - 执行引擎

### 2.1 执行服务

```
src/codemesh/execution/service.py
├── CodexExecutor [L17-20] - 执行器协议接口
├── StubExecutor [L22-63] - 测试替身执行器
├── ExecutionService [L66-72] - 执行编排服务
└── build_execution_request(...) [L74-86] → ExecutionRequest
```

### 2.2 执行模型

```
src/codemesh/execution/models.py
├── ExecutionStatus [L15-21] - PENDING|RUNNING|SUCCEEDED|FAILED|BLOCKED
├── ExecutorMode [L24-28] - BUILD|TEST|REFACTOR|REVIEW
├── RetryDirective [L31-36] - RETRY|ESCALATE|ABORT
├── ExecutionError [L39-41] - 执行错误基类
├── ExecutionRequest [L44-58] - 执行请求
├── ExecutionReport [L61-95] - 执行报告
├── WorkspaceLifecycleStatus [L98-106] - 工作区生命周期状态
├── WorkspaceMergeConflictError [L109-111] - 合并冲突错误
├── ExecutionManifest [L114-128] - 执行清单
├── WorkspaceRecord [L131-145] - 工作区记录
└── WorkspaceMetadata [L148-162] - 工作区元数据
```

### 2.3 Codex 适配器

```
src/codemesh/execution/codex_adapter.py [L1-593]
├── DEFAULT_CODEX_BIN [L30] - 默认 Codex CLI 路径
├── DEFAULT_TEST_COMMAND [L31] - 默认测试命令
├── ENV_CODEX_BIN [L32] - 环境变量：Codex 二进制路径
├── ENV_CODEX_MODEL [L33] - 环境变量：模型选择
├── ENV_CODEX_EXTRA_FLAGS [L34] - 环境变量：额外参数
├── ENV_CODEX_UNSAFE [L35] - 环境变量：不安全模式
├── ENV_SKIP_TESTS [L36] - 环境变量：跳过测试
├── CodexAdapterError [L39-41] - 适配器错误基类
├── _CodexRunResult [L43-49] - Codex 运行结果内部结构
├── _TestRunResult [L51-56] - 测试结果内部结构
├── parse_execution_envelope(payload) [L58-75] → CodexCliRequestEnvelope
├── build_codex_prompt(envelope) [L77-145] → str
├── collect_changed_paths(...) [L147-200] → list[Path]
├── _collect_changed_files_from_tracked_rules(...) [L202-250] → list[Path]
├── _parse_tracked_rule(...) [L252-280] → tuple[Path, str] | None
├── _run_codex_cli(...) [L282-350] → _CodexRunResult
├── _parse_codex_response(...) [L352-400] → dict[str, Any]
├── _extract_last_message(...) [L402-450] → str
├── _run_tests(...) [L452-500] → _TestRunResult
├── _build_execution_report(...) [L502-550] → ExecutionReport
├── _categorize_failure(...) [L552-575] → AdapterFailureCategory
└── execute(request) [L577-593] → ExecutionReport
```

### 2.4 工作区管理

```
src/codemesh/execution/workspace.py
├── prepare_task_workspace(...) [L1-80] → Path - 准备工作区
├── read_task_workspace_record(workspace_path) [L82-110] → WorkspaceRecord
├── write_task_workspace_record(workspace_path, record) [L112-130] → None
├── mark_task_workspace(workspace_path, status, ...) [L132-160] → None
├── merge_task_workspace(workspace_path, codebase_root, ...) [L162-220] → None
├── cleanup_task_workspace(workspace_path) [L222-250] → None
├── _resolve_git_executable() [L252-270] → str
├── _run_git_command(args, cwd, ...) [L272-310] → subprocess.CompletedProcess
└── _check_merge_conflicts(repo_path) [L312-350] → list[str]
```

---

## 3. Planning - 规划服务

### 3.1 规划服务

```
src/codemesh/planning/service.py
├── PlanningService [L18-181]
│   ├── __init__(template_selector) [L19-23] - 初始化
│   ├── build_task_tree(nodes) [L25-32] → TaskTree
│   ├── build_contract(contract) [L34-35] → TaskContract
│   ├── execution_order(tree) [L37-59] → tuple[str, ...]
│   ├── select_template(...) [L61-79] → PlanTemplateSelection
│   ├── build_foundation_plan(...) [L81-116] → tuple[TaskTree, tuple[TaskContract, ...]]
│   └── _resolve_plan_template(plan_template) [L143-181] → PlanTemplate
```

### 3.2 规划模型

```
src/codemesh/planning/models.py
├── PlanTemplate [L15-25] - FOUNDATION|COMPREHENSIVE|MINIMAL
├── TaskNodeType [L28-35] - LEAF|BRANCH|ROOT
├── FilesystemScope [L103-110] - owned_paths|readable_paths|forbidden_paths
├── ImportPolicy [L113-120] - allowed_external_imports|forbidden_cross_module_imports
├── TraceabilityInfo [L123-130] - upstream_requirement|acceptance_criteria
├── ExecutionProtocol [L133-140] - cycle|process_doc_path|module_readme_required
├── ModelTier [L143-150] - STANDARD|ADVANCED|EXPERT
├── MergePolicy [L153-165] - task_branch|isolated_worktree|requires_isolated_workspace
├── TaskContract [L38-100] - 任务合同核心模型
├── TaskNode [L168-195] - 任务树节点
├── TaskTree [L198-210] - 任务树
├── PlanTemplateSelection [L213-225] - 模板选择结果
├── PlanTemplateSelector [L228-240] - 模板选择器协议
└── PlanningError [L243-245] - 规划错误
```

### 3.3 模板选择器

```
src/codemesh/planning/selectors.py
├── DeterministicPlanTemplateSelector [L8-50]
│   └── select(goal, modules, acceptance_criteria) [L15-50] → PlanTemplateSelection
└── RandomPlanTemplateSelector [L53-80] (测试用)
    └── select(goal, modules, acceptance_criteria) [L60-80] → PlanTemplateSelection
```

### 3.4 模板构建器

```
src/codemesh/planning/templates.py
├── build_module_plan(...) [L1-100] → tuple[list[TaskNode], list[TaskContract], int]
├── _build_task_id(...) [L102-110] - 任务 ID 生成器
├── _build_leaf_node(...) [L112-130] - 叶子节点构建器
├── _build_branch_node(...) [L132-150] - 分支节点构建器
└── _merge_dependencies(...) [L152-170] - 依赖合并器
```

---

## 4. QA - 质量保证

### 4.1 QA 服务

```
src/codemesh/qa/service.py
├── QAService [L25-432]
│   ├── __init__(repository_checks) [L28-29] - 初始化
│   ├── evaluate_execution(contract, report) [L31-86] → QAReport
│   ├── summarize_acceptance(report) [L88-93] → AcceptanceSummary
│   ├── evaluate_branch_acceptance(...) [L95-200+] → BranchAcceptanceReport
│   ├── _evaluate_scope_compliance(contract, report) [L250-280] → CheckResult
│   ├── _build_execution_evidence(report) [L282-300] → tuple[str, ...]
│   ├── evaluate_repository_qa(...) [L302-350] → RepositoryQAReport
│   ├── _resolve_repository_command_working_directory(...) [L352-370]
│   ├── _run_repository_commands(...) [L372-400]
│   └── _parse_check_result(...) [L402-432]
```

### 4.2 QA 模型

```
src/codemesh/qa/models.py
├── QAStatus [L12-18] - PASS|FAIL|BLOCKED|PENDING
├── CheckStatus [L21-27] - PASS|FAIL|BLOCKED|PENDING|SKIPPED
├── CheckResult [L30-45] - name|status|detail
├── QAReport [L48-75] - task_id|status|summary|checks|evidence
├── AcceptanceSummary [L78-90] - accepted|criteria|notes
├── BranchAcceptanceReport [L93-120] - branch_task_id|status|summary
├── RepositoryCommandCheck [L123-140] - command|expected_exit|expected_output
├── RepositoryCheckConfig [L143-160] - commands|working_directory
├── RepositoryQAReport [L163-185] - status|summary|checks
└── QAError [L188-190] - QA 错误基类
```

### 4.3 仓库检查

```
src/codemesh/qa/repository_checks.py
├── RepositoryCheckService [L8-100]
│   ├── check_import_rules(path) [L15-30] → CheckResult
│   ├── check_type_consistency(path) [L32-50] → CheckResult
│   ├── check_test_coverage(path) [L52-70] → CheckResult
│   └── run_all_checks(path) [L72-100] → list[CheckResult]
└── ImportRuleChecker [L103-150] - 导入规则检查器
```

---

## 5. Gates - 审批门控

### 5.1 门控服务

```
src/codemesh/gates/service.py
├── GateService [L16-80]
│   ├── open_gate(gate) [L19-20] → GateSnapshot
│   ├── decide(gate, decision) [L22-32] → GateSnapshot
│   ├── snapshot_for_mission(...) [L34-48] → GateSnapshot
│   ├── allowed_actions(gate) [L50-53] → tuple[GateAction, ...]
│   └── build_packet(...) [L55-80] → GatePacket
```

### 5.2 门控模型

```
src/codemesh/gates/models.py
├── GateName [L10-15] - GATE_A|GATE_B|GATE_C
├── GateAction [L18-23] - APPROVE|REJECT|REVISE
├── GateStatus [L26-31] - IDLE|WAITING|DECIDED
├── GateDecision [L34-45] - gate|action|comments|decided_by
├── GateSnapshot [L48-60] - gate|status|last_decision
├── GateAReviewPackage [L63-75] - 门控A评审包
├── GateBReviewPackage [L78-95] - 门控B评审包
├── GateCReviewPackage [L98-110] - 门控C评审包
└── GatePacket [L113-130] - 完整门控数据包
```

---

## 6. Governance - 治理服务

### 6.1 治理服务

```
src/codemesh/governance/service.py
├── GovernanceError [L16-18] - 治理错误基类
└── GovernanceService [L20-139]
    ├── record_decision(...) [L21-34] → DecisionLogEntry
    ├── record_failure(...) [L36-54] → FailureRecord
    ├── build_proposal_from_failures(failures) [L56-86] → GovernanceProposal | None
    ├── decide_proposal(...) [L88-114] → GovernanceProposal
    ├── summarize(...) [L116-128] → GovernanceSummary
    └── _build_proposal_id(...) [L130-139] → str
```

### 6.2 治理模型

```
src/codemesh/governance/models.py
├── DecisionLogEntry [L15-35] - 决策日志条目
├── FailureRecord [L38-60] - 失败记录
├── ProposalStatus [L63-68] - PENDING|APPROVED|REJECTED
├── ProposalType [L71-75] - RULE|PROCESS
├── GovernanceProposal [L78-115] - 治理提案
└── GovernanceSummary [L118-135] - 治理摘要
```

---

## 7. Decision - 决策服务

### 7.1 决策服务

```
src/codemesh/decision/service.py [L1-911]
├── DecisionError [L16-18] - 决策错误基类
├── PROMPT_CONTRACTS [L20-900+] - 提示合同定义集合
└── DecisionService [L900+-911]
    ├── __init__(...) - 初始化
    ├── build_bundle(raw_request) → DecisionBundle - 构建决策包
    └── _run_prompt_contract(contract, context) - 执行提示合同
```

### 7.2 决策模型

```
src/codemesh/decision/models.py
├── ViewpointRole [L12-18] - STRATEGIST|SCOUT|COACH|JUDGE
├── PromptContractRole [L21-28] - 提示合同角色
├── PromptOutputField [L31-40] - field|description|required
├── PromptContract [L43-60] - 提示合同定义
├── ViewpointCard [L63-80] - 视角卡片
├── MissionBrief [L83-100] - 任务简报
├── OptionMemo [L103-120] - 选项备忘录
├── DecisionBundle [L123-135] - 决策包聚合
└── DecisionError [L138-140] - 决策错误
```

---

## 8. Artifacts - 工件存储

### 8.1 工件存储

```
src/codemesh/artifacts/store.py
├── ArtifactType [L10-18] - task_contract|execution_report|qa_report|...
├── ArtifactEnvelope [L21-45] - 工件信封(id|type|content|metadata)
├── ArtifactStore [L48-100] - 工件存储服务
│   ├── __init__(storage_path) [L50-55] - 初始化存储
│   ├── put(envelope) [L57-70] → str - 存储工件
│   ├── get(artifact_id) [L72-85] → ArtifactEnvelope - 获取工件
│   ├── list_artifacts(mission_id) [L87-95] → list[str] - 列出工件
│   └── delete(artifact_id) [L97-100] → bool - 删除工件
└── ArtifactNotFoundError [L102-104] - 工件不存在错误
```

### 8.2 工件模型

```
src/codemesh/artifacts/schemas.py
├── ArtifactMetadata [L10-25] - 工件元数据
├── TaskContractArtifact [L28-45] - 任务合同工件
├── ExecutionReportArtifact [L48-65] - 执行报告工件
├── QAReportArtifact [L68-85] - QA报告工件
└── ArtifactUnion [L88-95] - 工件联合类型
```

---

## 9. API - 接口层

### 9.1 FastAPI 应用

```
src/codemesh/api/app.py [L1-1145]
├── PUBLIC_API [L48-59] - 公共API列表
├── create_app(runtime) [L61-1145] - FastAPI应用工厂
│   ├── /health [L69-71] - 健康检查
│   ├── /meta/public-api [L73-75] - 公共API元数据
│   ├── /api/v1/missions [L77-92] - 创建任务
│   ├── /api/v1/missions [L94-98] - 列出任务
│   ├── /api/v1/missions/{mission_id} [L100-103] - 获取任务
│   ├── /api/v1/missions/{mission_id} [L105-109] - 删除任务
│   ├── /api/v1/missions/{mission_id}/gates/{gate_name} [L111-127] - 获取门控包
│   └── ...更多路由
├── _get_mission_service(request) [L1000+] - 获取任务服务
├── _coerce_payload(value) [L1020+] - 转换payload
├── _coerce_mission_response(created) [L1040+] - 转换任务响应
└── _invoke(func) [L1060+] - 调用包装器
```

### 9.2 API 服务层

```
src/codemesh/api/services.py
├── MissionApiError [L18-20] - API错误基类
├── MissionServiceUnavailableError [L22-24] - 服务不可用错误
├── MissionApiService [L27-199] - API服务协议
├── MissionRuntime [L196-199] - 运行时协议
├── MissionControlError [L18别名] - 控制错误
├── MissionNotFoundError [L20别名] - 未找到错误
├── invoke_task_intervention(...) [L500+] - 调用任务干预
└── invoke_workspace_recovery(...) [L550+] - 调用工作区恢复
```

### 9.3 API 模式

```
src/codemesh/api/schemas.py
├── MissionCreateRequest [L10-25] - 创建任务请求
├── MissionResponse [L28-45] - 任务响应
├── MissionListResponse [L48-55] - 任务列表响应
├── GateDecisionRequest [L58-70] - 门控决策请求
├── ArtifactPayloadResponse [L73-85] - 工件payload响应
├── PublicApiResponse [L88-95] - 公共API响应
├── MissionTimelineResponse [L98-110] - 任务时间线响应
├── ProposalDecisionRequest [L113-125] - 提案决策请求
├── TaskInterventionRequest [L128-140] - 任务干预请求
└── WorkspaceRecoveryRequest [L143-155] - 工作区恢复请求
```

### 9.4 CLI 入口

```
src/codemesh/api/cli.py
├── main() [L1-50] - CLI入口点
├── start_command(...) [L52-100] - start子命令
├── list_command() [L102-130] - list子命令
├── show_command(mission_id) [L132-160] - show子命令
├── gate_command(mission_id, gate_name, action) [L162-200] - gate子命令
└── _format_mission_table(missions) [L250-280] - 格式化任务表格
```

---

## 10. Shared - 共享基础

### 10.1 基础类型

```
src/codemesh/shared/types/base.py
├── utc_now() [L8-9] → datetime - UTC当前时间
├── StrictModel [L12-13] - 严格模型基类(extra=forbid,frozen=True)
└── MutableStrictModel [L16-17] - 可变严格模型基类(extra=forbid)
```

### 10.2 共享基础设施

```
src/codemesh/shared/infra/
├── __init__.py - 基础设施包
├── http_client.py - HTTP客户端
├── cache.py - 缓存抽象
├── message_queue.py - 消息队列抽象
└── file_system.py - 文件系统抽象
```

### 10.3 共享工具库

```
src/codemesh/shared/lib/
├── __init__.py - 工具库包
├── validators.py - 验证器
├── formatters.py - 格式化器
├── crypto.py - 加密工具
└── id_generator.py - ID生成器
```

---

## 11. TUI - 终端界面

### 11.1 TUI 应用

```
src/codemesh/tui/app.py
├── CodeMeshTUI [L15-100] - Textual TUI应用类
│   ├── __init__() [L20-30] - 初始化
│   ├── compose() [L32-50] → ComposeResult - 组合UI
│   ├── on_mount() [L52-60] - 挂载事件
│   ├── watch_mission() [L62-75] - 监听任务变化
│   ├── action_quit() [L77-80] - 退出动作
│   └── action_refresh() [L82-90] - 刷新动作
└── run_tui(mission_id) [L102-110] - 运行TUI入口
```

### 11.2 TUI 展示器

```
src/codemesh/tui/presenter.py
├── MissionPresenter [L15-80] - 任务展示器
│   ├── __init__(mission_service) [L18-25] - 初始化
│   ├── present_mission(mission_id) [L27-45] → MissionViewModel - 展示任务
│   ├── present_mission_list() [L47-60] → list[MissionSummaryViewModel] - 展示任务列表
│   └── _format_phase(phase) [L62-75] - 格式化阶段
├── MissionViewModel [L82-95] - 任务视图模型
├── MissionSummaryViewModel [L97-110] - 任务摘要视图模型
└── PhaseFormatter [L112-130] - 阶段格式化器
```

---

## 12. Observability - 可观测性

### 12.1 可观测性服务

```
src/codemesh/observability/service.py
├── ObservabilityService [L15-100] - 可观测性服务
│   ├── __init__(store) [L18-25] - 初始化
│   ├── record_event(event) [L27-40] → str - 记录事件
│   ├── record_span(span) [L42-55] → str - 记录跨度
│   ├── record_metric(metric) [L57-70] → str - 记录指标
│   ├── query_events(filters) [L72-85] → list[Event] - 查询事件
│   └── query_spans(trace_id) [L87-100] → list[Span] - 查询跨度
└── create_observability_service(config) [L102-110] - 工厂函数
```

### 12.2 可观测性模型

```
src/codemesh/observability/models.py
├── Event [L15-35] - 事件模型
├── Span [L38-60] - 跨度模型
├── Trace [L63-80] - 追踪模型
├── Metric [L83-100] - 指标模型
├── LogEntry [L103-120] - 日志条目模型
├── ObservabilityError [L123-125] - 可观测性错误
└── QueryFilter [L128-140] - 查询过滤器
```

### 12.3 导出器

```
src/codemesh/observability/exporters.py
├── Exporter [L10-25] - 导出器协议
├── ConsoleExporter [L28-50] - 控制台导出器
├── FileExporter [L53-80] - 文件导出器
├── OTLPExporter [L83-110] - OTLP导出器
├── CompositeExporter [L113-140] - 复合导出器
└── create_exporter(config) [L143-155] - 工厂函数
```

---

## 13. App - 应用引导

### 13.1 运行时引导

```
src/codemesh/app/bootstrap.py
├── CodeMeshRuntime [L20-80] - 运行时容器
│   ├── __init__(config) [L23-40] - 初始化
│   ├── initialize() [L42-55] - 初始化运行时
│   ├── shutdown() [L57-70] - 关闭运行时
│   └── _wire_dependencies() [L72-80] - 装配依赖
├── RuntimeConfig [L82-100] - 运行时配置
├── build_runtime(config) [L102-115] → CodeMeshRuntime - 运行时工厂
└── create_default_runtime() [L117-125] → CodeMeshRuntime - 默认运行时工厂
```

---

## 附录：文件索引

### A. 核心模块文件

```
src/codemesh/
├── __init__.py                 - 包入口
├── app/
│   ├── __init__.py
│   ├── bootstrap.py            - 运行时引导 [L1-125]
│   ├── PROCESS.md
│   └── README.md
├── artifacts/
│   ├── __init__.py
│   ├── store.py                - 工件存储 [L1-120]
│   ├── schemas.py              - 工件模式 [L1-95]
│   ├── PROCESS.md
│   └── README.md
├── api/
│   ├── __init__.py
│   ├── app.py                  - FastAPI应用 [L1-1145]
│   ├── services.py             - API服务层 [L1-600+]
│   ├── schemas.py              - API模式 [L1-155]
│   ├── cli.py                  - CLI入口 [L1-280]
│   ├── contracts.py            - API契约
│   ├── shell.py                - Shell集成
│   ├── PROCESS.md
│   └── README.md
├── missions/
│   ├── __init__.py
│   ├── models.py               - 任务模型 [L1-90]
│   ├── service.py              - 任务服务 [L1-180]
│   ├── workflow.py             - 工作流服务 [L1-1226]
│   ├── scheduler.py            - 调度器 [L1-90]
│   ├── orchestrator.py         - 编排器 [L1-147]
│   ├── pipeline.py             - 管道
│   ├── control.py              - 控制器
│   ├── persistence.py          - 持久化
│   ├── events.py               - 事件
│   ├── runtime_health.py       - 运行时健康
│   ├── runtime_layout.py       - 运行时布局
│   ├── PROCESS.md
│   └── README.md
├── execution/
│   ├── __init__.py
│   ├── service.py              - 执行服务 [L1-86]
│   ├── models.py               - 执行模型 [L1-162]
│   ├── codex_adapter.py        - Codex适配器 [L1-593]
│   ├── workspace.py            - 工作区管理 [L1-350]
│   ├── command.py              - 命令执行
│   ├── patches.py              - 补丁处理
│   ├── PROCESS.md
│   └── README.md
├── planning/
│   ├── __init__.py
│   ├── service.py              - 规划服务 [L1-181]
│   ├── models.py               - 规划模型 [L1-245]
│   ├── selectors.py            - 模板选择器 [L1-80]
│   ├── templates.py              - 模板构建器 [L1-170]
│   ├── PROCESS.md
│   └── README.md
├── qa/
│   ├── __init__.py
│   ├── service.py              - QA服务 [L1-432]
│   ├── models.py               - QA模型 [L1-190]
│   ├── repository_checks.py    - 仓库检查 [L1-150]
│   ├── PROCESS.md
│   └── README.md
├── gates/
│   ├── __init__.py
│   ├── service.py              - 门控服务 [L1-80]
│   ├── models.py               - 门控模型 [L1-130]
│   ├── PROCESS.md
│   └── README.md
├── governance/
│   ├── __init__.py
│   ├── service.py              - 治理服务 [L1-139]
│   ├── models.py               - 治理模型 [L1-135]
│   ├── PROCESS.md
│   └── README.md
├── decision/
│   ├── __init__.py
│   ├── service.py              - 决策服务 [L1-911]
│   ├── models.py               - 决策模型 [L1-140]
│   ├── PROCESS.md
│   └── README.md
├── observability/
│   ├── __init__.py
│   ├── service.py              - 可观测性服务 [L1-100]
│   ├── models.py               - 可观测性模型 [L1-140]
│   ├── exporters.py            - 导出器 [L1-155]
│   ├── PROCESS.md
│   └── README.md
├── tui/
│   ├── __init__.py
│   ├── app.py                  - TUI应用 [L1-110]
│   ├── presenter.py            - TUI展示器 [L1-130]
│   ├── PROCESS.md
│   └── README.md
└── shared/
    ├── __init__.py
    ├── types/
    │   ├── __init__.py
    │   └── base.py               - 基础类型 [L1-18]
    ├── infra/
    │   └── __init__.py
    ├── lib/
    │   └── __init__.py
    ├── PROCESS.md
    └── README.md
```

---

## B. 测试文件索引

```
tests/
├── api/
│   ├── test_app.py             - API应用测试
│   ├── test_cli.py             - CLI测试
│   ├── test_contract_baseline.py - 契约基线测试
│   └── test_shell.py           - Shell集成测试
├── app/
│   └── test_bootstrap.py       - 引导测试
├── artifacts/
│   ├── test_schemas.py         - 工件模式测试
│   └── test_store.py           - 工件存储测试
├── decision/
│   └── test_decision_service.py - 决策服务测试
├── execution/
│   ├── test_codex_adapter.py   - Codex适配器测试
│   ├── test_execution_service.py - 执行服务测试
│   ├── test_patches.py         - 补丁测试
│   └── test_workspace.py       - 工作区测试
├── gates/
│   ├── test_gate_service.py    - 门控服务测试
│   └── test_models.py          - 门控模型测试
├── governance/
│   └── test_governance_service.py - 治理服务测试
├── missions/
│   ├── test_events.py          - 事件测试
│   ├── test_mission_control.py - 任务控制测试
│   ├── test_mission_pipeline.py - 任务管道测试
│   ├── test_mission_service.py - 任务服务测试
│   ├── test_mission_workflow.py - 任务工作流测试
│   ├── test_orchestrator.py    - 编排器测试
│   ├── test_persistence.py     - 持久化测试
│   └── test_scheduler.py       - 调度器测试
├── observability/
│   └── test_service.py         - 可观测性服务测试
├── planning/
│   └── test_planning_service.py - 规划服务测试
├── qa/
│   ├── test_qa_service.py      - QA服务测试
│   └── test_repository_checks.py - 仓库检查测试
└── tui/
    ├── test_cli_tui.py         - CLI TUI测试
    ├── test_presenter.py       - 展示器测试
    └── test_textual_app.py     - Textual应用测试
```

---

## C. 使用指南

### C.1 快速定位符号

```bash
# 查找类定义
grep -r "class MissionService" src/

# 查找函数定义
grep -r "def build_execution_batches" src/

# 查找模型字段
grep -r "mission_id:" src/codemesh/missions/models.py
```

### C.2 理解模块依赖

```bash
# 查看导入关系
grep -r "from codemesh.missions" src/ | head -20

# 查看被导入情况
grep -r "missions.service" src/ | head -20
```

### C.3 追踪类型定义

```bash
# 查找类型别名
grep -r "MissionId =" src/

# 查找泛型使用
grep -r "list\[TaskContract\]" src/
```

---

**文档版本**: 1.0  
**生成日期**: 2026-03-31  
**适用范围**: CodeMesh v0.1.0
