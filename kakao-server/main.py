import uuid
import re
import os
import asyncio
import httpx
from fastapi import FastAPI, Request, BackgroundTasks
from urllib.parse import urlparse

app = FastAPI(title="ANSIMTALK Kakao Server")

AGENT_URL = os.getenv("AGENT_URL")
API_KEY = os.getenv("AGENTBUILDER_API_KEY")

def extract_images(text):
    pattern = r"!\[([^\]]*)\]\((https://[^)\s]+)\)"
    images = []

    for alt, url in re.findall(pattern, text):
        if url.startswith(
            "https://raw.githubusercontent.com/"
            "DongJoonLee2003/sagi_tamji/"
            "assets/ecrm-guide-images/"
        ):
            images.append({
                "altText": alt,
                "imageUrl": url
            })

    clean_text = re.sub(pattern, "", text).strip()

    return clean_text, images

def kakao_response(text):
    clean_text, images = extract_images(text)
    clean_text = clean_text.replace("**", "")

    if images:
        outputs = [
            {
                "simpleText": {
                    "text": clean_text[:1000]
                }
            }
        ]

        for image in images[:2]:
            outputs.append({
                "simpleImage": image
            })

    else:
        chunks = [
            clean_text[i:i+1000]
            for i in range(0, len(clean_text), 1000)
        ]

        outputs = [
            {"simpleText": {"text": chunk}}
            for chunk in chunks[:3]
        ]

    return {
        "version": "2.0",
        "template": {
            "outputs": outputs
        }
    }

@app.get("/")
async def health_check():
    return {"status": "ok", "service": "ANSIMTALK"}


async def analyze(message, session_id):
    async with httpx.AsyncClient(timeout=48) as client:
        response = await client.post(
            AGENT_URL,
            headers={
                "x-api-key": API_KEY,
                "Content-Type": "application/json"
            },
            json={
                "input_value": message,
                "session_id": session_id
            }
        )

        response.raise_for_status()
        data = response.json()

        return data["outputs"][0]["outputs"][0]["results"]["message"]["text"]


async def send_callback(message, callback_url, session_id):
    try:
        reply = await asyncio.wait_for(
            analyze(message, session_id), timeout=48
        )
    except Exception:
        reply = (
            "분석이 지연되고 있습니다. "
            "확인 전에는 송금하거나 링크를 누르지 마세요."
        )

    async with httpx.AsyncClient(timeout=5) as client:
        await client.post(
            callback_url,
            json=kakao_response(reply)
        )


@app.post("/kakao")
async def kakao_skill(
    request: Request,
    background_tasks: BackgroundTasks
):
    data = await request.json()
    user_request = data.get("userRequest", {})

    message = user_request.get("utterance", "").strip()
    callback_url = user_request.get("callbackUrl")
    user_id = user_request.get("user", {}).get("id")

    if not user_id:
        return kakao_response(
            "사용자 정보를 확인할 수 없습니다."
        )

    session_id = str(
        uuid.uuid5(uuid.NAMESPACE_URL, "ansimtalk:" + user_id)
    )



    if not message:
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
            return kakao_response("콜백 주소를 확인할 수 없습니다.")

        background_tasks.add_task(
            send_callback, message, callback_url, session_id
        )

        return {
            "version": "2.0",
            "useCallback": True
        }

    return kakao_response(
        "안심톡 연결 준비 중입니다. "
        "AI 챗봇 콜백 설정이 필요합니다."
    )
