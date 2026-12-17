# Synchronize standalone agents into HashiCorp Vault

Use this recipe with the [UC3 standalone setup](../../standalone/README.md). It collects successful agent lifecycle audit records from IAI, filters them with Fluent Bit 5.2.1, delivers them through Antenna 26.03.0 using SSF polling, and reconciles the corresponding Vault identity. The SaaS recipe is unchanged. This is an isolated local sample, not a production audit transport.

```mermaid
flowchart LR
 IAI[IAI audit logs] --> COL[Collector]
 COL --> FB[Fluent Bit]
 FB --> REL[Relay]
 REL --> TX[Antenna transmitter]
 TX -->|SSF polling| RX[Antenna receiver]
 RX --> Q[Durable relay queue]
 Q --> W[Worker]
 W -->|Read current agent| IAI
 W --> V[Vault entity, alias, ACL and registration]
```

## Before you begin

- Complete IAI deployment, CLI login and UC3 agent/client provisioning in the [standalone setup](../../standalone/README.md).
- Use Bash, Docker/Compose, `jq`, Python 3, OpenSSL, Vault Enterprise 2.1.x with Agent Registry and an isolated root namespace. The Antenna images require registry access. On macOS use an OpenSSL version supporting `req -addext`.
- Obtain a Verify OAuth client authorized for SSF polling using client credentials and `client_secret_post`. Keep its credentials private.
- The standalone host ports are transmitter **9144**, receiver **9143**, relay **18080**. SaaS can retain 9044/9043. Stop only a previous dedicated standalone stack if these ports are occupied; never overwrite its runtime directory or remove volumes. The Compose project name is `uc3-iai-vault-sync`.
- Use a dedicated lab Vault token with permissions for the profile/policy preparation and reconciliation. The sample does not require a Vault token in the course app. Do not store actual credentials in source control. The [sample provisioner policy](vault/provisioner.hcl) illustrates worker permissions for an already prepared Vault; adjust its profile name to match your setup and obtain an approved token for it.

## 1. Configure the recipe

From the UC3 root:

```bash
cd sync/iai-vault-sync
umask 077
(set -o noclobber; cat config.env.example > config.env)
chmod 600 config.env
${EDITOR:-vi} config.env
```

Set `IAI_CONTAINER` to the running IAI container (`docker ps`), `IAI_CONNECTION_ENV` to the existing CLI connection file, `VAULT_ADDR` and `VAULT_PROFILE` to the UC3 Vault and its IAI OAuth profile, `VAULT_AUDIENCE` to the app `CREDENTIAL_AUDIENCE`, and the three `STREAM_*` values (API security application credentials). Keep the UC3 policy names unless they conflict with existing policies. `PUBLIC_CA_BUNDLE` must be a readable CA bundle. Export the approved Vault token privately in each setup or worker shell before running a recipe command; for example:

```bash
read -rsp 'Vault lab token: ' VAULT_TOKEN; echo
export VAULT_TOKEN
bash scripts/01_preflight.sh
```

**Expected:** healthy IAI, valid CLI context, unsealed Vault and successful SSF OAuth token preflight. Stop on failure.

## 2. Prepare Vault

```bash
bash scripts/02_prepare_vault.sh
```

**Expected:** IAI issuer and approved audience match, profile is enabled, `sub` and `act.sub` resolve the agent, authorization details are mandatory, and both dedicated ACL and ceiling permit only `course-tools/data/premium-enrollment` with `read`. Existing conflicting profiles/policies must not be overwritten. New profiles use JWKS with the IAI CA and mandatory audience. For an existing static-key profile, set `VAULT_STATIC_KEY_APPROVED=true` only after the administrator verifies the pinned key against the current IAI signer. The script does not modify existing trust. If an existing profile uses JWKS, its URI must match discovery.

## 3. Start Antenna and the relay

```bash
bash scripts/03_generate_certs.sh
bash scripts/04_render.sh
bash scripts/05_start_antenna.sh
bash scripts/06_create_stream.sh
```

**Expected:** TLS certificates created/reused, transmitter metadata advertises the event types, relay healthy and SSF stream registered. A stream creation HTTP success is not proof of delivery.

## 4. Start the audit collector, Fluent Bit and worker

Open a separate Bash terminal in this recipe directory for each long-running process. Export the approved lab token in each terminal (the collector and Fluent Bit scripts share the same config preflight).

Terminal 1 — collect IAI audit JSON:

```bash
bash scripts/07_collect_live.sh
```

Terminal 2 — start Fluent Bit:

```bash
bash scripts/08_start_fluent_bit.sh
```

Terminal 3 — reconcile allowed identities:

```bash
bash scripts/09_worker.sh
```

Terminal 4 — inspect health:

```bash
bash scripts/10_status.sh
```

