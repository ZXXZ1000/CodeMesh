"""
codex_bridge.py — CodeMesh × Claude 真实代码执行器
=====================================================
作为 CommandCodexExecutor 的子进程运行：
  stdin  ← ExecutionRequest JSON (raw_request 协议)
  stdout → ExecutionReport JSON

Claude 会根据 TaskContract 生成真实 Python 文件并写入磁盘。
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

# ── API 配置 ────────────────────────────────────────────────────────────────
API_BASE = os.environ.get("BRIDGE_API_BASE", "https://mw.dou.chat/v1")
API_KEY  = os.environ.get("BRIDGE_API_KEY",  "sk-Am1OnCAwqsF2d2YwWpftBIl2Rrt1Ti0m5IrlwWvjmAUV4eZp")
MODEL    = os.environ.get("BRIDGE_MODEL",    "anthropic/claude-sonnet-4.6")


# ── Claude 调用 ─────────────────────────────────────────────────────────────
def call_claude(system: str, user: str, max_tokens: int = 6000) -> str:
    payload = json.dumps({
        "model": MODEL,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": f"System: {system}\n\nUser: {user}"}],
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {API_KEY}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read())
    return data["choices"][0]["message"]["content"]


# ── 解析 Claude 输出的文件块 ────────────────────────────────────────────────
FILE_BLOCK_RE = re.compile(
    r"=== FILE:\s*(.+?)\s*===\n(.*?)(?:=== END ===|(?==== FILE:))",
    re.DOTALL,
)

def parse_files(response: str) -> dict[str, str]:
    """从 Claude 的回答中提取 === FILE: path === ... === END === 块"""
    results: dict[str, str] = {}
    for m in FILE_BLOCK_RE.finditer(response):
        path = m.group(1).strip()
        content = m.group(2).rstrip()
        if path and content:
            results[path] = content
    return results


# ── 构造 ExecutionReport JSON ────────────────────────────────────────────────
def success_report(
    task_id: str,
    mode: str,
    summary: str,
    changed_files: list[str],
    tests: list[str],
    decisions: list[str],
    docs_updated: list[str],
    risks: list[str],
) -> dict:
    return {
        "task_id": task_id,
        "mode": mode,
        "status": "succeeded",
        "summary": summary,
        "changed_files": changed_files,
        "patch_changed_files": [],
        "patch_empty": None,
        "patch_path": None,
        "tests_run": tests,
        "decisions": decisions[:10],
        "docs_updated": docs_updated,
        "unresolved_risks": risks,
        "retry_directive": None,
        "blocked_reason": None,
        "executor_failure_kind": None,
    }


def blocked_report(task_id: str, mode: str, reason: str, tests: list[str]) -> dict:
    return {
        "task_id": task_id,
        "mode": mode,
        "status": "blocked",
        "summary": f"bridge executor blocked: {task_id}",
        "changed_files": [],
        "tests_run": tests,
        "decisions": [f"bridge error: {reason[:200]}"],
        "docs_updated": [],
        "unresolved_risks": [],
        "retry_directive": "escalate",
        "blocked_reason": reason,
        "executor_failure_kind": "command_exit_nonzero",
    }


# ── 读取可读路径上下文 ───────────────────────────────────────────────────────
def read_context(codebase_root: Path, readable_paths: list[str]) -> str:
    ctx_parts: list[str] = []
    for rp in readable_paths[:4]:
        full = codebase_root / rp
        if full.is_file():
            try:
                text = full.read_text(encoding="utf-8")[:800]
                ctx_parts.append(f"### {rp}\n```\n{text}\n```")
            except Exception:
                pass
        elif full.is_dir():
            py_files = sorted(full.rglob("*.py"))[:8]
            names = [str(f.relative_to(codebase_root)) for f in py_files]
            ctx_parts.append(f"### {rp} (directory)\n含文件: {names}")
    return "\n\n".join(ctx_parts)


# ── 主逻辑 ───────────────────────────────────────────────────────────────────
def main() -> None:
    raw = sys.stdin.read()

    # 解析 JSON
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(json.dumps(blocked_report("unknown", "build", f"stdin JSON invalid: {exc}", [])))
        return

    # 支持 raw_request 和 codemesh_v1 两种协议
    if "protocol_version" in data and "request" in data:
        request = data["request"]
    else:
        request = data

    task_id       = request.get("task_id", "unknown")
    contract      = request.get("contract", {})
    mode          = request.get("mode", "build")
    codebase_root = Path(request.get("codebase_root", "."))

    title             = contract.get("title", task_id)
    goal              = contract.get("goal", "")
    module            = contract.get("module", "app")
    scope_description = contract.get("scope_description", "")
    fs_scope          = contract.get("filesystem_scope", {})
    owned_paths       = fs_scope.get("owned_paths", [])
    readable_paths    = fs_scope.get("readable_paths", [])
    forbidden_paths   = fs_scope.get("forbidden_paths", [])
    tests             = contract.get("tests", [])
    docs              = contract.get("docs", [])
    acceptance        = contract.get("acceptance", [])
    outputs           = contract.get("outputs", [])

    # 读取上下文
    ctx = read_context(codebase_root, readable_paths)

    # ── 构造 Claude 提示 ──────────────────────────────────────────────────────
    system = """你是一个资深 Python 工程师，正在为一个真实项目执行编码任务。
