
import os
import re
import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "AnsimTalk Fraud DB",
    host="0.0.0.0",
    port=int(os.getenv("PORT", "8000")),
    stateless_http=True,
    json_response=True
)

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_PUBLISHABLE_KEY"]

FIELDS = (
    "id,fraud_type,subtype,channel,approach,"
    "suspicious_action,risk_signals,response_guide,"
    "source_urls,keywords,ecrm_category,ecrm_subcategory"
)

COMMON_WORDS = {
    "링크", "문자", "요구", "접속",
    "안내", "확인", "요청", "사칭",
    "송금", "입금", "선입금", "결제",
    "판매", "수수료", "정보", "미배송",
    "설치", "인증", "비용", "환불",
    "오류", "추가", "사기", "온라인"
}


def fetch_patterns(pattern_id=None):
    params = {
        "select": FIELDS,
        "is_active": "eq.true"
    }

    if pattern_id:
        params["id"] = f"eq.{pattern_id}"

    response = httpx.get(
        f"{SUPABASE_URL}/rest/v1/fraud_patterns",
        headers={"apikey": SUPABASE_KEY},
        params=params,
        timeout=10
    )

    response.raise_for_status()
    return response.json()


@mcp.tool()
def search_fraud_patterns(
    query: str,
    limit: int = 3
) -> dict:
    """
    개인정보가 제거된 검색어로 기존 사기 수법을 검색합니다.
    관련성이 높은 사례와 낮은 후보를 구분합니다.
    검색 점수는 사기 확률이 아닙니다.
    """

    notice = (
        "검색 관련성은 사기 위험도와 다릅니다. "
        "검색 결과가 없어도 안전을 의미하지 않습니다."
    )

    try:
        rows = fetch_patterns()
    except httpx.HTTPError:
        return {
            "status": "db_error",
            "strong_matches": [],
            "weak_matches": [],
            "needs_external_search": True,
            "notice": notice
        }

    tokens = sorted({
        token for token in re.findall(
            r"[가-힣a-zA-Z0-9]+", query.lower()
        )
        if len(token) >= 2
    })

    strong = []
    weak = []

    for row in rows:

        subtype = (row.get("subtype") or "").lower()
        approach = (row.get("approach") or "").lower()
        action = (row.get("suspicious_action") or "").lower()
        risk = (row.get("risk_signals") or "").lower()
        keywords = " ".join(
            row.get("keywords") or []
        ).lower()

        score = 0
        matched = []
        specific = []

        for token in tokens:

            if not any(
                token in field for field in
                [subtype, approach, action, risk, keywords]
            ):
                continue

            matched.append(token)

            if token in COMMON_WORDS:
                score += 1
                continue

            if token in subtype:
                score += 5
            elif token in approach:
                score += 3
            else:
                score += 2

            specific.append(token)

        if score == 0:
            continue

        result = {
            **row,
            "match_score": score,
            "matched_keywords": matched,
            "specific_matches": specific
        }

        if score >= 5 and len(specific) >= 2:
            result["relevance"] = "strong"
            strong.append(result)
        else:
            result["relevance"] = "weak"
            weak.append(result)

    strong.sort(
        key=lambda x: (-x["match_score"], x["id"])
    )

    weak.sort(
        key=lambda x: (-x["match_score"], x["id"])
    )

    limit = max(1, min(limit, 5))

    status = (
        "strong_match" if strong
        else "weak_match" if weak
        else "no_match"
    )

    return {
        "status": status,
        "strong_matches": strong[:limit],
        "weak_matches": weak[:limit],
        "needs_external_search": not bool(strong),
        "notice": notice
    }


@mcp.tool()
def get_fraud_pattern(pattern_id: str) -> dict:
    """
    사기 수법 ID로 활성 패턴의 상세 정보를 조회합니다.
    """

    try:
        rows = fetch_patterns(pattern_id)
    except httpx.HTTPError:
        return {"status": "db_error"}

    if not rows:
        return {"status": "not_found"}

    return {
        "status": "found",
        "pattern": rows[0]
    }


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