**Expected:** Antenna, relay and Fluent Bit containers running; worker waiting for allowlisted events. Only explicitly allowlisted agents are modified. For ACTIVE agents, the worker verifies the enabled `identity-<AgentID>` client, its `client_credentials` grant and its `extension.entity_id` / `entity_type` association before provisioning. The collector may replay retained logs; the relay deduplicates by audit UUID. Never delete `runtime/` or truncate collector files while running.

## 5. Synchronize the UC3 agent

Use the exact `AGENT_ID` recorded by the standalone setup. Allowlist the agent. For an existing ACTIVE agent whose initial events may have already been processed, stop the worker with Ctrl+C before bootstrap to avoid concurrent writers:

```bash
bash scripts/11_allow_agent.sh "$AGENT_ID"
bash scripts/12_reconcile_existing.sh "$AGENT_ID"
bash scripts/13_verify_agent.sh "$AGENT_ID" active
```

Restart Terminal 3 (`bash scripts/09_worker.sh`). Bootstrap is a one-time current-state reconciliation, not evidence of event delivery. If a previous manual UC3 entity has a different ACL, stop and review it rather than automatically replacing its policy. Do not allowlist unrelated agents.

**Expected:** `iai-agent-<AgentID>` enabled, alias `name` and `external_id` equal the AgentID, `issuer` equals IAI discovery issuer, alias points to the generated Vault UUID, baseline ACL and registration ceiling attached, required RAR enabled.

## 6. Verify automatic synchronization

Before testing, record the UUID after `13_verify_agent.sh ... active`:

```bash
cp runtime/verify-entity.json runtime/initial-entity.json
printf 'status: SUSPENDED\n' > runtime/test-agent-status.yaml
ibm-agentid patch agents "$AGENT_ID" -d runtime/test-agent-status.yaml
ibm-agentid get agents "$AGENT_ID" -o json | jq '{id,status}'
bash scripts/10_status.sh
```

Wait for the worker to finish the matching audit UUID, then read the resulting state (do not run bootstrap during the test):

```bash
bash scripts/13_verify_agent.sh "$AGENT_ID" inactive
printf 'status: ACTIVE\n' > runtime/test-agent-status.yaml
ibm-agentid patch agents "$AGENT_ID" -d runtime/test-agent-status.yaml
ibm-agentid get agents "$AGENT_ID" -o json | jq '{id,status}'
bash scripts/10_status.sh
```

After the corresponding job completes:

```bash
bash scripts/13_verify_agent.sh "$AGENT_ID" active
jq -e --arg id "$(jq -er '.data.id' runtime/initial-entity.json)" '.data.id==$id' runtime/verify-entity.json
```

**Expected:** suspension disables the entity and removes registration; reactivation restores registration and enables the same UUID. Alias is retained by default. If the IAI version rejects the lifecycle transition, use the approved registry procedure and confirm the audit event. Do not bypass approval. Run the UC3 portal and verify authorization denial/success separately.

For a fresh lifecycle test, create an additional disposable agent in UNDER_REVIEW, provision its dedicated identity client, allowlist it before activation, and check absent then active using `13_verify_agent.sh`. Delete only a dedicated disposable test agent after testing suspension/reactivation. The worker confirms a management GET 404 before disabling/de-registering a deleted agent; do not remove it from the allowlist until processing completes. Default deletion retains the disabled entity and alias. Optional purge is off by default and is intended only for a disposable isolated lab.

## Event contract

| Action | Antenna event URI | Payload |
|---|---|---|
| Create | `urn:ietf:params:scim:event:prov:create:full` | SCIM agent ID, schemas, available audit attributes |
| Status change | `urn:ietf:params:scim:event:prov:patch:full` | SCIM PatchOp, replace status |
| Delete | `https://example.invalid/events/iai-agent-lifecycle` | Existing standalone deletion extension |

The two common event schema definitions are copied unchanged from the SaaS recipe. The standalone mapper adds `audit_time` (allowed by the existing schemas) to retain the original event time; the audit UUID in SET `txn` is the deduplication key. Creation includes the audit projection, not a complete SCIM read; the worker fetches authoritative IAI state instead of trusting an event snapshot. The receiver also accepts legacy standalone lifecycle events for compatibility. The SaaS transmitter and receiver remain unchanged. The standalone recipe uses different ingestion and reconciliation handlers because audit collection and IAI management authentication differ.

## Troubleshooting and stop

See [troubleshooting](docs/02_Troubleshooting.md). Use `bash scripts/10_status.sh` and the worker output to locate failures. A delivered SET alone is not sufficient; verify entity, issuer-bound alias, ACL and registration. Stop the collector and worker with Ctrl+C, then run `bash scripts/14_stop.sh` to stop only this project and preserve its queues. Do not use `down -v`. IAI and Vault remain running. Restart with existing runtime keys and state; do not recreate an existing SSF stream.

For repeatable offline checks run `bash tests/run.sh`. See [validation evidence](../../standalone/VALIDATION.md) for tested and outstanding integration checks. This lab relay uses a private network and persistent local queues; production deployment needs supported authenticated transport, retention, monitoring, recovery and operational controls.
