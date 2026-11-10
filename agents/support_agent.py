"""Agente realista: enruta preguntas técnicas a doc_search o code_runner vía orquestador."""
import asyncio
import os
import sys

import httpx
from rich import print

# Configurable: dentro de la imagen de agents/Dockerfile, localhost es el propio
# contenedor y el orquestador no está ahí (en Compose es http://orchestrator:8080).
ORCH = os.getenv("ORCHESTRATOR_URL", "http://localhost:8080").rstrip("/") + "/tasks"

def choose_tool(message: str) -> tuple[str, dict]:
    low = message.lower()
    if low.startswith("run:") or "ejecuta" in low or "calcula" in low:
        return "code_runner", {"code": message.replace("run:", "").strip()}
    return "doc_search", {"q": message}

async def main():
    user = " ".join(sys.argv[1:]) or "Qué es MCP y cómo se observa con OTEL"
    tool, payload = choose_tool(user)
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(ORCH, json={"tool": tool, "input": payload, "tenant": "agent-support"})
        r.raise_for_status()
        data = r.json()
    print("[bold]Agente soporte técnico[/bold]")
    print({"user": user, "selected_tool": tool, "answer": data["output"]})

if __name__ == "__main__":
    asyncio.run(main())
