# UC3 — standalone course agent and Vault credential access

Configure IBM Agent Identity standalone to authorize a Course Assistant to retrieve a premium enrollment credential from HashiCorp Vault. Use the same course portal as the SaaS deployment, with IAI-issued actor, task and privileged JWTs and automatic agent lifecycle synchronization. Use an isolated loopback Vault with dummy keys.

```mermaid
flowchart LR
 H[Verify human JWT] --> T[IAI Task exchange]
 A[IAI identity JWT] --> T
 T --> P[IAI Privileged exchange]
 A --> P
 P --> V[Vault issuer alias and RAR]
 V --> C[Premium API]
 R[IAI audit events] --> F[Fluent Bit]
 F --> S[Antenna SSF and reconciliation]
 S --> V
```

## Before you begin

- Running IBM Agent Identity standalone RC2, administrative CLI login and trusted IAI CA. Complete the standalone CLI installation guide first (published CLI 1.0.0; RC2 lab used 0.0.4).
- Licensed Vault Enterprise 2.1.x with OAuth Resource Server and Agent Registry; isolated root namespace and loopback HTTP only. Set `VAULT_LICENSE_PATH` to a readable Enterprise license before starting a new Vault instance. Never restart an existing in-memory Vault just to run this guide.
- IBM Verify tenant with a directory-read client, approved active SCIM owner and permission to create a new subject application; separate SSF client for the synchronization recipe.
- Bash, curl, jq, OpenSSL, Python 3, Node 18+ and Docker Compose, and access to the Antenna and Fluent Bit images. Do not use real credentials in this demo.

## Step 1 — Connect and install application dependencies

Open Bash and enter the extracted repository from its parent directory. Keep the root path available throughout the procedure. Replace sample placeholder values with the actual values for your environment. Run one block at a time; stop on unexpected output.

```bash
bash
```

```bash
cd agent-identity-vault-course-agent-sample-main &&
export UC3_ROOT="$PWD" &&
pwd &&
test -f "$UC3_ROOT/standalone/prepare.py" &&
test -f "$UC3_ROOT/app/package.json" &&
echo 'PASS: UC3 repository root verified.'
```

**Expected:** The absolute path of the extracted UC3 repository and PASS. If already in the repository, skip `cd` and run the remaining checks. If you extracted it under a different name, use that directory instead.

Load the standalone connection profile and verify certificate trust before health or OAuth calls.

```bash
source "$HOME/iai-cli/connection.env" &&
unset IBM_AGENTID_SERVER IBM_AGENTID_TOKEN IBM_AGENTID_CONTEXT &&
test -r "${IAI_LOGIN_FILE:?}" && test -r "${IAI_CA_CERT:?}" &&
ibm-agentid login -d "$IAI_LOGIN_FILE" --context "$IAI_CONTEXT" &&
ibm-agentid context use "$IAI_CONTEXT" &&
printf 'Deployment: %s; context: %s\n' "$IAI" "$IAI_CONTEXT"
```

**Expected:** Intended IAI deployment and context (e.g. `https://localhost:8436`, `iai-local`). Do not continue if the server is wrong.

### Certificate management and health check

Use the trusted CA configured during **Installing and configuring the IBM Agent Identity CLI** (certificate management / connection setup). The CA must validate the server certificate and the configured hostname. If it is missing, obtain the approved CA from the deployment administrator. For an isolated local Docker installation using a trusted self-signed server certificate, the following is an example of retrieving the public certificate only. Run it only when this certificate is the trust anchor for the local service; for a CA-signed certificate obtain the issuing CA chain instead.

```bash
# Example: set the actual container name first.
export IAI_CONTAINER='<running-IAI-container-name>'
# Copy to a new file; do not overwrite the existing trusted CA.
docker cp "$IAI_CONTAINER:/var/ais/certs/server.crt" "$HOME/iai-cli/iai-tls-candidate.crt" &&
openssl x509 -in "$HOME/iai-cli/iai-tls.crt" -noout -subject -issuer -dates -fingerprint -sha256
```

Confirm the certificate fingerprint against the approved deployment certificate before using it. Update the CLI login configuration and `IAI_CA_CERT` in `connection.env` consistently if a trust change is approved. Do not disable TLS verification. Skip certificate extraction if the configured CA is already valid.

