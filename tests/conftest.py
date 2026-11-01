import os

# tools/*/server.py configuran el exportador OTLP al importarse si
# OTEL_EXPORTER_OTLP_ENDPOINT está en el entorno (p. ej. tras `source .env`), y
# orchestrator/otel.py lo hace siempre: con el SDK desactivado ningún test
# intenta exportar spans a un collector, que solo añadía reintentos y ruido en
# stderr al terminar. setdefault: quien quiera trazas en los tests puede
# exportar OTEL_SDK_DISABLED=false.
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
