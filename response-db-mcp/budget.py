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


def database_output(data, offset):
    invalid = (
        "invalid_categories" if "invalid_categories" in data else "invalid_action_ids"
    )
    errors = data[invalid]
    # Keep invalid input echoes from crowding out the requested records.
    reported = []
    for value in errors:
        if len(compact([*reported, value])) > 300:
            break
        reported.append(value)
    key = next(
        k
        for k in ("actions", "service_ids_by_action", "evidence_by_action")
        if k in data
    )
    if key == "actions":
        rows = data[key]
        if invalid == "invalid_categories":
            rows = [
                {k: row[k] for k in ("action_id", "category", "action")} for row in rows
            ]
    else:
        # One link per record so a single action with many sources can span pages.
        rows = [
            (aid, item) for aid, items in data[key].items() for item in items or [None]
        ]

    def build(n):
        page = rows[offset : offset + n]
        result = {
            invalid: reported,
            **metadata(len(rows), n, len(errors) != len(reported)),
            "next_offset": offset + n if offset + n < len(rows) else None,
        }
        if key == "actions":
            result[key] = page
        else:
            agencies = key == "service_ids_by_action"
            target = "agencies" if agencies else "sources"
            links, records = {}, {}
            for aid, item in page:
                links.setdefault(aid, [])
                if item is not None:
                    links[aid].append(item)
                    ref = item if agencies else item["source_id"]
                    if ref is not None:
                        records[ref] = data[target][ref]
            result.update({key: links, target: records})
        return result

    result = prefix(max(0, len(rows) - offset), build)
    if result["next_offset"] == offset:
        raise ValueError("단일 DB 항목이 응답 한도를 초과합니다.")
    return result