```bash
source "$HOME/iai-cli/connection.env" &&
test -r "${IAI_CA_CERT:?}" && echo "Using CA: $IAI_CA_CERT"
```


For local Docker, check the internal service health endpoint (not the management/OAuth port).

```bash
export IAI_INTERNAL=https://localhost:8437
curl --fail-with-body -sS --cacert "$IAI_CA_CERT" \
  "$IAI_INTERNAL/healthcheck" | jq -e 'select(.status=="good")|{status,components:[.components[]?|{name,status}]}' &&
echo 'PASS: IAI server health.'
```

**Expected:** `good`, healthy database/cache components and PASS. If the internal endpoint is not exposed, use the administrator's health-check procedure instead. Do not continue when the server is unhealthy.

```bash
cd "$UC3_ROOT"
python3 -m venv .venv && source .venv/bin/activate &&
python -m pip install -r standalone/requirements.txt
```

**Expected:** Python provisioning dependencies installed. Also run `(cd "$UC3_ROOT/app" && npm ci)` with Node 18+ before starting the application.

Create a private directory for provisioning diagnostics outside Git. All subsequent CLI commands should be run with this terminal/context.

```bash
umask 077
set -o pipefail
export UC3_WORK=$(mktemp -d "$HOME/iai-uc3.XXXXXXXX")
cd "$UC3_WORK"
printf 'Private workspace: %s\n' "$UC3_WORK"
```

**Expected:** A private workspace path. Do not upload its contents or real `.env.standalone.local`.

## Step 2 — Verify directory, signing and grants

Set the human tenant base URL, SCIM owner ID and the intended approved login label (the app uses ID-token `preferred_username`, then `email`, then `sub`). Use the intended canonical username; ASCII case-only differences in the verified login label are accepted for the exact SCIM ID.

```bash
export DIRECTORY_URL='https://<your-verify-tenant>'
export AGENT_OWNER='<active-Verify-SCIM-user-id>'
export HUMAN_LOGIN='<exact-login-username>'
export EXCHANGE_GRANT='urn:ietf:params:oauth:grant-type:token-exchange'
export IAI_ADMIN_TOKEN=$(ibm-agentid login -d "$IAI_LOGIN_FILE" --no-save --print-token)
test -n "$IAI_ADMIN_TOKEN" &&
REGISTRY_HTTP=$(curl -sS --cacert "$IAI_CA_CERT" \
  -H "Authorization: Bearer ${IAI_ADMIN_TOKEN:?}" \
  "$IAI/v1.0/config/registry" -o registry.json -w '%{http_code}') &&
printf 'Registry HTTP %s\n' "$REGISTRY_HTTP" &&
if [ "$REGISTRY_HTTP" = 200 ]; then
  jq '.ownerValidation' registry.json
elif [ "$REGISTRY_HTTP" = 404 ] && jq -e '
  (.error=="CSINH2001E" and .error_description=="Registry configuration not found.") or
  (.error=="not_found" and .error_description=="registry configuration has not been set")
' registry.json >/dev/null; then
  echo 'Registry not initialized. Complete shared prerequisites before proceeding.'
else
  jq '{error,error_description}' registry.json
  echo 'FAIL: Unexpected registry response.' >&2
  false
fi
```

**Expected:** HTTP 200 with strict owner validation, or one of the two recognized uninitialized-registry responses (HTTP 404). For a recognized 404, follow [shared prerequisites](shared-prerequisites.md) and repeat Step 2. Stop on any unrelated error. Use the actual SCIM ID, not a username, for `AGENT_OWNER`.

```bash
ibm-agentid get oauth-providers default -o json > provider.json &&
jq '.token_settings | {access_token_type,signing_algorithm,signing_key_store,signing_key_label,grant_types,user_registry_connection,pre_mapping_rule_id,post_mapping_rule_id,enrich_request_rule_id,token_access_policy_id}' provider.json
```

**Expected:** strict owner validation, signing algorithm `RS256`, JWT token type, both required grants and a matching `user_registry_connection`. If registry/provider settings are missing, follow [shared prerequisites](shared-prerequisites.md) before continuing. If an existing deployment has a provider pre-mapping rule, inspect it and ensure it is limited to its intended client; do not remove it. The UC3 helper never writes provider/registry settings.

