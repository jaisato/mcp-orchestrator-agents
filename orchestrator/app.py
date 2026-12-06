import os
import time

import httpx
from fastapi import FastAPI, HTTPException
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.trace import Status, StatusCode

from adapters.loader import load_adapter
from otel import latency_hist, tracer
from routing import resolve_route
from schemas import TaskRequest, TaskResponse
from strict_json import StrictJSONRoute

app = FastAPI(title="MCP Orchestrator with Agent Examples", version="1.0.0")
# Antes de declarar las rutas: NaN/Infinity y surrogates sueltos dan 422 (ver strict_json.py).
app.router.route_class = StrictJSONRoute
FastAPIInstrumentor.instrument_app(app)
HTTPXClientInstrumentor().instrument()
# Mismo sitio que en docker-compose.yml: fuera de /app/adapters, que es el paquete
# Python con loader.py (un volumen montado ahí lo taparía).
adapter = load_adapter(os.getenv("ADAPTER_TARBALL", "/adapters/adapter_v1.tar.gz"))
# Tope del cuerpo de /tasks. La entrada de una tool es una consulta o un snippet (unos KB), pero FastAPI no
# acota el cuerpo y lo lee entero antes de validarlo, también el de una petición simple de otra web (sin
# preflight CORS) que luego rechaza por Content-Type: unos GB dejaban al orquestador sin memoria. Por encima,
# 413 sin leerlo (o en cuanto se pasa, si llega por trozos). Las tools aceptan esto más un margen.
MAX_BODY_BYTES = 1024 * 1024

@app.get("/health")
def health():
    return {"status": "ok", "adapter": adapter.name}

@app.post("/tasks", response_model=TaskResponse, max_body_size=MAX_BODY_BYTES)
async def run_task(req: TaskRequest):
    route = resolve_route(req.tool)
    url = route["url"].rstrip("/") + "/mcp/invoke"
    start = time.perf_counter()
    status = "ok"
    with tracer.start_as_current_span("mcp.tool.invoke") as span:
        span.set_attribute("mcp.tool.name", req.tool)
        span.set_attribute("mcp.adapter.name", adapter.name)
        span.set_attribute("mcp.tool.timeout_ms", route["timeout_ms"])
        span.set_attribute("tenant", req.tenant)
        try:
            # 1) Tool call only: the httpx handlers below apply to the request,
            #    raise_for_status and JSON decoding, never to adapter code.
            try:
                async with httpx.AsyncClient(timeout=route["timeout_ms"] / 1000) as client:
                    r = await client.post(url, json={"tool": req.tool, "input": req.input, "tenant": req.tenant})
                    r.raise_for_status()
                    try:
                        tool_result = r.json()
                    except ValueError:
                        tool_result = None
            except httpx.TimeoutException as e:
                status = "timeout"; span.record_exception(e); span.set_status(Status(StatusCode.ERROR)); raise HTTPException(504, "Timeout invocando tool MCP")
            except httpx.HTTPStatusError as e:
                # The tool rejected the call. A 4xx (e.g. guardrail block) is the
                # caller's fault and keeps its status and the tool's detail; any
                # other upstream failure is a 502. Never leak internal URLs.
                status = "error"; span.record_exception(e); span.set_status(Status(StatusCode.ERROR))
                upstream = e.response.status_code
                if 400 <= upstream < 500:
                    detail = "Petición rechazada por la tool MCP"
                    try:
                        body = e.response.json()
                    except ValueError:
                        body = None
                    # A valid JSON body that is not an object (string, list, null)
                    # has no "detail": keep the upstream 4xx with the generic message.
                    if isinstance(body, dict) and "detail" in body:
                        detail = body["detail"]
                    raise HTTPException(upstream, detail)
                raise HTTPException(502, f"La tool MCP respondió {upstream}")
            except httpx.HTTPError as e:
                status = "error"; span.record_exception(e); span.set_status(Status(StatusCode.ERROR)); raise HTTPException(502, "Error invocando tool MCP")
            except Exception as e:  # noqa: BLE001  # último recurso: cualquier otro fallo, al span y como 500 saneado
                status = "error"; span.record_exception(e); span.set_status(Status(StatusCode.ERROR)); raise HTTPException(500, "Error interno del orquestador")
            tool_data = tool_result.get("data", {}) if isinstance(tool_result, dict) else None
            if not isinstance(tool_data, dict):
                # Malformed tool response (non-JSON, non-object, or a "data" that
                # is not an object): upstream error, not an adapter failure.
                status = "error"; span.set_status(Status(StatusCode.ERROR)); raise HTTPException(502, "Respuesta no válida de la tool MCP")

            # 2) Adapter code: whatever it raises (HTTPException, httpx errors,
            #    ValueError...) is an internal failure -> sanitized 500.
            try:
                output = adapter.postprocess(req.tool, tool_data, req.input)
                return TaskResponse(status="ok", routed_to=url, adapter=adapter.name, output=output)
            except Exception as e:  # noqa: BLE001  # código del adapter cargado en caliente: cualquier fallo es un 500 saneado
                status = "error"; span.record_exception(e); span.set_status(Status(StatusCode.ERROR)); raise HTTPException(500, "Error interno del orquestador")
        finally:
            elapsed = (time.perf_counter() - start) * 1000
            span.set_attribute("mcp.tool_result_status", status)
            latency_hist.record(elapsed, {"mcp.tool.name": req.tool, "mcp.adapter.name": adapter.name, "mcp.tool_result_status": status})
