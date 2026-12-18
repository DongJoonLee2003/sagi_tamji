import uuid
import re
import os
import time
import asyncio
import httpx

from fastapi import FastAPI, Request, BackgroundTasks
from urllib.parse import urlparse

app = FastAPI(title="ANSIMTALK Kakao Server")

AGENT_URL = os.getenv("AGENT_URL")
API_KEY = os.getenv("AGENTBUILDER_API_KEY")

# 사용자별 신고 안내 진행 상태
GUIDES = {}
GUIDE_TTL = 1800
MAX_GUIDES = 200

IMAGE_PREFIX = (
    "https://raw.githubusercontent.com/"
    "DongJoonLee2003/sagi_tamji/"
    "assets/ecrm-guide-images/"
)

IMAGE_PATTERN = re.compile(
    r"!\[([^\]]*)\]\((https://[^)\s]+)\)"
)

NEXT = "신고 다음 단계"
PREV = "신고 이전 단계"
END = "신고 안내 종료"


def allowed_image(url):
    parsed = urlparse(url)

    return (
        url.startswith(IMAGE_PREFIX)
        and parsed.scheme == "https"
        and parsed.netloc == "raw.githubusercontent.com"
        and "%" not in parsed.path
        and "\\" not in parsed.path
        and ".." not in parsed.path.split("/")
        and not parsed.query
        and not parsed.fragment
        and parsed.path.lower().endswith(
            (".jpg", ".jpeg", ".png")
        )
    )


def split_text(text, limit=900):
    chunks = []
    text = text.strip()

    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)

        if cut < 1:
            cut = text.rfind(" ", 0, limit)

        if cut < 1:
            cut = limit

        chunks.append(text[:cut].strip())
        text = text[cut:].strip()

    if text:
        chunks.append(text)

    return chunks


def kakao_response(text):
    text = text.replace("**", "")
    chunks = split_text(text)

    return {
        "version": "2.0",
        "template": {
            "outputs": [
                {"simpleText": {"text": chunk}}
                for chunk in chunks[:3]
            ] or [
                {"simpleText": {
                    "text": "다시 질문해 주세요."
                }}
            ]
        }
    }


def parse_guide(text):
    text = text.replace("**", "")

    sections = re.split(
        r"(?m)(?=^\s*#{1,6}\s*\d+\s*단계)",
        text
    )

    pages = []
    found_image = False

    for section in sections:
        images = []

        for alt, url in IMAGE_PATTERN.findall(section):
            if allowed_image(url):
                found_image = True

                images.append({
                    "imageUrl": url,
                    "altText": alt[:200] or "ECRM 안내 화면"
                })

        description = IMAGE_PATTERN.sub("", section)
        description = re.sub(
            r"(?m)^\s*#{1,6}\s*", "", description
        ).strip()

        chunks = split_text(description, 850)

        if not chunks and images:
            chunks = [
                "아래 신고 안내 화면을 확인해 주세요."
            ]

        for i, chunk in enumerate(chunks):
            pages.append({
                "text": chunk,
                "images": images[:2] if i == 0 else []
            })

        for i in range(2, len(images), 2):
            group = images[i:i + 2]

            heading = (
                description.splitlines()[0][:100]
                if description else "ECRM 신고 안내"
            )

            captions = "\n".join(
                image["altText"] for image in group
            )

            pages.append({
                "text": heading + "\n" + captions,
                "images": group
            })

    return pages if found_image else []


def save_guide(session_id, pages):
    now = time.monotonic()

    expired = [
        key for key, value in GUIDES.items()
        if now - value["updated"] > GUIDE_TTL
    ]

    for key in expired:
        GUIDES.pop(key, None)

    if len(GUIDES) >= MAX_GUIDES:
        oldest = min(
            GUIDES,
            key=lambda key: GUIDES[key]["updated"]
        )
        GUIDES.pop(oldest, None)

    GUIDES[session_id] = {
        "pages": pages,
        "index": 0,
        "updated": now
    }


