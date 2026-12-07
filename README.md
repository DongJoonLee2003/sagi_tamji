# SafeTalk MCP 서버

SafeTalk는 사기 의심 상황과 관련된 공개 피해 사례와 공식 경고를 검색하는 MCP 서버입니다.

## 로컬 실행

Python 3.12와 `uv`가 필요합니다. 프로젝트 폴더에서 실행합니다.

```sh
uv sync --locked
uv run --locked python -m server
```

MCP 클라이언트에서 Streamable HTTP 주소 `http://127.0.0.1:8000/mcp`를 입력합니다. 호스트와 포트는 `SAFETALK_HOST`와 `SAFETALK_PORT` 환경변수로 바꿀 수 있습니다.

## MCP 도구

| 도구 | 필수 입력 | 추가 입력 |
| --- | --- | --- |
| `search_similar_cases` | `query` (의심 수법 요약) | `requested_action` (요구받은 행동) |
| `search_entity_reports` | `entity_name` (업체명 또는 공개 SNS 사용자 이름) | `entity_type` (`company` 또는 `social_account`) |
| `search_official_warnings` | `query` (의심 수법 요약) | |

세 도구 모두 `keywords`, `platforms`, `max_results_per_platform`을 선택적으로
받습니다. 결과 상한의 기본값은 플랫폼당 5건이며 1~20건을 지정할 수 있습니다.
`social_account`에는 URL 대신 `@`가 있거나 없는 공개 사용자 이름을 넣습니다.
기본 검색 범위는 아래 공통 검색 서비스 표와 같습니다.

응답에는 검색어, 조회 상태, 정상 응답을 받은 플랫폼, 결과 수, 출처 링크,
검색 오류가 포함됩니다. `success`에서 결과가 0건이면 검색은 완료된 상태이며,
`partial_success`나 `failure`일 때는 `errors`에서 조회하지 못한 출처를 확인합니다.
검색 결과는 사례와 경고에 대한 근거이며 사기 여부를 확정하지 않습니다.

## 검증

```sh
uv run --locked pytest
uv run --locked ruff check .
```

테스트는 로컬 서버를 시작하고 Streamable HTTP로 도구 목록, 필수 입력 검증,
자격증명이 없는 호출의 구조화된 응답을 확인합니다. 정상 검색 결과는 Mock으로
검증합니다. 외부 API 키가 필요하지 않습니다.

## 검색 Provider

Phase 2는 Provider를 개별적으로 실행하고 검증할 수 있는 검색 계층입니다.
각 Provider의 비동기 `search` 함수에 `httpx.AsyncClient`와 `SearchRequest`를 넘깁니다.
Brave Provider에는 `instagram`, `facebook`, `official` 중 검색 대상도 넘깁니다.
요청에는 채팅 원문이나 개인 식별 정보 대신 검색에 필요한 공개 키워드만 사용합니다.

환경변수 이름은 [.env.example](.env.example)에 정리했습니다. 사용하는 Provider의
키만 셸 환경이나 Builder 시크릿에 설정합니다.

- **네이버**는 NAVER API HUB 블로그 검색을 사용합니다. NCP에서 검색 API를
  구독하고 Client ID와 Client Secret을 발급받습니다. 문서의 일일 한도는
  25,000회이며, 이관 공지는 한시적 무료 요금제를 안내합니다. 검색 결과를
  다른 출처와 함께 표시하기 전에 표시 및 가공 관련 특약을 확인합니다.
  [블로그 검색 API](https://api.ncloud-docs.com/docs/naver-api-hub-search-blog) ·
  [이관 및 요금 안내](https://developers.naver.com/notice/article/32530)
- **X**는 Grok Responses API의 내장 X Search를 사용합니다. Grok 모델은
  `XAI_MODEL`로 지정할 수 있으며, 기본값은 `grok-4.7`입니다. API 응답의
  인용 메타데이터에서 X 게시물 링크만 반환하고 본문은 null로 둡니다.
  사용량 요금에는 모델 토큰과 X에서 가져온 게시물·프로필이 포함됩니다.
  [X Search](https://docs.grok.com/developers/tools/x-search) ·
  [요금](https://docs.x.ai/developers/pricing) ·
  [이용 정책](https://x.ai/legal/acceptable-use-policy)
- **Brave**는 Search 플랜의 Web Search API를 사용합니다. 인스타그램과
  페이스북은 검색엔진에 색인된 공개 페이지를 대상으로 합니다. 공식 기관
  검색의 초기 대상은 경찰청, 금융감독원, 한국인터넷진흥원입니다.
  Search 플랜의 공개 요금은 1,000건당 5달러입니다. 검색 결과 저장 및
  재배포 범위는 플랜 약관을 따릅니다.
  [Web Search](https://api-dashboard.search.brave.com/documentation/services/web-search) ·
  [요금](https://brave.com/search/api/) ·
  [약관](https://api-dashboard.search.brave.com/documentation/resources/terms-of-service)

Provider 테스트는 `uv run --locked pytest tests/test_providers.py`로 실행합니다.
HTTP 요청과 응답은 Mock으로 검증하며 실제 API 키나 유료 호출이 필요하지 않습니다.

## 공통 검색 서비스

Phase 3부터 서버 내부에서 `services.search_service.search(client, plan)`으로
`SearchPlan`을 실행할 수 있습니다. `client`는 호출자가 관리하는
`httpx.AsyncClient`입니다. 세 검색 목적의 기본 범위는 다음과 같습니다.

| 목적 | 기본 검색 범위 |
| --- | --- |
| `similar_cases` | 네이버 뉴스·블로그·카페글, X, 인스타그램, 페이스북, 공식 기관 |
| `entity_reports` | 네이버 블로그·카페글, X, 인스타그램, 페이스북 |
| `official_warnings` | 공식 기관과 네이버 뉴스 |

`platforms`를 지정하면 해당 목적의 기본 범위를 좁힐 수 있습니다.
검색어에는 공개 가능한 요약·키워드만 전달합니다. 검색 서비스에서 이메일,
웹 주소, 전화번호나 계좌번호처럼 보이는 긴 숫자열을 제거하지만 사람 이름이나
주소 등 모든 개인정보를 식별할 수 없으므로 채팅 원문을 입력하지 않습니다.

`max_results_per_platform`은 플랫폼별 반환 상한이며 대상 API에는 각 검색당
한 번 요청합니다. 같은 URL의 결과는 검색 대상 순서의 첫 복사본을 유지하며,
비교할 때만 추적 파라미터와 URL 조각을 제외합니다. `searched_platforms`는
정상 응답을 받은 플랫폼이며 결과가 0건이어도 포함됩니다. 일부 검색 대상만
실패하면 `partial_success`, 모두 실패하면 `failure`가 반환됩니다.
공식 기관 자료와 네이버 뉴스 보도에는 서로 다른 출처 값이 포함됩니다.
검색 서비스 테스트는 실제 API 키 없이 `pytest tests/test_services.py`로 실행합니다.
