#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
id="${1:?Usage: bash scripts/11_allow_agent.sh AGENT_ID}"
[[ "$id" =~ ^[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12}$ ]]
ibm-agentid get agents "$id" -o json | jq -e --arg id "$id" 'select(.id==$id)|{id,displayName,status}'
grep -Fxq "$id" runtime/allowlist.txt || printf '%s\n' "$id" >> runtime/allowlist.txt
echo 'Allowlisted. Existing agent? run 12_reconcile_existing.sh to bootstrap.'
