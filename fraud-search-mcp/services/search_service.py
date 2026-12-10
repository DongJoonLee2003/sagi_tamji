import asyncio
from dataclasses import dataclass

import httpx

from providers import naver, web_search, xai
from providers._http import ProviderError
from schemas import (
    Platform,
    SearchFailure,
    SearchPlan,
    SearchPurpose,
    SearchRequest,
    SearchResponse,
    SearchResult,
    SearchStatus,
)
from services.query_builder import build_query, prepare_terms
from services.result_processor import ranked_results


@dataclass(frozen=True)
class _Target:
    platform: Platform
    naver_type: naver.SearchType | None = None


_NEWS = _Target("naver", "news")
_BLOG = _Target("naver", "blog")
_CAFE = _Target("naver", "cafearticle")
_SOCIAL = (_Target("x"), _Target("instagram"), _Target("facebook"))
_OFFICIAL = _Target("official")

_TARGETS: dict[SearchPurpose, tuple[_Target, ...]] = {
    "similar_cases": (_NEWS, _BLOG, _CAFE, *_SOCIAL, _OFFICIAL),
    "entity_reports": (_BLOG, _CAFE, *_SOCIAL),
    "official_warnings": (_OFFICIAL, _NEWS),
}


async def _search_target(
    client: httpx.AsyncClient, target: _Target, request: SearchRequest
) -> list[SearchResult] | SearchFailure:
    try:
        if target.naver_type is not None:
            results = await naver.search(client, request, search_type=target.naver_type)
            return [
                result.model_copy(update={"source": target.naver_type})
                for result in results
            ]
        if target.platform == "x":
            return await xai.search(client, request)
        if target.platform in ("instagram", "facebook", "official"):
            return await web_search.search(client, request, target.platform)
        raise ValueError(f"Unsupported target: {target}")
    except ProviderError as exc:
        return SearchFailure(**exc.error.model_dump(), source=target.naver_type)


async def search(client: httpx.AsyncClient, plan: SearchPlan) -> SearchResponse:
    terms = prepare_terms(plan)
    defaults = _TARGETS[plan.purpose]
    allowed = {target.platform for target in defaults}
    if plan.platforms is not None and not set(plan.platforms) <= allowed:
        raise ValueError("검색 목적에서 지원하지 않는 플랫폼이 포함되어 있습니다.")
    targets = [
        target
        for target in defaults
        if plan.platforms is None or target.platform in plan.platforms
    ]
    outcomes = await asyncio.gather(
        *(
            _search_target(
                client,
                target,
                SearchRequest(
                    query=build_query(plan.purpose, terms, target.platform),
                    max_results=plan.max_results_per_platform,
                ),
            )
            for target in targets
        )
    )
    errors = []
    searched = []
    batches = []
    for target, outcome in zip(targets, outcomes, strict=True):
        if isinstance(outcome, SearchFailure):
            errors.append(outcome)
        else:
            searched.append(target.platform)
            batches.append(outcome)

    status: SearchStatus = "success"
    if errors:
        status = "partial_success" if searched else "failure"
    query = build_query(plan.purpose, terms)
    rows, total = ranked_results(batches, plan.max_results_per_platform, query)
    return SearchResponse(
        query=query,
        status=status,
        searched_platforms=list(dict.fromkeys(searched)),
        results=rows,
        total_count=total,
        returned_count=len(rows),
        truncated=len(rows) < total,
        errors=errors,
    )
