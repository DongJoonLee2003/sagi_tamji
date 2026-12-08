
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

# 일반적인 단어는 검색 점수에서 제외
STOP_WORDS = {
    "링크", "문자", "요구", "접속", "안내",
    "확인", "요청", "온라인", "관련",
    "사기", "의심", "방법", "내용",
    "명목", "경우", "허위", "사칭"
}

# 여러 사기 유형에서 공통으로 나타나는 행동
COMMON_ACTIONS = {
    "송금", "입금", "선입금", "결제",
    "판매", "수수료", "정보", "미배송",
    "설치", "인증", "비용", "환불",
    "오류", "추가"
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
    개인정보가 제거된 검색어로 유사 사기 수법을 검색합니다.
    검색 점수는 관련성 지표이며 사기 확률이 아닙니다.
    """

    try:
        rows = fetch_patterns()
    except httpx.HTTPError:
        return {"status": "db_error", "matches": []}

    tokens = sorted({
        token
        for token in re.findall(
            r"[가-힣a-zA-Z0-9]+", query.lower()
        )
        if len(token) >= 2
        and token not in STOP_WORDS
    })

    results = []

    for row in rows:

        subtype = (row.get("subtype") or "").lower()
        approach = (row.get("approach") or "").lower()
        action = (
            row.get("suspicious_action") or ""
        ).lower()
        risk = (row.get("risk_signals") or "").lower()
        keywords = " ".join(
            row.get("keywords") or []
        ).lower()

        score = 0
        matched = []
        specific_matches = []

        for token in tokens:

            if token in COMMON_ACTIONS:
                if any(
                    token in field
                    for field in [
                        subtype, approach,
                        action, risk, keywords
                    ]
                ):
                    score += 1
                    matched.append(token)
                continue

            if token in subtype:
                weight = 5
            elif token in approach:
                weight = 3
            elif token in action or token in risk:
                weight = 2
            elif token in keywords:
                weight = 2
            else:
                continue

            score += weight
            matched.append(token)
            specific_matches.append(token)

        # 최소 점수 및 핵심 키워드 조건
        if score >= 5 and specific_matches:
            results.append({
                **row,
                "match_score": score,
                "matched_keywords": matched,
                "specific_matches": specific_matches
            })

    results.sort(
        key=lambda x: (-x["match_score"], x["id"])
    )

    # 최고점 대비 60% 미만인 결과 제외
    if results:
        threshold = results[0]["match_score"] * 0.6

        results = [
            row for row in results
            if row["match_score"] >= threshold
        ]

    return {
        "status": "matched" if results else "no_match",
        "matches": results[:max(1, min(limit, 5))],
        "notice": (
            "검색 점수는 사기 확률이 아닙니다. "
            "검색 결과가 없어도 안전을 의미하지 않습니다."
        )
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
