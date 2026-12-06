"""Orchestrator error mapping; the tool is replaced by an in-process transport."""
import io
import sys
import tarfile
import unittest
from pathlib import Path

try:
    import httpx
    import pytest
    from fastapi.testclient import TestClient
except ImportError as exc:  # stdlib-only `python3 -m unittest discover -s tests`
    raise unittest.SkipTest(f"requires the orchestrator dependencies ({exc.name})") from exc

ROOT = Path(__file__).resolve().parents[1] / "orchestrator"


@pytest.fixture
def client(tmp_path, monkeypatch):
    tarball = tmp_path / "adapter.tar.gz"
    code = b"NAME = 'test'\ndef postprocess(tool, data, user): return data\n"
    with tarfile.open(tarball, "w:gz") as tar:
        info = tarfile.TarInfo("adapter.py")
        info.size = len(code)
        tar.addfile(info, io.BytesIO(code))
    monkeypatch.setenv("ADAPTER_TARBALL", str(tarball))
    monkeypatch.setenv("OTEL_SDK_DISABLED", "true")
    monkeypatch.syspath_prepend(str(ROOT))
    for name in ("app", "routing", "schemas", "strict_json", "otel", "adapters", "adapters.loader"):
        sys.modules.pop(name, None)
    import app as app_module

    def use(handler):
        real = httpx.AsyncClient

        def factory(*args, **kwargs):
            return real(*args, transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(app_module.httpx, "AsyncClient", factory)

    yield TestClient(app_module.app), use
    for name in ("app", "routing", "schemas", "strict_json", "otel", "adapters", "adapters.loader"):
        sys.modules.pop(name, None)


def test_tool_rejection_keeps_4xx(client):
    test_client, use = client
    use(lambda request: httpx.Response(400, json={"detail": "Código bloqueado por guardrails"}))
    r = test_client.post("/tasks", json={"tool": "code_runner", "input": {"code": "import os"}})
    assert r.status_code == 400
    assert r.json()["detail"] == "Código bloqueado por guardrails"


def test_tool_failure_is_502_without_internal_url(client):
    test_client, use = client
    use(lambda request: httpx.Response(500, text="boom"))
    r = test_client.post("/tasks", json={"tool": "doc_search", "input": {"q": "mcp"}})
    assert r.status_code == 502
    assert "http://" not in r.json()["detail"]


def test_ok_path(client):
    test_client, use = client
    use(lambda request: httpx.Response(200, json={"status": "ok", "data": {"hits": []}}))
    r = test_client.post("/tasks", json={"tool": "doc_search", "input": {"q": "mcp"}})
    assert r.status_code == 200
    assert r.json()["output"] == {"hits": []}


def test_invalid_json_from_tool_is_502(client):
    test_client, use = client
    use(lambda request: httpx.Response(200, text="not json"))
    r = test_client.post("/tasks", json={"tool": "doc_search", "input": {"q": "mcp"}})
    assert r.status_code == 502


@pytest.mark.parametrize("data", [["a", "list"], "a string", None, 42])
def test_non_object_tool_data_is_502(client, data):
    test_client, use = client
    use(lambda request: httpx.Response(200, json={"status": "ok", "data": data}))
    r = test_client.post("/tasks", json={"tool": "doc_search", "input": {"q": "mcp"}})
    assert r.status_code == 502


def test_tool_response_without_data_reaches_adapter_as_empty_object(client):
    test_client, use = client
    use(lambda request: httpx.Response(200, json={"status": "ok"}))
    r = test_client.post("/tasks", json={"tool": "doc_search", "input": {"q": "mcp"}})
    assert r.status_code == 200
    assert r.json()["output"] == {}


def test_adapter_value_error_stays_sanitized_500(client, monkeypatch):
    test_client, use = client
    app_module = sys.modules["app"]

    def postprocess(tool, data, user):
        raise ValueError("secret internal detail")

    monkeypatch.setattr(app_module.adapter, "postprocess", postprocess)
    use(lambda request: httpx.Response(200, json={"status": "ok", "data": {}}))
    r = test_client.post("/tasks", json={"tool": "doc_search", "input": {"q": "mcp"}})
    assert r.status_code == 500
    assert "secret" not in r.json()["detail"]


@pytest.mark.parametrize("body", ["a string", ["a", "list"], None, 42])
def test_tool_rejection_with_non_object_json_keeps_4xx(client, body):
    test_client, use = client
    use(lambda request: httpx.Response(400, json=body))
    r = test_client.post("/tasks", json={"tool": "code_runner", "input": {"code": "x"}})
    assert r.status_code == 400
    assert r.json()["detail"] == "Petición rechazada por la tool MCP"


def test_adapter_http_exception_is_sanitized_500(client, monkeypatch):
    test_client, use = client
    app_module = sys.modules["app"]
    recorded = []
    monkeypatch.setattr(app_module.latency_hist, "record", lambda value, attrs: recorded.append(attrs))

    def postprocess(tool, data, user):
        raise app_module.HTTPException(418, "adapter secret")

    monkeypatch.setattr(app_module.adapter, "postprocess", postprocess)
    use(lambda request: httpx.Response(200, json={"status": "ok", "data": {}}))
    r = test_client.post("/tasks", json={"tool": "doc_search", "input": {"q": "mcp"}})
    assert r.status_code == 500
    assert "secret" not in r.json()["detail"]
    assert recorded[-1]["mcp.tool_result_status"] == "error"


@pytest.mark.parametrize(
    "error",
    [
        lambda: httpx.HTTPStatusError(
            "boom",
            request=httpx.Request("GET", "http://internal/x"),
            response=httpx.Response(403, json={"detail": "adapter secret"}),
        ),
        lambda: httpx.ReadTimeout("adapter timeout secret"),
        lambda: httpx.ConnectError("adapter connect secret"),
    ],
)
def test_adapter_httpx_errors_are_sanitized_500(client, monkeypatch, error):
    test_client, use = client
    app_module = sys.modules["app"]
    recorded = []
    monkeypatch.setattr(app_module.latency_hist, "record", lambda value, attrs: recorded.append(attrs))

    def postprocess(tool, data, user):
        raise error()

    monkeypatch.setattr(app_module.adapter, "postprocess", postprocess)
    use(lambda request: httpx.Response(200, json={"status": "ok", "data": {}}))
    r = test_client.post("/tasks", json={"tool": "doc_search", "input": {"q": "mcp"}})
    assert r.status_code == 500
    assert "secret" not in r.json()["detail"]
    assert recorded[-1]["mcp.tool_result_status"] == "error"


@pytest.mark.parametrize("tenant", ["", "x" * 65, "a b", "evil\nlog"])
def test_invalid_tenant_is_rejected_before_calling_the_tool(client, tenant):
    test_client, use = client

    def handler(request):
        raise AssertionError("the tool must not be called")

    use(handler)
    r = test_client.post("/tasks", json={"tool": "doc_search", "input": {"q": "mcp"}, "tenant": tenant})
    assert r.status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        # json.loads acepta NaN y escapes \ud800 sin pareja: la llamada a la tool
        # fallaba al serializarse y /tasks respondía 500 (o el 422 del tenant no se
        # podía serializar y salía un 500 sin manejar).
        '{"tool": "doc_search", "input": {"q": NaN}}',
        '{"tool": "doc_search", "input": {"q": -Infinity}}',
        '{"tool": "doc_search", "input": {"q": "a\\ud800"}}',
        '{"tool": "doc_search", "input": {"\\udfff": "q"}}',
        '{"tool": "doc_search", "input": {"q": "ok"}, "tenant": "\\ud800"}',
        # 1e999 no es una constante: desborda el float y json.loads lo deja en inf.
        '{"tool": "doc_search", "input": {"q": [{"a": 1e999}]}}',
        '{"tool": "doc_search", "input": {"q": "ok"}, "tenant": -1e999}',
    ],
)
def test_json_the_tool_cannot_receive_is_422_not_500(client, body):
    test_client, use = client
    calls = []
    use(lambda request: calls.append(request) or httpx.Response(200, json={"status": "ok", "data": {}}))
    r = TestClient(test_client.app, raise_server_exceptions=False).post(
        "/tasks", content=body, headers={"content-type": "application/json"}
    )
    assert r.status_code == 422, r.text
    assert r.json()["detail"][0]["type"] == "json_invalid"
    assert calls == []


