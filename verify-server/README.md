# 안심톡 검증 서버 (verify-server)

사기 의심 메시지 속 **URL·전화번호·계좌·사칭 기관**을 규칙으로 검증하는 작은 API 서버입니다.
Be My Agent 빌더의 **API 요청 카드**(또는 MCP 도구)로 불러 씁니다.

- 판정은 전부 코드 규칙으로 계산 → 같은 입력이면 항상 같은 결과
- 외부 호출: Google Safe Browsing(키가 있을 때만), 단축 URL 펼치기(단축 URL 서비스 주소에만 요청)
- 전화번호·계좌는 외부 조회 없이 **경찰청·더치트 조회 안내**만 돌려줌 (더치트 공개 API 없음, 크롤링 안 함)
- 결과 등급: `위험`(점수 5 이상) / `주의`(2~4) / `확인된 위험 신호 없음`(0~1)

## 엔드포인트

| 방식 | 주소 | 용도 |
|---|---|---|
| GET | `/health` | 상태 확인 |
| GET | `/verify?org=..&phone=..&account=..&url=..` | 빌더 API 요청 카드(URL 모드). **`url`은 반드시 맨 끝**에 두세요. |
| POST | `/verify` (JSON `{"urls":[],"phones":[],"accounts":[],"org":"","text":""}`) | cURL 모드나 다른 클라이언트 |
| GET/POST | `/mask` (`text=` 또는 JSON `{"text":""}`) | 개인정보 마스킹. `format=text`면 가린 글만 돌려줌 |
| GET | `/health?detail=1` | Safe Browsing 키·토큰이 **설정됐는지만** 확인 (값은 안 보여 줌) |
| POST | `/mcp` | MCP(Streamable HTTP). 도구 `verify_suspicious_info`, `mask_personal_info` |

- `format=text`를 붙이면 JSON 대신 **바로 모델에 넣을 수 있는 한국어 요약**만 돌려줍니다.
- `defang=1`을 붙이면 요약 속 **의심 주소만** `hxxp://nhis-refund[.]top`처럼 눌러도 열리지 않게 바꿉니다.
  공식 주소·조회 안내 링크는 그대로 둡니다. 빌더 안전 필터에 걸릴 때 시도해 보세요. (MCP 도구는 기본으로 켜짐)
- 입력에 `hxxp://…[.]…`처럼 무력화된 주소가 와도 원래 주소로 되돌려 검사합니다.

### 마스킹 규칙 (`/mask`, 그리고 `text` 검증 시 자동 적용)
| 구분 | 대상 | 처리 |
|---|---|---|
| 항상 가림 | 주민·외국인등록번호(실제 날짜일 때), 카드번호(4-4-4-4, 또는 '카드' 뒤 Luhn 통과 번호), CVC, 여권, 운전면허, 인증번호·OTP, 비밀번호 | `[주민번호]`, `[인증번호]` 등으로 바꿈 |
| 사용자 정보 | 이메일 | `[이메일]` |
| 가리지 않음 | 사기범 전화번호, 입금 요구 계좌, URL, 사칭 기관명 | 검증에 필요해 그대로 둠 |

- "비밀번호 변경하세요"처럼 값이 없는 문장, "인증번호 6자리" 같은 안내는 가리지 않습니다.
- 이름·주소는 규칙으로 정확히 찾기 어려워 대상에서 뺐습니다. 필요하면 LLM 단계에서 처리하세요.

### Safe Browsing
- 키는 요청 주소가 아니라 `X-Goog-Api-Key` 헤더로 보냅니다. 로그에 키가 남지 않습니다.
- 네트워크 오류·5xx·429는 한 번 더 시도합니다. 400·403(키·설정 오류)은 바로 `error`로 표시합니다.
- 같은 주소 결과는 5분간 저장해 다시 묻지 않습니다(`SB_CACHE_SECONDS`). 입력한 주소와 그 사이트 첫 화면 주소를 함께 조회합니다.
- 조회에 실패해도 다른 규칙의 판정은 그대로이고, 요약에 "조회가 수행되지 않았다"고 적습니다.
- 값은 `a, b` / `['a','b']` / 반복 파라미터 모두 받습니다. `없음`, `null`은 무시합니다.
- `text`(원문)를 주면 빠진 URL·번호·계좌를 규칙으로 자동 추출하고, `org`가 없으면 원문에서 기관명을 찾습니다.

## Render 배포

1. 이 `verify-server` 폴더를 GitHub 저장소로 올립니다. `.venv`는 `.gitignore`로 빠집니다.
2. Render → **New → Blueprint** → 저장소를 고르면 `render.yaml`대로 만들어집니다.
   직접 만들 경우 **New → Web Service** 설정:
   - Runtime: Python, Region: Singapore
   - Build: `pip install -r requirements.txt`
   - Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Health Check Path: `/health`
3. Environment에 비밀값을 넣습니다. 코드나 기획서에는 절대 쓰지 마세요.
   - `GSB_API_KEY`: Google Cloud Console → Safe Browsing API 사용 설정 → API 키
   - `VERIFY_TOKEN`: 아무 긴 임의 문자열. 설정하면 호출에 `X-API-Key` 헤더 또는 `token=` 파라미터가 필요합니다.
4. 배포가 끝나면 `https://<서비스이름>.onrender.com/health`가 `ok`인지 확인합니다.

> ⚠️ **무료 플랜은 15분간 호출이 없으면 잠들고, 다음 호출 때 깨어나는 데 수십 초가 걸립니다.**
> 심사 기간(12/15~12/18)에 첫 호출이 시간 초과로 실패할 수 있습니다.
> 심사 기간만 **유료 Starter 플랜**으로 올리는 것을 권장합니다.

## 빌더 카드 연결 (GET 방식)

```
Fraud_Input_Analysis (구조화 출력: urls, phones, accounts, claimed_org 필드)
  → 파서(템플릿) → API 요청 카드(GET) → 유형 변환(Message) → 최종 모델 프롬프트에 {검증결과}로 삽입
```

파서 템플릿 예시 (url은 맨 끝, 토큰은 맨 앞):

```
https://<서비스이름>.onrender.com/verify?token=<VERIFY_TOKEN>&format=text&org={claimed_org}&phone={phones}&account={accounts}&url={urls}
```

- 헤더를 넣을 수 있는 cURL 모드라면 토큰은 `-H "X-API-Key: ..."`로 보내는 편이 더 안전합니다.
- 응답(`format=text`)은 `[검증 결과] 위험 (점수 N)`으로 시작하는 요약입니다. 최종 모델에는 "이 검증 결과의 등급을 바꾸지 말고 쉬운 말로 설명하라"고 지시하세요.

## 로컬 실행·테스트

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt pytest pytest-asyncio   # macOS/Linux는 .venv/bin/python
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m uvicorn app.main:app --port 8765
```

## 공식 기관 데이터 (`app/data/official.json`)

- 주요 기관 29곳의 대표번호와 도메인 **초안**입니다. 모든 항목이 `"verified": false` 상태입니다.
- **팀원이 각 기관 공식 홈페이지에서 번호와 도메인을 확인한 뒤 `true`로 바꿔 주세요.** 틀린 번호는 오판정을 만듭니다.
- 기관을 추가할 때는 같은 형식(name, category[public/bank/delivery/company], aliases, phones, domains)으로 넣으면 됩니다.
