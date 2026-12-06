import os

from fastapi import FastAPI, HTTPException
from mcp.server.fastmcp import FastMCP
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from pydantic import BaseModel


def _setup_tracing() -> None:
    """Exporta por OTLP los spans del servicio.

    FastAPIInstrumentor solo crea spans si hay un TracerProvider del SDK; sin él
    usaba el proveedor no-op y, aunque docker-compose fija OTEL_SERVICE_NAME y
    OTEL_EXPORTER_OTLP_ENDPOINT, la traza que propaga el orquestador (cabecera
    traceparent de HTTPXClientInstrumentor) terminaba en él: la tool nunca
    aparecía en el collector. Resource.create() toma el nombre de
    OTEL_SERVICE_NAME y el SDK respeta OTEL_SDK_DISABLED. Sin endpoint
    configurado (tests, `python server.py` por stdio) no se instala nada, para
    no reintentar conexiones a localhost:4317 ni ensuciar stderr.
    """
    if not (os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")):
        return
    provider = TracerProvider(resource=Resource.create())
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)


_setup_tracing()

# Tope del cuerpo de /mcp/invoke: el de /tasks en el orquestador (1 MiB) más un margen para "tool" y
# "tenant", que añade al reenviar. Sin él, FastAPI leía entero cualquier cuerpo antes de validarlo.
MAX_BODY_BYTES = 1024 * 1024 + 4096
app = FastAPI(title="MCP Tool - code_runner", max_body_size=MAX_BODY_BYTES)
FastAPIInstrumentor.instrument_app(app)
mcp = FastMCP("code_runner")
class Invoke(BaseModel):
    tool: str
    input: dict
    tenant: str = "demo"

@app.get("/mcp/manifest")
def manifest():
    return {"name":"code_runner","description":"Ejecutor controlado de snippets Python demo","guardrails":["no imports","no IO","timeout simulated"]}

GUARDRAIL_MESSAGE = "Código bloqueado por guardrails"


class GuardrailError(ValueError):
    """El snippet incumple los guardrails; HTTP lo traduce a 400 y MCP a error de tool."""


def run_snippet(code: str) -> dict:
    if "import" in code or "open(" in code or "__" in code:
        raise GuardrailError(GUARDRAIL_MESSAGE)
    if code.strip() == "1+1":
        result = 2
    elif "sum(" in code:
        result = "simulated_sum_result"
    else:
        result = f"dry_run_ok:{code[:80]}"
    return {"status":"ok", "data":{"code": code, "stdout": str(result), "safety":"sandbox-mock"}}


@app.post("/mcp/invoke")
def invoke(req: Invoke):
    try:
        return run_snippet(str(req.input.get("code", "")))
    except GuardrailError as exc:
        raise HTTPException(400, str(exc)) from exc


@mcp.tool(name="code_runner", description="Ejecutor controlado de snippets Python demo")
def code_runner_tool(code: str, tenant: str = "demo") -> dict:
    # Antes llamaba a invoke() y la HTTPException llegaba al cliente MCP como
    # "400: Código bloqueado..."; GuardrailError da el mensaje limpio.
    return run_snippet(code)


if __name__ == "__main__":
    mcp.run(transport="stdio")
