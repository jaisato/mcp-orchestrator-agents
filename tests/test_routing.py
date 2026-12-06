import asyncio

from orchestrator.routing import resolve_route
from tools.code_runner.server import mcp as code_runner_mcp
from tools.doc_search.server import mcp as doc_search_mcp


def test_doc_search_route():
    assert resolve_route("doc_search")["timeout_ms"] == 2500


def test_fastmcp_tools_registered_and_invocable():
    cr_tools = asyncio.run(code_runner_mcp.list_tools())
    ds_tools = asyncio.run(doc_search_mcp.list_tools())
    assert any(t.name == "code_runner" for t in cr_tools)
    assert any(t.name == "doc_search" for t in ds_tools)

    cr_res = asyncio.run(code_runner_mcp.call_tool("code_runner", {"code": "1+1"}))
    cr_content = cr_res[0] if isinstance(cr_res, tuple) else cr_res
    assert cr_content and "2" in cr_content[0].text

    ds_res = asyncio.run(doc_search_mcp.call_tool("doc_search", {"q": "MCP protocol"}))
    ds_content = ds_res[0] if isinstance(ds_res, tuple) else ds_res
    assert ds_content and "mcp-001" in ds_content[0].text


def test_code_runner_guardrail_messages():
    import pytest
    from fastapi.testclient import TestClient
    from mcp.server.fastmcp.exceptions import ToolError

    from tools.code_runner import server

    r = TestClient(server.app).post("/mcp/invoke", json={"tool": "code_runner", "input": {"code": "import os"}})
    assert r.status_code == 400
    assert r.json() == {"detail": server.GUARDRAIL_MESSAGE}

    with pytest.raises(ToolError) as excinfo:
        asyncio.run(code_runner_mcp.call_tool("code_runner", {"code": "open('/etc/passwd')"}))
    assert str(excinfo.value).endswith(server.GUARDRAIL_MESSAGE)
    assert "400" not in str(excinfo.value)


def test_tool_tracing_is_installed_only_with_an_otlp_endpoint(monkeypatch):
    from tools.code_runner import server

    installed = []
    monkeypatch.setattr(server.trace, "set_tracer_provider", installed.append)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    server._setup_tracing()
    assert installed == []

    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-collector:4317")
    server._setup_tracing()
    assert len(installed) == 1
    installed[0].shutdown()


def test_tools_reject_oversized_bodies_without_reading_them(raw_post):
    from tools.code_runner import server as code_runner
    from tools.doc_search import server as doc_search

    for server in (code_runner, doc_search):
        status, delivered = raw_post(server.app, "/mcp/invoke", [b"{}"], declared=server.MAX_BODY_BYTES + 1)
        assert status == 413
        assert delivered == 0