Discover both authorization servers independently. Do not interchange their endpoints.

```bash
curl --fail-with-body -sS "$DIRECTORY_URL/oauth2/.well-known/openid-configuration" -o verify-discovery.json &&
curl --fail-with-body -sS --cacert "$IAI_CA_CERT" "$IAI/oauth2/.well-known/openid-configuration" -o iai-discovery.json &&
jq '{issuer,authorization_endpoint,token_endpoint,jwks_uri,introspection_endpoint}' verify-discovery.json &&
jq '{issuer,token_endpoint,jwks_uri,introspection_endpoint}' iai-discovery.json
```

**Expected:** Two different issuers. Use these actual endpoints in Step 5. If IAI is reached by a different hostname, its CA, issuer and published metadata must agree with that hostname.

### Verify external signing-key reachability from IAI

IAI must fetch the Verify JWKS to validate the human subject token. A successful workstation request alone does not establish connectivity from IAI. On a Docker installation, set the actual running IAI container name and run this read-only diagnostic if `curl` is available inside the container. For other deployments, use the administrator's equivalent in-network diagnostic.

```bash
export IAI_CONTAINER='<running-IAI-container-name>'
VERIFY_JWKS_URI=$(jq -er '.jwks_uri|select(startswith("https://"))' verify-discovery.json) &&
docker exec "$IAI_CONTAINER" curl -fsS --connect-timeout 5 --max-time 5 \
  -w '\nHTTP %{http_code}; DNS %{time_namelookup}s; total %{time_total}s\n' "$VERIFY_JWKS_URI"
```

**Expected:** HTTP 200, a JWKS containing the expected RSA signing key (`kid`), and a response within the IAI build's outbound HTTP timeout (5 seconds in the tested RC2 build). Run more than once to identify intermittent DNS delay. If `CSIAQ5068E` (unable to retrieve RSA signing key) occurs during exchange, check issuer/JWKS URI, token `kid`, DNS resolution, network egress and TLS trust from the IAI runtime. A response taking nearly the whole timeout can still lead to intermittent exchange failures. Have the deployment administrator correct DNS/network access before retrying; do not hardcode public IP addresses, bypass TLS, or modify the SaaS application. If curl is absent, use an approved equivalent diagnostic in the same network context.

## Step 3 — Register and activate the Course Agent

Use a new UC3 agent so other identities and clients remain unchanged. Registry ownership is distinct from authorization to act for a human.

```bash
export AGENT_NAME="UC3 Course Agent $(date -u +%Y%m%dT%H%M%SZ)"
ibm-agentid get agents --search "$AGENT_NAME" -o json > agent-search.json &&
jq -e 'type=="array" and length==0' agent-search.json &&
jq -n --arg n "$AGENT_NAME" --arg o "$AGENT_OWNER" \
  '{schemas:["urn:ietf:params:scim:schemas:core:ibm:2.0:Agent"],displayName:$n,description:"UC3 standalone course agent",owners:[{value:$o,type:"User"}]}' > agent-create.json &&
ibm-agentid create agents -d agent-create.json -o json > agent-created.json &&
export AGENT_ID=$(jq -er '.id' agent-created.json) &&
jq '{id,displayName,status,owners}' agent-created.json
```

**Expected:** New Agent ID and `UNDER_REVIEW` (or `ACTIVE` if approved automatically). If a command returns an unexpected status, stop; never activate an unrelated agent.

```bash
if [ "$(jq -r .status agent-created.json)" = UNDER_REVIEW ]; then
  printf 'status: ACTIVE\n' > agent-status.yaml
  ibm-agentid patch agents "$AGENT_ID" -d agent-status.yaml
elif [ "$(jq -r .status agent-created.json)" != ACTIVE ]; then
  echo 'Unexpected status; stop.' >&2; false
fi
```

```bash
ibm-agentid get agents "$AGENT_ID" -o json > agent.json &&
jq -e --arg a "$AGENT_ID" --arg o "$AGENT_OWNER" 'select(.id==$a and .status=="ACTIVE" and any(.owners[]?;.value==$o and .type=="User"))|{id,status,owners}' agent.json
```

**Expected:** `ACTIVE`, with the approved owner. Record the Agent ID. To resume an interrupted setup, explicitly recover this exact ID from `agent-created.json`, not by creating another agent.