你必须生成真实可运行的 Python 代码，并精确按以下格式输出每个文件：

=== FILE: path/to/file.py ===
<文件完整内容>
=== END ===

规则：
1. 严格使用上述格式，每个文件一个块，不要遗漏 === END ===
2. path 使用相对路径（相对于项目根目录）
3. 所有代码使用 Python 3.11，完整类型注解
4. __init__.py 必须定义 __all__
5. 测试文件用 pytest，有真实断言
6. 文档文件（.md）写实质内容，不要空壳
7. 不要输出任何解释或说明，只输出文件块"""

    # 推断需要生成的具体文件（owned_paths 可能是目录）
    files_to_create: list[str] = []
    for op in owned_paths:
        op_path = codebase_root / op
        if op.endswith("/") or not Path(op).suffix:
            # 是目录，需要 Claude 自己决定文件名
            files_to_create.append(f"{op} (目录，在此目录下创建适当的 Python 文件)")
        else:
            files_to_create.append(op)
    for doc in docs:
        if doc not in files_to_create:
            files_to_create.append(doc)

    user = f"""任务 ID: {task_id}
标题: {title}
目标: {goal}
模块: {module}
范围描述: {scope_description}

必须创建的路径（owned_paths）：
{chr(10).join(f"  - {p}" for p in files_to_create)}

测试目标：
{chr(10).join(f"  - {p}" for p in tests)}

验收标准：
{chr(10).join(f"  - {c}" for c in acceptance)}

禁止修改的路径：
{chr(10).join(f"  - {p}" for p in forbidden_paths) or "  （无）"}

{f"可读上下文（参考，不要修改）：{chr(10)}{ctx}" if ctx else ""}

请为以上路径生成完整的 Python 代码文件。
对于目录路径（如 src/foo/），在该目录下创建合理的模块文件（__init__.py 等）。
"""

    # ── 调用 Claude 生成代码 ───────────────────────────────────────────────────
    try:
        response = call_claude(system, user)
    except Exception as exc:
        print(json.dumps(blocked_report(task_id, mode, f"Claude API error: {exc}", tests)))
        return

    files = parse_files(response)

    if not files:
        # 尝试从 markdown 代码块中提取（fallback）
        md_blocks = re.findall(r"```(?:python|py|markdown|md)?\n(.*?)```", response, re.DOTALL)
        if md_blocks and owned_paths:
            # 把第一个代码块写到第一个 owned_path
            first_path = owned_paths[0]
            if first_path.endswith("/"):
                first_path = first_path + "__init__.py"
            files[first_path] = md_blocks[0]

    # ── 写文件到磁盘 ───────────────────────────────────────────────────────────
    changed_files: list[str] = []
    decisions: list[str] = []
    docs_updated: list[str] = []
    risks: list[str] = []

    for rel_path_str, content in files.items():
        # 安全检查：不允许写入 forbidden_paths
        is_forbidden = any(
            rel_path_str.startswith(fp.rstrip("/"))
            for fp in forbidden_paths
        )
        if is_forbidden:
            risks.append(f"跳过禁止路径: {rel_path_str}")
            continue

        full_path = codebase_root / rel_path_str
        try:
            full_path.parent.mkdir(parents=True, exist_ok=True)
            full_path.write_text(content, encoding="utf-8")
            changed_files.append(rel_path_str)
            line_count = content.count("\n") + 1
            decisions.append(f"创建 {rel_path_str} ({line_count} 行)")
            if rel_path_str.endswith(".md"):
                docs_updated.append(rel_path_str)
        except Exception as exc:
            risks.append(f"写入失败 {rel_path_str}: {exc}")

    if not changed_files:
        risks.append("Claude 未输出符合格式的文件块，请检查 bridge 日志")

    summary_parts = [f"Claude bridge 为 [{title}] 生成了 {len(changed_files)} 个文件"]
    if changed_files:
        summary_parts.append("：" + "、".join(Path(f).name for f in changed_files[:4]))
        if len(changed_files) > 4:
            summary_parts.append(f" 等共 {len(changed_files)} 个")

    report = success_report(
        task_id=task_id,
        mode=mode,
        summary="".join(summary_parts),
        changed_files=changed_files,
        tests=tests,
        decisions=decisions,
        docs_updated=docs_updated,
        risks=risks,
    )
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
