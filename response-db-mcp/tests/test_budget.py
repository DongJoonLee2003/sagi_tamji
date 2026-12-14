import asyncio
import json
import pytest
from mcp.client import Client
from server import build_server, RepositoryCache


@pytest.mark.parametrize("mode", ["legacy", "2026-07-28"])
def test_pages(tmp_path, mode):
    async def run():
        cache = RepositoryCache(summary_path=tmp_path / "test.json")
        db = await cache.get()
        async with Client(build_server(cache), mode=mode) as client:
            for tool in (await client.list_tools()).tools:
                args = (
                    {}
                    if tool.name.startswith("list")
                    else {"action_ids": list(db.actions)}
                )
                sizes = []
                count = 0
                while True:
                    r = await client.call_tool(tool.name, args)
                    assert not r.is_error, r.content
                    data = r.structured_content
                    assert json.loads(r.content[0].text) == data
                    sizes.append(
                        (
                            len(r.content[0].text),
                            len(r.model_dump_json(by_alias=True, exclude_none=True)),
                        )
                    )
                    assert sizes[-1][1] <= 5000
                    count += data["returned_count"]
                    if data["next_offset"] is None:
                        break
                    assert data["next_offset"] == count and data["returned_count"]
                    args["offset"] = count
                assert count == data["total_count"]
                print(tool.name, count, len(sizes), *map(max, zip(*sizes)))

    asyncio.run(run())
