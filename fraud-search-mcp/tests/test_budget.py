import asyncio
import json
from mcp.client import Client
from server import server
from services import search_service
from schemas import SearchResult


def test_search_budget(monkeypatch):
    async def fake(client, target, request):
        return [
            SearchResult(
                platform=target.platform,
                title="팀미션" if i == 95 else "기타",
                url=f"https://example.org/{i}?a=1&b=2",
                published_at="2026-12-01",
                content='한글"\\🙂\n' * 300,
                content_type="snippet",
                retrieval_method="search_api",
            )
            for i in range(100)
        ]

    monkeypatch.setattr(search_service, "_search_target", fake)

    async def run():
        async with Client(server) as client:
            for tool in (await client.list_tools()).tools:
                field = tool.input_schema["required"][0]
                r = await client.call_tool(
                    tool.name, {field: "팀미션", "max_results_per_platform": 20}
                )
                assert not r.is_error, r.content
                data = r.structured_content
                assert json.loads(r.content[0].text) == data
                assert data["truncated"] and data["results"][0]["title"] == "팀미션"
                assert data["total_count"] == 100 and data["returned_count"] == len(
                    data["results"]
                )
                size = len(r.model_dump_json(by_alias=True, exclude_none=True))
                print(tool.name, len(r.content[0].text), size)
                assert size <= 5000

    asyncio.run(run())
