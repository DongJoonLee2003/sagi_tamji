import asyncio

import pytest
from fastapi.testclient import TestClient

from app.checks import LEVEL_CAUTION, LEVEL_DANGER, LEVEL_NONE, match_org, registrable_domain, verify
from app.main import app


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    monkeypatch.delenv("GSB_API_KEY", raising=False)
    monkeypatch.delenv("VERIFY_TOKEN", raising=False)


def run(**kw):
    return asyncio.run(verify(**kw))


def codes(r):
    return {s["code"] for s in r["signals"]}


def test_registrable_domain():
    assert registrable_domain("www.nhis.or.kr") == "nhis.or.kr"
    assert registrable_domain("a.b.kbstar.com") == "kbstar.com"


def test_org_alias_longest_wins():
    assert match_org("건보공단")["name"] == "국민건강보험공단"
    assert match_org("건강보험심사평가원 직원")["name"] == "건강보험심사평가원"
    assert match_org("") is None


def test_scenario_delivery_smishing():
    r = run(text="[CJ대한통운] 주소지 불명으로 반송 예정. 주소 확인: http://cjlogistics-kr.top/a", org="CJ대한통운")
    assert r["level"] == LEVEL_DANGER
    assert {"url_impersonation", "url_suspicious_tld"} <= codes(r)


def test_scenario_public_org_wrong_phone():
    r = run(org="건강보험공단", phones="02-1234-5678")
    assert "phone_not_official" in codes(r)
    assert r["level"] in {LEVEL_CAUTION, LEVEL_DANGER}
    assert "1577-1000" in r["summary"]


def test_scenario_loan_account():
    r = run(org="KB국민은행", phones="070-1234-5678",
            text="저금리 대환대출 가능. 기존 대출 상환금은 아래 계좌로 입금하세요 123-456-7890123")
    assert r["level"] == LEVEL_DANGER
    assert {"account_bank_org", "phone_070", "phone_not_official"} <= codes(r)
    assert r["accounts"][0]["masked"].endswith("0123")
    assert "7890123" not in r["summary"]


def test_public_org_account():
    r = run(org="검찰", accounts="110-123-456789")
    assert "account_public_org" in codes(r)


def test_official_url_is_not_flagged():
    r = run(urls="https://www.nhis.or.kr/nhis/index.do", org="국민건강보험공단")
    assert r["level"] == LEVEL_NONE
    assert r["notes"]


def test_lookalike():
    assert codes(run(urls="kbstarr.com/login")) & {"url_lookalike", "url_impersonation"}
    assert "url_lookalike" in codes(run(urls="nhls.or.kr"))


def test_no_double_count_and_2char_org():
    r = run(text="[검찰] 사건 조회 http://spo-case.xyz 계좌 110-222-333333 입금")
    assert r["org"]["name"] == "검찰청"
    assert "account_public_org" in codes(r)
    assert "url_not_official_for_org" not in codes(r)  # 이미 사칭으로 잡힌 주소는 중복 감점 없음
    assert run(text="우리 아들이 하나만 사 달래요")["org"] is None


def test_short_brand_token_and_inferred_org():
    r = run(text="[국세청] 환급금 조회 http://nts-refund.click")
    assert r["org"]["name"] == "국세청" and r["org"]["inferred_from_text"]
    assert "url_impersonation" in codes(r)
    assert r["level"] == LEVEL_DANGER
    # 3글자 브랜드가 다른 단어 속에 섞여 있으면 잡지 않는다
    assert "url_impersonation" not in codes(run(urls="https://www.ventsupply.com"))


def test_same_input_same_output():
    a = run(org="우체국", text="우체국 택배 미수령 http://epost-delivery.xyz 확인바람")
    b = run(org="우체국", text="우체국 택배 미수령 http://epost-delivery.xyz 확인바람")
    a.pop("summary"); b.pop("summary")
    assert a == b


def test_list_like_strings():
    r = run(urls="['http://1.2.3.4/x', 'nhis-pay.shop']", phones="['+1 555 123 4567']")
    assert {"url_ip_host", "url_impersonation", "phone_international"} <= codes(r)


def test_http_get_url_last_with_ampersand():
    c = TestClient(app)
    res = c.get("/verify?org=건강보험공단&phone=02-111-2222&url=http://nhis-refund.top/a?b=1&c=2")
    assert res.status_code == 200
    body = res.json()
    assert body["urls"][0]["input"] == "http://nhis-refund.top/a?b=1&c=2"
    assert body["level"] == LEVEL_DANGER


def test_http_text_format_and_token(monkeypatch):
    monkeypatch.setenv("VERIFY_TOKEN", "t0k")
    c = TestClient(app)
    assert c.get("/verify?org=검찰").status_code == 401
    res = c.get("/verify?token=t0k&format=text&org=검찰&account=1234567890")
    assert res.status_code == 200 and res.text.startswith("[검증 결과]")


def test_post_and_health():
    c = TestClient(app)
    assert c.get("/health").text == "ok"
    res = c.post("/verify", json={"text": "국세청 환급금 http://nts-refund.click"})
    assert res.json()["level"] in {LEVEL_CAUTION, LEVEL_DANGER}


def test_mcp_tool_listing():
    with TestClient(app) as c:
        res = c.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            headers={"Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
        )
        assert res.status_code == 200, res.text
        assert "verify_suspicious_info" in res.text
