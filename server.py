from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from mcp.server import MCPServer
from mcp.types import ToolAnnotations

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
        tool,
        structured_output=True,
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True),
    )


def main() -> None:
    host, port = server_address()
    server.run(transport="streamable-http", host=host, port=port)


if __name__ == "__main__":
    main()
