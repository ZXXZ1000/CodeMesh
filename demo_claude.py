"""
CodeMesh × Claude API 集成演示
================================
使用 codex_bridge.py 作为真实执行器（通过 CommandCodexExecutor 协议接入），
Claude 会生成真实 Python 代码文件并写入 demo_target/ 目录：
  raw_request → Decision环 → Gate A → Planning → Bridge(Claude实际写文件) → QA → Gate B
"""

from __future__ import annotations

import json
import sys
import urllib.request
import urllib.error
from pathlib import Path

# ── API 配置 ────────────────────────────────────────────────────────────────
API_BASE = "https://mw.dou.chat/v1"
API_KEY  = "sk-Am1OnCAwqsF2d2YwWpftBIl2Rrt1Ti0m5IrlwWvjmAUV4eZp"
MODEL    = "anthropic/claude-sonnet-4.6"


def call_claude(system: str, user: str, max_tokens: int = 2000) -> str:
    """调用 Claude API（纯标准库，不依赖 openai/httpx 包）"""
    payload = json.dumps({
        "model": MODEL,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": f"System: {system}\n\nUser: {user}"}],
    }).encode()

    req = urllib.request.Request(
        f"{API_BASE}/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {API_KEY}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read())
    return data["choices"][0]["message"]["content"].strip()


# ── CodeMesh 导入 ────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent / "src"))

from codemesh.app import build_runtime, CodeMeshRuntime
from codemesh.execution.command import CommandCodexExecutor
from codemesh.execution.models import (
    ExecutionReport, ExecutionRequest, ExecutionStatus, ExecutorMode,
)
from codemesh.gates import GateDecision, GateName, GateAction

# bridge 脚本路径（与本文件同目录）
BRIDGE_SCRIPT = str(Path(__file__).parent / "codex_bridge.py")
# 目标项目目录（CodeMesh 在此写入生成的代码）
TARGET_PROJECT = Path(__file__).parent / "demo_target"


# ── 显示工具 ─────────────────────────────────────────────────────────────────
SEP = "─" * 60

def banner(title: str) -> None:
    print(f"\n{'═'*60}")
    print(f"  {title}")
    print('═'*60)

def section(title: str) -> None:
    print(f"\n{SEP}")
    print(f"  {title}")
    print(SEP)

def show_mission_brief(brief) -> None:
    print(f"  目标: {brief.goal}")
    print(f"  语言: {brief.coding_profile.language} {brief.coding_profile.runtime}")
    print(f"  交付物: {', '.join(brief.deliverables)}")
    print(f"  约束: {', '.join(brief.constraints[:4])}...")

def show_option_memo(memo) -> None:
    print(f"  推荐方案: {memo.recommended_option}")
    print(f"  模块: {', '.join(memo.modules)}")
    print(f"  理由: {memo.rationale[:120]}...")
    if memo.risks:
        print(f"  风险: {', '.join(memo.risks)}")

def show_task_tree(tree) -> None:
    for node in tree.nodes:
        prefix = "  📁" if node.node_type == "branch" else "    📄"
        deps = f" (依赖: {', '.join(node.depends_on)})" if node.depends_on else ""
        print(f"{prefix} {node.task_id}: {node.name}{deps}")

def show_contracts(contracts) -> None:
    for c in contracts:
        print(f"\n  ── 合同: {c.title}")
        print(f"     目标: {c.goal}")
        print(f"     模块: {c.module}")
        print(f"     负责路径: {', '.join(c.filesystem_scope.owned_paths)}")
        print(f"     测试: {', '.join(c.tests)}")

def show_execution_reports(reports) -> None:
    for r in reports:
        status_icon = "✅" if r.status == "succeeded" else "❌"
        print(f"\n  {status_icon} 任务 {r.task_id}")
        print(f"     摘要: {r.summary}")
        if r.decisions:
            for d in r.decisions[:3]:
                print(f"     · {d}")

def show_qa_reports(reports) -> None:
    for r in reports:
        verdict_icon = "✅" if r.verdict == "passed" else "❌"
        print(f"  {verdict_icon} QA [{r.task_id}]: {r.summary}")

def show_governance(gov) -> None:
    print(f"  状态: {gov.status}")
    if hasattr(gov, 'decision_log') and gov.decision_log:
        print(f"  决策日志条数: {len(gov.decision_log)}")


# ── 主演示流程 ────────────────────────────────────────────────────────────────
def run_demo(requirement: str) -> None:
    banner(f"CodeMesh × Claude Demo")
    print(f"\n  需求: 「{requirement}」")
    print(f"  模型: {MODEL}")
    print(f"  API:  {API_BASE}")

    # 1. 先验证 API 连通性
    section("Step 0 · 验证 Claude API 连通性")
    try:
        ping = call_claude(
            "你是 CodeMesh 系统的 AI 助手",
            f"我正在用 CodeMesh 构建一个系统：「{requirement}」，请用一句话概括这个需求的核心价值。",
            max_tokens=100,
        )
        print(f"  ✅ API 连接成功")
        print(f"  Claude 的理解: {ping}")
    except Exception as e:
        print(f"  ❌ API 连接失败: {e}")
        print("  将使用 Stub 模式继续演示...")

    # 2. 构建 Runtime — 使用 CommandCodexExecutor + codex_bridge.py
    section("Step 1 · 初始化 CodeMesh Runtime（接入真实 Codex CLI）")
    TARGET_PROJECT.mkdir(parents=True, exist_ok=True)

    # uv run python codex_bridge.py — 在子进程里调用 Claude 生成真实代码
    bridge_executor = CommandCodexExecutor(
        command=("uv", "run", "python", BRIDGE_SCRIPT)
    )
    runtime = build_runtime(
        project_root=TARGET_PROJECT,
        executor=bridge_executor,
    )
    print(f"  ✅ Runtime 就绪")
    print(f"  执行器: CommandCodexExecutor → codex_bridge.py → Claude ({MODEL})")
    print(f"  目标目录: {TARGET_PROJECT}")

    # 3. Decision 环
    section("Step 2 · Decision 环（Strategist → Scout → Explorer → Critic → Decider）")
    bundle = runtime.decision_service.build_bundle(requirement)
    print("\n  [Mission Brief]")
    show_mission_brief(bundle.mission_brief)
    print(f"\n  [Viewpoint Cards] — 收到 {len(bundle.cards)} 张视角卡")
    for card in bundle.cards:
        print(f"    • {card.role.value}: {card.summary}")
    print("\n  [Option Memo]")
    show_option_memo(bundle.option_memo)

    # 4. Claude 增强决策（用 LLM 对 option_memo 做深度分析）
    section("Step 3 · Claude 增强分析（对决策结果做 LLM 深度点评）")
    try:
        analysis = call_claude(
            "你是一个资深软件架构师，擅长评估 AI 编码系统的决策质量。",
            f"""
CodeMesh 系统对需求「{requirement}」做出了以下决策：

推荐方案: {bundle.option_memo.recommended_option}
模块列表: {', '.join(bundle.option_memo.modules)}
理由: {bundle.option_memo.rationale[:200]}
识别风险: {', '.join(bundle.option_memo.risks)}

请给出：
1. 这个决策的优点（1-2句）
2. 可能遗漏的考量（1-2句）
3. 建议补充的第一个任务（1句）

格式：优点: / 遗漏: / 建议:
""",
            max_tokens=400,
        )
        for line in analysis.strip().splitlines():
            if line.strip():
                print(f"  {line.strip()}")
    except Exception as e:
        print(f"  (Claude 分析跳过: {e})")

    # 5. 创建 Mission（停在 Gate A）
    section("Step 4 · 创建 Mission → 停在 Gate A")
    record = runtime.mission_control_service.create_mission(requirement)
    mission_id = record.mission_snapshot.mission_id
    print(f"  ✅ Mission 创建成功")
    print(f"  Mission ID: {mission_id}")
    print(f"  当前阶段:   {record.mission_snapshot.phase}")
    print(f"  当前状态:   {record.mission_snapshot.status}")

    # 展示 Gate A 状态
    print(f"\n  [Gate A 状态]")
    print(f"  当前阶段: {record.mission_snapshot.phase} — 等待人类审批")

    # 6. Gate A 审批
    section("Step 5 · Gate A — 自动审批（APPROVE）→ Claude bridge 实际写文件")
    print("  ⏳ 审批后 bridge 子进程将被调用，Claude 正在生成真实代码...")
    record = runtime.mission_control_service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    print(f"  ✅ Gate A 已审批")
    print(f"  当前阶段: {record.mission_snapshot.phase}")

    # 列出 bridge 写入的文件
    written = sorted(TARGET_PROJECT.rglob("*"))
    written_files = [f for f in written if f.is_file()]
    if written_files:
        print(f"\n  📁 Bridge 已写入 {len(written_files)} 个文件到 {TARGET_PROJECT.name}/:")
        for wf in written_files[:12]:
            size = wf.stat().st_size
            print(f"     {wf.relative_to(TARGET_PROJECT)}  ({size} bytes)")
    else:
        print(f"  ⚠️  {TARGET_PROJECT} 下暂无文件（bridge 可能遇到问题）")

    # 7. 等待执行（此时 Workflow 在后台跑）
    section("Step 6 · 执行环（Planning → Claude Executor → QA）")
    print("  正在执行工作流（Claude 正在处理各个任务）...")

    snapshot = record.mission_snapshot
    artifacts = runtime.artifact_store

    all_artifact_ids = snapshot.artifact_ids
    print(f"\n  已生成工件: {len(all_artifact_ids)} 个")

    # 用 artifact_id 前缀区分类型
    type_counts: dict[str, int] = {}
    task_tree_env = contract_envs, exec_envs, qa_envs = [], [], []
    task_tree_env = []
    contract_envs: list = []
    exec_envs: list = []
    qa_envs: list = []

    for aid in all_artifact_ids:
        try:
            rec = artifacts.get(aid)
            env = rec.artifact          # ArtifactEnvelope
            prefix = env.artifact_id.split(":")[0] if ":" in env.artifact_id else env.artifact_id
            type_counts[prefix] = type_counts.get(prefix, 0) + 1
            if "task_tree" in prefix:
                task_tree_env.append(env)
            elif "task_contract" in prefix or "task_co" in prefix:
                contract_envs.append(env)
            elif "execution" in prefix:
                exec_envs.append(env)
            elif "qa_repo" in prefix:
                qa_envs.append(env)
        except Exception:
            pass

    # 打印各类型概要
    if task_tree_env:
        env = task_tree_env[0]
        tree = env.content
        if hasattr(tree, "nodes"):
            print(f"\n  [任务树] — 共 {len(tree.nodes)} 个节点")
            show_task_tree(tree)

    if contract_envs:
        print(f"\n  [任务合同] — 共 {len(contract_envs)} 份")
        contracts = [e.content for e in contract_envs]
        show_contracts(contracts[:3])

    if exec_envs:
        print(f"\n  [执行报告] — 共 {len(exec_envs)} 份")
        show_execution_reports([e.content for e in exec_envs])

    if qa_envs:
        print(f"\n  [QA 报告] — 共 {len(qa_envs)} 份")
        show_qa_reports([e.content for e in qa_envs])

    # 8. Gate B 审批
    current_phase = record.mission_snapshot.phase
    if current_phase in ("gate_b_pending",):
        section("Step 7 · Gate B — 自动审批（APPROVE）")
        record = runtime.mission_control_service.decide_gate(
            mission_id,
            GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        )
        print(f"  ✅ Gate B 已审批")
        print(f"  当前阶段: {record.mission_snapshot.phase}")

    # 9. 最终状态
    section("Step 8 · Mission 最终状态")
    final = record.mission_snapshot
    print(f"  Mission ID: {final.mission_id}")
    print(f"  最终阶段:   {final.phase}")
    print(f"  最终状态:   {final.status}")

    # 工件总览
    print(f"\n  [已生成工件总览] — 共 {len(final.artifact_ids)} 个")
    for aid in final.artifact_ids:
        try:
            art = artifacts.get(aid)
            env = art.artifact
            print(f"    ✅ {env.artifact_id[:50]}")
        except Exception:
            print(f"    ? {aid[:40]}...")

    # 10. Claude 最终点评
    section("Step 9 · Claude 对本次任务的最终总结")
    try:
        summary = call_claude(
            "你是一个 AI 编码系统的质量审查员。",
            f"""
CodeMesh 刚完成了一个编码任务的完整流水线：
- 需求: 「{requirement}」
- 推荐方案: {bundle.option_memo.recommended_option}
- 模块: {', '.join(bundle.option_memo.modules)}
- 最终阶段: {final.phase}
- 最终状态: {final.status}

请用3句话总结这次任务的执行质量，以及对后续开发的建议。
""",
            max_tokens=300,
        )
        print(f"\n  {summary}")
    except Exception as e:
        print(f"  (Claude 总结跳过: {e})")

    # 11. 导出所有工件到本地 JSON
    section("Step 10 · 导出工件到本地文件")
    output_dir = Path("codemesh_output") / mission_id
    output_dir.mkdir(parents=True, exist_ok=True)

    import json as _json

    all_dump = artifacts.dump()
    for artifact_id, record in all_dump.items():
        env = record.get("artifact", {})
        content = env.get("content")
        artifact_type = env.get("artifact_type", "unknown")

        # 用 artifact_id 作为文件名（替换不合法字符）
        safe_name = artifact_id.replace(":", "__").replace("/", "_")[:80]
        out_file = output_dir / f"{safe_name}.json"

        try:
            with open(out_file, "w", encoding="utf-8") as f:
                _json.dump(
                    {
                        "artifact_id": artifact_id,
                        "artifact_type": str(artifact_type),
                        "produced_by": env.get("produced_by"),
                        "created_at": str(env.get("created_at", "")),
                        "content": (
                            content.model_dump(mode="python")
                            if hasattr(content, "model_dump")
                            else str(content)
                        ),
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                )
            print(f"  💾 {out_file.name}")
        except Exception as e:
            print(f"  ⚠️  {safe_name}: {e}")

    print(f"\n  📁 全部工件保存在: {output_dir.resolve()}")

    banner("✅ Demo 完成")
    print(f"\n  📂 查看生成工件: {output_dir.resolve()}")
    print(f"  使用 'codemesh mission list --project-root .' 查看所有 Mission\n")


# ── 入口 ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    requirement = sys.argv[1] if len(sys.argv) > 1 else "做一个用户认证服务，包含注册、登录和 JWT 验证"
    run_demo(requirement)


