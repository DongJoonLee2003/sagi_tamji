"""안심톡 검증 서버.

엔드포인트
  GET  /health                      상태 확인 (Render 헬스체크용)
  GET  /verify?org=..&phone=..&account=..&url=..   빌더 'API 요청' 카드(URL 모드)용
        * url 은 반드시 맨 마지막에 두세요. url= 뒤의 내용은 '&'가 있어도 통째로 URL로 읽습니다.
  POST /verify   {"urls":[], "phones":[], "accounts":[], "org":"", "text":""}
  POST /mcp      MCP(Streamable HTTP) – 도구 이름: verify_suspicious_info

인증: 환경변수 VERIFY_TOKEN 을 설정하면 헤더 X-API-Key 또는 쿼리 token= 이 필요합니다.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from urllib.parse import parse_qs, unquote_plus

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel

from .checks import verify
from .masking import mask_text

_TRUE = {"1", "true", "yes", "on"}

try:  # MCP 는 선택 기능: 패키지가 없거나 초기화에 실패해도 REST 는 동작한다
    from mcp.server.fastmcp import FastMCP

    try:
        from mcp.server.transport_security import TransportSecuritySettings

        _security = {"transport_security": TransportSecuritySettings(enable_dns_rebinding_protection=False)}
    except ImportError:
        _security = {}
    mcp = FastMCP("ansimtalk-verify", stateless_http=True, json_response=True, **_security)
except ImportError:
    mcp = None


if mcp is not None:

    @mcp.tool()
    async def verify_suspicious_info(
        urls: list[str] | None = None,
        phones: list[str] | None = None,
        accounts: list[str] | None = None,
        org: str | None = None,
        text: str | None = None,
        defang: bool = True,
    ) -> dict:
        """사기 의심 메시지의 URL·전화번호·계좌·사칭 기관을 규칙으로 검증한다.
        urls: 메시지 속 링크, phones: 상대방(발신) 번호, accounts: 입금 요구 계좌,
        org: 상대가 자칭한 기관명(예: 건강보험공단), text: 원문(선택, 빠진 항목 자동 추출).
        반환값의 level(위험/주의/확인된 위험 신호 없음)은 바꾸지 말고, summary 를 근거로 답변한다.
        defang=True 이면 summary 속 의심 주소를 눌러도 열리지 않는 형태(hxxp://a[.]b)로 준다."""
        return await verify(urls=urls, phones=phones, accounts=accounts, org=org, text=text, defang=defang)

    @mcp.tool()
    async def mask_personal_info(text: str) -> dict:
        """사용자 입력에서 주민번호·카드번호·CVC·여권·운전면허·인증번호·비밀번호·이메일을 가린다.
        사기범의 전화번호·입금 계좌·URL·기관명은 검증에 필요하므로 그대로 둔다.
        masked_text 를 이후 단계에 사용한다."""
        return mask_text(text)

    _mcp_app = mcp.streamable_http_app()  # 내부 경로 /mcp


@asynccontextmanager
async def lifespan(app: FastAPI):
    if mcp is not None:
        async with mcp.session_manager.run():
            yield
    else:
        yield


app = FastAPI(title="안심톡 검증 서버", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def mcp_token_guard(request: Request, call_next):
    expected = os.environ.get("VERIFY_TOKEN")
    if expected and request.url.path.startswith("/mcp") and request.headers.get("x-api-key") != expected:
        return JSONResponse({"detail": "invalid token"}, status_code=401)
    return await call_next(request)


def _check_token(request: Request, query_token: str | None) -> None:
    expected = os.environ.get("VERIFY_TOKEN")
    if not expected:
        return
    if request.headers.get("x-api-key") == expected or query_token == expected:
        return
    raise HTTPException(status_code=401, detail="invalid token")


def _parse_raw_query(raw: str) -> tuple[dict[str, list[str]], str | None]:
    """url= 를 기준으로 앞부분은 일반 파라미터, 뒷부분은 통째로 URL 값으로 읽는다."""
    url_value = None
    head = raw
    for marker in ("&url=", "&urls="):
        i = raw.find(marker)
        if i != -1:
            head, url_value = raw[:i], raw[i + len(marker):]
            break
    else:
        for marker in ("url=", "urls="):
            if raw.startswith(marker):
                head, url_value = "", raw[len(marker):]
                break
    params = parse_qs(head, keep_blank_values=False)
    return params, (unquote_plus(url_value) if url_value else None)


def _first(params: dict[str, list[str]], *names: str) -> list[str]:
    out: list[str] = []
    for n in names:
        out += params.get(n, [])
    return out


@app.get("/health")
async def health(detail: str | None = None):
    if (detail or "").lower() in _TRUE:
        # 설정 여부만 알려 준다. 키·토큰 값은 절대 내보내지 않는다.
        return JSONResponse({
            "ok": True,
            "safe_browsing_configured": bool(os.environ.get("GSB_API_KEY")),
            "token_required": bool(os.environ.get("VERIFY_TOKEN")),
        })
    return PlainTextResponse("ok")


@app.get("/verify")
async def verify_get(request: Request):
    params, url_value = _parse_raw_query(request.url.query)
    _check_token(request, (params.get("token") or [None])[0])
    result = await verify(
        urls=[url_value] if url_value else [],
        phones=_first(params, "phone", "phones"),
        accounts=_first(params, "account", "accounts"),
        org=" ".join(_first(params, "org")) or None,
        text=" ".join(_first(params, "text")) or None,
        defang=params.get("defang", [""])[0].lower() in _TRUE,
    )
    if params.get("format", [""])[0] == "text":
        return PlainTextResponse(result["summary"])
    return JSONResponse(result)


class VerifyBody(BaseModel):
    urls: list[str] | str | None = None
    phones: list[str] | str | None = None
    accounts: list[str] | str | None = None
    org: str | None = None
    text: str | None = None


@app.post("/verify")
async def verify_post(body: VerifyBody, request: Request, token: str | None = None, format: str | None = None,
                      defang: str | None = None):
    _check_token(request, token)
    result = await verify(**body.model_dump(), defang=(defang or "").lower() in _TRUE)
    if format == "text":
        return PlainTextResponse(result["summary"])
    return JSONResponse(result)


class MaskBody(BaseModel):
    text: str = ""


def _mask_response(text: str, fmt: str | None):
    result = mask_text(text)
    if fmt == "text":
        return PlainTextResponse(result["masked_text"])
    return JSONResponse(result)


@app.get("/mask")
async def mask_get(request: Request, text: str = "", token: str | None = None, format: str | None = None):
    """빌더 API 요청 카드(URL 모드)용. text 는 맨 끝에 두는 것을 권장한다."""
    _check_token(request, token)
    return _mask_response(text, format)


@app.post("/mask")
async def mask_post(body: MaskBody, request: Request, token: str | None = None, format: str | None = None):
    _check_token(request, token)
    return _mask_response(body.text, format)


if mcp is not None:
    # FastAPI 라우트(/health, /verify)가 먼저 매칭되고, 나머지(/mcp)는 MCP 앱이 처리한다.
    app.mount("/", _mcp_app)
