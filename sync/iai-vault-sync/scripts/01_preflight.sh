#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
for cmd in docker jq curl python3 openssl vault ibm-agentid; do command -v "$cmd" >/dev/null || { echo "Missing $cmd"; exit 1; }; done
docker info >/dev/null
docker compose version
docker inspect -f '{{.State.Running}}' "$IAI_CONTAINER" | grep -x true
curl -fsS --cacert "$IAI_CA_CERT" "$IAI/oauth2/.well-known/openid-configuration" | jq -e --arg i "$IAI/oauth2" 'select(.issuer==$i)|{issuer,token_endpoint,jwks_uri}'
ibm-agentid login -d "$IAI_LOGIN_FILE" --context "$IAI_CONTEXT" >/dev/null
ibm-agentid context use "$IAI_CONTEXT" >/dev/null
ibm-agentid get agents
curl -fsS "$VAULT_ADDR/v1/sys/health" | jq -e '{initialized,sealed,version} | select(.initialized==true and .sealed==false and (.version|startswith("2.1.")))'
vault token lookup -format=json | jq '.data|{policies,ttl}'
[[ "$STREAM_CLIENT_ID" != CHANGE_ME && "$STREAM_CLIENT_SECRET" != CHANGE_ME && "$STREAM_DISCOVERY" != *YOUR-IDP* ]]
curl -fsS "$STREAM_DISCOVERY" > runtime/stream-discovery.json
endpoint=$(jq -er '.token_endpoint|select(startswith("https://"))' runtime/stream-discovery.json)
curl --fail-with-body -sS --data-urlencode grant_type=client_credentials --data-urlencode "client_id=$STREAM_CLIENT_ID" --data-urlencode "client_secret=$STREAM_CLIENT_SECRET" "$endpoint" | jq -e '(.access_token|type)=="string"' >/dev/null
echo 'PASS: IAI, Vault, CLI and IdP stream token preflight.'
