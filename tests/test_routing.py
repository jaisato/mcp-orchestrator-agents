from orchestrator.routing import resolve_route


def test_doc_search_route():
    assert resolve_route("doc_search")["timeout_ms"] == 2500
