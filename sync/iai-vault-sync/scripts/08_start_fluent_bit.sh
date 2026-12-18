#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
docker compose --profile live up -d fluent-bit
docker compose logs --tail=50 fluent-bit