## Step 4 — Configure the human subject application in IBM Verify

Create a new confidential OpenID Connect application named `UC3_standalone_subject`. Use the existing Verify UI procedure in [SaaS OBO guide](../docs/08-CONFIGURE-VERIFY-OBO.md) as the navigation reference, with the following standalone differences.

| Setting | Standalone value |
|---|---|
| Grant | Authorization Code |
| PKCE | Required; S256 |
| Redirect | `http://localhost:4000/callback` |
| Client authentication | `client_secret_post` |
| Access token format/signature | Signed JWT, RS256 |
| Scopes | `openid profile email course.enroll` |
| ID and access token subject | Same Verify SCIM ID (`sub`) |
| Access token audience | Subject application's client ID (may be one of multiple audiences) |
| Entitlements | Approved test human(s) only |
| Delegation | `may_act` JSON object in the **signed access token** |

Configure the Verify custom mapping for access-token claims so that the actual signed access token contains `may_act: {"sub":"<IAI Agent ID>"}`. Use the new IAI Agent ID, not the identity OAuth client ID and not the SaaS Agent ID. In the SaaS instructions the mapping is applied to introspection; for external JWT trust, adding it **only** to introspection is not sufficient. Follow the installed Verify version's access-token claim mapping UI. Keep the ID-token login label available to the sample. If the ID token and access token have different subject formats, configure them to the same verified SCIM ID; the sample deliberately rejects mismatches.

```bash
jq -n --arg a "$AGENT_ID" '{may_act:{sub:$a}}'
```

**Expected:** Mapping example for this agent. Record the new subject client ID and original secret. Under Sign-on → Custom scopes and API access, add and save `course.enroll` when restricting custom scopes. Confirm the granted human access token actually contains `course.enroll`; scope derivation in IAI cannot grant authority the human does not have. Do not change the existing SaaS application, its consent CEL rule, or its actor association.

For the existing directory API client, verify `readUsers` entitlement and that each approved user exists. A separate directory client is recommended; it must not use IAI administrator credentials at runtime.

## Step 5 — Configure the standalone environment

Return to the repository root. Create the standalone file only if one does not already exist. Keep your old `.env` intact.

```bash
cd "$UC3_ROOT"
(umask 077; set -o noclobber; cat .env.standalone.example > .env.standalone.local) &&
chmod 600 .env.standalone.local
```

**Expected:** A new private `.env.standalone.local`. If it exists, review the existing file instead of overwriting it.

Generate four independent secrets for the new clients and local session (do not share the values):

```bash
printf 'Actor client ID: identity-%s\nTask client ID: task-%s\nPrivileged client ID: privileged-%s\n' "$AGENT_ID" "$AGENT_ID" "$AGENT_ID"
for name in SESSION_SECRET ACTOR_CLIENT_SECRET STS_CLIENT_SECRET CREDENTIAL_CLIENT_SECRET; do
  printf '%s=' "$name"; openssl rand -hex 32
done
jq -nc --arg id "$AGENT_OWNER" --arg name "$HUMAN_LOGIN" '{($id):$name}'
```

**Expected:** Three printed client IDs, four different secrets, and a JSON object for `IAI_ALLOWED_USERS_JSON`. Do not regenerate client secrets if the clients already exist. Edit `.env.standalone.local` locally using the following mapping. All required fields are present in the template.