def guide_response(session_id):
    guide = GUIDES.get(session_id)

    if (
        not guide
        or time.monotonic() - guide["updated"] > GUIDE_TTL
    ):
        GUIDES.pop(session_id, None)

        return kakao_response(
            "신고 안내가 종료되었어요. "
            "ECRM 신고 방법을 다시 요청해 주세요."
        )

    pages = guide["pages"]
    index = guide["index"]
    page = pages[index]

    guide["updated"] = time.monotonic()

    text = (
        f"🛡️ ECRM 신고 안내\n"
        f"안내 화면 {index + 1}/{len(pages)}\n\n"
        + page["text"]
    )

    outputs = [
        {"simpleText": {"text": text[:1000]}}
    ]

    for image in page["images"][:2]:
        outputs.append({"simpleImage": image})

    buttons = []

    if index > 0:
        buttons.append({
            "label": "이전 단계",
            "action": "message",
            "messageText": PREV
        })

    if index < len(pages) - 1:
        buttons.append({
            "label": "다음 단계",
            "action": "message",
            "messageText": NEXT
        })

    buttons.append({
        "label": "안내 종료",
        "action": "message",
        "messageText": END
    })

    return {
        "version": "2.0",
        "template": {
            "outputs": outputs,
            "quickReplies": buttons
        }
    }

def carousel_guide_response(session_id):
    guide = GUIDES.get(session_id)

    if not guide:
        return kakao_response(
            "신고 안내를 다시 요청해 주세요."
        )

    pages = guide["pages"]
    cards = []

    for index, page in enumerate(pages):
        for image in page["images"]:
            cards.append({
                "title": f"신고 안내 {index + 1}",
                "description": image["altText"][:40],
                "thumbnail": {
                    "imageUrl": image["imageUrl"],
                    "fixedRatio": True,
                    "link": {
                        "web": image["imageUrl"]
                    }
                }
            })

    print(
        f"ECRM carousel: pages={len(pages)}, "
        f"cards={len(cards)}",
        flush=True
    )

    if not cards:
        return guide_response(session_id)

    full_text = "\n\n".join(
        page["text"] for page in pages
    )

    chunks = split_text(full_text, 900)

    intro = (
        "🛡️ ECRM 신고 안내\n\n"
        "사진을 좌우로 넘겨 확인해 주세요.\n"
        "사진을 누르면 크게 볼 수 있어요.\n\n"
    )

    groups = [
        cards[i:i + 10]
        for i in range(0, len(cards), 10)
    ]

    # 카카오톡 출력 제한을 초과할 경우
    # 기존 방식으로 전체 내용 보존
    if len(groups) + len(chunks) > 3:
        print(
            "ECRM carousel fallback: output limit",
            flush=True
        )
        return guide_response(session_id)

    outputs = [
        {
            "simpleText": {
                "text": intro + chunks[0]
            }
        }
    ] if chunks else [
        {
            "simpleText": {
                "text": intro
            }
        }
    ]

    for group in groups:
        outputs.append({
            "carousel": {
                "type": "basicCard",
                "items": group
            }
        })

    for chunk in chunks[1:]:
        outputs.append({
            "simpleText": {
                "text": chunk
            }
        })

    return {
        "version": "2.0",
        "template": {
            "outputs": outputs
        }
    }



@app.get("/")
async def health_check():
    return {
        "status": "ok",
        "service": "ANSIMTALK"
    }


def kakao_photo(value, *, image_param=False):
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        return False
    try:
        url = urlparse(value)
        host = url.hostname or ""
        if (url.scheme != "https" or not host.endswith(".kakaocdn.net")
                or url.port not in (None, 443) or url.username is not None
                or not url.path.strip("/") or chr(92) in value):
            return False
    except ValueError:
        return False
    # Some Kakao photo URLs have no filename extension.
    return (image_param or host == "secure.kakaocdn.net"
            or bool(re.search(r"\.(?:jpe?g|png|webp|gif|heic)$", url.path, re.I)))


def builder_payload(message, session_id, photo=None):
    payload = {"input_value": message, "session_id": session_id}
    if photo:
        payload["file_path"] = [photo]
        if not message or message == photo:
            payload["input_value"] = "첨부한 사진 속 내용을 확인하고 사기 위험성을 분석해 주세요."
    return payload


