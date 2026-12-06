import asyncio
import os

import pytest

# tools/*/server.py configuran el exportador OTLP al importarse si
# OTEL_EXPORTER_OTLP_ENDPOINT está en el entorno (p. ej. tras `source .env`), y
# orchestrator/otel.py lo hace siempre: con el SDK desactivado ningún test
# intenta exportar spans a un collector, que solo añadía reintentos y ruido en
# stderr al terminar. setdefault: quien quiera trazas en los tests puede
# exportar OTEL_SDK_DISABLED=false.
os.environ.setdefault("OTEL_SDK_DISABLED", "true")


@pytest.fixture
def raw_post():
    """POST directo a una app ASGI: ``(status, bytes del cuerpo que la app llegó a leer)``.

    TestClient lee el cuerpo entero antes de entregarlo, así que no sirve para ver cuánto lee la app. Con
    ``declared`` se envía Content-Length con ese valor; sin él, el cuerpo va por trozos (chunked).
    """

    def post(app, path, chunks, *, declared=None):
        pending = list(chunks)
        delivered = 0
        sent = []

        async def receive():
            nonlocal delivered
            if not pending:
                return {"type": "http.disconnect"}
            chunk = pending.pop(0)
            delivered += len(chunk)
            return {"type": "http.request", "body": chunk, "more_body": bool(pending)}

        async def send(message):
            sent.append(message)

        framing = (b"content-length", str(declared).encode()) if declared is not None else (b"transfer-encoding", b"chunked")
        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
            "scheme": "http", "path": path, "raw_path": path.encode(), "root_path": "", "query_string": b"",
            "headers": [(b"content-type", b"application/json"), framing],
            "client": ("127.0.0.1", 50000), "server": ("testserver", 80), "state": {},
        }
        asyncio.run(app(scope, receive, send))
        return next(m["status"] for m in sent if m["type"] == "http.response.start"), delivered

    return post
