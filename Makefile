.PHONY: up down logs health smoke agent-support agent-devops swap-v1 swap-v2 test
up:
	ADAPTER_FILE=$${ADAPTER_FILE:-adapter_v1.tar.gz} docker compose up -d --build

down:
	docker compose down -v

logs:
	docker compose logs -f --tail=200

health:
	curl -s http://localhost:8080/health | jq

smoke:
	curl -s http://localhost:8080/tasks -H 'content-type: application/json' -d '{"tool":"doc_search","input":{"q":"MCP OpenTelemetry"}}' | jq
	curl -s http://localhost:8080/tasks -H 'content-type: application/json' -d '{"tool":"code_runner","input":{"code":"1+1"}}' | jq

agent-support:
	python3 -m venv .venv && . .venv/bin/activate && pip install -r agents/requirements.txt && python agents/support_agent.py "Qué es MCP y cómo se observa con OTEL"

agent-devops:
	python3 -m venv .venv && . .venv/bin/activate && pip install -r agents/requirements.txt && python agents/devops_agent.py

swap-v1:
	ADAPTER_FILE=adapter_v1.tar.gz docker compose up -d orchestrator

swap-v2:
	ADAPTER_FILE=adapter_v2.tar.gz docker compose up -d orchestrator

test:
	./ci/test_hot_swap.sh
