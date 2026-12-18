#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
# Stops only the dedicated integration project. Does not delete volumes or IAI/Vault.
docker compose --profile live down
