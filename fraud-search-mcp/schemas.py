from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
)

Platform = Literal["naver", "x", "instagram", "facebook", "official"]
SearchPurpose = Literal["similar_cases", "entity_reports", "official_warnings"]
NaverSource = Literal["news", "blog", "cafearticle"]
SearchStatus = Literal["success", "partial_success", "failure"]
SearchErrorCode = Literal[
    "missing_credentials",
    "authentication",
    "rate_limit",
    "timeout",
    "network",
    "upstream_error",
    "invalid_response",
]
MAX_RESULTS_PER_PLATFORM = 20
PublicText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
]
SearchKeywords = Annotated[list[PublicText], Field(max_length=8)]
SearchLimit = Annotated[int, Field(ge=1, le=MAX_RESULTS_PER_PLATFORM, strict=True)]
type SelectedPlatforms[T] = Annotated[list[T], Field(min_length=1, max_length=5)]


class SearchRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    query: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
    ]
    max_results: int = Field(default=5, ge=1, le=MAX_RESULTS_PER_PLATFORM, strict=True)


class SearchResult(BaseModel):
    platform: Platform
    title: str | None = None
    content: str | None = None
    url: AnyHttpUrl
    published_at: date | datetime | None = None
    content_type: Literal["snippet", "citation", "original", "generated_summary"]
    retrieval_method: Literal["search_api", "x_search"] | None = None
    source: NaverSource | None = None


class SearchError(BaseModel):
    platform: Platform
    code: SearchErrorCode
    http_status: int | None = None


class SearchPlan(BaseModel):
    purpose: SearchPurpose
    subject: PublicText
    requested_action: PublicText | None = None
    keywords: SearchKeywords = Field(default_factory=list)
    platforms: SelectedPlatforms[Platform] | None = None
    max_results_per_platform: SearchLimit = 5


class SearchFailure(SearchError):
    source: NaverSource | None = None


class SearchResponse(BaseModel):
    total_count: int = 0
    returned_count: int = 0
    truncated: bool = False
    query: str
    status: SearchStatus
    searched_platforms: list[Platform]
    results: list[SearchResult]
    errors: list[SearchFailure]

    @computed_field
    @property
    def result_count(self) -> int:
        return len(self.results)
