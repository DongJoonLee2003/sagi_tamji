"""개인정보 마스킹 (규칙 기반, 같은 입력이면 항상 같은 결과).

원칙
  A. 항상 가린다: 주민·외국인등록번호, 카드번호, CVC, 여권번호, 운전면허번호, 인증번호, 비밀번호
  B. 사용자 개인 연락 정보: 이메일
  C. 가리지 않는다(검증에 필요한 사기 단서): 상대방 전화번호, 입금 요구 계좌, URL, 사칭 기관명

가린 자리에는 '[주민번호]'처럼 종류가 드러나는 표시를 남겨, 다음 단계(모델)가
'사용자가 인증번호를 알려 줬다'는 사실은 알 수 있게 한다.
"""

from __future__ import annotations

import re
from datetime import date


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        n = int(ch)
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        total += n
        alt = not alt
    return total % 10 == 0


def _valid_rrn(front: str, back: str) -> bool:
    """주민·외국인등록번호 모양인지(생년월일이 실제 날짜이고 성별 자리가 1~8)."""
    if back[0] not in "12345678":
        return False
    century = {"1": 1900, "2": 1900, "5": 1900, "6": 1900, "3": 2000, "4": 2000, "7": 2000, "8": 2000}[back[0]]
    try:
        date(century + int(front[:2]), int(front[2:4]), int(front[4:6]))
    except ValueError:
        return False
    return True


_D = r"(?<![\d])"   # 앞이 숫자가 아님
_E = r"(?![\d])"    # 뒤가 숫자가 아님

_RRN = re.compile(_D + r"(\d{6})\s*[-–]?\s*(\d{7})" + _E)
_CARD_FMT = re.compile(_D + r"\d{4}[- ]\d{4}[- ]\d{4}[- ]\d{4}" + _E + r"|" + _D + r"\d{4}[- ]\d{6}[- ]\d{5}" + _E)
# 띄어쓰기 없는 15~16자리는 계좌번호일 수도 있어서, 앞에 '카드'가 있고 카드 검증식(Luhn)이 맞을 때만 가린다
_CARD_RAW = re.compile(r"((?:카드|card)[^\d\n]{0,20}?)" + _D + r"(\d{15,16})" + _E, re.I)
_CVC = re.compile(r"(CVC|CVV|씨브이씨|보안\s*코드\s*3자리)(\s*[:：=]?\s*)(\d{3,4})" + _E, re.I)
_PASSPORT = re.compile(r"(?<![A-Za-z0-9])[MSRODmsrod]\d{8}(?![A-Za-z0-9])")
_DRIVER = re.compile(_D + r"\d{2}-\d{2}-\d{6}-\d{2}" + _E)
_OTP = re.compile(
    r"(?<![A-Za-z])(인증\s*번호|인증\s*코드|승인\s*번호|확인\s*코드|보안\s*코드|OTP|일회용\s*비밀번호|verification\s*code|code)"
    r"([^\d\n]{0,12}?)" + _D + r"(\d{4,8})(?![\d-])",
    re.I,
)
# 값에 영문·숫자가 하나라도 있어야 비밀번호로 본다 ('비밀번호 변경하세요' 같은 문장은 그대로 둔다)
_PASSWORD = re.compile(
    r"(?<![A-Za-z])(비밀\s*번호|비번|패스워드|password|passwd|pw|PIN|핀\s*번호)(?![A-Za-z])"
    r"(\s*(?:은|는|이|가|:|：|=)?\s*)(?!https?:|www\.)([^\s,;]*[A-Za-z0-9][^\s,;]*)",
    re.I,
)
# 'http://기관주소@사기주소' 같은 URL 속 '@'는 사기 단서라서 이메일로 가리지 않는다
_EMAIL = re.compile(r"(?<![/\w.%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

LABELS = {
    "rrn": "[주민번호]",
    "card": "[카드번호]",
    "cvc": "[CVC]",
    "passport": "[여권번호]",
    "driver_license": "[운전면허번호]",
    "otp": "[인증번호]",
    "password": "[비밀번호]",
    "email": "[이메일]",
}


def mask_text(text: str | None) -> dict:
    """개인정보를 가린 글과, 무엇을 몇 개 가렸는지 돌려준다."""
    s = text or ""
    found: dict[str, int] = {}

    def hit(kind: str) -> str:
        found[kind] = found.get(kind, 0) + 1
        return LABELS[kind]

    # 비밀번호·인증번호처럼 '단어 + 값' 형태를 먼저 처리해야 값이 다른 규칙에 잘못 잡히지 않는다
    s = _PASSWORD.sub(lambda m: m.group(1) + m.group(2) + hit("password"), s)
    s = _OTP.sub(lambda m: m.group(1) + m.group(2) + hit("otp"), s)
    s = _CVC.sub(lambda m: m.group(1) + m.group(2) + hit("cvc"), s)
    s = _RRN.sub(lambda m: hit("rrn") if _valid_rrn(m.group(1), m.group(2)) else m.group(0), s)
    s = _CARD_FMT.sub(lambda m: hit("card"), s)
    s = _CARD_RAW.sub(lambda m: m.group(1) + hit("card") if _luhn_ok(m.group(2)) else m.group(0), s)
    s = _DRIVER.sub(lambda m: hit("driver_license"), s)
    s = _PASSPORT.sub(lambda m: hit("passport"), s)
    s = _EMAIL.sub(lambda m: hit("email"), s)

    return {"masked_text": s, "found": found, "masked_count": sum(found.values())}
