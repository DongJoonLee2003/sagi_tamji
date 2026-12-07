import re
from typing import Literal

import httpx
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

from schemas import (
    PublicText,
    SearchKeywords,
    SearchLimit,
    SearchPlan,
    SearchResponse,
    SelectedPlatforms,
)
from services.search_service import search

EntityType = Literal["company", "social_account"]
EntityPlatform = Literal["naver", "x", "instagram", "facebook"]
_PUBLIC_HANDLE = re.compile(r"@?([\w.]+)")


async def search_entity_reports(
    ctx: Context[httpx.AsyncClient],
    entity_name: PublicText,
    entity_type: EntityType | None = None,
    keywords: SearchKeywords | None = None,
    platforms: SelectedPlatforms[EntityPlatform] | None = None,
    max_results_per_platform: SearchLimit = 5,
) -> SearchResponse:
    """특정 업체나 공개 SNS 계정과 관련된 피해 제보를 찾을 때 사용합니다.

    entity_name에는 업체명 또는 공개 사용자 이름을 넣습니다. entity_type은
    업체명일 때 company, 공개 SNS 사용자 이름일 때 social_account입니다.
    keywords는 추가 공개 검색어이고 platforms는 검색 범위를 좁힙니다.
    max_results_per_platform은 플랫폼별 상한입니다. 조회 상태, 출처 링크,
    검색 결과와 조회 오류를 반환하며 대상의 사기 여부는 판정하지 않습니다.
    """
    if entity_type == "social_account":
        handle = _PUBLIC_HANDLE.fullmatch(entity_name)
        if handle is None:
            raise ToolError(
                "공개 SNS 계정은 URL이나 표시 이름 대신 사용자 이름을 입력하세요."
            )
        entity_name = f"@{handle[1]}"
    plan = SearchPlan(
        purpose="entity_reports",
        subject=entity_name,
        keywords=keywords or [],
        platforms=platforms,
        max_results_per_platform=max_results_per_platform,
    )
    return await search(ctx.request_context.lifespan_context, plan)
