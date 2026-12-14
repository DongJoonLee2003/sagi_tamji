# 안심톡 (SafeTalk)

사기 의심 메시지를 분석하고 사용자의 피해 상황에 맞춰 대응 절차와 신고 화면을 안내하는 서비스입니다.

| 디렉터리 | 역할 | 실행 위치 |
| --- | --- | --- |
| [kakao-server](kakao-server/) | 카카오톡 요청과 에이전트 응답 중계 | POST /kakao |
| [fraud-search-mcp](fraud-search-mcp/) | 유사 사기 사례 및 공식 경고 검색 | 컨테이너 8000 |
| [fraud-db-mcp](fraud-db-mcp/) | Supabase 사기 유형 조회 | 컨테이너 8000 |
| [verify-server](verify-server/) | URL·전화번호 등 의심 정보 검증 | 컨테이너 8000 |
| [response-db-mcp](response-db-mcp/) | 피해 대응 조치와 담당 기관 조회 | 컨테이너 8002 |
| [ecrm-photo-mcp](ecrm-photo-mcp/) | ECRM 신고 단계별 화면 안내 | 컨테이너 8000 |

## 로컬 실행

서비스마다 의존성과 MCP 버전이 다르므로 개별 가상환경 또는 컨테이너를 사용합니다. 환경 변수는 각 서비스의 README와 .env.example을 참고하고 키는 커밋하지 않습니다.

카카오 중계 서버는 AGENT_URL과 AGENTBUILDER_API_KEY를 환경에 설정한 뒤 실행합니다.

```sh
cd kakao-server
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8080
```

Docker 빌드 컨텍스트는 각 서버 폴더입니다. 여러 서버를 함께 실행할 때는 호스트 포트를 다르게 지정합니다. 예를 들어 ECRM 서버는 저장소 루트에서 다음과 같이 실행합니다.

```sh
docker build -t safetalk-ecrm ./ecrm-photo-mcp
docker run --rm -p 127.0.0.1:8004:8000 safetalk-ecrm
```

사기 유형 DB에는 SUPABASE_URL과 SUPABASE_PUBLISHABLE_KEY가 필요합니다. ECRM 이미지는 assets/ecrm-guide-images 브랜치의 ecrm_guide_images/ 경로를 직접 참조하므로 브랜치와 경로를 유지합니다.

## 테스트

각 서비스의 개발 의존성을 설치한 환경에서 해당 디렉터리로 이동해 `python -m pytest -q`를 실행합니다. 검색 및 대응 DB의 HTTP 테스트에는 로컬 포트 바인딩이 필요합니다. 검증 서버는 requirements.txt에 지정된 MCP 1.x 환경에서 테스트합니다.
