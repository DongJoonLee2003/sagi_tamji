import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app import checks
from app.checks import LEVEL_DANGER, refang, safe_browsing, verify
from app.main import app
from app.masking import mask_text


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv("GSB_API_KEY", raising=False)
    monkeypatch.delenv("VERIFY_TOKEN", raising=False)
    checks._sb_cache.clear()


# ------------------------------------------------------------ 마스킹

def m(text):
    return mask_text(text)


def test_mask_rrn_card_otp_password_email():
    r = m("주민번호 900101-1234567, 카드 1234-5678-9012-3456 CVC 123, "
          "인증번호 482913 알려줬어요. 비밀번호는 abc1234! 이메일 hong@example.com")
    t = r["masked_text"]
    for raw in ["900101-1234567", "1234-5678-9012-3456", "123,", "482913", "abc1234!", "hong@example.com"]:
        assert raw not in t, raw
    assert {"rrn", "card", "cvc", "otp", "password", "email"} <= set(r["found"])
    assert "인증번호 [인증번호]" in t and "[주민번호]" in t


def test_mask_keeps_scam_clues():
    text = ("[국민건강보험공단] 환급금 확인 http://nhis-refund.top 문의 070-1234-5678 "
            "수수료는 국민은행 123-456-7890123 으로 입금")
    r = m(text)
    assert r["masked_text"] == text and r["masked_count"] == 0


def test_mask_no_false_positive():
    for text in ["비밀번호 변경하세요", "비밀번호를 입력하라는 링크", "인증번호 6자리를 보내래요",
                 "인증번호 요청 1588-1234 로 전화", "2026년 12월 8일 오후 3시", "http://kbstar.com@evil.top/login"]:
        assert m(text)["masked_text"] == text, text


def test_mask_rrn_needs_real_date_and_card_needs_context():
    assert m("1234561234567")["masked_count"] == 0          # 13월이 없으니 주민번호 아님
    assert m("계좌 4111111111111111 로 입금")["masked_count"] == 0   # '카드'가 없으면 계좌일 수 있어 그대로
    assert m("카드번호 4111111111111111")["found"] == {"card": 1}


def test_mask_is_deterministic():
    s = "OTP 123456, 주민번호 8501012345678"
    assert m(s) == m(s)


# ------------------------------------------------------------ 주소 정리

def test_refang_and_defanged_input():
    assert refang("hxxp://nhis-refund[.]top") == "http://nhis-refund.top"
    r = asyncio.run(verify(urls="hxxps://nhis-refund[.]top/a", org="건강보험공단"))
    assert r["urls"][0]["host"] == "nhis-refund.top"
    assert r["level"] == LEVEL_DANGER


def test_defang_output_only_for_suspicious_hosts():
    r = asyncio.run(verify(org="건강보험공단", urls="http://nhis-refund.top", defang=True))
    s = r["summary"]
    assert "nhis-refund[.]top" in s and "nhis-refund.top" not in s
    assert "nhis.or.kr" in s                      # 공식 주소 안내는 그대로
    assert "https://www.boho.or.kr" in s          # 조회 안내 링크도 그대로


def test_text_is_masked_before_extraction():
    r = asyncio.run(verify(text="주민번호 900101-1234567 보냈어요. 링크 http://nts-refund.click"))
    assert r["masked"] == {"rrn": 1}
    assert not any("1234567" in p["input"] for p in r["phones"])


# ------------------------------------------------------------ Safe Browsing

def _client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_sb_key_in_header_retry_and_cache(monkeypatch):
    monkeypatch.setenv("GSB_API_KEY", "k-secret")
    calls = []

    def handler(req: httpx.Request):
        calls.append(req)
        assert "k-secret" not in str(req.url)            # 키는 주소에 없다
        assert req.headers["x-goog-api-key"] == "k-secret"
        if len(calls) == 1:
            return httpx.Response(503)                  # 첫 시도 실패 → 재시도
        return httpx.Response(200, json={"matches": [
            {"threat": {"url": "http://bad.example/"}, "threatType": "SOCIAL_ENGINEERING"}]})

    async def go():
        async with _client(handler) as c:
            a = await safe_browsing(["http://bad.example/", "http://ok.example/"], c)
            b = await safe_browsing(["http://bad.example/", "http://ok.example/"], c)  # 캐시
            return a, b

    a, b = asyncio.run(go())
    assert a["status"] == "ok" and a["matches"] == {"http://bad.example/": ["SOCIAL_ENGINEERING"]}
    assert b["matches"] == a["matches"] and b.get("cached")
    assert len(calls) == 2


def test_sb_bad_key_is_error_without_retry(monkeypatch):
    monkeypatch.setenv("GSB_API_KEY", "k")
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(403)

    async def go():
        async with _client(handler) as c:
            return await safe_browsing(["http://x.example/"], c)

    r = asyncio.run(go())
    assert r["status"] == "error" and r["error"] == "HTTP 403" and len(calls) == 1


def test_sb_site_root_match_flags_deep_path(monkeypatch):
    monkeypatch.setenv("GSB_API_KEY", "k")

    def handler(req):
        return httpx.Response(200, json={"matches": [
            {"threat": {"url": "http://phish.example/"}, "threatType": "SOCIAL_ENGINEERING"}]})

    async def go():
        async with _client(handler) as c:
            return await verify(urls="http://phish.example/deep/login?id=1", client=c)

    r = asyncio.run(go())
    assert "url_safe_browsing" in {s["code"] for s in r["signals"]}
    assert r["level"] == LEVEL_DANGER


def test_sb_error_does_not_change_level(monkeypatch):
    monkeypatch.setenv("GSB_API_KEY", "k")

    async def go():
        async with _client(lambda req: httpx.Response(500)) as c:
            return await verify(urls="https://www.nhis.or.kr/", org="국민건강보험공단", client=c)

    r = asyncio.run(go())
    assert r["safe_browsing_status"] == "error"
    assert r["level"] == checks.LEVEL_NONE
    assert "수행되지 않았습니다" in r["summary"]


# ------------------------------------------------------------ HTTP

def test_http_mask_and_health_detail(monkeypatch):
    c = TestClient(app)
    res = c.post("/mask", json={"text": "인증번호 123456"})
    assert res.json()["masked_text"] == "인증번호 [인증번호]"
    assert c.get("/mask", params={"text": "OTP 9999", "format": "text"}).text == "OTP [인증번호]"
    monkeypatch.setenv("GSB_API_KEY", "secret-value")
    d = c.get("/health?detail=1")
    assert d.json() == {"ok": True, "safe_browsing_configured": True, "token_required": False}
    assert "secret-value" not in d.text
    monkeypatch.setenv("VERIFY_TOKEN", "t")
    assert c.post("/mask", json={"text": "x"}).status_code == 401


def test_http_get_defang():
    c = TestClient(app)
    res = c.get("/verify?format=text&defang=1&org=건강보험공단&url=http://nhis-refund.top/a")
    assert "nhis-refund[.]top" in res.text
