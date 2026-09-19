import os

ROUTES = {
    "doc_search": {"url": os.getenv("DOC_SEARCH_URL", "http://localhost:8091"), "timeout_ms": 2500},
    "code_runner": {"url": os.getenv("CODE_RUNNER_URL", "http://localhost:8092"), "timeout_ms": 2500},
}

def resolve_route(tool: str) -> dict:
    if tool not in ROUTES:
        raise KeyError(f"Tool no soportada: {tool}")
    return ROUTES[tool]
