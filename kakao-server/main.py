
from fastapi import FastAPI, Request

app = FastAPI(title="SafeTalk Kakao Server")


@app.get("/")
async def health_check():
    return {"status": "ok", "service": "SafeTalk"}


@app.post("/kakao")
async def kakao_skill(request: Request):
    data = await request.json()

    user_message = data.get(
        "userRequest", {}
    ).get("utterance", "")

    if not user_message.strip():
        reply = "사기가 의심되는 문자 내용을 보내주세요."
    else:
        reply = (
            "🛡️ 안심톡 연동 테스트 성공!\n\n"
            "메시지가 정상적으로 전달되었습니다.\n"
            "현재는 테스트 단계로, 사기 분석은 제공되지 않습니다."
        )

    return {
        "version": "2.0",
        "template": {
            "outputs": [
                {"simpleText": {"text": reply}}
            ]
        }
    }
