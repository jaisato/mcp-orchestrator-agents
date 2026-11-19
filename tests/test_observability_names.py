"""El dashboard y el README consultan las series que el collector publica.

Nada ataba esos nombres: el histograma se declara en orchestrator/otel.py, el
exportador prometheus del collector decide con qué nombre llega a Prometheus
(otel/collector-config.yaml) y el dashboard de Grafana y el README lo consultan
por ese nombre. Si uno de los tres se mueve, los paneles se quedan sin datos y
ningún otro test lo ve.
"""
import json
import re
import unittest
from pathlib import Path

try:
    import yaml
except ImportError as exc:  # stdlib-only `python3 -m unittest discover -s tests`
    raise unittest.SkipTest(f"requires PyYAML ({exc.name})") from exc

ROOT = Path(__file__).resolve().parents[1]

# Sufijo que el exportador añade al nombre según la unidad del instrumento.
UNIT_SUFFIX = {"ms": "milliseconds", "s": "seconds"}


def _published_series() -> set[str]:
    source = (ROOT / "orchestrator" / "otel.py").read_text(encoding="utf-8")
    name, unit = re.search(r'create_histogram\(\s*"([^"]+)",\s*unit="([^"]+)"', source).groups()
    config = yaml.safe_load((ROOT / "otel" / "collector-config.yaml").read_text(encoding="utf-8"))
    # Salvo con `add_metric_suffixes: false`, el exportador prometheus añade la
    # unidad al nombre. Comprobado con la imagen del compose (collector-contrib
    # 0.104.0): sin la opción publica mcp_tool_latency_ms_milliseconds_*.
    if config["exporters"]["prometheus"].get("add_metric_suffixes", True):
        name = f"{name}_{UNIT_SUFFIX[unit]}"
    return {f"{name}_{suffix}" for suffix in ("bucket", "count", "sum")}


def _queried_series(promql: str) -> set[str]:
    return set(re.findall(r"\bmcp_\w+", promql))


def test_dashboard_queries_series_the_collector_publishes():
    dashboard = json.loads((ROOT / "grafana" / "dashboards" / "mcp.json").read_text(encoding="utf-8"))
    queried = {
        series
        for panel in dashboard["panels"]
        for target in panel.get("targets", [])
        for series in _queried_series(target["expr"])
    }

    assert queried, "el dashboard no consulta ninguna serie mcp_*"
    assert queried <= _published_series()


def test_readme_queries_series_the_collector_publishes():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```promql\n(.*?)```", readme, flags=re.DOTALL)
    queried = {series for block in blocks for series in _queried_series(block)}

    assert queried, "el README no propone ninguna consulta mcp_*"
    assert queried <= _published_series()