| Variables | Source |
|---|---|
| `VERIFY_ISSUER`, `VERIFY_AUTHORIZATION_ENDPOINT`, `VERIFY_TOKEN_ENDPOINT`, `VERIFY_JWKS_URI`, `VERIFY_INTROSPECTION_ENDPOINT` | `verify-discovery.json` |
| `SUBJECT_CLIENT_ID`, `SUBJECT_CLIENT_SECRET` | New Verify human application |
| `SUBJECT_REDIRECT_URI`, `SUBJECT_SCOPES` | Step 4; retain the exact callback and scopes |
| `VERIFY_MANAGEMENT_CLIENT_ID`, `VERIFY_MANAGEMENT_CLIENT_SECRET`, `VERIFY_MANAGEMENT_SCOPES` | Approved Verify user-read API client; leave scopes empty if not required |
| `AGENT_ID` | Step 3 |
| `ACTOR_CLIENT_ID`, `ACTOR_CLIENT_SECRET` | `identity-<AgentID>`, generated secret |
| `STS_CLIENT_ID`, `STS_CLIENT_SECRET` | `task-<AgentID>`, generated secret |
| `IAI_ISSUER`, `IAI_TOKEN_ENDPOINT`, `IAI_JWKS_URI`, `IAI_INTROSPECTION_ENDPOINT` | `iai-discovery.json` |
| `IAI_CA_CERT` | Absolute path or `~/iai-cli/iai-tls.crt` matching the IAI server |
| `IAI_SUBJECT_TOKEN_TYPE` | `urn:ibm:verify:human-jwt` (or approved matching registered type name) |
| `IAI_ALLOWED_USERS_JSON` | Single-quoted JSON mapping SCIM ID to canonical login label, e.g. `'{"65000515SN":"scott"}'` (illustrative) |
| `SESSION_SECRET` | Generated secret |
| `USE_LLM` | `false` initially |
| `AGENT_ADT_TYPE`, `COURSE_API_AUDIENCE` | Keep the template values |

The allowlist makes this tutorial explicitly bind the human SCIM ID to the display identity used in RAR and the original demo course database. Add approved humans to the map **before provisioning**, if needed; each must have unique normalized usernames. The agent owner need not be every user in the map. For later changes, the task policy and app must be updated together through an administrator-approved change, not by editing the local allowlist alone.

Do not set `ACTOR_SCOPES` to a course scope. The standalone implementation does not use `STS_REQUESTED_SCOPE` or `ACTOR_SCOPES`; identity-only and task grants are separate. No `IAI_DEPLOYMENT` entry is needed inside the file; startup selection is explicit.

## Step 6 — Provision IAI resources

Optional local policy check: `node standalone/policies.test.js`.

In `.env.standalone.local` also set `CREDENTIAL_CLIENT_ID=privileged-<AgentID>`, `CREDENTIAL_CLIENT_SECRET` to the fourth generated secret; keep `TASK_SCOPE=course.enroll`, `CREDENTIAL_SCOPE=vault.read`, `COURSE_API_AUDIENCE=course-api`, `CREDENTIAL_AUDIENCE=vault-course-tools` (or the approved existing profile audience), and the exact dummy path. Use `PORT=4000`. `MAX_CREDENTIAL_TTL=3600` is the approved maximum for this isolated RC2 dummy-key example (the provider in the lab issues 3600-second access tokens). A lower approved maximum may be selected if the provider actually issues shorter tokens. Do not increase the limit above 3600 or change the shared provider merely to pass the sample. The application checks actual `exp - iat` in both the signed token and introspection. Remove any previous `ALLOW_DUMMY_TTL_EXCEPTION=true` setting; there is no TTL bypass. `USE_LLM` is not used by the existing Node portal.

```bash
cd "$UC3_ROOT"
python -m standalone.prepare
python -m standalone.prepare --apply
```

**Expected:** PASS for discovery, signing, grants, directory, provider lifetime and resource read-back. The helper uses CLI for Identity client and rules and REST for exchange-client bindings; it recognizes RC2 `scope` string and earlier `scopes` array read-back. Existing mismatched rules/clients are not overwritten. For an interrupted older deployment with outdated rules, use the cleanup guide or register a new agent; retain shared ADTs and provider settings. If `vault:path_access` already exists with an incompatible schema, stop: it is a global ADT. Do not delete or overwrite it. Use an isolated IAI deployment or get an administrator-approved compatible schema migration, validating affected clients. 

The RC2 rules read subject/actor claims from `rctx` with legacy fallback and accept `client.client_id` or `client.id`. They validate recognized RAR metadata (`approvalMode`, `required`) separately from exact business fields and validate the consent items returned by enrichment. Task policy checks signed external human claims and actor; grants `course.enroll` + exactly `PREM-801`/`premium_enroll`/reference. Privileged policy checks the resulting task JWT, same actor, exact task claims, and grants only `vault.read` + exact path and `["read"]`. Missing/expanded scopes, wrong clients, wrong agent, unsupported course or wrong path deny. Both exchanges retain default may_act validation.

## Step 7 — Review and attach provider mapping

