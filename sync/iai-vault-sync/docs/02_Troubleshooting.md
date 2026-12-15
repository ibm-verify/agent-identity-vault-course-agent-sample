# Troubleshooting and acceptance checklist

Use the README's terminal instructions. Never paste tokens, secret files, expanded Compose config or full debug logs into a ticket. For non-default ports, source `scripts/common.sh` first.

| Symptom | Check / action |
|---|---|
| `vault --version` 2.1 but server returns 2.0 | Inspect actual server process and license. Stop only a dedicated lab instance when approved. |
| `source ./zshrc` fails | The shell file is `~/.zshrc` (zsh); in Bash set PATH explicitly. |
| CLI `x509 unknown authority` | Inspect IAI server TLS certificate, copy current cert from `/var/ais/certs/server.crt` for verified self-signed lab, update actual login CA reference; don't bypass TLS. |
| CLI authentication expired or wrong context | Re-login with saved login file, select correct context, verify `get agents`. |
| Missing `IAI_CONTEXT` | Set actual context in config.env or regenerate connection.env with current CLI guide. |
| Vault profile 404 | Run profile setup only for new profile. 401/403 are not absence. |
| Duplicate issuer | Reuse compatible existing profile; don't overwrite another issuer or change RAR. |
| JWKS TLS failure | Check host discovery URI and IAI CA; Vault server must reach it. |
| Vault accessor invalid | Use returned `mount_accessor` or root config_id-derived fallback; recreate after dev server reset; validate actual alias. |
| Image denied/not found | Obtain entitlement and exact Antenna 26.03.0 image; no embedded image in archive. |
| Container fails on Apple silicon | Check Colima amd64 emulation and resources (IAI previously needed 8 GiB); increase resources only with approval. |
| Port conflict | `lsof` and `docker ps`; change `TX_PORT`, `RX_PORT`, `RELAY_PORT` in config.env for this project only. |
| Antenna config file/keys error | Verify `runtime/tx`, `runtime/rx`, permissions, certificate files and mount locations. Keep private files private. |
| Antenna partition not ready | Check readiness logs and metadata; don't repeatedly recreate databases. |
| Receiver cannot reach issuer / JWKS | Internal DNS must resolve antenna-transmitter and both containers must share network; check SSL_CERT_FILE and cert SAN; the IdP also needs outbound reachability. |
| Stream 401/403 | Verify actual poll client, secret, grant and authentication method; IAI admin and runtime credentials are not the same as SSF poll credentials. |
| Stream HTTP success, no events | Check event type catalogue on both roles, advertised/requested events, receiver action rules, polling authorization, transmitter mapper logs. |
| Fluent Bit no old events | Its Tail DB remembers offsets. Use fresh offline test directory; don't delete live DB to fix an unrelated error. |
| Fluent Bit no live events | Check Terminal 1 collector still running and correct container name; `tail -n 5 runtime/logs/iai-live.log` (locally only). |
| Relay HTTP 403 | Check generated relay key and render output; restart affected containers after intentional key changes. |
| Relay HTTP 503 | Check relay logs and transmitter TLS/ingress; batch adapter retries entire batch; duplicate event IDs are safe at queue. |
| Antenna mapper error | Check actual JSON and known event fields. `modified` must contain status change. Do not confuse root audit ID with data.id. |
| Receiver action error (including global `event` collision) | Check validated subject and txn, private relay DNS/key, `queued` log. An Antenna SET acceptance is not Vault success. |
| Queue pending / retry | Inspect `bash scripts/10_status.sh` and worker Terminal 3. It backs off on failure; IAI non-delete 404 remains retryable, not permission to delete. |
| Job ignored | Agent was not allowlisted. For existing agent bootstrap current state after allowlisting. For fresh test allowlist before activation. |
| Vault registration lookup 400 | Only exact `agent for provided entity id does not exist` is treated as missing; other errors stop. |
| Alias belongs to another entity | Worker refuses remap. Resolve manually after ownership and profile review. |
| Registration duplicate name | Unique `iai-agent-<AgentID>` is used; inspect existing data instead of creating duplicates. |
| Worker can't write Vault | Check token expiry and policy capabilities. Dev root only for dedicated lab. Worker reads current profile each time. |
| Worker sees stale profile | Rerun prepare after Vault restart, review new accessor, bootstrap allowed identities. Don't leave stale registration from another namespace. |
| Suspend or reactivate rejected by CLI | Confirm permitted transition in build and use lifecycle administrator procedure. Do not force approval. |
| Vault entity/alias present but runtime token rejected | Check issuer, actual `sub`/`act.sub`, profile accessor, audience, RAR and policies; metadata sync is not runtime token access. |

## Acceptance evidence (fill after executing)

| Test | Expected | Result |
|---|---|---|
| CLI agent creation | UNDER_REVIEW and successful `created` audit | Not run in this package |
| Fluent Bit offline | creation, activation, deletion only | User's earlier v5.2.1 test passed |
| Antenna metadata + stream | signed SET poll established | Pending |
| Activation end-to-end | enabled entity, alias, registry | Pending |
| Suspension | entity disabled, registration absent | Pending |
| Reactivation | same Vault UUID, alias restored, registry restored | Pending |
| Deletion | disabled/absent per selected retention | Pending |
| Replay and duplicate | no duplicate identity or registry | Pending live |
| Unallowlisted agent | no Vault write | Pending live |
| Failed IAI read | no Vault write; retry | Pending live |
| Restart relay/worker | queue retained, jobs resume | Pending live |
| Runtime JWT subject/actor and RAR | confirmed with real IAI tokens | Separate Task 3/4 validation |

Local tests: from recipe root run `bash tests/run.sh`. They validate shell syntax, YAML/JSON schema parsing when PyYAML is installed, mapper/receiver contract under mocked Antenna interfaces, Python compile, and mocked worker lifecycle. No Docker engine, live product credentials, IAI server or Vault server are required for these checks. They do not establish support for the actual Antenna runtime or Vault 2.1.0 endpoints.
