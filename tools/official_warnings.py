from typing import Literal

import httpx
from mcp.server.mcpserver import Context

from schemas import (
    PublicText,
    SearchKeywords,
    SearchLimit,
    SearchPlan,
    SearchResponse,
    SelectedPlatforms,
)
from services.search_service import search

WarningPlatform = Literal["official", "naver"]


async def search_official_warnings(
    ctx: Context[httpx.AsyncClient],
    query: PublicText,
    keywords: SearchKeywords | None = None,
    platforms: SelectedPlatforms[WarningPlatform] | None = None,
    max_results_per_platform: SearchLimit = 5,
) -> SearchResponse:
    """의심 수법에 관한 공식 기관 경고와 관련 뉴스 보도를 찾을 때 사용합니다.

    query에는 의심되는 수법, keywords에는 추가 공개 검색어를 넣습니다.
    platforms에서 official은 기관 도메인, naver는 뉴스 검색입니다.
    max_results_per_platform은 플랫폼별 상한입니다. 조회 상태, 출처 링크,
    검색 결과와 조회 오류를 반환하며, 기관 자료와 뉴스는 출처로 구분됩니다.
    """
    plan = SearchPlan(
        purpose="official_warnings",
        subject=query,
        keywords=keywords or [],
        platforms=platforms,
        max_results_per_platform=max_results_per_platform,
    )
    return await search(ctx.request_context.lifespan_context, plan)
