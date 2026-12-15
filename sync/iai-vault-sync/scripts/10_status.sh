#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
docker compose --profile live ps
curl -fsS -H "X-Lab-Key: $(cat runtime/relay.key)" "http://127.0.0.1:$RELAY_PORT/status" | jq .
