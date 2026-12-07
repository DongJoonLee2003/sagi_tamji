from typing import Literal

import httpx
from pydantic import AnyHttpUrl, BaseModel

from config import BRAVE_WEB_SEARCH_URL, SEARCH_TIMEOUT_SECONDS
from providers._http import credential, request_json
from schemas import SearchRequest, SearchResult

WebPlatform = Literal["instagram", "facebook", "official"]

_DOMAINS: dict[WebPlatform, tuple[str, ...]] = {
    "instagram": ("instagram.com",),
    "facebook": ("facebook.com",),
    "official": ("police.go.kr", "fss.or.kr", "kisa.or.kr"),
}


class _WebItem(BaseModel):
    url: AnyHttpUrl
    title: str | None = None
    description: str | None = None


class _WebResults(BaseModel):
    results: list[_WebItem]


class _WebResponse(BaseModel):
    type: Literal["search"]
    web: _WebResults | None = None


async def search(
    client: httpx.AsyncClient, request: SearchRequest, platform: WebPlatform
) -> list[SearchResult]:
    domains = _DOMAINS[platform]
    scope = " OR ".join(f"site:{domain}" for domain in domains)
    if len(domains) > 1:
        scope = f"({scope})"
    response = await request_json(
        client,
        "GET",
        BRAVE_WEB_SEARCH_URL,
        platform=platform,
        response_model=_WebResponse,
        headers={"X-Subscription-Token": credential(platform, "BRAVE_SEARCH_API_KEY")},
        params={
            "q": f"{scope} {request.query}",
            "count": request.max_results,
            "result_filter": "web",
            "text_decorations": "false",
        },
        timeout=SEARCH_TIMEOUT_SECONDS,
    )
    items = response.web.results if response.web else []
    results = []
    for item in items:
        host = (item.url.host or "").lower().rstrip(".")
        if any(host == domain or host.endswith(f".{domain}") for domain in domains):
            results.append(
                SearchResult(
                    platform=platform,
                    title=item.title,
                    content=item.description,
                    url=item.url,
                    content_type="snippet",
                    retrieval_method="search_api",
                )
            )
    return results[: request.max_results]
