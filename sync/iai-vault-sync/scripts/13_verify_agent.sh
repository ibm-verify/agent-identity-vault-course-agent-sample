#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
id="${1:?Usage: bash scripts/13_verify_agent.sh AGENT_ID [active|inactive|absent]}"
mode="${2:-active}"
[[ "$id" =~ ^[a-fA-F0-9-]{36}$ ]]
code=$(curl -sS -H "X-Vault-Token: $VAULT_TOKEN" -o runtime/verify-entity.json -w '%{http_code}' "$VAULT_ADDR/v1/identity/entity/name/iai-agent-$id")
if [[ "$mode" == absent ]]; then [[ "$code" == 404 ]]; echo 'PASS: no Vault entity'; exit; fi
[[ "$code" == 200 ]] || { echo "Vault entity GET HTTP $code"; exit 1; }
accessor=$(jq -er '.data.mount_accessor // ("oauth-resource-server_root_"+.data.config_id)' runtime/profile.json)
if [[ "$mode" == active ]]; then
  jq -e --arg id "$id" --arg accessor "$accessor" '.data|select(.disabled==false and .metadata.iai_agent_id==$id and any(.aliases[]?;.name==$id and .mount_accessor==$accessor))|{id,name,disabled,aliases}' runtime/verify-entity.json
  if [[ -n "${VAULT_BASELINE_POLICY:-}" ]]; then jq -e --arg p "$VAULT_BASELINE_POLICY" '.data.policies|sort==[$p]' runtime/verify-entity.json >/dev/null; fi
  alias_id=$(jq -er --arg id "$id" --arg accessor "$accessor" '[.data.aliases[]?|select(.name==$id and .mount_accessor==$accessor)]|select(length==1)|.[0].id' runtime/verify-entity.json)
  issuer=$(jq -er '.data.issuer_id' runtime/profile.json)
  curl -fsS -H "X-Vault-Token: $VAULT_TOKEN" "$VAULT_ADDR/v1/identity/entity-alias/id/$alias_id" | jq -e --arg id "$id" --arg issuer "$issuer" --arg e "$(jq -er '.data.id' runtime/verify-entity.json)" '.data|select(.name==$id and .external_id==$id and .issuer==$issuer and .canonical_id==$e)|{id,issuer,external_id,canonical_id}'
elif [[ "$mode" == inactive ]]; then
  jq -e '.data|select(.disabled==true)|{id,name,disabled,aliases}' runtime/verify-entity.json
  if [[ "$REMOVE_ALIAS_ON_SUSPEND" == true ]]; then jq -e --arg a "$accessor" '.data|all(.aliases[]?;.mount_accessor!=$a)' runtime/verify-entity.json >/dev/null; fi
else echo 'Unknown mode'; exit 1; fi
entity=$(jq -er '.data.id' runtime/verify-entity.json)
code=$(curl -sS -H "X-Vault-Token: $VAULT_TOKEN" -o runtime/verify-reg.json -w '%{http_code}' "$VAULT_ADDR/v1/agent-registry/registration/entity-id/$entity")
if [[ "$mode" == active ]]; then
  [[ "$code" == 200 ]]; policy_map=${VAULT_AGENT_POLICIES:-}; [[ -n "$policy_map" ]] || policy_map='{}'; expected_policy=$(printf '%s' "$policy_map" | jq -er --arg a "$id" --arg p "$VAULT_POLICY" '.[$a] // $p'); jq -e --arg e "$entity" --arg p "$expected_policy" '.data|select(.entity_id==$e and (.ceiling_policies|index($p)!=null) and .optional_authorization_details==false)|{id,entity_id,display_name,ceiling_policies}' runtime/verify-reg.json
else
  if [[ "$code" == 400 ]]; then jq -e '.errors|index("agent for provided entity id does not exist")!=null' runtime/verify-reg.json >/dev/null; else [[ "$code" == 404 ]]; fi
fi
echo "PASS: $mode $id (Vault UUID $entity)"
