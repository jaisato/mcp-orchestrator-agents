import importlib.util
from pathlib import Path

import pytest

AGENTS = Path(__file__).resolve().parents[1] / "agents"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"agent_{name}", AGENTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", ["support_agent", "devops_agent"])
def test_agents_default_to_the_local_orchestrator(name, monkeypatch):
    monkeypatch.delenv("ORCHESTRATOR_URL", raising=False)
    assert _load(name).ORCH == "http://localhost:8080/tasks"


@pytest.mark.parametrize("name", ["support_agent", "devops_agent"])
def test_agents_honour_orchestrator_url(name, monkeypatch):
    # Dentro de la imagen de agents/, localhost es el propio contenedor.
    monkeypatch.setenv("ORCHESTRATOR_URL", "http://orchestrator:8080/")
    assert _load(name).ORCH == "http://orchestrator:8080/tasks"


def test_support_agent_still_chooses_the_tool():
    agent = _load("support_agent")
    assert agent.choose_tool("run: 1+1") == ("code_runner", {"code": "1+1"})
    assert agent.choose_tool("Qué es MCP") == ("doc_search", {"q": "Qué es MCP"})
