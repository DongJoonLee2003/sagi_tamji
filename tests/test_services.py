import asyncio
import json

import httpx
import pytest

from schemas import SearchPlan, SearchResult
from services.result_processor import process_results
from services.search_service import search


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    for name in (
        "NAVER_CLIENT_ID",
        "NAVER_CLIENT_SECRET",
        "XAI_API_KEY",
        "BRAVE_SEARCH_API_KEY",
    ):
        monkeypatch.setenv(name, "test-key")


def _target(request):
    if request.url.host == "naverapihub.apigw.ntruss.com":
        return request.url.path.rsplit("/", 1)[1]
    if request.url.host == "api.x.ai":
        return "x"
    query = request.url.params["q"]
    if "site:instagram.com" in query:
        return "instagram"
    if "site:facebook.com" in query:
        return "facebook"
    return "official"


def _empty_response(target):
    if target in ("news", "blog", "cafearticle"):
        return httpx.Response(200, json={"items": []})
    if target == "x":
        return httpx.Response(200, json={"status": "completed", "output": []})
    return httpx.Response(200, json={"type": "search"})


def _run(plan, handler):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await search(client, plan)

    return asyncio.run(asyncio.wait_for(run(), timeout=5))


@pytest.mark.parametrize(
    ("purpose", "expected", "suffix"),
    [
        (
            "similar_cases",
            {"news", "blog", "cafearticle", "x", "instagram", "facebook", "official"},
            "피해 사례",
        ),
        (
            "entity_reports",
            {"blog", "cafearticle", "x", "instagram", "facebook"},
            "사기 피해 제보",
        ),
        ("official_warnings", {"news", "official"}, "소비자 경보 주의"),
    ],
)
def test_search_routing_parallelism_and_query_privacy(purpose, expected, suffix):
    started = set()
    ready = asyncio.Event()

    async def respond(request):
        target = _target(request)
        query = (
            json.loads(request.content)["input"]
            if target == "x"
            else request.url.params.get("query", request.url.params.get("q"))
        )
        assert "팀미션" in query
        assert "추가 입금" in query
        assert suffix in query
        assert "010" not in query
        assert "secret@example.com" not in query
        assert "private.example" not in query
        if purpose == "official_warnings" and target == "news":
            assert "보도" in query
        started.add(target)
        if started == expected:
            ready.set()
        await ready.wait()
        return _empty_response(target)

    result = _run(
        SearchPlan(
            purpose=purpose,
            subject="팀미션 010-1234-5678",
            requested_action="추가 입금",
            keywords=["secret@example.com", "https://private.example/chat"],
        ),
        respond,
    )
    assert started == expected
    assert result.status == "success"
    assert result.result_count == 0
    assert result.errors == []
    assert result.query == f"팀미션 추가 입금 {suffix}"


def test_failed_naver_source_does_not_hide_completed_empty_search():
    def respond(request):
        if _target(request) == "news":
            return httpx.Response(429)
        return _empty_response(_target(request))

    partial = _run(
        SearchPlan(purpose="official_warnings", subject="투자 사기"),
        respond,
    )
    assert partial.status == "partial_success"
    assert partial.searched_platforms == ["official"]
    assert partial.result_count == 0
    assert [(error.platform, error.source, error.code) for error in partial.errors] == [
        ("naver", "news", "rate_limit")
    ]

    failed = _run(
        SearchPlan(
            purpose="official_warnings", subject="투자 사기", platforms=["naver"]
        ),
        respond,
    )
    assert failed.status == "failure"
    assert failed.searched_platforms == []
    assert failed.errors[0].source == "news"


def test_invalid_scope_and_private_only_input_do_not_trigger_a_request():
    for plan in (
        SearchPlan(purpose="official_warnings", subject="투자", platforms=["x"]),
        SearchPlan(purpose="entity_reports", subject="010-1234-5678"),
    ):
        with pytest.raises(ValueError):
            _run(plan, lambda _: pytest.fail("unexpected provider call"))


def _result(platform, url, title):
    return SearchResult(
        platform=platform,
        url=url,
        title=title,
        content_type="snippet",
        retrieval_method="search_api",
    )


def test_first_source_wins_and_original_url_is_preserved():
    first = _result(
        "naver", "https://www.fss.or.kr/warn?id=1&utm_source=news#section", "첫 결과"
    )
    duplicate = _result("official", "https://www.fss.or.kr/warn?id=1", "두 번째 결과")
    different = _result("official", "https://www.fss.or.kr/warn?id=2", "별도 경고")

    results = process_results([[first], [duplicate, different]], 2)

    assert results == [first, different]
    assert (
        str(results[0].url) == "https://www.fss.or.kr/warn?id=1&utm_source=news#section"
    )


def test_naver_sources_share_one_platform_cap():
    batches = [
        [
            _result("naver", "https://example.com/news/1", "뉴스1"),
            _result("naver", "https://example.com/news/2", "뉴스2"),
        ],
        [_result("naver", "https://example.com/blog/1", "블로그1")],
    ]
    assert [result.title for result in process_results(batches, 2)] == [
        "뉴스1",
        "블로그1",
    ]
