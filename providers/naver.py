from datetime import date, datetime
from email.utils import parsedate_to_datetime
from typing import Literal

import httpx
from pydantic import AnyHttpUrl, BaseModel, Field

from config import NAVER_SEARCH_BASE_URL, SEARCH_TIMEOUT_SECONDS
from providers._http import credential, request_json
from schemas import SearchRequest, SearchResult

SearchType = Literal["blog", "news", "cafearticle"]
SortOrder = Literal["sim", "date"]

_SEARCH_ENDPOINTS: dict[SearchType, str] = {
    "blog": f"{NAVER_SEARCH_BASE_URL}/blog",
    "news": f"{NAVER_SEARCH_BASE_URL}/news",
    "cafearticle": f"{NAVER_SEARCH_BASE_URL}/cafearticle",
}


class _SearchItem(BaseModel):
    link: AnyHttpUrl
    original_link: AnyHttpUrl | Literal[""] | None = Field(
        default=None, alias="originallink"
    )
    title: str | None = None
    description: str | None = None
    postdate: str | None = None
    pub_date: str | None = Field(default=None, alias="pubDate")


class _SearchResponse(BaseModel):
    items: list[_SearchItem]


def _published_at(item: _SearchItem, search_type: SearchType) -> date | datetime | None:
    try:
        if search_type == "news" and item.pub_date:
            return parsedate_to_datetime(item.pub_date)
        if search_type == "blog" and item.postdate:
            return date.fromisoformat(item.postdate)
    except ValueError:
        return None
    return None


async def search(
    client: httpx.AsyncClient,
    request: SearchRequest,
    *,
    search_type: SearchType = "blog",
    sort: SortOrder = "sim",
) -> list[SearchResult]:
    response = await request_json(
        client,
        "GET",
        _SEARCH_ENDPOINTS[search_type],
        platform="naver",
        response_model=_SearchResponse,
        headers={
            "X-NCP-APIGW-API-KEY-ID": credential("naver", "NAVER_CLIENT_ID"),
            "X-NCP-APIGW-API-KEY": credential("naver", "NAVER_CLIENT_SECRET"),
        },
        params={"query": request.query, "display": request.max_results, "sort": sort},
        timeout=SEARCH_TIMEOUT_SECONDS,
    )
    return [
        SearchResult(
            platform="naver",
            title=item.title,
            content=item.description,
            url=item.original_link or item.link,
            published_at=_published_at(item, search_type),
            content_type="snippet",
            retrieval_method="search_api",
        )
        for item in response.items[: request.max_results]
    ]