async def analyze(message, session_id, photo=None):
    async with httpx.AsyncClient(timeout=48) as client:
        response = await client.post(
            AGENT_URL,
            headers={
                "x-api-key": API_KEY,
                "Content-Type": "application/json"
            },
            json=builder_payload(message, session_id, photo)
        )

        response.raise_for_status()
        data = response.json()

        replies = []

        for group in data.get("outputs", []):
            for output in group.get("outputs", []):
                result = output.get("results", {})
                message_data = result.get("message", {})

                if isinstance(message_data, dict):
                    text = message_data.get("text", "")

                    if text and text not in replies:
                        replies.append(text)

        if not replies:
            raise ValueError("Empty agent response")

        return "\n\n".join(replies)


async def send_callback(
    message, callback_url, session_id, photo=None
):
    try:
        reply = await asyncio.wait_for(
            analyze(message, session_id, photo),
            timeout=48
        )

        pages = parse_guide(reply)

        if pages:
            save_guide(session_id, pages)
            payload = carousel_guide_response(session_id)
        else:
            payload = kakao_response(reply)

    except Exception:
        payload = kakao_response(
            "분석이 지연되고 있습니다. "
            "확인 전에는 송금하거나 링크를 누르지 마세요."
        )

    async with httpx.AsyncClient(timeout=5) as client:
        response = await client.post(
            callback_url,
            json=payload
        )

        response.raise_for_status()


@app.post("/kakao")
async def kakao_skill(
    request: Request,
    background_tasks: BackgroundTasks
):
    data = await request.json()
    user_request = data.get("userRequest", {})

    message = (user_request.get("utterance") or "").strip()
    params = (data.get("action") or {}).get("params") or {}
    photo = next((params.get(key) for key in ("image", "photo", "sys_image", "sys.image")
                  if kakao_photo(params.get(key), image_param=True)), None)
    if not photo and kakao_photo(message):
        photo = message

    callback_url = user_request.get("callbackUrl")

    user_id = user_request.get(
        "user", {}
    ).get("id")

    if not user_id:
        return kakao_response(
            "사용자 정보를 확인할 수 없습니다."
        )

    session_id = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            "ansimtalk:" + user_id
        )
    )

    # 신고 안내 버튼 처리
    if message == END:
        GUIDES.pop(session_id, None)

        return kakao_response(
            "신고 안내를 종료했어요.\n"
            "추가로 궁금한 사항이 있으면 질문해 주세요.\n"
            "실제 신고 접수는 ECRM에서 직접 진행해 주세요."
        )

    if message in (NEXT, PREV):
        guide = GUIDES.get(session_id)

        if (
            not guide
            or time.monotonic() - guide["updated"] > GUIDE_TTL
        ):
            GUIDES.pop(session_id, None)

            return kakao_response(
                "신고 안내가 만료되었어요. "
                "신고 방법을 다시 요청해 주세요."
            )

        if message == NEXT:
            guide["index"] = min(
                guide["index"] + 1,
                len(guide["pages"]) - 1
            )

        else:
            guide["index"] = max(
                guide["index"] - 1, 0
            )

        return guide_response(session_id)

    if not message and not photo:
        return kakao_response(
            "사기가 의심되는 문자 내용을 보내주세요."
        )

    if callback_url:
        parsed = urlparse(callback_url)

        if (
            parsed.scheme != "https"
            or parsed.hostname != "bot-api.kakao.com"
            or parsed.port not in (None, 443)
            or parsed.username
            or parsed.password
        ):
            return kakao_response(
                "콜백 주소를 확인할 수 없습니다."
            )

        background_tasks.add_task(
            send_callback,
            message,
            callback_url,
            session_id,
            photo
        )

        return {
            "version": "2.0",
            "useCallback": True
        }

    return kakao_response(
        "안심톡 연결 준비 중입니다. "
        "AI 챗봇 콜백 설정이 필요합니다."
    )
