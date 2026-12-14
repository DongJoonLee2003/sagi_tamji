import asyncio
import json
import shutil

import pytest
from openpyxl import load_workbook

from repository import WORKBOOK, Repository
from server import RepositoryCache, create_app, main


@pytest.mark.parametrize(
    "sheet,cell,value",
    [
        ("actions", "B7", "A01"),
        ("actions", "E6", None),
        ("actions", "E5", "unknown"),
        ("actions_agencies", "C6", "missing"),
        ("action_sources", "D6", "missing"),
    ],
)
def test_invalid_data(tmp_path, sheet, cell, value):
    path = tmp_path / "invalid.xlsx"
    book = load_workbook(WORKBOOK)
    book[sheet][cell] = value
    book.save(path)
    with pytest.raises(ValueError, match=sheet):
        Repository(path)
    assert not (tmp_path / "action_summary.json").exists()


def test_cache_and_recovery(tmp_path):
    async def verify():
        path = tmp_path / "test.xlsx"
        summary = tmp_path / "action_summary.json"
        cache = RepositoryCache(path)
        assert not summary.exists()
        shutil.copyfile(WORKBOOK, path)
        first, second = await asyncio.gather(cache.get(), cache.get())
        assert first is second
        previous = summary.read_bytes()
        book = load_workbook(path)
        book["actions"]["E6"] = None
        book.save(path)
        assert await cache.get() is first
        assert cache.stale
        assert summary.read_bytes() == previous
        book["actions"]["E6"] = "변경"
        book.save(path)
        updated = await cache.get()
        assert updated is not first
        assert not cache.stale
        assert json.loads(summary.read_bytes()) == [
            row.model_dump() for row in updated.summary
        ]
        assert updated.summary[0].action == "변경"

    asyncio.run(verify())


def test_invalid_token(monkeypatch):
    monkeypatch.setenv("MCP_AUTH_TOKEN", "bad token")
    with pytest.raises(SystemExit, match="MCP_AUTH_TOKEN"):
        create_app("127.0.0.1")


@pytest.mark.parametrize("port", ["0", "65536", "abc"])
def test_bad_port(monkeypatch, port):
    monkeypatch.setenv("SAFETALK_PORT", port)
    with pytest.raises(SystemExit, match="SAFETALK_PORT"):
        main()


def test_first_load_and_read_only_input(tmp_path):
    from mcp.server.mcpserver.exceptions import ToolError

    async def verify():
        source = tmp_path / "input"
        source.mkdir()
        path = source / "db.xlsx"
        output = tmp_path / "cache" / "summary.json"
        cache = RepositoryCache(path, output)
        with pytest.raises(ToolError, match="찾을 수 없습니다"):
            await cache.get()
        shutil.copyfile(WORKBOOK, path)
        source.chmod(0o555)
        try:
            assert len((await cache.get()).actions) == 87
            assert output.is_file()
            assert not cache.stale
        finally:
            source.chmod(0o755)

    asyncio.run(verify())


def test_unwritable_summary_keeps_queries_available(tmp_path, caplog):
    output = tmp_path / "action_summary.json"
    output.mkdir()
    cache = RepositoryCache(WORKBOOK, output)
    db = asyncio.run(cache.get())
    assert len(db.summary) == 87
    assert db.actions["B02"].steps
    assert not cache.stale
    assert "요약 JSON 저장 실패" in caplog.text
