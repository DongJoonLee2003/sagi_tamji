"""안심톡 ECRM 신고 화면 사진 MCP 서버.

신고 유형과 단계를 받아, 설명과 마크다운 이미지가 들어 있는 안내문을 돌려준다.
사진 파일은 공개 GitHub 주소를 쓴다(채팅창은 공개 주소의 이미지만 보여 줄 수 있음).
"""
import os

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

BASE = ("https://raw.githubusercontent.com/DongJoonLee2003/sagi_tamji/"
        "assets/ecrm-guide-images/ecrm_guide_images/")

# 유형: (범죄유형 경로, 유형 설명 사진, 사전 질문 사진, 피해 내용 사진, 검색 낱말)
TYPES = {
    "직거래사기": ("사이버사기 → 직거래사기", "form/G01.png", "form/I01.jpg", ["form/J01.jpg", "form/J06.jpg"], ["직거래", "중고", "당근", "번개장터", "중고나라"]),
    "쇼핑몰사기": ("사이버사기 → 쇼핑몰사기", "form/G03.png", "form/K02.jpg", ["form/K05.jpg"], ["쇼핑몰"]),
    "스미싱": ("사이버금융범죄 → 스미싱", "form/G12.png", None, ["form/F09.jpg", "form/F10.jpg"], ["스미싱", "택배", "청첩장", "부고", "문자"]),
    "메신저피싱": ("사이버금융범죄 → 메신저피싱", "form/G07.png", None, ["form/H01.jpg", "form/H02.jpg"], ["메신저", "카톡 사칭", "자녀", "지인 사칭", "가족"]),
    "피싱": ("사이버금융범죄 → 피싱", "form/G10.png", None, ["form/L02.jpg"], ["피싱", "가짜 사이트"]),
    "사이버 투자 사기": ("기타사이버사기 → 사이버 투자 사기", "form/G06.png", None, ["form/M04.jpg", "form/M06.jpg"], ["투자", "리딩방", "코인"]),
    "로맨스스캠": ("기타사이버사기 → 로맨스스캠", "form/G05.png", None, ["form/N03.jpg", "form/N05.jpg"], ["로맨스", "연인", "외국인"]),
    "계정도용": ("해킹 → 계정도용", "form/G18.png", None, ["form/P03.jpg", "form/P04.jpg"], ["계정", "해킹", "도용"]),
}


def match_type(text: str):
    text = (text or "").strip()
    if text in TYPES:
        return text
    # '메신저피싱'이 '피싱'보다 먼저 걸리도록 긴 이름부터 비교한다
    for name in sorted(TYPES, key=len, reverse=True):
        if name in text:
            return name
    for name, info in TYPES.items():
        if any(word in text for word in info[4]):
            return name
    return None


def steps(case_type: str | None):
    """단계 번호 -> (설명, [(사진 설명, 파일)])"""
    result = {
        1: ("주소창에 ecrm.police.go.kr 를 직접 입력합니다. 문자로 받은 링크로 들어가지 않습니다.", [("ECRM 첫 화면", "01_main.jpg")]),
        2: ("[신고하기]를 누르고, 안내창에서 [확인]을 누릅니다.", [("신고하기 버튼", "02_report_button.jpg"), ("안내창 확인 버튼", "03_procedure_popup.jpg")]),
        3: ("개인정보에 동의하고 휴대폰으로 본인인증을 합니다.", [("개인정보 동의", "04_privacy_consent.jpg"), ("본인인증 선택", "05_identity_verification.jpg")]),
        4: ("긴급 사안이 아니라고, 인터넷에서 생긴 피해라고 답하고 처리 지침에 동의합니다.", [("긴급 사안 질문", "form/A03.jpg"), ("오프라인 사안 질문", "form/A05.jpg"), ("처리 지침 동의", "form/A07.jpg")]),
        6: ("증거자료를 올립니다. 신분증 사진은 꼭 필요하고, 이체 내역과 대화 캡처도 올립니다.", [("신분증 첨부", "form/C02.jpg"), ("이체·대화 내역 첨부", "form/C03.jpg")]),
        7: ("내 정보와 상대방 정보를 씁니다. 모르는 칸은 '모름'이라고 씁니다.", [("내 정보 입력", "form/E01.jpg"), ("상대방 정보 입력", "form/E03.jpg")]),
        9: ("평일 오전 9시~오후 6시에 신분증을 들고 가까운 경찰서에 가야 정식 접수됩니다.", [("접수 절차", "06_case_procedure.jpg")]),
    }
    if case_type:
        path, desc, pre, damage, _ = TYPES[case_type]
        photos = [("범죄유형 고르기", "form/B03.jpg"), (f"{case_type} 설명", desc)]
        if pre:
            photos.append(("사전 질문", pre))
        result[5] = (f"범죄유형은 '{path}'를 고르고 [로봇이 아닙니다]에 체크합니다.", photos)
        result[8] = ("질문에 답합니다. 피해 내용은 50자 이상, 언제·어디서·어떻게·얼마 순서로 씁니다.",
                     [(f"피해 내용 입력 {i}", f) for i, f in enumerate(damage, 1)])
    else:
        result[5] = ("피해에 맞는 범죄유형을 고릅니다.", [("범죄유형 고르기", "form/B03.jpg")])
    return dict(sorted(result.items()))


def build_guide(case_type: str = "", step: int = 0) -> str:
    name = match_type(case_type)
    all_steps = steps(name)
    if step:
        if step not in all_steps:
            if step == 8:
                return "어떤 피해인지에 따라 화면이 달라요. 피해 종류를 먼저 확인해 주세요."
            return "단계는 1부터 9까지입니다."
        selected = {step: all_steps[step]}
    elif name:
        selected = all_steps
    else:
        selected = {n: all_steps[n] for n in (1, 2, 3)}

    lines = []
    for number, (text, photos) in selected.items():
        lines.append(f"### {number}단계\n{text}")
        lines.extend(f"![{alt}]({BASE}{path})" for alt, path in photos)
    if not name and not step:
        lines.append("어떤 피해를 당하셨나요? " + ", ".join(TYPES))
    return "\n\n".join(lines)


mcp = FastMCP(
    "ansimtalk-ecrm-photo",
    host="0.0.0.0",
    port=int(os.environ.get("PORT", "8000")),
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


@mcp.tool()
def get_ecrm_report_photos(case_type: str = "", step: int = 0) -> str:
    """ECRM(경찰청 사이버범죄 신고) 신고 방법을 화면 사진과 함께 돌려준다.
    case_type: 직거래사기, 쇼핑몰사기, 스미싱, 메신저피싱, 피싱, 사이버 투자 사기, 로맨스스캠, 계정도용 중 하나. 모르면 빈 값.
    step: 특정 단계만 필요하면 1~9, 전체는 0.
    반환된 마크다운 이미지 줄(![..](..))은 주소를 바꾸지 말고 그대로 답변에 넣는다.
    보이스피싱(전화 사칭)은 ECRM 대상이 아니므로 이 도구를 쓰지 않고 112를 안내한다."""
    return build_guide(case_type, step)


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
