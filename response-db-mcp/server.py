import asyncio
import logging
import os
import re
from contextlib import asynccontextmanager
from hmac import compare_digest
from pathlib import Path

import uvicorn
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from typing import Annotated
from pydantic import Field
from budget import bounded, database_output
from repository import WORKBOOK, Repository
from schemas import Catalog, Contacts, Details, References, Selection


Offset = Annotated[
    int,
    Field(
        ge=0,
        description="다음 페이지는 같은 인자에 next_offset을 offset으로 전달. null까지 반복하고 행동별 연결 목록은 합칩니다.",
    ),
]


class RepositoryCache:
    def __init__(self, path=WORKBOOK, summary_path=None):
        self.summary_path = summary_path
        self.stale = False
        self.path = path
        self.lock = asyncio.Lock()
        self.version = None
        self.snapshot = None

    async def get(self) -> Repository:
        async with self.lock:
            try:
                stat = self.path.stat()
                version = (
                    stat.st_ino,
                    stat.st_mtime_ns,
                    stat.st_ctime_ns,
                    stat.st_size,
                )
                if self.snapshot is None or version != self.version:
                    self.snapshot = await asyncio.to_thread(
                        Repository, self.path, self.summary_path
                    )
                    self.version = version
            except Exception as exc:
                # Workbook parsers may raise different errors during a partial save.
                if not self.stale:
                    logging.getLogger(__name__).warning(
                        "Excel DB 갱신 실패 (%s), 경로: %s, 기존 캐시 사용 가능: %s",
                        type(exc).__name__,
                        self.path,
                        self.snapshot is not None,
                    )
                self.stale = True
                if self.snapshot is None:
                    if isinstance(exc, FileNotFoundError):
                        message = "피해 대응 Excel 파일을 찾을 수 없습니다."
                    elif isinstance(exc, PermissionError):
                        message = "피해 대응 Excel 파일을 읽을 권한이 없습니다."
                    else:
                        message = "피해 대응 Excel을 읽거나 검증하지 못했습니다."
                    raise ToolError(message) from exc
            else:
                self.stale = False
            return self.snapshot


async def list_response_actions(
    ctx: Context[RepositoryCache],
    categories: Selection | None = None,
    offset: Offset = 0,
) -> Catalog:
    """전체 또는 지정한 대분류의 행동 요약을 원본 순서대로 조회합니다."""
    db = await ctx.request_context.lifespan_context.get()
    return Catalog(
        actions=[
            dict(action_id=a.action_id, category=a.category, action=a.action)
            for a in db.summary
            if categories is None or a.category in categories
        ],
        invalid_categories=[
            c for c in dict.fromkeys(categories or []) if c not in db.categories
        ],
    )


async def get_response_actions(
    ctx: Context[RepositoryCache], action_ids: Selection, offset: Offset = 0
) -> Details:
    """선택한 행동의 조건, 절차, 서류, 기한과 법적 근거를 조회합니다."""
    db = await ctx.request_context.lifespan_context.get()
    valid, invalid = db.select(action_ids)
    return Details(
        actions=[db.actions[key] for key in valid], invalid_action_ids=invalid
    )


async def get_response_agencies(
    ctx: Context[RepositoryCache], action_ids: Selection, offset: Offset = 0
) -> Contacts:
    """행동별 서비스 ID와 창구 연락처를 조회합니다. 빈 목록은 연결 창구가 없음을 뜻합니다."""
    db = await ctx.request_context.lifespan_context.get()
    valid, invalid = db.select(action_ids)
    links = {key: db.services[key] for key in valid}
    return Contacts(
        service_ids_by_action=links,
        agencies={sid: db.agencies[sid] for ids in links.values() for sid in ids},
        invalid_action_ids=invalid,
    )


async def get_response_sources(
    ctx: Context[RepositoryCache], action_ids: Selection, offset: Offset = 0
) -> References:
    """행동별 근거와 출처를 조회합니다. 출처 ID가 비어 있는 근거도 포함합니다."""
    db = await ctx.request_context.lifespan_context.get()
    valid, invalid = db.select(action_ids)
    links = {key: db.evidence[key] for key in valid}
    return References(
        evidence_by_action=links,
        sources={
            row.source_id: db.sources[row.source_id]
            for rows in links.values()
            for row in rows
            if row.source_id is not None
        },
        invalid_action_ids=invalid,
    )


def build_server(cache):

    @asynccontextmanager
    async def lifespan(_: MCPServer[RepositoryCache]):
        yield cache

    server = MCPServer("SafeTalk Response DB", version="0.1.0", lifespan=lifespan)
    for tool in (
        list_response_actions,
        get_response_actions,
        get_response_agencies,
        get_response_sources,
    ):
        server.add_tool(
            bounded(tool, database_output),
            structured_output=True,
            annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
        )
    return server


def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def create_app(host: str) -> ASGIApp:
    token = os.environ.get("MCP_AUTH_TOKEN", "")
    if token and not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
        raise SystemExit("MCP_AUTH_TOKEN must be a valid Bearer token when set.")

    configured = os.getenv("RESPONSE_DB_PATH")
    path = Path(configured).expanduser() if configured else WORKBOOK
    if not configured and not path.exists() and path.with_name("db.xlsx").is_file():
        path = path.with_name("db.xlsx")
    output = os.getenv("RESPONSE_SUMMARY_PATH")
    cache = RepositoryCache(path, Path(output).expanduser() if output else None)

    async def ready(_: Request) -> JSONResponse:
        try:
            await cache.get()
        except ToolError:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        if cache.stale:
            return JSONResponse({"status": "stale"}, status_code=503)
        return JSONResponse({"status": "ready"})

    app = build_server(cache).streamable_http_app(host=host)
    app.add_route("/ready", ready, methods=["GET"])
    app.add_route("/health", health, methods=["GET"])

    if not token:
        return app

    expected = token.encode("ascii")

    async def authenticated_app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] not in {"/health", "/ready"}:
            authorization = [
                value for name, value in scope["headers"] if name == b"authorization"
            ]
            if len(authorization) == 1:
                scheme, _, supplied = authorization[0].partition(b" ")
                if scheme.lower() == b"bearer" and compare_digest(
                    supplied.lstrip(b" "), expected
                ):
                    await app(scope, receive, send)
                    return
            response = JSONResponse(
                {"error": "Unauthorized"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        await app(scope, receive, send)

    return authenticated_app


def main() -> None:
    host = os.environ.get("SAFETALK_HOST", "127.0.0.1").strip()
    port = os.environ.get("SAFETALK_PORT", "8002")
    if not host or not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        raise SystemExit("Check SAFETALK_HOST and SAFETALK_PORT (1-65535).")
    uvicorn.run(create_app(host), host=host, port=int(port))


if __name__ == "__main__":
    main()
