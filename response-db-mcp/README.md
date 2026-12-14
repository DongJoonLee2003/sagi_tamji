# SafeTalk · 피해 대응 DB MCP

안심톡 AI 에이전트가 피해 상황에 맞는 **대응 절차, 담당 기관, 공식 근거**를 조회하는 MCP 서버입니다.

## 피해 대응 DB 설계

- **자료 조사** · 경찰청·금융감독원·한국인터넷진흥원 등의 공식 안내에서 피해자가 취할 수 있는 조치를 추렸습니다.
- **분류 설계** · 대응 목적에 따라 8개 분류(A~H)를 만들고 조치별 적용·제외 조건을 정리했습니다.
- **정보 연결** · 조치 ID를 기준으로 근거 자료와 이용 창구를 연결했습니다.

| [DB 구성](data/SafeTalk_피해대응_DB_87.xlsx) | 등록 수 | 주요 정보 |
| --- | ---: | --- |
| 대응 조치 | 87개 | 적용·제외 조건, 절차, 필요 서류, 기한 |
| 기관·서비스 창구 | 79개 | 담당 기관, 전화번호, 운영시간, URL |
| 출처 | 86건 | 발행 기관, 문서명, 원문 링크 |

**A~H는 실행 순서를 뜻하지 않습니다.** 추가 피해를 막는 조치는 B, 이미 발생한 피해의 회복을 돕는 조치는 G로 분류합니다.

<details>
<summary>8개 분류와 설계 참고 자료</summary>

| 코드 | 대응 영역 | 코드 | 대응 영역 |
| --- | --- | --- | --- |
| A | 위험 확인 및 상황 평가 | E | 신고 및 제보 |
| B | 즉각적인 피해 차단 | F | 상담 및 피해자 지원 |
| C | 보안 조치 및 복구 | G | 피해구제 및 권리 회복 |
| D | 증거 및 증빙자료 확보 | H | 사후 관리 및 재피해 예방 |

안심톡에서 분류의 명칭과 범위를 정할 때 다음 자료를 참고했습니다.

- [NIST SP 800-61 Rev. 2](https://doi.org/10.6028/NIST.SP.800-61r2) · 사고 분석, 차단, 복구
- [호주 Scamwatch](https://www.scamwatch.gov.au/stop-check-protect/what-to-do-if-youve-been-scammed) · 피해 신고, 지원, 회복

</details>

## 조회 방식

```mermaid
flowchart TD
    A["분류별 조치 목록 조회"] --> B["에이전트가 조치 ID 선택"]
    B --> C["적용 조건과 절차"]
    B --> D["담당 기관과 연락처"]
    B --> E["공식 근거와 원문"]
```

- **응답 크기 제한**을 고려해 목록에는 ID·분류·조치명만 담고, 선택한 조치의 상세 정보를 별도로 조회합니다. 한 번에 담기 어려운 결과는 [페이지로 나눕니다](budget.py).
- **Excel 원본이 바뀌면** [서버](server.py)가 다음 요청에서 데이터를 다시 읽습니다. 갱신에 실패하면 이전에 저장한 정상 데이터로 응답합니다. 이전 데이터도 없으면 오류를 반환합니다.

## 도구와 호출 예시

> “은행 직원이라는 사람이 안전계좌로 돈을 옮기라고 해서 300만 원을 보냈어요.”

에이전트가 피해 차단 목록에서 ‘사기이용계좌·계정 지급정지 요청’(`B01`)을 찾은 뒤 필요한 정보를 조회하는 예입니다.

| 도구 | 조회 내용 | 입력 예시 |
| --- | --- | --- |
| `list_response_actions` | 피해 차단 조치 목록 | `{"categories":["B"]}` |
| `get_response_actions` | 적용·제외 조건, 절차, 서류, 기한 | `{"action_ids":["B01"]}` |
| `get_response_agencies` | 담당 기관, 전화번호, 운영시간 | `{"action_ids":["B01"]}` |
| `get_response_sources` | 근거 문서, 원문 링크, 확인일 | `{"action_ids":["B01"]}` |

<details>
<summary>호출 예시와 여러 페이지의 결과 합치기</summary>

MCP 클라이언트에서 `tools/call`의 `params`에 아래 값을 넣습니다.

```json
{
  "name": "get_response_actions",
  "arguments": {"action_ids": ["B01"]}
}
```

**페이지 조회**

- `next_offset`이 숫자면 기존 인자에 해당 값을 `offset`으로 추가해 다시 호출합니다.
- `next_offset`이 `null`이면 종료합니다. 마지막 페이지에서도 `truncated`는 참일 수 있습니다.

**결과 처리**

- `result.structuredContent`에서 목록·상세는 조치 단위로, 기관·근거는 연결 단위로 읽습니다.
- 같은 조치의 `service_ids_by_action`과 `evidence_by_action`은 페이지 순서대로 이어 붙입니다.
- 기관과 출처는 각각 ID별로 병합합니다.
- 잘못된 분류와 조치 ID는 `invalid_categories`와 `invalid_action_ids`에서 확인합니다.

</details>

## 로컬 실행

Python 3.12와 uv가 필요합니다. 저장소 루트에서 실행합니다.

```sh
cd response-db-mcp
uv sync --locked
uv run --locked python -m server
```

- **연결** · Streamable HTTP로 `http://127.0.0.1:8002/mcp`에 접속합니다.
- **인증** · 기본값은 비활성화입니다. 인증을 사용하려면 서버에 `MCP_AUTH_TOKEN`을 설정하고 클라이언트에 `Authorization: Bearer <토큰>`을 추가합니다.

<details>
<summary>데이터 경로 · Docker 배포 · 상태 확인 및 테스트</summary>

- [환경변수 예시](.env.example)에서 Excel 원본 경로는 `RESPONSE_DB_PATH`, 요약 JSON 경로는 `RESPONSE_SUMMARY_PATH`로 지정합니다.
- 로컬에서 `.env`를 사용하면 `uv run --locked --env-file .env python -m server`로 실행합니다.

```sh
docker build -t safetalk-response-db .
docker run --rm -e MCP_AUTH_TOKEN -p 127.0.0.1:8002:8002 safetalk-response-db
```

- **기본 데이터** · 이미지에 빌드 시점의 Excel이 포함됩니다.
- **외부 데이터** · `input/db.xlsx`를 준비하고 이미지 이름 앞에 `-v "$PWD/input:/app/data:ro"`를 추가합니다.
- **권한** · 컨테이너 UID 10001에 원본 읽기와 요약 디렉터리 쓰기 권한이 필요합니다.
- **상태 확인** · `/health`는 프로세스, `/ready`는 데이터 상태를 확인합니다. 최초 로딩 실패 시 `503 unavailable`, 이전 캐시 사용 시 `503 stale`을 반환합니다.

```sh
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
```

</details>
