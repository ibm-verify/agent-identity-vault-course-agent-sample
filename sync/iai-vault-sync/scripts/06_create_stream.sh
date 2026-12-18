#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
if [[ -f runtime/stream.created ]]; then echo 'Stream already created in this workspace. Check logs; do not create duplicate.'; exit 0; fi
jq -n --arg client "$STREAM_CLIENT_ID" --arg secret "$STREAM_CLIENT_SECRET" --arg discovery "$STREAM_DISCOVERY" '{name:"iai-vault-lifecycle",metadataUrl:"https://antenna-transmitter:9044/.well-known/ssf-configuration",authorizationScheme:{type:"urn:ietf:rfc:6749",attributes:{grantType:"client_credentials",clientId:$client,clientSecret:$secret,clientAuthenticationMethod:"client_secret_post",discoveryURI:$discovery}},ssfStream:{delivery:{method:"urn:ietf:rfc:8936"},events_requested:["urn:ietf:params:scim:event:prov:create:full","urn:ietf:params:scim:event:prov:patch:full","https://example.invalid/events/iai-agent-lifecycle"]}}' > runtime/stream-request.json
curl --fail-with-body -sS --cacert runtime/certs/ca.pem -X POST -H 'Content-Type: application/json' --data-binary @runtime/stream-request.json "https://localhost:$RX_PORT/mgmt/v2.0/receivers/config" > runtime/stream-response.json
: > runtime/stream.created
echo 'Stream create HTTP success. Verify actual polling in receiver logs; do not print credential-bearing response.'
docker compose logs --tail=50 antenna-receiver
