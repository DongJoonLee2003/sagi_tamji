<img align="right" src="docs/images/logo.png" width="94" alt="안심톡 로고">

# 안심톡

**카카오톡 기반 사기 위험 판단 및 피해 대응 AI 에이전트**<br>
2026 비 마이 에이전트 공모전 · 팀 지문동

[카카오톡 채널](https://pf.kakao.com/_JsxnxmX) · [시스템 구조](#architecture) · [서버별 구현](#servers) · [실행 화면](#examples) · [개발 환경](#setup)

안심톡은 의심스러운 연락을 받았을 때 **무엇이 위험한지, 지금 무엇을 해야 하는지** 카카오톡으로 안내합니다.

- **이 저장소** · 카카오톡 중계 서버 1개와 사기 정보 검색·검증 및 피해 대응 안내를 위한 MCP 서버 5개
- **Be My Agent Builder** · 상황 분석과 답변을 담당하는 에이전트 4개와 조사 절차를 정의한 스킬 3개

## 어떤 문제를 해결하나요?

> “배송기사가 제 이름과 어제 주문한 냉장고까지 알아요. 주소 확인 링크를 눌러도 될까요?”

상대방이 실제 주문 내역을 알고 있으면 사칭인지 판단하기 어렵습니다. 안심톡은 같은 문자라도 사용자가 어디까지 진행했는지에 따라 다르게 안내합니다.

- **링크를 열기 전**에는 의심스러운 점과 배송 여부를 직접 확인하는 방법을 설명합니다.
- **이미 링크를 열었다면** 정보를 입력했거나 앱을 설치했는지 확인하고 필요한 조치를 안내합니다.

<p align="center">
  <img src="docs/images/overview.png" width="460" alt="사기 위험 판단부터 우선 조치와 신고 절차 안내까지"><br>
  <sub>서비스 흐름을 재구성한 그림입니다. 실제 대화는 아래 실행 화면에서 확인할 수 있습니다.</sub>
</p>

<a id="architecture"></a>

## 시스템 구조

```mermaid
flowchart TD
    K["카카오톡 챗봇"] -->|"메시지 전송"| R["카카오 중계 서버"]
    R -->|"입력과 세션 ID"| A
    subgraph Builder["Be My Agent Builder"]
        A["상황 판단"] -->|"위험성 확인"| B["메인"]
        A -->|"추가 피해 우려"| C["긴급 대응"]
        A -->|"절차·후속 질문"| D["질의응답"]
        B --> E["자료 조회 및 답변 작성"]
        C --> E
        D --> E
    end
    E <-->|"스킬에 따라 필요한 도구만 호출"| M["MCP 서버 5개"]
    E -->|"분석 결과"| R
    R -->|"카카오 콜백"| K
```

상황 판단 에이전트는 상대방의 요구와 사용자가 실제로 한 일을 구분한 뒤, 피해 여부와 질문에 따라 답변을 맡을 에이전트를 선택합니다.

| 사용자 질문 | 담당 에이전트 | 먼저 안내하는 내용 |
| --- | --- | --- |
| “은행 직원이 돈을 옮기라는데 믿어도 되나요?” | 메인 | 유사 사례와 공식 경고에서 확인한 위험 신호 |
| “이미 300만 원을 보냈어요.” | 긴급 대응 | 추가 송금 중단과 피해 차단 절차 |
| “신고 화면에서 어디를 눌러요?” | 질의응답 | 현재 단계에서 선택할 항목과 버튼 위치 |

<a id="servers"></a>

## 서버별 구현

### [카카오톡 중계 서버](kakao-server/main.py)

- **대화 맥락 유지** · 같은 사용자의 요청에는 동일한 세션 ID를 붙여 Builder에 전달합니다.
- **사진 전달** · 첨부한 사진의 URL을 `file_path`에 담아 보냅니다.
- **비동기 응답** · FastAPI가 `POST /kakao` 요청을 받으면 콜백 주소를 확인하고, 분석이 끝난 뒤 해당 주소로 답변을 보냅니다.
- **신고 단계 이동** · 사용자가 이전·다음 버튼을 누르면 세션에 저장한 신고 안내 화면을 불러옵니다.

### 스킬별 MCP 서버 활용

**1. 사기 사례 조사와 의심 정보 검증**

- [사기 유형 DB](fraud-db-mcp/)에서 상대방의 접근 방식과 요구가 비슷한 사례를 먼저 찾습니다.
- 사례가 부족하면 [외부 검색 서버](fraud-search-mcp/)가 네이버·X·Brave를 동시에 검색하고, 중복 링크를 제거한 뒤 관련도순으로 정리합니다.
- [검증 서버](verify-server/)는 URL의 위험 신호를 분석하고 전화번호와 계좌번호를 확인할 수 있는 조회 경로를 안내합니다.

**2. 피해 대응 방법 조사**

- [피해 대응 DB](response-db-mcp/)에서 8개 분류로 정리한 87개 조치 중 상황에 맞는 후보를 찾습니다.
- 조치별 적용 조건과 실행 절차, 담당 기관, 공식 근거를 함께 확인합니다.

**3. 신고 화면 조회**

- [ECRM 안내 서버](ecrm-photo-mcp/server.py)에서 경찰청 사이버범죄 신고시스템(ECRM)의 실제 화면과 설명을 피해 유형과 신고 단계에 맞춰 가져옵니다.

<a id="examples"></a>

## 카카오톡 실행 화면

각 사례를 펼치면 실제 질문과 답변을 볼 수 있습니다. 캡처에 포함된 의심 주소에는 접속하지 마세요.

<details>
<summary><strong>모바일 · ECRM 신고 안내</strong> · 신고 전 조치부터 신고 버튼 선택까지</summary>

카카오톡에서 **이전 단계**와 **다음 단계**를 눌러 신고 화면과 설명을 다시 볼 수 있습니다.

| ① 신고 전 긴급 조치 | ② ECRM 접속 | ③ 신고하기 선택 |
| :---: | :---: | :---: |
| ![카드 결제 피해 관련 긴급 대응 안내](docs/images/ecrm-1.png) | ![공식 사이트 주소와 첫 화면](docs/images/ecrm-2.png) | ![신고하기 버튼과 확인 창 위치](docs/images/ecrm-3.png) |

</details>

<details>
<summary><strong>PC · 배송 사칭 의심</strong> · 이름과 주문 상품을 아는 사람이 주소 확인을 요구했어요.</summary>

상대방이 주문 정보를 알고 있어도 사칭을 의심할 만한 이유와 쇼핑몰에서 배송을 확인하는 방법을 설명합니다.

![배송 주소 확인 문자에 대한 질문과 분석](docs/images/delivery.png)
![배송 사칭 판단 근거와 참고 출처, 후속 질문](docs/images/delivery-answer.png)

</details>

<details>
<summary><strong>PC · 투자 사기 의심</strong> · 30만 원을 넣고 수익을 봤는데 이번엔 500만 원을 더 넣으래요.</summary>

추가 입금을 멈추도록 먼저 안내한 뒤, 처음 30만 원을 어떻게 보냈는지 묻습니다.

![SNS 투자 권유와 추가 입금 요구에 대한 대화](docs/images/investment.png)
![긴급 대응 순서와 입금 방식 확인 질문](docs/images/investment-answer.png)

</details>

<details>
<summary><strong>PC · 건강보험 환급금 사칭</strong> · 문자를 받았는데 아직 링크는 누르지 않았어요.</summary>

문자 속 주소가 건강보험공단의 공식 주소와 어떻게 다른지 설명하고, 공단에 직접 확인하는 방법을 안내합니다.

![건강보험 환급금 문자에 대한 질문과 분석](docs/images/refund.png)
![주소 검증 결과와 위험 신호, 판단 근거](docs/images/refund-answer.png)

</details>

<details>
<summary>카카오톡 채널과 QR 코드</summary>

1. [안심톡 채널](https://pf.kakao.com/_JsxnxmX)을 열거나 QR 코드를 스캔해 채팅을 시작하세요.
2. 이름과 계좌번호 등 개인정보를 가리고, 상대방이 요구한 일과 이미 한 일을 구분해 적어 주세요.

<p align="center">
  <a href="https://pf.kakao.com/_JsxnxmX"><img src="docs/images/channel.png" height="115" alt="카카오톡 안심톡 채널"></a>
  <img src="docs/images/qr.png" height="115" alt="안심톡 카카오톡 채널 QR 코드">
</p>

</details>

<a id="setup"></a>

## 개발 환경

- **개별 서버 실행** · 로컬에서는 Python 3.12를 사용합니다. MCP 서버는 Docker로도 실행할 수 있습니다.
- **카카오톡 연동** · Builder에 MCP 서버를 연결한 뒤, 중계 서버에 에이전트 호출 주소와 API 키를 설정합니다.

<details>
<summary>카카오 중계 서버 실행 및 연동</summary>

실행 전에 다음 환경변수를 설정하세요. API 키는 저장소에 커밋하지 마세요.

- `AGENT_URL` · Builder에서 발급한 에이전트 호출 주소
- `AGENTBUILDER_API_KEY` · 에이전트 호출용 API 키

```sh
cd kakao-server
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8080
```

- **상태 확인** · 로컬 서버의 `GET /` 응답을 확인합니다.
- **챗봇 연결** · 카카오톡 챗봇에 외부에서 접근 가능한 HTTPS 서버의 `POST /kakao` 경로를 등록합니다.
- **콜백 설정** · AI 챗봇 콜백을 활성화합니다. 콜백 주소가 없으면 중계 서버가 에이전트를 호출하지 않습니다.

</details>

<details>
<summary>MCP 서버별 설정 · Docker 실행 · 테스트</summary>

서버마다 MCP 버전이 달라 가상환경이나 컨테이너를 분리합니다. Docker 빌드 컨텍스트는 각 서버 디렉터리입니다.

- [사기 유형 DB](fraud-db-mcp/README.md) · `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` 설정
- [사기 사례 검색](fraud-search-mcp/README.md) · 사용할 검색 API의 키 설정
- [검증 서버](verify-server/README.md) · MCP 1.x 사용, Google Safe Browsing 연동 시 키 설정
- [피해 대응 DB](response-db-mcp/README.md) · Excel 원본과 요약 데이터 경로 확인
- [ECRM 안내](ecrm-photo-mcp/) · [신고 화면 이미지](https://github.com/DongJoonLee2003/sagi_tamji/tree/assets/ecrm-guide-images/ecrm_guide_images)를 직접 참조하므로 브랜치와 경로 유지

저장소 루트에서 ECRM 서버를 실행하는 예시입니다.

```sh
docker build -t ansim-ecrm ./ecrm-photo-mcp
docker run --rm -p 127.0.0.1:8004:8000 ansim-ecrm
```

**테스트**

- `fraud-search-mcp`, `response-db-mcp`, `verify-server`의 각 개발 환경에서 해당 디렉터리로 이동해 `python -m pytest -q`를 실행합니다.
- 검색 서버와 피해 대응 DB의 HTTP 테스트를 실행하려면 로컬 포트를 열 수 있어야 합니다.

</details>
