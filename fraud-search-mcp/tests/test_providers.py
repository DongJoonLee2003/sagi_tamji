import asyncio
import json

import httpx
import pytest
from pydantic import ValidationError

from providers import naver, web_search, xai
from providers._http import ProviderError
from schemas import SearchRequest


@pytest.fixture(autouse=True)
def api_credentials(monkeypatch):
    for name in (
        "NAVER_CLIENT_ID",
        "NAVER_CLIENT_SECRET",
        "XAI_API_KEY",
        "BRAVE_SEARCH_API_KEY",
    ):
        monkeypatch.setenv(name, "test-key")
    monkeypatch.delenv("XAI_MODEL", raising=False)


def run_search(search, handler, *args, **kwargs):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await search(
                client,
                SearchRequest(query="팀미션 피해", max_results=2),
                *args,
                **kwargs,
            )

    return asyncio.run(run())


def test_naver_blog_request_and_normalization():
    def respond(request):
        assert str(request.url.copy_with(query=None)) == (
            "https://naverapihub.apigw.ntruss.com/search/v1/blog"
        )
        assert request.url.params["query"] == "팀미션 피해"
        assert request.url.params["display"] == "2"
        assert request.url.params["sort"] == "sim"
        assert request.headers["X-NCP-APIGW-API-KEY-ID"] == "test-key"
        assert request.headers["X-NCP-APIGW-API-KEY"] == "test-key"
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "title": "<b>팀미션</b> 사례",
                        "description": "검색 스니펫",
                        "link": "https://blog.naver.com/example/123",
                        "postdate": "20261112",
                    }
                ]
            },
        )

    (result,) = run_search(naver.search, respond)
    assert result.platform == "naver"
    assert result.title == "<b>팀미션</b> 사례"
    assert result.published_at.isoformat() == "2026-11-12"
    assert result.content_type == "snippet"


def test_naver_news_uses_original_url_and_publication_time():
    def respond(request):
        assert request.url.path == "/search/v1/news"
        assert dict(request.url.params) == {
            "query": "팀미션 피해",
            "display": "2",
            "sort": "date",
        }
        article = {
            "title": "피해 보도",
            "description": "기사 스니펫",
            "link": "https://news.naver.com/article/123",
            "originallink": "https://example.org/article/123",
            "pubDate": "Thu, 11 Jun 2026 18:34:00 +0900",
        }
        return httpx.Response(
            200,
            json={
                "items": [
                    article,
                    {**article, "originallink": "", "pubDate": "unknown"},
                ]
            },
        )

    original, fallback = run_search(
        naver.search, respond, search_type="news", sort="date"
    )
    assert str(original.url) == "https://example.org/article/123"
    assert original.title == "피해 보도"
    assert original.content == "기사 스니펫"
    assert original.published_at.isoformat() == "2026-06-11T18:34:00+09:00"
    assert str(fallback.url) == "https://news.naver.com/article/123"
    assert fallback.published_at is None


def test_naver_cafearticle_keeps_post_url_without_inventing_date():
    def respond(request):
        assert request.url.path == "/search/v1/cafearticle"
        assert request.url.params["sort"] == "sim"
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "title": "피해 제보",
                        "description": "카페글 스니펫",
                        "link": "https://cafe.naver.com/example/123",
                        "cafeurl": "https://cafe.naver.com/example",
                    }
                ]
            },
        )

    (result,) = run_search(naver.search, respond, search_type="cafearticle")
    assert str(result.url) == "https://cafe.naver.com/example/123"
    assert result.content == "카페글 스니펫"
    assert result.published_at is None


@pytest.mark.parametrize(
    ("platform", "valid_host"),
    [
        ("instagram", "www.instagram.com"),
        ("facebook", "m.facebook.com"),
        ("official", "www.fss.or.kr"),
    ],
)
def test_brave_domain_scope(platform, valid_host):
    def respond(request):
        assert request.url.host == "api.search.brave.com"
        assert request.headers["X-Subscription-Token"] == "test-key"
        assert f"site:{valid_host.split('.', 1)[1]}" in request.url.params["q"]
        assert request.url.params["count"] == "2"
        return httpx.Response(
            200,
            json={
                "type": "search",
                "web": {
                    "results": [
                        {
                            "url": f"https://{valid_host}.example.org/post",
                            "title": "outside domain",
                        },
                        {
                            "url": f"https://{valid_host}/post",
                            "description": "출처 스니펫",
                        },
                    ]
                },
            },
        )

    (result,) = run_search(web_search.search, respond, platform)
    assert result.platform == platform
    assert result.url.host == valid_host
    assert result.content == "출처 스니펫"


def test_grok_x_search_uses_only_post_citations(monkeypatch):
    monkeypatch.setenv("XAI_MODEL", "configured-grok-model")

    def respond(request):
        assert str(request.url) == "https://api.x.ai/v1/responses"
        assert request.headers["Authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["model"] == "configured-grok-model"
        assert body["input"] == "팀미션 피해"
        assert body["tools"] == [{"type": "x_search"}]
        assert body["store"] is False
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [
                    {"type": "custom_tool_call", "name": "x_keyword_search"},
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "생성된 요약과 https://x.com/example/status/999",
                                "annotations": [
                                    {"type": "url_citation", "url": url}
                                    for url in (
                                        "https://x.com/example",
                                        "https://x.com/example/status/123",
                                        "https://twitter.com/example/status/123",
                                        "https://x.com.example.org/example/status/456",
                                    )
                                ],
                            }
                        ],
                    },
                ],
            },
        )

    (result,) = run_search(xai.search, respond)
    assert str(result.url) == "https://x.com/example/status/123"
    assert result.content_type == "citation"
    assert result.content is None


def test_empty_results_and_incomplete_grok_response():
    assert (
        run_search(naver.search, lambda _: httpx.Response(200, json={"items": []}))
        == []
    )
    assert (
        run_search(
            web_search.search,
            lambda _: httpx.Response(200, json={"type": "search"}),
            "instagram",
        )
        == []
    )
    with pytest.raises(ProviderError, match="x: upstream_error"):
        run_search(
            xai.search,
            lambda _: httpx.Response(200, json={"status": "incomplete", "output": []}),
        )


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "authentication"),
        (403, "authentication"),
        (429, "rate_limit"),
        (500, "upstream_error"),
        (200, "invalid_response"),
    ],
)
def test_provider_error_excludes_upstream_body(status, code):
    with pytest.raises(ProviderError, match=f"naver: {code}") as exc:
        run_search(
            naver.search,
            lambda _: httpx.Response(status, text="private query or token"),
        )
    assert exc.value.error.code == code
    assert exc.value.error.http_status == (None if status == 200 else status)
    assert "private" not in str(exc.value)


@pytest.mark.parametrize(
    ("exception", "code"),
    [
        (httpx.ReadTimeout, "timeout"),
        (httpx.ConnectError, "network"),
    ],
)
def test_transport_errors(exception, code):
    def fail(request):
        raise exception("private query or token", request=request)

    with pytest.raises(ProviderError, match=f"naver: {code}") as exc:
        run_search(naver.search, fail)
    assert "private" not in str(exc.value)


def test_missing_key_prevents_http_call(monkeypatch):
    monkeypatch.delenv("XAI_API_KEY")
    with pytest.raises(ProviderError, match="x: missing_credentials"):
        run_search(xai.search, lambda _: pytest.fail("unexpected request"))


@pytest.mark.parametrize(
    "data", [{"query": "  "}, {"query": "검색", "max_results": 21}]
)
def test_request_bounds(data):
    with pytest.raises(ValidationError):
        SearchRequest(**data)
