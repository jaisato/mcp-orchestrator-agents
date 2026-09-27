import os, time
from fastapi import FastAPI, HTTPException
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.trace import Status, StatusCode
import httpx
from schemas import TaskRequest, TaskResponse
from routing import resolve_route
from adapters.loader import load_adapter
from otel import tracer, latency_hist

app = FastAPI(title="MCP Orchestrator with Agent Examples", version="1.0.0")
FastAPIInstrumentor.instrument_app(app)
HTTPXClientInstrumentor().instrument()
adapter = load_adapter(os.getenv("ADAPTER_TARBALL", "/app/adapters/adapter_v1.tar.gz"))

class _UpstreamResponseError(HTTPException):
    """Raised by the orchestrator itself for an unusable tool response.

    Only this subclass is passed through unchanged; an HTTPException raised by
    an adapter's postprocess must not leak its status/detail.
    """


@app.get("/health")
def health():
    return {"status": "ok", "adapter": adapter.name}

@app.post("/tasks", response_model=TaskResponse)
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
            async with httpx.AsyncClient(timeout=route["timeout_ms"] / 1000) as client:
                r = await client.post(url, json={"tool": req.tool, "input": req.input, "tenant": req.tenant})
                r.raise_for_status()
                # Only a malformed tool response is an upstream (502) error; a
                # ValueError from the adapter or response validation below must
                # stay a sanitized 500.
                try:
                    tool_result = r.json()
                except ValueError:
                    tool_result = None
            if not isinstance(tool_result, dict):
                status = "error"; span.set_status(Status(StatusCode.ERROR)); raise _UpstreamResponseError(502, "Respuesta no válida de la tool MCP")
            output = adapter.postprocess(req.tool, tool_result.get("data", {}), req.input)
            return TaskResponse(status="ok", routed_to=url, adapter=adapter.name, output=output)
        except _UpstreamResponseError:
            raise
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
        except Exception as e:
            status = "error"; span.record_exception(e); span.set_status(Status(StatusCode.ERROR)); raise HTTPException(500, "Error interno del orquestador")
        finally:
            elapsed = (time.perf_counter() - start) * 1000
            span.set_attribute("mcp.tool_result_status", status)
            latency_hist.record(elapsed, {"mcp.tool.name": req.tool, "mcp.adapter.name": adapter.name, "mcp.tool_result_status": status})
