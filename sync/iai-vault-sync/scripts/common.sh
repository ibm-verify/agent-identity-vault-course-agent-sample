#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="$PWD"
[[ -r config.env ]] || { echo 'Copy config.env.example to config.env and edit first.' >&2; exit 1; }
source ./config.env
[[ -r "$IAI_CONNECTION_ENV" ]] || { echo 'Missing CLI connection.env; complete fresh installation guide.' >&2; exit 1; }
source "$IAI_CONNECTION_ENV"
: "${IAI:?}" "${IAI_CA_CERT:?}" "${IAI_LOGIN_FILE:?}" "${IAI_CONTEXT:?}" "${VAULT_ADDR:?}" "${VAULT_TOKEN:?}"
export IAI IAI_CA_CERT IAI_LOGIN_FILE IAI_CONTEXT VAULT_ADDR VAULT_TOKEN
unset VAULT_NAMESPACE IBM_AGENTID_SERVER IBM_AGENTID_TOKEN IBM_AGENTID_CONTEXT
mkdir -p runtime/{logs,state,relay,certs,tx,rx}
chmod 700 runtime
export COMPOSE_PROJECT_NAME=uc3-iai-vault-sync
export TX_PORT RX_PORT RELAY_PORT