This build's pre-mapping is provider-level; client-local pre-mapping is not established. Task token must have `may_act.sub=AgentID`, privileged token must have `sub=act.sub=AgentID`. The mapping generated by Step 6 is restricted to the two UC3 client IDs and validated incoming identities. Do not replace an existing shared mapping. The helper creates a new composition and retains the original source and provider backup. Existing code may contain incompatible globals/early returns, so review before attaching. If the existing mapping cannot be safely composed, stop and use an isolated provider. Retest existing flows after any approved provider change.

```bash
python -m standalone.provider_mapping
# Inspect the printed .runtime/uc3-provider-composed-<AgentID>.js and backup.
# Only after explicit administrator approval:
python -m standalone.provider_mapping --apply --reviewed
```

Expected: new composed provider rule attached; all other token settings unchanged. No automatic restart; if stale runtime behavior occurs, check build reload behavior before coordinating a restart. Do not lower the shared provider TTL to pass UC3.

## Step 8 — Configure Vault foundation and synchronize the agent

Use Vault 2.1+ with the necessary agent authorization features. In the existing root-namespace local Vault session, keep the admin token only in the terminal (`VAULT_TOKEN`); never copy it into app configuration. Set the actual profile name (template `iai`). For a new isolated dev instance only, start a separate Vault terminal with `vault server -dev -dev-listen-address=127.0.0.1:8200` after setting its license; use the generated root token privately. Do not restart an existing server. Inspect existing profile before creation; do not create a duplicate for an issuer.

```bash
export VAULT_ADDR=http://127.0.0.1:8200
vault status
export VAULT_OAUTH_PROFILE=iai
vault read -format=json "sys/config/oauth-resource-server/$VAULT_OAUTH_PROFILE" | jq '.data|{issuer_id,use_jwks,jwks_uri,user_claim,actor_claim,enabled,optional_authorization_details,audiences}'
```

**Create the profile ONLY if the read above reports that it does not exist** (and no other profile already uses this issuer). `VAULT_AUDIENCE` must equal `CREDENTIAL_AUDIENCE` in `.env.standalone.local`; `IAI`, `IAI_CA_CERT` and `UC3_WORK` come from the earlier steps.

```bash
export VAULT_AUDIENCE=vault-course-tools   # exactly the app CREDENTIAL_AUDIENCE
jq -n \
  --arg i "$IAI/oauth2" \
  --arg j "$IAI/oauth2/jwks" \
  --arg aud "$VAULT_AUDIENCE" \
  --rawfile ca "$IAI_CA_CERT" \
  '{
    issuer_id:$i,
    use_jwks:true,
    jwks_uri:$j,
    jwks_ca_pem:$ca,
    audiences:[$aud],
    user_claim:"sub",
    actor_claim:"act.sub",
    supported_algorithms:["RS256"],
    jwt_type:"access_token",
    optional_authorization_details:false,
    enabled:true
  }' > "$UC3_WORK/vault-profile-create.json"

vault write \
  "sys/config/oauth-resource-server/$VAULT_OAUTH_PROFILE" \
  @"$UC3_WORK/vault-profile-create.json"

# Verify the created profile
vault read -format=json "sys/config/oauth-resource-server/$VAULT_OAUTH_PROFILE" | jq '.data|{issuer_id,use_jwks,jwks_uri,user_claim,actor_claim,enabled,optional_authorization_details,audiences}'
```

**Expected:** matching IAI issuer, `sub`, `act.sub`, enabled, mandatory RAR and the exact approved audience from `.env.standalone.local`. For an existing JWKS profile, verify the discovery JWKS URI. For an existing static-key profile (`use_jwks=false`), have the Vault administrator compare the pinned RSA public key to the current IAI signing key and approve reuse. Do not change its trust settings. If no profile exists for this issuer, the standalone recipe creates a JWKS-backed profile using the IAI CA and configured audience. Vault must be able to reach the IAI JWKS endpoint. Do not create a duplicate issuer profile or overwrite an incompatible one.

Inspect mount and secret first:

```bash
vault secrets list -format=json | jq '."course-tools/"|{type,options}'
# New mount ONLY if absent:
vault secrets enable -path=course-tools -version=2 kv
# New dummy fixture ONLY if absent; CAS prevents overwriting:
vault kv put -mount=course-tools -cas=0 premium-enrollment api_key=course-premium-demo-key-2026
```

