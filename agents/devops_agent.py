"""Agente DevOps: genera un diagnóstico usando búsqueda documental y validación de snippet."""
import asyncio
import os

import httpx
from rich import print

# Configurable: dentro de la imagen de agents/Dockerfile, localhost es el propio
# contenedor y el orquestador no está ahí (en Compose es http://orchestrator:8080).
ORCH = os.getenv("ORCHESTRATOR_URL", "http://localhost:8080").rstrip("/") + "/tasks"

async def call(tool, input):
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(ORCH, json={"tool": tool, "input": input, "tenant":"agent-devops"})
        r.raise_for_status()
        return r.json()["output"]

async def main():
    docs = await call("doc_search", {"q":"OpenTelemetry métricas trazas MCP"})
    calc = await call("code_runner", {"code":"1+1"})
    print("[bold]Agente DevOps[/bold]")
    print({"diagnostic":"El stack MCP responde y el sandbox mock ejecuta comprobación básica.", "docs":docs, "check":calc})

if __name__ == "__main__":
    asyncio.run(main())
