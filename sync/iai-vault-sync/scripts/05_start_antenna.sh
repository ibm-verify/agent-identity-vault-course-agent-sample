#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
test -s runtime/relay.env
docker compose config --quiet
docker compose pull antenna-transmitter antenna-receiver sync-relay
docker compose up -d antenna-transmitter antenna-receiver sync-relay
docker compose ps
# Startup checks are bounded, not an unconditional sleep.
for i in $(seq 1 40); do
  if curl -fsS --max-time 3 --cacert runtime/certs/ca.pem "https://localhost:$TX_PORT/.well-known/ssf-configuration" > runtime/metadata.json && jq -e '.issuer and .jwks_uri' runtime/metadata.json >/dev/null; then
    jq '{issuer,jwks_uri,delivery_methods_supported,events_supported}' runtime/metadata.json
    curl -fsS "http://127.0.0.1:$RELAY_PORT/health"; echo
    echo 'PASS: Transmitter metadata and relay reachable. Check receiver logs before registering.'; exit 0
  fi
  sleep 3
done
docker compose logs --tail=60 antenna-transmitter antenna-receiver sync-relay
exit 1
