import asyncio
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import httpx2
import pytest
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
TEST_TOKEN = secrets.token_urlsafe(32)


@pytest.fixture(scope="module")
def mcp_url(tmp_path_factory, request):
    enabled = getattr(request, "param", True)
    with socket.socket() as listener:
        listener.bind((HOST, 0))
        port = listener.getsockname()[1]

    log_path = tmp_path_factory.mktemp("safetalk") / "server.log"
    env = {**os.environ, "SAFETALK_HOST": HOST, "SAFETALK_PORT": str(port)}
    env.pop("MCP_AUTH_ENABLED", None)
    if enabled:
        env["MCP_AUTH_ENABLED"] = "true"
    env["MCP_AUTH_TOKEN"] = TEST_TOKEN
    for key in (
        "NAVER_CLIENT_ID",
        "NAVER_CLIENT_SECRET",
        "XAI_API_KEY",
        "BRAVE_SEARCH_API_KEY",
    ):
        env.pop(key, None)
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

            yield f"http://{HOST}:{port}/mcp"
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


@pytest.mark.parametrize("mode", ["2026-07-28", "legacy"])
@pytest.mark.parametrize("mcp_url", [True, False], indirect=True)
def test_streamable_http(mcp_url, mode, request):
    async def verify():
        async with (
            httpx2.AsyncClient(
                headers={"Authorization": f"Bearer {TEST_TOKEN}"}
                if request.node.callspec.params["mcp_url"] else {}
            ) as http_client,
            Client(
                streamable_http_client(mcp_url, http_client=http_client),
                mode=mode,
                read_timeout_seconds=5,
            ) as client,
        ):
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            inputs = {
                "search_similar_cases": ("query", "naver"),
                "search_entity_reports": ("entity_name", "x"),
                "search_official_warnings": ("query", "official"),
            }
            assert tools.keys() == inputs.keys()
            for name, (field, platform) in inputs.items():
                assert tools[name].input_schema["required"] == [field]
                assert tools[name].output_schema is not None

                result = await client.call_tool(
                    name, {field: "팀미션", "platforms": [platform]}
                )
                assert not result.is_error
                assert result.structured_content["status"] == "failure"
                assert result.structured_content["result_count"] == 0
                assert all(
                    error["code"] == "missing_credentials"
                    for error in result.structured_content["errors"]
                )

                invalid = await client.call_tool(name, {})
                assert invalid.is_error

    asyncio.run(asyncio.wait_for(verify(), timeout=15))


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE", "OPTIONS"])
@pytest.mark.parametrize(
    "authorization", [None, "Bearer wrong-token", "Basic wrong-token"]
)
def test_mcp_rejects_unauthorized_requests(mcp_url, method, authorization):
    headers = {"Authorization": authorization} if authorization else {}
    response = httpx.request(method, mcp_url, headers=headers, timeout=5)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_health_check_is_public(mcp_url):
    response = httpx.get(mcp_url.removesuffix("/mcp") + "/health", timeout=5)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("token", [None, "", "   "])
def test_server_refuses_to_start_without_a_token(token):
    env = {**os.environ, "MCP_AUTH_ENABLED": "true"}
    if token is None:
        env.pop("MCP_AUTH_TOKEN", None)
    else:
        env["MCP_AUTH_TOKEN"] = token
    result = subprocess.run(
        [sys.executable, "-m", "server"],
        check=False,
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode != 0
    assert "Set MCP_AUTH_TOKEN" in result.stderr
