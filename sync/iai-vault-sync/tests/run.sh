#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for f in scripts/*.sh tests/run.sh; do bash -n "$f"; done
echo 'PASS: Bash syntax'
python3 - <<'PY'
import ast,pathlib
for p in list(pathlib.Path('scripts').glob('*.py'))+list(pathlib.Path('relay').glob('*.py'))+list(pathlib.Path('tests').glob('*.py')):ast.parse(p.read_text())
print('PASS: Python syntax')
try: import yaml
except ImportError: print('SKIP: PyYAML not installed'); raise SystemExit(0)
import json
for p in list(pathlib.Path('antenna').rglob('*.yml'))+[pathlib.Path('compose.yaml')]: yaml.safe_load(p.read_text())
s=yaml.safe_load(pathlib.Path('antenna/custom_events.yml').read_text());[json.loads(e['schema']) for e in s['custom_event_types']]
common=yaml.safe_load(pathlib.Path('../antenna/reference-implementation/recipes/verify-vault/transmitter/configs/custom_events.yml').read_text())
assert s['custom_event_types'][:2]==common['custom_event_types']
print('PASS: YAML, custom event JSON schema parsing and unchanged SaaS create/patch definitions')
PY
if command -v node >/dev/null; then node tests/test_mapper.cjs; else echo 'SKIP: node missing'; fi
PYTHONDONTWRITEBYTECODE=1 python3 tests/test_worker.py
PYTHONDONTWRITEBYTECODE=1 python3 tests/test_relay.py
