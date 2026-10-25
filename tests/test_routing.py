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
