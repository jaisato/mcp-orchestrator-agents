#!/usr/bin/env bash
set -euo pipefail
export ADAPTER_FILE=adapter_v1.tar.gz
docker compose up -d --build orchestrator
sleep 5
BEFORE=$(curl -s http://localhost:8080/tasks -H 'content-type: application/json' -d @ci/payloads/hot_swap_before.json)
echo "$BEFORE" | grep '"adapter":"v1"'
docker compose stop orchestrator
export ADAPTER_FILE=adapter_v2.tar.gz
docker compose up -d orchestrator
sleep 5
AFTER=$(curl -s http://localhost:8080/tasks -H 'content-type: application/json' -d @ci/payloads/hot_swap_after.json)
echo "$AFTER" | grep '"adapter":"v2"'
echo "$AFTER" | grep '"style":"explicativo"'
echo "OK hot-swap"