If fixture already exists, verify it locally; do not overwrite real credentials. Then deploy the [standalone synchronization recipe](../sync/iai-vault-sync/README.md). Set `VAULT_AUDIENCE` to exactly the app `CREDENTIAL_AUDIENCE`. For an existing static-key profile only, set `VAULT_STATIC_KEY_APPROVED=true` after administrator verification of the pinned key; leave it false otherwise. The recipe prepares the dedicated baseline ACL and ceiling, connects Fluent Bit to the Antenna transmitter, and registers an SSF stream with the receiver. Allowlist the exact UC3 Agent ID from Step 3. For this already ACTIVE agent, perform the documented one-time bootstrap with the worker stopped, verify the Vault state, and start the worker again. All subsequent lifecycle changes are processed automatically.

**Expected:** enabled `iai-agent-<AgentID>` entity, issuer-bound OAuth alias (`external_id=AgentID`), `uc3-standalone-subject` baseline ACL and `uc3-standalone-ceiling` registration policy, both limited to the UC3 credential path. The registration must require RAR. Verify automatic suspension/reactivation as described in the recipe, then leave the agent ACTIVE before running the app. If the registry API is unsupported or a conflicting existing entity/policy is found, stop rather than bypass the check. Use the event-driven recipe, not the superseded manual reconciliation helper.

## Step 9 — Run the existing course portal

```bash
cd "$UC3_ROOT/app"
npm ci
IAI_DEPLOYMENT=standalone npm start
```

From a second terminal, verify the portal is running:

```bash
curl --fail-with-body -sS http://localhost:4000/health | jq -e 'select(.status=="UP")|{status,service}'
```

**Expected:** `status: UP`. Open http://localhost:4000. Sign in as approved human; standard enrollment should work. Choose Enterprise AI Agent Security (`PREM-801`): actor token → human-context Task JWT → agent-context credential JWT → Vault read → Premium API → enrollment. The app verifies JWT signatures using each issuer's JWKS, checks active introspection, exact scopes, audience, RAR and identity. The app rejects a credential whose lifetime exceeds the approved `MAX_CREDENTIAL_TTL` (3600 seconds in the RC2 example); no Vault read occurs on failure. If a human token expires, sign out and sign in again, and retry the task. A newly issued credential is fetched for each premium checkout. The same dummy API key is checked by the protected enrollment API; the key is not sent to the browser.

**Expected portal results:**

| Action | Expected result |
|---|---|
| Sign in as approved user | PASS: portal displays courses |
| Enroll BAS-101 or IAM-201 | PASS: standard enrollment without Vault |
| Enroll PREM-801 | PASS: premium checkout, credential retrieved from Vault, protected API succeeds |
| Enroll PREM-901 | Denied by configured task restriction |
| Suspend the agent and wait for sync | Vault identity disabled, privileged operation denied |
| Reactivate the same agent and wait for sync | Same canonical entity and alias restored/enabled, premium operation succeeds |

### Validate the portal and lifecycle

Select `PREM-901` (not authorized); suspend the agent and verify the event worker disables the Vault entity and removes registration, then attempt premium enrollment (denied); reactivate, verify automatic synchronization and retest; change only the dummy Vault fixture in the isolated test after backing it up to show protected API denies the wrong key, then restore. Test direct wrong path/capabilities, expanded scope, and wrong audience against IAI and Vault before publication. Keep the original [negative tests](../docs/12-NEGATIVE-TESTS.md) as SaaS reference, not as standalone commands. Record the live policy, TTL, Vault audience and event-driven synchronization results before treating the lab as validated.

## Inspect and rollback

```bash
ibm-agentid get clients "task-$AGENT_ID" -o json | jq '{client_id,scope,scopes,audience,authorization_details_types,extension}'
ibm-agentid get clients "privileged-$AGENT_ID" -o json | jq '{client_id,scope,scopes,audience,authorization_details_types,extension}'
ibm-agentid get rules "uc3-credential-access-$AGENT_ID" -o json | jq -r .source
```

Stop app, restore prior provider pointer via the cleanup guide, disable and remove only the dedicated Vault entity/registration/alias and clients, rules and agent. Keep shared ADTs, human trust, provider keys, directory and Vault profile. See [cleanup guide](CLEANUP.md). Stop the dedicated synchronization worker before manual cleanup.
