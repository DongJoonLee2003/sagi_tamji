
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
    개인정보가 제거된 검색어를 받아
    기존 사기 수법과 위험 신호를 검색합니다.
    검색 결과는 사기 확정 판정이 아닙니다.
    """
    try:
        rows = fetch_patterns()
    except httpx.HTTPError:
        return {"status": "db_error", "matches": []}

    tokens = set(
        re.findall(r"[가-힣a-zA-Z0-9]+", query.lower())
    )

    results = []

    for row in rows:
        keywords = row.get("keywords") or []

        text = " ".join([
            str(row.get("subtype") or ""),
            str(row.get("approach") or ""),
            str(row.get("suspicious_action") or ""),
            str(row.get("risk_signals") or ""),
            " ".join(keywords)
        ]).lower()

        matched = [
            token for token in tokens
            if len(token) >= 2 and token in text
        ]

        score = len(matched)

        if score > 0:
            results.append({
                **row,
                "match_score": score,
                "matched_keywords": matched
            })

    results.sort(
        key=lambda x: x["match_score"],
        reverse=True
    )

    return {
        "status": "matched" if results else "no_match",
        "matches": results[:max(1, min(limit, 5))],
        "notice": "검색 결과가 없더라도 안전을 의미하지 않습니다."
    }


@mcp.tool()
def get_fraud_pattern(pattern_id: str) -> dict:
    """
    사기 수법 ID로 활성 패턴의
    상세 정보와 위험 신호를 조회합니다.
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
