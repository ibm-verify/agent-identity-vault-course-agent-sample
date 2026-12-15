#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
id="${1:?Usage: bash scripts/12_reconcile_existing.sh AGENT_ID}"
grep -Fxq "$id" runtime/allowlist.txt
# Direct administrative bootstrap, not a fabricated IAI audit event. Must be invoked with worker stopped (single writer lock).
exec python3 -u scripts/worker.py --bootstrap "$id"
