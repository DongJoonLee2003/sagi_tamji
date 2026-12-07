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
    ) -> dict:
        """사기 의심 메시지의 URL·전화번호·계좌·사칭 기관을 규칙으로 검증한다.
        urls: 메시지 속 링크, phones: 상대방(발신) 번호, accounts: 입금 요구 계좌,
        org: 상대가 자칭한 기관명(예: 건강보험공단), text: 원문(선택, 빠진 항목 자동 추출).
        반환값의 level(위험/주의/확인된 위험 신호 없음)과 summary 를 답변에 사용한다."""
        return await verify(urls=urls, phones=phones, accounts=accounts, org=org, text=text)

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


@app.get("/health", response_class=PlainTextResponse)
async def health() -> str:
    return "ok"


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
async def verify_post(body: VerifyBody, request: Request, token: str | None = None, format: str | None = None):
    _check_token(request, token)
    result = await verify(**body.model_dump())
    if format == "text":
        return PlainTextResponse(result["summary"])
    return JSONResponse(result)


if mcp is not None:
    # FastAPI 라우트(/health, /verify)가 먼저 매칭되고, 나머지(/mcp)는 MCP 앱이 처리한다.
    app.mount("/", _mcp_app)
