# UC3 RC2 verification record — 15 December 2026

## Offline package checks

- 52 simulated policy/mapping scenarios passed (legacy context, RC2 rctx/client_id, metadata, consent and denials).
- 9 simulated standalone credential claim and TTL checks passed; 300-second and 3600-second configurations enforced, oversize lifetime rejected.
- Synchronization script checks: Bash/Python syntax, YAML/custom event schema equality, mapper/receiver checks, 8 worker tests and 1 relay test passed.
- Existing SaaS two-stage exchange mock test passed; full application suite blocked because required npm dependencies were not cached in the packaging environment. Install with `npm ci`, then `npm test` from `app/` in the target environment.
- No live Verify, IAI, Antenna or Vault services available in the packaging environment; these tests are not a fresh end-to-end run. December 14 runtime logs show both UC3 rule pipelines and provider mapping ran on RC2; earlier lab testing reported successful credential read and lifecycle behavior. Reexecute the standalone guide to accept the assembled package, and use existing SaaS setup for a live regression test where required.

## Release gates

Run the standalone portal with a new approved agent, both token exchanges and actual Vault read, then suspend/reactivate with the worker running. Verify granted RAR, signature, active token, exact scope/audience and actual TTL. Keep other clients, shared ADTs, provider settings and Vault profiles unchanged; use only dummy credentials. A live SaaS test has not been run in this packaging session.
