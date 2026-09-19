from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

resource = Resource.create({"service.name": "mcp-orchestrator"})
trace_provider = TracerProvider(resource=resource)
trace_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
trace.set_tracer_provider(trace_provider)
metric_reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=3000)
metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[metric_reader]))
tracer = trace.get_tracer("mcp.orchestrator")
meter = metrics.get_meter("mcp.orchestrator")
latency_hist = meter.create_histogram("mcp_tool_latency_ms", unit="ms", description="Latencia de invocaciones MCP")