def test_paired_surrogate_escape_reaches_the_tool(client):
    test_client, use = client
    seen = []
    use(lambda request: seen.append(request.content) or httpx.Response(200, json={"status": "ok", "data": {}}))
    body = '{"tool": "doc_search", "input": {"q": "\\ud83d\\ude00"}}'
    r = test_client.post("/tasks", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 200, r.text
    assert "\U0001f600".encode() in seen[0]


@pytest.mark.parametrize("declared", [True, False], ids=["content-length", "chunked"])
def test_oversized_body_is_413_without_reading_it_whole(client, raw_post, declared):
    # FastAPI no acota el cuerpo y lo leía entero antes de validarlo: unos GB (también los de una petición
    # simple de otra web, que luego rechaza por Content-Type) dejaban al orquestador sin memoria.
    test_client, use = client

    def handler(request):
        raise AssertionError("the tool must not be called")

    use(handler)
    limit = sys.modules["app"].MAX_BODY_BYTES
    chunk = b"a" * (64 * 1024)
    chunks = [b'{"tool": "doc_search", "input": {"q": "', *([chunk] * (limit // len(chunk) * 4))]
    status, delivered = raw_post(
        test_client.app, "/tasks", chunks, declared=sum(map(len, chunks)) if declared else None
    )
    assert status == 413
    # Con Content-Length no se lee nada; por trozos, como mucho el tope y el trozo que lo pasa.
    assert delivered == 0 if declared else delivered <= limit + len(chunk)


def test_body_just_under_the_limit_still_reaches_the_tool(client):
    test_client, use = client
    seen = []
    use(lambda request: seen.append(len(request.content)) or httpx.Response(200, json={"status": "ok", "data": {}}))
    limit = sys.modules["app"].MAX_BODY_BYTES
    prefix, suffix = '{"tool": "code_runner", "input": {"code": "', '"}, "tenant": "agent-support"}'
    body = prefix + "x" * (limit - len(prefix) - len(suffix)) + suffix
    assert len(body.encode()) == limit
    r = test_client.post("/tasks", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 200, r.text
    # Lo que se reenvía a la tool cabe en su tope (el del orquestador más un margen).
    from tools.code_runner import server

    assert seen and seen[0] <= server.MAX_BODY_BYTES
