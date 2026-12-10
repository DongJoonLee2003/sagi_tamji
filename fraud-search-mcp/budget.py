"""Shared by standalone Docker/Render builds. Keep deployment copies identical."""

import json


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def fits(data):
    # Include the escaped text copy, structured copy and room for JSON-RPC.
    envelope = {
        "content": [{"type": "text", "text": compact(data)}],
        "structuredContent": data,
        "isError": False,
    }
    return len(compact(envelope).encode("utf-16-le")) // 2 <= 4500


def prefix(total, build):
    """Largest fitting prefix. Only slice source records or plain text."""
    low, high = 0, total
    best = None
    while low <= high:
        n = (low + high) // 2
        candidate = build(n)
        if fits(candidate):
            best = candidate
            low = n + 1
        else:
            high = n - 1
    if best is None:
        raise ValueError("고정 응답이 너무 큽니다. 조회 범위를 줄여 주세요.")
    return best


def metadata(total, count, reduced=False):
    return dict(
        total_count=total, returned_count=count, truncated=reduced or count < total
    )


def bounded(tool, transform):
    from functools import wraps

    from mcp.types import CallToolResult, TextContent

    @wraps(tool)
    async def invoke(*args, **kwargs):
        result = await tool(*args, **kwargs)
        data = transform(result.model_dump(mode="json"), kwargs.get("offset", 0))
        return CallToolResult(
            content=[TextContent(type="text", text=compact(data))],
            structured_content=data,
        )

    return invoke
