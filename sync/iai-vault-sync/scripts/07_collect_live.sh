#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
# At-least-once lab source: reread retained logs on restart; relay deduplicates by event ID.
# Only one collector at a time. Do not truncate the tail file or its DB.
python3 scripts/collect.py "$IAI_CONTAINER"
