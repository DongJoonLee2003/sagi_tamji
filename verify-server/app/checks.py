"""안심톡 검증 로직.

판정은 전부 규칙(코드)으로 정해서, 같은 입력에는 항상 같은 결과가 나오게 한다.
외부 호출은 두 가지뿐이다.
  - Google Safe Browsing 조회 (키가 없으면 건너뜀)
  - 단축 URL 펼치기 (단축 URL 서비스 주소에만 요청을 보냄)
전화번호·계좌는 외부에 조회하지 않고, 공식 조회 창구 안내만 돌려준다.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx

from .masking import mask_text

# httpx 는 INFO 로그에 요청 주소를 남긴다. 키가 로그에 찍히지 않도록 경고 이상만 남긴다.
logging.getLogger("httpx").setLevel(logging.WARNING)

DATA = json.loads((Path(__file__).parent / "data" / "official.json").read_text(encoding="utf-8"))
ORGS: list[dict] = DATA["orgs"]
SHORTENERS = set(DATA["shorteners"])
SUSPICIOUS_TLDS = set(DATA["suspicious_tlds"])

KR_SECOND_LEVEL = {"co", "or", "go", "ac", "ne", "re", "pe", "mil", "hs", "ms", "es", "sc", "kg"}
OFFICIAL_DOMAINS: dict[str, dict] = {d: org for org in ORGS for d in org["domains"]}

LEVEL_DANGER = "위험"
LEVEL_CAUTION = "주의"
LEVEL_NONE = "확인된 위험 신호 없음"

HTTP_TIMEOUT = float(os.environ.get("HTTP_TIMEOUT", "3"))
SB_TIMEOUT = float(os.environ.get("SB_TIMEOUT", "4"))
SB_CACHE_SECONDS = int(os.environ.get("SB_CACHE_SECONDS", "300"))


# ---------------------------------------------------------------- 입력 정리

_REFANG = [
    (re.compile(r"\bhxxp(s?)", re.I), r"http\1"),
    (re.compile(r"\[\s*(?:\.|dot)\s*\]|\(\s*(?:\.|dot)\s*\)|\{\s*\.\s*\}", re.I), "."),
    (re.compile(r"\[\s*:\s*\]"), ":"),
    (re.compile(r"\[\s*/\s*\]"), "/"),
]


def refang(s: str) -> str:
    """'hxxp://nhis-refund[.]top'처럼 무력화해 둔 주소를 원래 형태로 되돌린다."""
    for pat, rep in _REFANG:
        s = pat.sub(rep, s)
    return s


def defang_hosts(text: str, hosts: list[str]) -> str:
    """글 속의 지정한 주소만 눌러도 열리지 않는 형태로 바꾼다 (hxxp://example[.]com).
    공식 조회 사이트 주소처럼 안내용 링크는 건드리지 않는다."""
    for host in sorted({h for h in hosts if h}, key=len, reverse=True):
        safe = host.replace(".", "[.]")
        text = re.sub(
            r"(https?)(://)" + re.escape(host) + r"|(?<![\w.\[])" + re.escape(host) + r"(?![\w-])",
            lambda m: ("hxxp" + m.group(1)[4:] + m.group(2) if m.group(1) else "") + safe,
            text,
            flags=re.I,
        )
    return text


_SPLIT = re.compile(r"[\s|]+|,\s*")
_STRIP = "[]()'\"<>{}"


def split_values(values: list[str] | str | None) -> list[str]:
    """'a, b', "['a', 'b']", 반복 파라미터 등 어떤 형태로 와도 값 목록으로 바꾼다."""
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    out: list[str] = []
    for v in values:
        for tok in _SPLIT.split(refang(v or "")):
            tok = tok.strip(_STRIP).strip()
            if tok and tok.lower() not in {"none", "null", "없음", "n/a"} and tok not in out:
                out.append(tok)
    return out


_URL_IN_TEXT = re.compile(r"(?:https?://|www\.)[^\s<>\"']+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}(?:/[^\s<>\"']*)?", re.I)
_PHONE_IN_TEXT = re.compile(r"(?:\+\d{1,3}[\s-]?)?\(?0\d{1,2}\)?[\s.-]?\d{3,4}[\s.-]?\d{4}|\b1\d{3}[\s.-]?\d{4}\b|\b00\d{3,}[\d\s-]{6,}")
_ACCOUNT_IN_TEXT = re.compile(r"(?:계좌|입금|송금|이체|상환)[^\d]{0,15}(\d[\d-]{8,20}\d)")


def extract_from_text(text: str) -> dict[str, list[str]]:
    """원문에서 URL·전화번호·계좌번호를 규칙으로 뽑는다 (구조화 출력이 놓친 것 보완용)."""
    text = refang(text or "")
    accounts = [m.group(1) for m in _ACCOUNT_IN_TEXT.finditer(text)]
    acc_digits = {re.sub(r"\D", "", a) for a in accounts}
    urls = [u.rstrip(".,)") for u in _URL_IN_TEXT.findall(text) if not re.fullmatch(r"[\d.]+", u)]
    phones = [p for p in _PHONE_IN_TEXT.findall(text) if re.sub(r"\D", "", p) not in acc_digits]
    return {"urls": urls, "phones": phones, "accounts": accounts}


# ---------------------------------------------------------------- 결과 구조


@dataclass
class Signal:
    code: str
    points: int
    message: str

    def as_dict(self) -> dict:
        return {"code": self.code, "points": self.points, "message": self.message}


@dataclass
class Report:
    signals: list[Signal] = field(default_factory=list)
    urls: list[dict] = field(default_factory=list)
    phones: list[dict] = field(default_factory=list)
    accounts: list[dict] = field(default_factory=list)
    org: dict | None = None
    notes: list[str] = field(default_factory=list)

    def add(self, code: str, points: int, message: str) -> None:
        if not any(s.code == code and s.message == message for s in self.signals):
            self.signals.append(Signal(code, points, message))


# ---------------------------------------------------------------- 기관

def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "").lower()


def match_org(claimed: str | None) -> dict | None:
    """'건보공단', '국민건강보험공단 콜센터' 같은 표현을 공식 기관과 맞춘다. 가장 긴 별칭이 이긴다."""
    c = _norm(claimed or "")
    if not c:
        return None
    best, best_len = None, 0
    for org in ORGS:
        for alias in [org["name"], *org["aliases"]]:
            a = _norm(alias)
            if len(a) >= 2 and (a in c or (len(c) >= 2 and c in a)) and len(a) > best_len:
                best, best_len = org, len(a)
    return best


_DISTINCT_2CHAR = {"검찰", "경찰", "건보", "농협", "신한", "카뱅", "카톡"}  # 일상 단어와 겹치지 않는 두 글자 이름


def infer_org_from_text(text: str) -> dict | None:
    """기관명이 따로 오지 않았을 때 원문에서 찾는다.
    오탐을 막으려고 3글자 이상 이름과, 일상어와 겹치지 않는 두 글자 이름만 쓴다('우리', '하나'는 제외)."""
    t = _norm(text)
    best, best_len = None, 0
    for org in ORGS:
        for alias in [org["name"], *org["aliases"]]:
            a = _norm(alias)
            if (len(a) >= 3 or a in _DISTINCT_2CHAR) and a in t and len(a) > best_len:
                best, best_len = org, len(a)
    return best


# ---------------------------------------------------------------- URL

def registrable_domain(host: str) -> str:
    labels = host.lower().strip(".").split(".")
    if len(labels) >= 3 and labels[-1] == "kr" and labels[-2] in KR_SECOND_LEVEL:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _brand(domain: str) -> str:
    return domain.split(".")[0]


def official_org_for(host: str) -> dict | None:
    reg = registrable_domain(host)
    if reg in OFFICIAL_DOMAINS:
        return OFFICIAL_DOMAINS[reg]
    return None


def _normalize_url(raw: str) -> str:
    """앞뒤 문장부호를 떼고, 스킴을 붙이고, 호스트를 소문자로 바꾸고, '#' 뒤를 버린다."""
    raw = refang(raw.strip()).strip(" \t\r\n'\"<>()[]{}").rstrip(".,;:!?。")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", raw, re.I):
        raw = "http://" + raw
    try:
        p = urlsplit(raw)
        netloc = p.netloc
        if p.hostname:
            netloc = netloc.replace(netloc.rsplit("@", 1)[-1], netloc.rsplit("@", 1)[-1].lower())
        return urlunsplit((p.scheme.lower(), netloc, p.path or "/", p.query, ""))
    except ValueError:
        return raw


async def expand_short_url(url: str, client: httpx.AsyncClient) -> str | None:
    """단축 URL 서비스 주소에만 HEAD 요청을 보내 Location을 읽는다 (최대 3번).
    단축 서비스가 아닌 주소에는 요청을 보내지 않으므로 임의 주소 접속 위험이 없다."""
    current = url
    for _ in range(3):
        host = (urlsplit(current).hostname or "").lower()
        if host not in SHORTENERS:
            break
        try:
            r = await client.head(current, follow_redirects=False, timeout=HTTP_TIMEOUT)
        except httpx.HTTPError:
            return None if current == url else current
        loc = r.headers.get("location")
        if not loc:
            break
        current = httpx.URL(current).join(loc).__str__()
    return current if current != url else None


def analyze_host(url: str, report: Report, claimed_org: dict | None) -> dict:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    info: dict = {"url": url, "host": host, "registrable": "", "official_org": None}
    if not host:
        return info

    try:
        ipaddress.ip_address(host)
        report.add("url_ip_host", 3, f"주소가 이름 대신 숫자(IP)로 되어 있습니다: {host}")
        return info
    except ValueError:
        pass

    reg = registrable_domain(host)
    info["registrable"] = reg
    if "@" in (parts.netloc or ""):
        report.add("url_at_sign", 3, "주소 안에 '@'가 있어 실제 접속 주소를 숨기는 형태입니다.")
    if "xn--" in host:
        report.add("url_punycode", 3, f"다른 나라 글자로 공식 주소를 흉내 낸 형태(퓨니코드)입니다: {host}")

    official = official_org_for(host)
    if official:
        info["official_org"] = official["name"]
        if claimed_org and official["name"] != claimed_org["name"]:
            report.add("url_org_mismatch", 2,
                       f"{claimed_org['name']}이라고 했지만 링크는 {official['name']}의 주소입니다.")
        else:
            report.notes.append(f"{host} 는 {official['name']}의 공식 주소로 등록된 도메인입니다. "
                                "그래도 문자 속 링크보다 공식 앱이나 직접 검색한 주소로 접속하세요.")
        return info

    if reg.endswith(".go.kr"):
        info["official_org"] = "정부기관(go.kr)"
        report.notes.append(f"{host} 는 정부기관 전용 도메인(go.kr)입니다.")
        return info

    # 공식 주소가 아닌데 기관 이름을 흉내 냈는지
    brand = _brand(reg)
    host_tokens = set(re.split(r"[.\-_]", host))
    before = len(report.signals)
    for off_domain, org in OFFICIAL_DOMAINS.items():
        ob = _brand(off_domain)
        if len(ob) < 3:
            continue
        # 4글자 이상은 주소 어디에 들어 있어도, 3글자(nts, ibk 등)는 '-'나 '.'로 나뉜 한 덩어리일 때만
        if (len(ob) >= 4 and ob in host) or ob in host_tokens:
            report.add("url_impersonation", 4,
                       f"'{org['name']}' 이름({ob})이 들어 있지만 공식 주소({off_domain})가 아닙니다: {host}")
            break
        if len(brand) >= 4 and 0 < _levenshtein(brand, ob) <= 2:
            report.add("url_lookalike", 4,
                       f"공식 주소 {off_domain} 와 철자가 비슷하게 꾸며진 주소입니다: {host}")
            break

    already_flagged = len(report.signals) > before  # 같은 주소를 두 번 감점하지 않는다
    if claimed_org and not already_flagged and not any(registrable_domain(d) == reg for d in claimed_org["domains"]):
        report.add("url_not_official_for_org", 3,
                   f"{claimed_org['name']}의 공식 주소({', '.join(claimed_org['domains'])})가 아닙니다: {host}")

    tld = host.rsplit(".", 1)[-1]
    if tld in SUSPICIOUS_TLDS:
        report.add("url_suspicious_tld", 1, f"피싱에 자주 쓰이는 주소 끝자리(.{tld})입니다.")
    return info


SB_ENDPOINT = "https://safebrowsing.googleapis.com/v4/threatMatches:find"
SB_THREATS = ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE", "POTENTIALLY_HARMFUL_APPLICATION"]
_sb_cache: dict[str, tuple[float, list[str]]] = {}  # url -> (만료 시각, 위협 종류)


def _site_root(url: str) -> str | None:
    """경로가 달라도 같은 사이트가 등록돼 있으면 잡히도록 사이트 첫 화면 주소도 함께 조회한다."""
    p = urlsplit(url)
    if not p.hostname:
        return None
    root = urlunsplit((p.scheme, p.netloc, "/", "", ""))
    return root if root != url else None


async def safe_browsing(urls: list[str], client: httpx.AsyncClient) -> dict:
    """구글 Safe Browsing 조회.
    - 키는 주소(쿼리)가 아니라 헤더로 보낸다: 서버·프록시 로그에 키가 남지 않게
    - 네트워크 오류·5xx·429 는 한 번 더 시도한다
    - 결과를 잠시(기본 5분) 저장해 같은 주소는 다시 묻지 않는다: 할당량 절약, 재실행 결과 일관
    반환 status: ok / skipped(키 없음) / no_urls / error"""
    key = os.environ.get("GSB_API_KEY")
    targets = list(dict.fromkeys(u for u in urls if u))
    if not key or not targets:
        return {"status": "skipped" if not key else "no_urls", "matches": {}}

    now = time.monotonic()
    matches: dict[str, list[str]] = {}
    ask: list[str] = []
    for u in targets:
        hit = _sb_cache.get(u)
        if hit and hit[0] > now:
            if hit[1]:
                matches[u] = hit[1]
        else:
            ask.append(u)
    if not ask:
        return {"status": "ok", "matches": matches, "cached": True}

    body = {
        "client": {"clientId": "ansimtalk", "clientVersion": "0.2"},
        "threatInfo": {
            "threatTypes": SB_THREATS,
            "platformTypes": ["ANY_PLATFORM"],
            "threatEntryTypes": ["URL"],
            "threatEntries": [{"url": u} for u in ask[:500]],
        },
    }
    last_error = ""
    for attempt in range(2):
        try:
            r = await client.post(SB_ENDPOINT, headers={"X-Goog-Api-Key": key}, json=body, timeout=SB_TIMEOUT)
            if r.status_code == 429 or r.status_code >= 500:
                last_error = f"HTTP {r.status_code}"
            elif r.status_code >= 400:
                # 400·403 은 키·설정 문제라 다시 시도해도 같다
                return {"status": "error", "error": f"HTTP {r.status_code}", "matches": matches}
            else:
                fresh: dict[str, list[str]] = {}
                for m in r.json().get("matches", []):
                    fresh.setdefault(m["threat"]["url"], []).append(m["threatType"])
                expires = time.monotonic() + SB_CACHE_SECONDS
                for u in ask:
                    _sb_cache[u] = (expires, sorted(set(fresh.get(u, []))))
                matches.update({u: sorted(set(t)) for u, t in fresh.items()})
                return {"status": "ok", "matches": matches}
        except httpx.HTTPError as e:
            last_error = type(e).__name__
        if attempt == 0:
            await asyncio.sleep(0.4)
    return {"status": "error", "error": last_error, "matches": matches}


# ---------------------------------------------------------------- 전화번호·계좌

def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def analyze_phone(raw: str, report: Report, claimed_org: dict | None) -> dict:
    d = _digits(raw)
    info = {"input": raw, "digits": d, "type": "unknown", "official_match": None}
    if raw.strip().startswith("+") and not d.startswith("82"):
        info["type"] = "international"
        report.add("phone_international", 3, f"해외에서 걸려 온 번호 형식입니다: {raw}")
    elif d.startswith("00") and len(d) > 6:
        info["type"] = "international"
        report.add("phone_international", 3, f"국제전화 번호 형식입니다: {raw}")
    elif d.startswith("070"):
        info["type"] = "internet"
        pts = 2 if claimed_org else 1
        report.add("phone_070", pts, f"인터넷 전화(070) 번호입니다. 기관·은행 사칭에 자주 쓰입니다: {raw}")
    elif d.startswith("01"):
        info["type"] = "mobile"
        if claimed_org and claimed_org["category"] in {"public", "bank"}:
            report.add("phone_mobile_for_org", 2,
                       f"{claimed_org['name']}이라면서 개인 휴대폰 번호({raw})를 썼습니다.")
    elif len(d) == 8 and d[:2] in {"15", "16", "18"}:
        info["type"] = "representative"
    elif len(d) <= 4:
        info["type"] = "short"

    if claimed_org:
        official = {_digits(p) for p in claimed_org["phones"]}
        info["official_match"] = d in official
        if d in official:
            report.notes.append(f"{raw} 는 {claimed_org['name']} 공식 번호와 같습니다. 단, 발신번호는 조작될 수 있으니 "
                                "받은 전화로 대화하지 말고 공식 번호로 직접 다시 걸어 확인하세요.")
        else:
            report.add("phone_not_official", 3,
                       f"{claimed_org['name']}의 공식 번호({', '.join(claimed_org['phones'])})가 아닙니다: {raw}")
    return info


def analyze_account(raw: str, report: Report, claimed_org: dict | None) -> dict:
    d = _digits(raw)
    info = {"masked": ("*" * max(len(d) - 4, 0)) + d[-4:] if d else "", "valid_format": 10 <= len(d) <= 16}
    if claimed_org and claimed_org["category"] == "public":
        report.add("account_public_org", 4,
                   f"{claimed_org['name']} 같은 공공기관은 개인 계좌로 돈을 보내라고 하지 않습니다.")
    elif claimed_org and claimed_org["category"] == "bank":
        report.add("account_bank_org", 3,
                   "금융회사는 대출 상환이나 보안 조치를 이유로 다른 계좌로 입금하라고 하지 않습니다.")
    return info


# ---------------------------------------------------------------- 종합

def level_for(score: int) -> str:
    if score >= 5:
        return LEVEL_DANGER
    if score >= 2:
        return LEVEL_CAUTION
    return LEVEL_NONE


async def verify(
    urls: list[str] | str | None = None,
    phones: list[str] | str | None = None,
    accounts: list[str] | str | None = None,
    org: str | None = None,
    text: str | None = None,
    client: httpx.AsyncClient | None = None,
    defang: bool = False,
) -> dict:
    url_list, phone_list, account_list = split_values(urls), split_values(phones), split_values(accounts)
    masked = None
    if text:
        # 주민번호·카드번호 등이 전화번호·계좌로 잘못 뽑히지 않도록 먼저 가린다
        masked = mask_text(text)
        text = masked["masked_text"]
        found = extract_from_text(text)
        url_list += [u for u in found["urls"] if u not in url_list]
        phone_list += [p for p in found["phones"] if p not in phone_list]
        account_list += [a for a in found["accounts"] if a not in account_list]

    report = Report()
    claimed = match_org(org)
    inferred = False
    if claimed is None and not org and text:
        claimed = infer_org_from_text(text)
        inferred = claimed is not None
    report.org = (
        {"claimed": org, "name": claimed["name"], "official_phones": claimed["phones"],
         "official_domains": claimed["domains"], "data_verified": claimed["verified"],
         "inferred_from_text": inferred}
        if claimed else ({"claimed": org, "name": None} if org else None)
    )

    own_client = client is None
    client = client or httpx.AsyncClient(headers={"User-Agent": "ansimtalk-verify/0.1"})
    try:
        normalized = list(dict.fromkeys(_normalize_url(u) for u in url_list[:10]))
        sb_targets: list[str] = []
        for u in normalized:
            entry = {"input": u}
            host = (urlsplit(u).hostname or "").lower()
            if host in SHORTENERS:
                report.add("url_shortener", 1, f"실제 주소를 감춘 단축 URL입니다: {host}")
                final = await expand_short_url(u, client)
                entry["expanded"] = final
                if final:
                    entry.update(analyze_host(final, report, claimed))
                    sb_targets.append(final)
                else:
                    entry["expanded_note"] = "단축 URL을 펼치지 못했습니다."
            else:
                entry.update(analyze_host(u, report, claimed))
            sb_targets.append(u)
            report.urls.append(entry)

        roots = [r for r in map(_site_root, sb_targets) if r]
        sb = await safe_browsing(sb_targets + roots, client)
        for entry in report.urls:
            cands = [entry["input"], entry.get("expanded") or ""]
            cands += [_site_root(c) or "" for c in cands if c]
            hits = [t for c in cands for t in sb["matches"].get(c, [])]
            entry["safe_browsing"] = sorted(set(hits)) if sb["status"] == "ok" else sb["status"]
            if hits:
                report.add("url_safe_browsing", 5,
                           f"구글 악성 사이트 목록에 등록된 주소입니다: {entry.get('host') or entry['input']}")
    finally:
        if own_client:
            await client.aclose()

    report.phones = [analyze_phone(p, report, claimed) for p in phone_list[:10]]
    report.accounts = [analyze_account(a, report, claimed) for a in account_list[:10]]

    score = sum(s.points for s in report.signals)
    level = level_for(score)
    lookup = [g for g in DATA["lookup_guide"]
              if ("phone" in g["for"] and report.phones) or ("account" in g["for"] and report.accounts)
              or ("url" in g["for"] and report.urls)]

    result = {
        "level": level,
        "score": score,
        "signals": [s.as_dict() for s in sorted(report.signals, key=lambda s: -s.points)],
        "org": report.org,
        "urls": report.urls,
        "phones": report.phones,
        "accounts": report.accounts,
        "notes": report.notes,
        "safe_browsing_status": sb["status"],
        "masked": masked["found"] if masked else {},
        "lookup_guide": lookup,
        "emergency": DATA["emergency"],
        "disclaimer": "검증 결과가 '위험 신호 없음'이어도 안전하다는 뜻은 아닙니다. "
                      "송금·앱 설치·개인정보 요청이 있으면 멈추고 공식 번호로 직접 확인하세요.",
    }
    summary = build_summary(result)
    if defang:
        # 공식 주소가 아닌 링크만 눌러도 열리지 않게 바꾼다 (빌더 안전 필터 대응, 사용자 오클릭 방지)
        bad_hosts = [e.get("host") for e in report.urls if e.get("host") and not e.get("official_org")]
        bad_hosts += [urlsplit(e["expanded"]).hostname for e in report.urls if e.get("expanded")]
        summary = defang_hosts(summary, [h for h in bad_hosts if h])
    result["summary"] = summary
    return result


def build_summary(r: dict) -> str:
    """다음 카드(모델)에 그대로 넣을 수 있는 한국어 요약."""
    lines = [f"[검증 결과] {r['level']} (점수 {r['score']})"]
    if r["org"] and r["org"].get("name"):
        o = r["org"]
        lines.append(f"- 사칭 의심 기관: {o['name']} / 공식 번호 {', '.join(o['official_phones'])} / "
                     f"공식 주소 {', '.join(o['official_domains'])}")
    if r["signals"]:
        lines.append("- 위험 신호:")
        lines += [f"  · {s['message']}" for s in r["signals"]]
    else:
        lines.append("- 규칙 검사에서 확인된 위험 신호 없음")
    for n in r["notes"]:
        lines.append(f"- 참고: {n}")
    if r["safe_browsing_status"] != "ok" and r["urls"]:
        lines.append("- 참고: 구글 악성 URL 조회는 이번에 수행되지 않았습니다.")
    if r["accounts"]:
        lines.append("- 계좌: " + ", ".join(a["masked"] for a in r["accounts"]))
    if r["lookup_guide"]:
        lines.append("- 직접 조회해 볼 곳: " + "; ".join(f"{g['name']} {g['url']}" for g in r["lookup_guide"]))
        if r["phones"] or r["accounts"]:
            lines.append("  (조회 결과가 없어도 안전하다는 뜻은 아닙니다)")
    lines.append("- 긴급 연락처: " + "; ".join(f"{e['name']} {e['phone']}({e['when']})" for e in r["emergency"]))
    lines.append(f"- 주의: {r['disclaimer']}")
    return "\n".join(lines)
