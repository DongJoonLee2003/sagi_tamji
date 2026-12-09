# SafeTalk 피해 대응 DB MCP

Python 3.12와 MCP SDK 2.3 기반의 읽기 전용 Streamable HTTP 서버입니다.
메인 에이전트가 행동을 선택하며 서버는 Excel에 기록된 정보만 조회합니다.
아래 명령은 response-db-mcp 디렉터리에서 실행합니다.

## 로컬 실행

```sh
uv sync --locked
export MCP_AUTH_TOKEN="$(openssl rand -hex 32)"
uv run --locked python -m server
```

클라이언트에서 같은 토큰을 사용해 `http://127.0.0.1:8002/mcp`에
`Authorization: Bearer <토큰>` 헤더를 보냅니다. 예시 명령은 실행할 때마다
새 토큰을 만듭니다. 운영 환경에서는 서버와 클라이언트에 동일한 값을 주입합니다.
환경변수는 프로세스에서 읽습니다. .env 파일을 쓰려면 .env.example을 복사해 값을 채우고
`uv run --env-file .env python -m server`로 실행합니다.

| 환경변수 | 기본값 및 역할 |
| --- | --- |
| MCP_AUTH_TOKEN | 필수 Bearer 토큰 |
| SAFETALK_HOST | 로컬 127.0.0.1, 컨테이너 0.0.0.0 |
| SAFETALK_PORT | 8002 |
| RESPONSE_DB_PATH | 로컬 data/SafeTalk_피해대응_DB_87.xlsx, 컨테이너 /app/data/db.xlsx |
| RESPONSE_SUMMARY_PATH | 로컬 Excel과 같은 폴더의 action_summary.json, 컨테이너 /app/cache/action_summary.json |

## 도구

| 이름 | 입력 예시 | 결과 |
| --- | --- | --- |
| list_response_actions | `{}` 또는 `{"categories":["A","B"]}` | actions 요약과 invalid_categories |
| get_response_actions | `{"action_ids":["B02","B09"]}` | actions 상세 |
| get_response_agencies | `{"action_ids":["B02","B09"]}` | agencies와 service_ids_by_action |
| get_response_sources | `{"action_ids":["B02","B09"]}` | sources와 evidence_by_action |

상세 조회는 중복 ID를 합치고 invalid_action_ids에 미등록 ID를 반환합니다.
등록된 행동에 연결된 창구가 없으면 해당 행동의 목록은 비어 있습니다.
source_id가 없는 근거도 유지합니다. 빈 배열은 입력 오류입니다.

## Docker

위에서 설정한 MCP_AUTH_TOKEN을 전달합니다.

```sh
docker build -t safetalk-response-db .
docker run --rm -p 127.0.0.1:8002:8002 -e MCP_AUTH_TOKEN safetalk-response-db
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
