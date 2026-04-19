from __future__ import annotations

from collections.abc import AsyncIterator, Callable

ROLE_MARKERS = {
    "product_strategist": "🧠 Product Strategist",
    "jtbd_analyst": "🎯 JTBD Analyst",
    "ux_flow_designer": "🧭 UX-Flow Designer",
    "business_risk_analyst": "🔍 Business-Risk Analyst",
    "product_integrator": "🧩 Product Integrator",
    "strategist": "🧠 Product Strategist",
    "scout": "🎯 JTBD Analyst",
    "explorer": "🧭 UX-Flow Designer",
    "critic": "🔍 Business-Risk Analyst",
    "decider": "🧩 Product Integrator",
}


async def stream_role_output(
    chunks: AsyncIterator[str],
    *,
    role: str,
    emit: Callable[[str], None] | None = None,
) -> str:
    lines: list[str] = []
    buffer = ""

    def push(line: str) -> None:
        lines.append(line)
        if emit is not None:
            emit(line)

    push(_role_marker(role))
    async for chunk in chunks:
        if not chunk:
            continue
        buffer += chunk
        while True:
            newline_index = buffer.find("\n")
            if newline_index < 0:
                break
            push(buffer[:newline_index])
            buffer = buffer[newline_index + 1 :]
    if buffer:
        push(buffer)
    return "\n".join(lines)


def _role_marker(role: str) -> str:
    normalized = role.strip().lower()
    if normalized in ROLE_MARKERS:
        return ROLE_MARKERS[normalized]
    label = normalized.replace("_", " ").strip().title() or "Unknown"
    return f"• {label}"
