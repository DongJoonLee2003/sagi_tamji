import httpx
from mcp.server.mcpserver import Context

from schemas import (
    Platform,
    PublicText,
    SearchKeywords,
    SearchLimit,
    SearchPlan,
    SearchResponse,
    SelectedPlatforms,
)
from services.search_service import search


async def search_similar_cases(
    ctx: Context[httpx.AsyncClient],
    query: PublicText,
    keywords: SearchKeywords | None = None,
    requested_action: PublicText | None = None,
    platforms: SelectedPlatforms[Platform] | None = None,
    max_results_per_platform: SearchLimit = 5,
) -> SearchResponse:
    """의심 수법과 비슷한 공개 피해 사례를 찾을 때 사용합니다.

    query에는 수법 요약, requested_action에는 요구받은 행동, keywords에는
    공개 검색에 필요한 핵심어를 넣습니다. platforms로 검색 범위를 좁힐 수
    있고 max_results_per_platform은 플랫폼별 결과 상한입니다.
    검색 상태, 출처 링크, 검색 결과와 조회 오류를 반환합니다.
    """
    plan = SearchPlan(
        purpose="similar_cases",
        subject=query,
        keywords=keywords or [],
        requested_action=requested_action,
        platforms=platforms,
        max_results_per_platform=max_results_per_platform,
    )
    return await search(ctx.request_context.lifespan_context, plan)
