#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
exec python3 -u scripts/worker.py "$@"
