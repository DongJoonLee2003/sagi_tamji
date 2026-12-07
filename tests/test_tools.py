import asyncio
import json
from types import SimpleNamespace

import httpx
from mcp.client import Client

import server as app


def test_search_tools_use_service_and_validate_arguments(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "test-key")
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "test-key")
    outbound = []

    def respond(request):
        if request.url.host == "api.x.ai":
            query = json.loads(request.content)["input"]
            outbound.append(query)
            return httpx.Response(200, json={"status": "completed", "output": []})
        assert request.url.host == "api.search.brave.com"
        outbound.append(request.url.params["q"])
        return httpx.Response(
            200,
            json={
                "type": "search",
                "web": {
                    "results": [
                        {"url": "https://www.fss.or.kr/example", "title": "경보"}
                    ]
                },
            },
        )

    def mock_client():
        return httpx.AsyncClient(transport=httpx.MockTransport(respond))

    monkeypatch.setattr(app, "httpx", SimpleNamespace(AsyncClient=mock_client))

    async def verify():
        async with Client(app.server) as client:
            entity = await client.call_tool(
                "search_entity_reports",
                {
                    "entity_name": "public_shop",
                    "entity_type": "social_account",
                    "platforms": ["x"],
                },
            )
            assert not entity.is_error
            assert entity.structured_content["status"] == "success"
            assert entity.structured_content["result_count"] == 0
            assert outbound == ["@public_shop 사기 피해 제보"]

            official = await client.call_tool(
                "search_official_warnings", {"query": "투자", "platforms": ["official"]}
            )
            assert not official.is_error
            response = official.structured_content
            assert response["status"] == "success"
            assert response["result_count"] == 1
            assert response["results"][0]["url"] == "https://www.fss.or.kr/example"

            similar = await client.call_tool(
                "search_similar_cases",
                {
                    "query": "팀미션",
                    "requested_action": "추가 입금",
                    "keywords": ["출금 제한"],
                    "platforms": ["x"],
                    "max_results_per_platform": 2,
                },
            )
            assert not similar.is_error
            assert outbound[-1] == "팀미션 출금 제한 추가 입금 피해 사례"

            for name, arguments in (
                (
                    "search_similar_cases",
                    {"query": "팀미션", "max_results_per_platform": 21},
                ),
                ("search_official_warnings", {"query": "투자", "platforms": ["x"]}),
                (
                    "search_entity_reports",
                    {"entity_name": "업체", "entity_type": "person"},
                ),
                (
                    "search_entity_reports",
                    {
                        "entity_name": "https://example.com/name",
                        "entity_type": "social_account",
                    },
                ),
            ):
                invalid = await client.call_tool(name, arguments)
                assert invalid.is_error
            assert len(outbound) == 3

    asyncio.run(asyncio.wait_for(verify(), timeout=10))
