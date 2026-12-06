# MCP Orchestrator Agents Kit

Proyecto completo para portfolio: un orquestador FastAPI que invoca tools estilo MCP, permite hot-swap de adaptadores y emite telemetría OpenTelemetry hacia Prometheus/Grafana.

## Qué incluye

- `orchestrator`: API FastAPI con endpoint `POST /tasks`.
- `tools/doc_search`: tool MCP HTTP que busca sobre un corpus local técnico.
- `tools/code_runner`: tool MCP HTTP con sandbox mock y guardrails.
- `agents/support_agent.py`: agente de soporte que decide tool según la intención del usuario.
- `agents/devops_agent.py`: agente que orquesta dos llamadas, búsqueda documental y comprobación de ejecución.
- `adapters/adapter_v1.tar.gz` y `adapter_v2.tar.gz`: adaptadores intercambiables en caliente mediante variable `ADAPTER_FILE`.
- `otel-collector`, `prometheus`, `grafana`: observabilidad lista para local.
- `ci/test_hot_swap.sh`: smoke test de aceptación.

## Arquitectura

```text
Usuario / Agente
      |
      v
FastAPI Orchestrator :8080
      |-- routing.py -> doc_search :8091
      |-- routing.py -> code_runner :8092
      |-- adapters/*.tar.gz -> postprocess v1/v2
      `-- OTEL spans/metrics -> Collector -> Prometheus -> Grafana
```

## Requisitos

- Windows 11 + WSL2 Ubuntu o Linux.
- Docker Desktop con integración WSL2.
- `make`, `curl`, `jq` recomendados.

En Ubuntu/WSL2:

```bash
sudo apt update
sudo apt install -y make curl jq python3-venv unzip
```

## Arranque local

```bash
unzip mcp-orchestrator-agents.zip
cd mcp-orchestrator-agents
make up
make health
make smoke
```

Servicios:

- Orquestador: `http://localhost:8080`
- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3000` usuario `admin`, contraseña `admin` (configurable con `GRAFANA_ADMIN_PASSWORD`). Todos los puertos del compose se publican solo en `127.0.0.1`.

## Uso API

Búsqueda documental:

```bash
curl -s http://localhost:8080/tasks \
  -H 'content-type: application/json' \
  -d '{"tool":"doc_search","input":{"q":"MCP OpenTelemetry RAG"},"tenant":"demo"}' | jq
```

Ejecución controlada:

```bash
curl -s http://localhost:8080/tasks \
  -H 'content-type: application/json' \
  -d '{"tool":"code_runner","input":{"code":"1+1"},"tenant":"demo"}' | jq
```

Payload bloqueado por guardrails:

```bash
curl -i http://localhost:8080/tasks \
  -H 'content-type: application/json' \
  -d '{"tool":"code_runner","input":{"code":"import os"}}'
```

## Agentes reales de ejemplo

Los agentes no llaman directamente a las tools. Llaman al orquestador, que enruta, aplica adapter y emite telemetría.

Llaman a `http://localhost:8080` salvo que `ORCHESTRATOR_URL` diga otra cosa (desde un contenedor, por ejemplo `docker run --network <red-de-compose> -e ORCHESTRATOR_URL=http://orchestrator:8080 ...` con la imagen de `agents/`).

### Agente de soporte técnico

Decide `doc_search` o `code_runner` con reglas simples:

```bash
make agent-support
python agents/support_agent.py "run: 1+1"
python agents/support_agent.py "Qué es QLoRA y cómo encaja con MCP"
```

### Agente DevOps

Hace dos pasos: busca documentación OTEL/MCP y valida el sandbox mock.

```bash
make agent-devops
```

## Hot-swap de adaptadores

Por defecto arranca `adapter_v1.tar.gz`. Cambia a v2 reiniciando sólo el orquestador:

```bash
docker compose stop orchestrator
ADAPTER_FILE=adapter_v2.tar.gz docker compose up -d orchestrator
curl -s http://localhost:8080/health | jq
make smoke
```

La respuesta debe cambiar de:

```json
"adapter": "v1", "style": "conciso"
```

a:

```json
"adapter": "v2", "style": "explicativo"
```

## Test de aceptación

```bash
make test
```

Valida que:

1. El orquestador arranca con v1.
2. Una llamada a `/tasks` devuelve `adapter:v1`.
3. Se reinicia sólo el orquestador con v2.
4. La misma llamada devuelve `adapter:v2` y `style:explicativo`.

## Observabilidad

Cada llamada del orquestador crea un span `mcp.tool.invoke` con atributos:

- `mcp.tool.name`
- `mcp.adapter.name`
- `mcp.tool.timeout_ms`
- `mcp.tool_result_status`
- `tenant` (1-64 caracteres `[A-Za-z0-9_.-]`; con otro valor `/tasks` responde 422 antes de llamar a la tool)

También registra el histograma `mcp_tool_latency_ms` con labels por tool, adapter y status.

En Grafana abre el dashboard `MCP / MCP Orchestrator`. En Prometheus puedes probar:

```promql
mcp_tool_latency_ms_count
mcp_tool_latency_ms_sum
```

El collector imprime trazas en logs:

```bash
docker compose logs -f otel-collector
```

## Estructura

```text
mcp-orchestrator-agents/
├─ docker-compose.yml
├─ orchestrator/
├─ tools/
├─ agents/
├─ adapters/
├─ ci/
├─ otel/
├─ grafana/
├─ prometheus.yml
└─ Makefile
```

## Despliegue en producción económico

Opción simple: VPS Docker con 2 vCPU y 4 GB RAM. Para una demo pública, expón sólo el orquestador detrás de Caddy/Traefik/Nginx con TLS. No expongas Grafana sin autenticación fuerte.

Pasos recomendados:

```bash
git clone <tu-repo>
cd mcp-orchestrator-agents
cp .env.example .env   # si añades secretos reales
ADAPTER_FILE=adapter_v2.tar.gz docker compose up -d --build
```

Endurecimiento mínimo:

- Añadir API key en el orquestador.
- Limitar `code_runner` a sandbox real o mantenerlo como dry-run.
- Separar red interna de tools.
- Persistir Grafana/Prometheus con volúmenes.
- Añadir alertas por tasa de error y latencia.

## Cómo extenderlo

Para añadir una nueva tool:

1. Crear carpeta en `tools/<tool_name>` con `server.py` y `manifest.json`.
2. Añadir servicio al `docker-compose.yml`.
3. Añadir ruta en `orchestrator/routing.py`.
4. Añadir test smoke.

Para añadir un adapter:

1. Crear `adapter.py` con `NAME` y `postprocess(tool_name, tool_data, user_input)`.
2. Empaquetarlo:

```bash
tar -C mi_adapter -czf adapters/adapter_v3.tar.gz .
ADAPTER_FILE=adapter_v3.tar.gz docker compose up -d orchestrator
```

## Validación local del cargador de adaptadores

Ejecuta las pruebas sin Docker ni servicios externos:

```bash
python3 -m unittest discover -s tests -v
```

El cargador acepta directorios y archivos regulares, rechaza rutas absolutas,
recorridos con `..`, enlaces y archivos especiales, y exige exactamente un
`adapter.py` con `postprocess` invocable. Los recursos temporales se conservan
mientras vive el adaptador y se limpian si la carga falla o al liberarlo.

Los adaptadores ejecutan código Python y deben proceder de una fuente de
confianza; la validación del TAR protege la extracción, no aísla su ejecución.

## Licencia

[MIT](LICENSE).
