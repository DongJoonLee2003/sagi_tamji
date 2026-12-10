import asyncio
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx2
import pytest
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client
from openpyxl import load_workbook

from repository import WORKBOOK

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
TEST_TOKEN = secrets.token_urlsafe(32)


@pytest.fixture(scope="function")
def mcp_url(tmp_path_factory, request):
    with socket.socket() as listener:
        listener.bind((HOST, 0))
        port = listener.getsockname()[1]

    log_path = tmp_path_factory.mktemp("safetalk") / "server.log"
    env = {**os.environ, "SAFETALK_HOST": HOST, "SAFETALK_PORT": str(port)}
    token = getattr(request, "param", TEST_TOKEN)
    if token is None:
        env.pop("MCP_AUTH_TOKEN", None)
    else:
        env["MCP_AUTH_TOKEN"] = token
    path = log_path.with_suffix(".xlsx")
    shutil.copyfile(WORKBOOK, path)
    env["RESPONSE_SUMMARY_PATH"] = str(log_path.parent / "cache" / "actions.json")
    env["RESPONSE_DB_PATH"] = str(path)
    with (
        log_path.open("wb") as log,
        subprocess.Popen(
            [sys.executable, "-m", "server"],
            cwd=PROJECT_ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        ) as process,
    ):
        try:
            deadline = time.monotonic() + 10
            while process.poll() is None and time.monotonic() < deadline:
                try:
                    with socket.create_connection((HOST, port), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.05)
            else:
                pytest.fail(f"SafeTalk did not start:\n{log_path.read_text()}")

            yield f"http://{HOST}:{port}/mcp", path
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


@pytest.mark.parametrize("mode", ["2026-07-28", "legacy"])
def test_streamable_http(mcp_url, mode):
    url, path = mcp_url

    async def verify():
        async with (
            httpx2.AsyncClient(
                headers={"Authorization": f"Bearer {TEST_TOKEN}"}
            ) as http_client,
            Client(
                streamable_http_client(url, http_client=http_client),
                mode=mode,
                read_timeout_seconds=5,
            ) as client,
        ):
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert set(tools) == {
                "list_response_actions",
                "get_response_actions",
                "get_response_agencies",
                "get_response_sources",
            }
            assert all(
                t.annotations.read_only_hint and t.output_schema for t in tools.values()
            )

            async def call(name, args):
                result = await client.call_tool(name, args)
                assert not result.is_error, result.content
                page = result.structured_content
                assert (
                    len(result.model_dump_json(by_alias=True, exclude_none=True)) < 5000
                )
                if page["next_offset"] is not None:
                    rest = await call(name, dict(args, offset=page["next_offset"]))
                    for key in ("actions", "agencies", "sources"):
                        if key in page:
                            if key == "actions":
                                page[key].extend(rest[key])
                            else:
                                page[key].update(rest[key])
                    for key in ("service_ids_by_action", "evidence_by_action"):
                        for aid, items in rest.get(key, {}).items():
                            page[key].setdefault(aid, []).extend(items)
                return page

            catalog = await call("list_response_actions", {})
            assert len(catalog["actions"]) == 87
            filtered = await call(
                "list_response_actions", {"categories": ["A", "B", "Z"]}
            )
            assert len(filtered["actions"]) == 17
            assert filtered["invalid_categories"] == ["Z"]
            args = {"action_ids": ["B02", "B09", "B02", "A01", "G14", "unknown"]}
            details = await call("get_response_actions", args)
            assert [a["action_id"] for a in details["actions"]] == [
                "B02",
                "B09",
                "A01",
                "G14",
            ]
            contacts = await call("get_response_agencies", args)
            links = contacts["service_ids_by_action"]
            assert links["A01"] == []
            assert set(contacts["agencies"]) == {
                sid for ids in links.values() for sid in ids
            }
            refs = await call("get_response_sources", args)
            assert any(
                row["source_id"] is None for row in refs["evidence_by_action"]["G14"]
            )
            for response in (details, contacts, refs):
                assert response["invalid_action_ids"] == ["unknown"]
            assert (
                await client.call_tool("get_response_actions", {"action_ids": []})
            ).is_error
            book = load_workbook(path)
            book["actions"]["E6"] = mode
            book.save(path)
            updated = await call("list_response_actions", {})
            assert updated["actions"][0]["action"] == mode

    asyncio.run(asyncio.wait_for(verify(), timeout=30))


def test_health_and_auth(mcp_url):
    url, _ = mcp_url
    assert httpx2.get(url.removesuffix("/mcp") + "/health").json() == {"status": "ok"}
    for headers in (
        {},
        {"Authorization": "Bearer invalid"},
        {"Authorization": "Basic invalid"},
    ):
        response = httpx2.post(url, headers=headers)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


def test_readiness_recovery(mcp_url):
    url, path = mcp_url
    base = url.removesuffix("/mcp")
    assert httpx2.get(base + "/ready").json() == {"status": "ready"}
    previous = path.read_bytes()
    try:
        path.unlink()
        assert httpx2.get(base + "/health").status_code == 200
        result = httpx2.get(base + "/ready")
        assert result.status_code == 503
        assert result.json() == {"status": "stale"}
    finally:
        path.write_bytes(previous)
    assert httpx2.get(base + "/ready").status_code == 200


@pytest.mark.parametrize("mcp_url", [None, ""], indirect=True)
def test_without_token(mcp_url):
    url, _ = mcp_url

    async def verify():
        async with Client(
            streamable_http_client(url), read_timeout_seconds=5
        ) as client:
            result = await client.call_tool("list_response_actions", {})
            assert not result.is_error
            assert len(result.structured_content["actions"]) == 87

    asyncio.run(asyncio.wait_for(verify(), timeout=15))
