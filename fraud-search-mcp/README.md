# SafeTalk · 사기 사례 검색 MCP

안심톡 AI 에이전트가 **유사 피해 사례, 업체·계정 제보, 공식 경고**를 검색하는 MCP 서버입니다. 관련도가 높은 결과부터 원문 링크와 함께 제공합니다.

## 검색 처리 흐름

```mermaid
flowchart LR
    A["목적별 검색어 생성"] --> B["여러 출처 병렬 검색"]
    B --> C["중복 제거 및 정렬"]
    C --> D["요약과 원문 링크 반환"]
```

| 고려 사항 | 구현 방법 |
| --- | --- |
| 검색어에 포함된 개인정보 | [검색어 구성](services/query_builder.py) 시 URL·이메일·긴 숫자열을 제거합니다. 이름과 주소는 남을 수 있어 대화 원문 대신 공개 가능한 요약을 사용합니다. |
| 응답 지연과 일부 API 장애 | [검색 API를 병렬로 호출](services/search_service.py)하고 성공한 결과와 실패한 출처를 구분해 반환합니다. |
| 중복과 관련도 | [URL 중복을 제거](services/result_processor.py)한 뒤 검색어별로 제목 일치에 2점, 본문 일치에 1점을 부여해 정렬합니다. |
| MCP 응답 크기 제한 | [긴 제목과 본문을 줄이고](services/output.py) 응답에 담을 수 있는 만큼 상위 결과부터 반환합니다. |

## 검색 도구

| 도구 | 조회 목적 | 기본 검색 범위 |
| --- | --- | --- |
| `search_similar_cases` | 유사 피해 사례 | 네이버 뉴스·블로그·카페, X, 인스타그램, 페이스북, 공식 기관 |
| `search_entity_reports` | 업체·계정 관련 제보 | 네이버 블로그·카페, X, 인스타그램, 페이스북 |
| `search_official_warnings` | 공식 경고와 관련 보도 | 공식 기관, 네이버 뉴스 |

### 호출 예시 · 쇼핑몰 리뷰 알바의 선입금 요구

> “인스타그램 계정 `@review_demo_01`에서 리뷰 알바를 소개받았어요. 상품값 30만 원을 먼저 보내면 원금에 수당까지 돌려준대요. 믿어도 될까요?”

아래는 가상의 공개 계정으로 만든 예시입니다.

| 확인할 내용 | 호출 도구 | 검색 입력 |
| --- | --- | --- |
| 같은 방식으로 돈을 요구한 피해 사례가 있나요? | `search_similar_cases` | 리뷰 알바 · 상품값 선입금 |
| 이 계정에 대한 피해 제보가 있나요? | `search_entity_reports` | `@review_demo_01` |
| 관련 기관은 어떤 수법을 경고했나요? | `search_official_warnings` | 리뷰 알바 선입금 사기 |

**계정 제보가 0건이어도 안전하다고 판단할 수 없습니다.** 에이전트는 유사 사례와 공식 경고에서 선입금 요구와 원금 반환 약속이 함께 나타나는지도 확인합니다.

<details>
<summary>도구별 호출 예시 · 검색 옵션 · API 키</summary>

아래 세 예시는 각각 별도 요청입니다. MCP `tools/call`의 `params`에 하나씩 전달합니다.

```json
{
  "name": "search_similar_cases",
  "arguments": {"query": "리뷰 알바", "requested_action": "상품값 선입금"}
}
```

```json
{
  "name": "search_entity_reports",
  "arguments": {"entity_name": "@review_demo_01", "entity_type": "social_account"}
}
```

```json
{
  "name": "search_official_warnings",
  "arguments": {"query": "리뷰 알바 선입금 사기"}
}
```

- `partial_success`는 일부 출처, `failure`는 모든 출처에서 검색에 실패했다는 뜻입니다. 원인은 `errors`에서 확인합니다.
- `truncated: true`이면 내용이나 결과 수가 줄었을 수 있습니다.

| 검색 경로 | 출처 | 환경변수 |
| --- | --- | --- |
| 네이버 | 뉴스·블로그·카페글 | `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` |
| X Search | X 공개 게시물 | `XAI_API_KEY` |
| Brave Search | 검색엔진에 색인된 인스타그램·페이스북 페이지와 공식 기관 자료 | `BRAVE_SEARCH_API_KEY` |

- `keywords`로 검색어를 추가하고 `platforms`로 검색 범위를 좁힙니다.
- `max_results_per_platform`은 플랫폼별 최대 결과 수입니다. 기본값은 5건이며 1~20건을 지정할 수 있습니다.

</details>

## 로컬 실행

Python 3.12와 uv를 준비한 뒤 저장소 루트에서 실행합니다.

```sh
cd fraud-search-mcp
uv sync --locked
test -e .env || cp .env.example .env
```

- **설정** · [환경변수 예시](.env.example)를 참고해 사용할 API 키를 `.env`에 입력합니다.
- **실행** · `uv run --locked --env-file .env python -m server`
- **연결** · Streamable HTTP로 `http://127.0.0.1:8000/mcp`에 접속합니다.
- **인증** · 기본값은 비활성화입니다. 공개 배포 전 서버에 `MCP_AUTH_ENABLED=true`와 `MCP_AUTH_TOKEN`을 설정하고 클라이언트에 `Authorization: Bearer <토큰>`을 추가합니다.

<details>
<summary>Docker · Be My Agent Builder 배포 및 테스트</summary>

- 빌드 컨텍스트는 `fraud-search-mcp`, 빌드 파일은 `Dockerfile`입니다.
- 포트는 `8000`, 상태 확인 경로는 `/health`입니다.
- Builder에 API 키와 토큰을 시크릿으로 등록합니다.

```sh
docker build -t safetalk-search .
docker run --rm --env-file .env -p 127.0.0.1:8000:8000 safetalk-search
```

```sh
uv run --locked pytest
uv run --locked ruff check .
```

</details>
