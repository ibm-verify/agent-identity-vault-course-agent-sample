#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
[[ "$VAULT_PROFILE" =~ ^[a-zA-Z0-9_-]+$ && "$VAULT_POLICY" =~ ^[a-zA-Z0-9_-]+$ ]]
curl -fsS "$VAULT_ADDR/v1/sys/health" | jq -e '.initialized and (.sealed|not) and (.version|startswith("2.1."))' >/dev/null
curl -fsS --cacert "$IAI_CA_CERT" "$IAI/oauth2/.well-known/openid-configuration" > runtime/iai-discovery.json
: "${VAULT_AUDIENCE:?Set the approved credential audience}"
issuer=$(jq -er '.issuer|select(startswith("https://"))' runtime/iai-discovery.json)
jwks=$(jq -er '.jwks_uri|select(startswith("https://"))' runtime/iai-discovery.json)
curl -fsS --cacert "$IAI_CA_CERT" "$jwks" | jq -e '.keys|length>0' >/dev/null
profile="$VAULT_ADDR/v1/sys/config/oauth-resource-server/$VAULT_PROFILE"
code=$(curl -sS -H "X-Vault-Token: $VAULT_TOKEN" -o runtime/profile.json -w '%{http_code}' "$profile")
case "$code" in
  404) jq -n --arg issuer "$issuer" --arg jwks "$jwks" --rawfile ca "$IAI_CA_CERT" --arg alg "$IAI_SIGNING_ALG" --arg aud "$VAULT_AUDIENCE" '{audiences:[$aud],issuer_id:$issuer,use_jwks:true,jwks_uri:$jwks,jwks_ca_pem:$ca,user_claim:"sub",actor_claim:"act.sub",supported_algorithms:[$alg],jwt_type:"access_token",optional_authorization_details:false,enabled:true}' > runtime/profile-create.json
       curl --fail-with-body -sS -X POST -H "X-Vault-Token: $VAULT_TOKEN" -H 'Content-Type: application/json' --data-binary @runtime/profile-create.json "$profile" > runtime/profile-create-response.json ;;
  200) echo 'Existing profile: validate, not overwrite.' ;;
  *) echo "Vault profile GET HTTP $code" >&2; exit 1 ;;
esac
curl -fsS -H "X-Vault-Token: $VAULT_TOKEN" "$profile" > runtime/profile.json
jq -e --arg issuer "$issuer" --arg jwks "$jwks" --arg alg "$IAI_SIGNING_ALG" --arg aud "$VAULT_AUDIENCE" '.data|select(.issuer_id==$issuer and (if .use_jwks==true then .jwks_uri==$jwks else .use_jwks==false end) and .user_claim=="sub" and .actor_claim=="act.sub" and .enabled==true and .optional_authorization_details==false and (.audiences|index($aud)!=null) and (.supported_algorithms|index($alg)!=null))|{issuer_id,use_jwks,jwks_uri,user_claim,actor_claim,audiences,config_id,mount_accessor}' runtime/profile.json
if jq -e '.data.use_jwks==false' runtime/profile.json >/dev/null; then
  [[ "${VAULT_STATIC_KEY_APPROVED:-false}" == true ]] || { echo 'STOP: Have the Vault administrator verify the pinned public key matches the current IAI signer; approve reuse explicitly.' >&2; exit 1; }
  echo 'PASS: Administrator-approved existing static signing-key profile; no trust settings modified.'
fi
# The two dedicated UC3 policies must permit only the same premium credential read.
ensure_policy() {
  local name="$1" file="$2"
  [[ "$name" =~ ^[a-zA-Z0-9_-]+$ ]] || return 1
  if vault policy read "$name" > runtime/existing-policy.hcl 2>/dev/null; then
    diff -w -B "$file" runtime/existing-policy.hcl || { echo "Existing policy $name differs; review explicitly." >&2; return 1; }
  else
    vault policy list -format=json > runtime/policies.json
    jq -e --arg p "$name" 'index($p)==null' runtime/policies.json >/dev/null
    vault policy write "$name" "$file"
  fi
  vault policy read "$name"
}
: "${VAULT_BASELINE_POLICY:?Set the dedicated UC3 baseline ACL}"
[[ "$VAULT_BASELINE_POLICY" != "$VAULT_POLICY" ]]
ensure_policy "$VAULT_POLICY" vault/ceiling.hcl
ensure_policy "$VAULT_BASELINE_POLICY" vault/baseline.hcl
: > runtime/profile.ready
printf 'PASS: Vault profile, baseline ACL and ceiling policy ready.\n'
