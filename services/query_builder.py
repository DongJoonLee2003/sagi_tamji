import re
import unicodedata

from schemas import Platform, SearchPlan, SearchPurpose

_PRIVACY_PATTERNS = (
    re.compile(r"https?://[^\s]+|www\.[^\s]+", re.IGNORECASE),
    re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}"),
    re.compile(r"(?<!\d)(?:\+\s*)?(?:\d[\s().-]*){7,}\d(?!\d)"),
)
_KEYWORD_SUFFIX: dict[SearchPurpose, str] = {
    "similar_cases": "피해 사례",
    "entity_reports": "사기 피해 제보",
    "official_warnings": "소비자 경보 주의",
}
_MAX_QUERY_LENGTH = 360


def _public_text(value: str) -> str:
    text = unicodedata.normalize("NFKC", value)
    text = "".join(char for char in text if unicodedata.category(char) != "Cf")
    for pattern in _PRIVACY_PATTERNS:
        text = pattern.sub(" ", text)
    return " ".join(text.split()).strip(" \"',;:()[]{}-+")


def prepare_terms(plan: SearchPlan) -> tuple[str, ...]:
    """Prepare public keywords before selecting or contacting providers."""
    subject = _public_text(plan.subject)
    if not subject:
        raise ValueError("검색에 사용할 공개 대상 또는 수법을 입력하세요.")
    fragments = [subject, *map(_public_text, plan.keywords)]
    if plan.requested_action:
        fragments.append(_public_text(plan.requested_action))
    return tuple(dict.fromkeys(fragment for fragment in fragments if fragment))


def build_query(
    purpose: SearchPurpose, terms: tuple[str, ...], platform: Platform | None = None
) -> str:
    suffix = _KEYWORD_SUFFIX[purpose]
    if purpose == "official_warnings" and platform == "naver":
        suffix = "소비자 경보 주의 보도"
    available = _MAX_QUERY_LENGTH - len(suffix) - 1
    return f"{' '.join(terms)[:available].rstrip()} {suffix}"
