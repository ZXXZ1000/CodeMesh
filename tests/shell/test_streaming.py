from __future__ import annotations

import asyncio

from codemesh.shell import stream_role_output


async def _chunk_stream(*chunks: str):
    for chunk in chunks:
        yield chunk


def test_stream_role_output_emits_marker_and_normalized_lines() -> None:
    emitted: list[str] = []

    rendered = asyncio.run(
        stream_role_output(
            _chunk_stream("第一行\n第二", "行\n第三行"),
            role="product_strategist",
            emit=emitted.append,
        )
    )

    assert emitted == ["🧠 Product Strategist", "第一行", "第二行", "第三行"]
    assert rendered.splitlines() == emitted


def test_stream_role_output_falls_back_for_unknown_role() -> None:
    rendered = asyncio.run(
        stream_role_output(
            _chunk_stream("payload"),
            role="qa_guard",
        )
    )

    assert rendered.splitlines()[0] == "• Qa Guard"
    assert rendered.splitlines()[1] == "payload"
