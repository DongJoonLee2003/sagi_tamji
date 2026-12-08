
# SafeTalk | Fraud Pattern DB MCP

## 1. 개발 목적

사용자가 입력한 사기 의심 메시지와 기존 사기 수법을
비교하여 메인 에이전트의 판단 근거를 제공하는 MCP 서버.

사기 여부를 직접 확정하지 않으며, 기존 수법과의
관련성이 부족한 경우 실시간 추가 검색을 권고한다.

## 2. 데이터 구축 기준

- 경찰청 ECRM 공식 사이버범죄 분류 체계 활용
- 국내외 학술 논문 및 공신력 있는 연구보고서 참고
- 공공기관의 사기 예방 및 대응 자료 활용
- 메시지 기반 분석이 가능한 수법 중심으로 선정
- 몸캠피싱, 파밍, 메모리해킹은 핵심 탐지 범위에서 제외

현재 Supabase에 총 15개의 사기 수법 패턴 등록.

공식 분류 기준:
https://ecrm.police.go.kr/minwon/crs/quick/cyber1

학술적 근거는 별도 구축 근거 문서에서 관리한다.

## 3. 기술 스택

- Language: Python 3.12
- MCP Framework: FastMCP
- Database: Supabase (PostgreSQL)
- API Client: HTTPX
- Transport: Streamable HTTP
- Deployment: Docker / Kakao AI Factory
- Version Control: GitHub

## 4. 시스템 구조

사용자 입력
→ 상황 판단 및 정보 구조화
→ 메인 에이전트
→ Fraud Pattern DB MCP
→ Supabase DB 조회
→ 검색 결과 반환
→ 메인 에이전트 종합 판단

## 5. MCP 도구 명세

### search_fraud_patterns

기존 사기 수법과 사용자 입력의 관련성을 분석한다.

입력 변수:

| 변수 | 타입 | 설명 |
|---|---|---|
| query | string | 개인정보가 제거된 검색어 |
| limit | integer | 그룹별 최대 반환 개수 (기본값 3) |

출력 변수:

| 변수 | 설명 |
|---|---|
| status | 검색 상태 |
| strong_matches | 관련성이 높은 사기 수법 |
| weak_matches | 관련성이 낮은 참고 후보 |
| needs_external_search | 추가 검색 권고 여부 |
| notice | 검색 결과 해석 시 유의사항 |

반환 상태:

- strong_match: 관련성 높은 기존 수법 존재
- weak_match: 일부 특징만 일치
- no_match: 일치하는 기존 수법 없음
- db_error: 데이터베이스 조회 실패

### get_fraud_pattern

사기 수법 ID를 기반으로 상세 정보를 조회한다.

입력 변수:

| 변수 | 타입 | 설명 |
|---|---|---|
| pattern_id | string | 사기 수법 고유 ID |

반환 상태:

- found: 상세 수법 조회 성공
- not_found: 조회 대상 없음
- db_error: 데이터베이스 조회 실패

## 6. 검색 알고리즘

필드별 가중치 기반 키워드 검색을 사용한다.

| 일치 조건 | 가중치 |
|---|---:|
| 세부 사기 수법 | 5 |
| 접근 명분 | 3 |
| 기타 위험 신호 및 키워드 | 2 |
| 공통 단어 | 1 |

총점 5점 이상이며 핵심 키워드가 2개 이상
일치하는 경우 strong_match 후보로 분류한다.

그 외 일치 결과는 weak_match 후보로 보존한다.

검색 점수는 사기 확률이 아니며,
가중치는 초기 테스트 기반의 자체 설정값이다.

## 7. 메인 에이전트 연동

주요 연동 모듈:

- assess_scam: 사기 가능성 분석
- provide_information: 기존 사기 수법 정보 제공
- fallback: 기존 수법과 불일치하는 사례 추가 확인

weak_match 또는 no_match 발생 시
실시간 뉴스 및 공식 자료 검색을 권고한다.

긴급 피해 대응은 DB 검색보다 우선한다.

## 8. 데이터베이스 구조

### fraud_patterns

기존 사기 수법 저장 및 검색용 테이블.

### fraud_candidates

신규 사기 수법 후보 저장 및 검수용 테이블.

신규 수법 등록 및 승인 기능은 별도 개발 대상으로,
현재 MCP는 기존 수법 조회 전용이다.

## 9. 개인정보 및 보안

- Supabase 읽기 전용 접근 권한 사용
- 활성화된 사기 수법만 조회
- API 키는 서버 환경변수로 관리
- 사용자 원문 및 개인정보를 DB에 저장하지 않음
- 신규 수법 자동 승인 기능 제공하지 않음

## 10. 환경변수

SUPABASE_URL
SUPABASE_PUBLISHABLE_KEY
PORT=8000

실제 API 키는 GitHub에 업로드하지 않는다.

## 11. 테스트 현황

- 택배 배송 사칭 검색: 성공
- 중고거래 사기 검색: 성공
- 공연 티켓 사기 검색: 성공
- 낮은 관련성 후보 분리: 확인
- 추가 검색 필요 여부 반환: 확인
- 상세 조회 및 메인 Agent 통합 테스트: 추가 확인 필요

## 12. 개발 현황

기존 사기 수법 검색 MCP 구현 및 배포 완료.

향후 개발:
- 신규 수법 후보 등록 MCP
- 신규 수법 검수 및 승인
- 검색 알고리즘 성능 개선
- 메인 에이전트 통합 검증

## 13. 유의사항

기존 사기 수법과 일치하지 않는다는 이유만으로
안전하다고 판단해서는 안 된다.

최종 판단은 메인 에이전트가 공식 자료,
실시간 검색 및 검증 도구 결과를 종합하여 수행한다.
