"""Agente DevOps: genera un diagnóstico usando búsqueda documental y validación de snippet."""
import asyncio

import httpx
from rich import print

ORCH = "http://localhost:8080/tasks"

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
