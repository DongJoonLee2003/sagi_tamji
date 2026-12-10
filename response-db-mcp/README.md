# SafeTalk 피해 대응 DB MCP

Python 3.12와 MCP SDK 2.3 기반의 읽기 전용 Streamable HTTP 서버입니다.
메인 에이전트가 행동을 선택하며 서버는 Excel에 기록된 정보만 조회합니다.
아래 명령은 response-db-mcp 디렉터리에서 실행합니다.

## 로컬 실행

```sh
uv sync --locked
uv run --locked python -m server
```

MCP_AUTH_TOKEN을 생략하거나 빈 값으로 두면 서버에 접근할 수 있는 누구나 도구를 호출할 수 있습니다.
인증을 사용하려면 실행 전에 서버에 토큰을 설정하고 클라이언트에 같은 값을 전달합니다.
환경변수는 프로세스에서 읽습니다. .env 파일을 쓰려면 .env.example을 복사해 값을 채우고
`uv run --env-file .env python -m server`로 실행합니다.

| 환경변수 | 기본값 및 역할 |
| --- | --- |
| MCP_AUTH_TOKEN | 선택 Bearer 토큰 |
| SAFETALK_HOST | 로컬 127.0.0.1, 컨테이너 0.0.0.0 |
| SAFETALK_PORT | 8002 |
| RESPONSE_DB_PATH | 로컬 data/SafeTalk_피해대응_DB_87.xlsx, 컨테이너 /app/data/db.xlsx |
| RESPONSE_SUMMARY_PATH | 로컬 Excel과 같은 폴더의 action_summary.json, 컨테이너 /app/cache/action_summary.json |

## MCP 도구 사용법

MCP 클라이언트에서 **Streamable HTTP**로 `http://127.0.0.1:8002/mcp`에 연결합니다.
서버에 토큰을 설정한 경우에만 `Authorization: Bearer <MCP_AUTH_TOKEN 값>` 헤더를 설정합니다.

먼저 `list_response_actions`로 상황에 맞는 `action_id`를 찾고, 필요한 상세 도구에 전달합니다.

| 도구 | 기능과 주요 응답 | 입력 예시 |
| --- | --- | --- |
| `list_response_actions` | 행동 ID, 대분류 코드, 행동명 조회 · `actions` | `{}` 전체 또는 `{"categories":["A","B"]}` |
| `get_response_actions` | 적용·제외 조건, 대응 절차, 서류, 기한, 법적 근거 조회 · `actions` | `{"action_ids":["B02","B09"]}` |
| `get_response_agencies` | 담당 기관, 전화번호, 운영시간, URL 조회 · `agencies` | `{"action_ids":["B02"]}` |
| `get_response_sources` | 공식 문서, 근거 위치, URL, 확인일 조회 · `sources` | `{"action_ids":["B02"]}` |

- **선택** `categories`는 대분류 A~H 중 하나 이상을 담은 문자열 배열입니다.
- **필수** 상세 도구 3개는 `action_ids`에 행동 ID를 한 개 이상 배열로 받습니다. 빈 배열은 입력 오류입니다.

### 페이지 처리

네 도구 모두 첫 호출은 기존 인자를 사용합니다. `next_offset`이 숫자이면 같은 인자에 해당 값을 `offset`으로 추가해 다음 페이지를 조회합니다. `next_offset`이 null이면 종료합니다. `truncated`는 마지막 페이지에서도 참일 수 있습니다.

`total_count`와 `returned_count`는 전체 및 현재 페이지의 건수입니다. 목록과 상세는 행동 단위이며, 기관과 근거는 연결 건수 기준입니다. 연결이 없는 행동도 빈 배열 한 건으로 계산합니다. 같은 행동의 연결 배열은 페이지 순서대로 이어 붙이고 기관·출처 사전은 ID별로 병합합니다. 잘못된 입력값 목록은 최대 300자까지만 표시합니다.

### 호출 예시

연결한 MCP 클라이언트에서 `tools/call`을 호출할 때 아래 값을 `params`로 전달합니다.

```json
{
  "name": "get_response_actions",
  "arguments": {"action_ids": ["B02", "B09"]}
}
```

응답의 `result.structuredContent`에서 결과를 읽습니다. 잘못된 분류나 ID는
`invalid_categories` 또는 `invalid_action_ids`에 표시되며 유효한 항목은 함께 반환됩니다.
행동별 기관은 `service_ids_by_action`, 근거는 `evidence_by_action`에서 찾습니다.
기관 목록이 비어 있으면 해당 행동에 등록된 창구가 없다는 뜻입니다.

## Docker

인증을 사용하려면 호스트에서 토큰을 설정하고 아래 docker run 명령에 `-e MCP_AUTH_TOKEN`을 이미지 이름 앞에 추가합니다.

```sh
docker build -t safetalk-response-db .
docker run --rm -p 127.0.0.1:8002:8002 safetalk-response-db
```

기본 이미지는 빌드 시점의 Excel을 포함합니다. 실행 중 교체하려면
호스트 디렉터리에 db.xlsx를 두고 docker run의 이미지 이름 앞에
`-v "$PWD/input:/app/data:ro"`를 추가합니다. 이 예시의 파일은 input/db.xlsx입니다.
컨테이너 UID 10001에 입력 읽기 권한과 요약 디렉터리 쓰기 권한이 필요합니다.

## 상태와 갱신

- GET /health는 프로세스가 응답하면 200을 반환합니다. Docker 상태 검사에 사용합니다.
- GET /ready는 도구 요청과 같은 갱신 검사를 거쳐 정상일 때 200 ready를 반환합니다.
  최초 로딩 실패는 503 unavailable, 기존 캐시로 응답 중이면 503 stale입니다.
  두 상태 경로는 인증 없이 접근할 수 있습니다.
- 첫 조회 시 Excel을 검증하고 이후 요청마다 파일 변경 여부를 확인합니다.
  변경 시 7개 요약 필드를 다시 추출해 JSON을 원자적으로 교체합니다.
  갱신 실패 시 경고를 기록하고 마지막 정상 데이터를 제공합니다.
  이전 데이터가 없으면 도구 오류를 반환합니다. 다음 요청에서 재시도합니다.
  캐시는 프로세스 재시작 시 사라집니다.

## 검증

```sh
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
```

통합 테스트는 임시 Excel 복사본과 로컬 임의 포트를 사용합니다.
