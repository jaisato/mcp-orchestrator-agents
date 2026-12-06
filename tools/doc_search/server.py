import os

from fastapi import FastAPI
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
app = FastAPI(title="MCP Tool - doc_search", max_body_size=MAX_BODY_BYTES)
FastAPIInstrumentor.instrument_app(app)
mcp = FastMCP("doc_search")

DOCS = [
    {"id":"rag-001","title":"RAG local","text":"Un RAG combina recuperación semántica con generación para responder con contexto trazable."},
    {"id":"mcp-001","title":"Model Context Protocol","text":"MCP estandariza cómo un agente descubre e invoca tools externas mediante manifiestos y llamadas controladas."},
    {"id":"otel-001","title":"OpenTelemetry","text":"OpenTelemetry permite emitir trazas, métricas y logs de servicios distribuidos."},
    {"id":"qlora-001","title":"QLoRA adapters","text":"QLoRA entrena adaptadores eficientes sobre modelos base cuantizados para especializar comportamiento."},
]
class Invoke(BaseModel):
    tool: str
    input: dict
    tenant: str = "demo"

@app.get("/mcp/manifest")
def manifest():
    return {"name":"doc_search","description":"Busca documentos locales de IA engineering","input_schema":{"q":"string"}}

@app.post("/mcp/invoke")
def invoke(req: Invoke):
    q = str(req.input.get("q", "")).lower()
    hits = []
    for doc in DOCS:
        score = sum(1 for term in q.split() if term in (doc["title"]+" "+doc["text"]).lower())
        if score > 0:
            hits.append({**doc, "score": score})
    hits = sorted(hits, key=lambda x: x["score"], reverse=True)[:3] or DOCS[:2]
    return {"status":"ok", "data":{"query": q, "hits": hits}}


@mcp.tool(name="doc_search", description="Busca documentos locales de IA engineering")
def doc_search_tool(q: str, tenant: str = "demo") -> dict:
    return invoke(Invoke(tool="doc_search", input={"q": q}, tenant=tenant))


if __name__ == "__main__":
    mcp.run(transport="stdio")
