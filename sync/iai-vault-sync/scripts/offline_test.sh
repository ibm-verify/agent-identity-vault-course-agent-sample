#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
mkdir -p runtime/offline
# New capture and new DB directory each run to avoid persisted offset reuse.
d=$(mktemp -d "$ROOT/runtime/offline/capture.XXXXXX")
docker logs "$IAI_CONTAINER" > "$d/iai.log" 2>&1
cat > "$d/offline.conf" <<'CONF'
[SERVICE]
    Flush 1
    Parsers_File /work/parsers.conf
[INPUT]
    Name tail
    Path /sample/iai.log
    Tag iai.audit
    Parser iai_json
    Read_from_Head true
    DB /sample/tail.db
    Buffer_Max_Size 1M
    Skip_Long_Lines On
[FILTER]
    Name lua
    Match iai.audit
    Script /work/agent-lifecycle.lua
    Call filter_agent_lifecycle
[OUTPUT]
    Name stdout
    Match iai.audit
    Format json_lines
CONF
docker run --rm -v "$ROOT/fluent-bit:/work:ro" -v "$d:/sample" cr.fluentbit.io/fluent/fluent-bit:5.2.1 -c /sample/offline.conf
