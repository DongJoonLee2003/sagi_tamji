import asyncio
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from mcp.client import Client

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"


@pytest.fixture(scope="module")
def mcp_url(tmp_path_factory):
    with socket.socket() as listener:
        listener.bind((HOST, 0))
        port = listener.getsockname()[1]

    log_path = tmp_path_factory.mktemp("safetalk") / "server.log"
    env = {**os.environ, "SAFETALK_HOST": HOST, "SAFETALK_PORT": str(port)}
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
def test_streamable_http(mcp_url, mode):
    async def verify():
        async with Client(mcp_url, mode=mode, read_timeout_seconds=5) as client:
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
