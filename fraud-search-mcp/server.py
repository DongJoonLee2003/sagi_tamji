import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from hmac import compare_digest

import httpx
import uvicorn
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from budget import bounded
from services.output import search_output
from config import server_address
from tools.entity_reports import search_entity_reports
from tools.official_warnings import search_official_warnings
from tools.similar_cases import search_similar_cases


@asynccontextmanager
async def search_lifespan(
    _: MCPServer[httpx.AsyncClient],
) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client


server = MCPServer("SafeTalk", version="0.1.0", lifespan=search_lifespan)
for tool in (search_similar_cases, search_entity_reports, search_official_warnings):
    server.add_tool(
        bounded(tool, search_output),
        structured_output=True,
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True),
    )


def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def create_app(host: str = "127.0.0.1") -> ASGIApp:
    app = server.streamable_http_app(host=host)
    app.add_route("/health", health, methods=["GET"])

    enabled = os.getenv("MCP_AUTH_ENABLED", "false").strip().lower()
    if enabled == "false":
        return app
    if enabled != "true":
        raise SystemExit("Set MCP_AUTH_ENABLED to true or false.")

    token = os.environ.get("MCP_AUTH_TOKEN", "")
    if not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
        raise SystemExit(
            "Set MCP_AUTH_TOKEN to a non-empty, valid Bearer token before starting."
        )
    expected = token.encode("ascii")

    async def authenticated_app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] != "/health":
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
    host, port = server_address()
    uvicorn.run(create_app(host), host=host, port=port)


if __name__ == "__main__":
    main()
