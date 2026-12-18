#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
[[ -s runtime/certs/ca.pem && -r "$PUBLIC_CA_BUNDLE" ]]
python3 - <<'PY'
import os, json, secrets, shutil
from pathlib import Path
r=Path('runtime'); cert=r/'certs'; keyfile=r/'relay.key'
if not keyfile.exists(): keyfile.write_text(secrets.token_hex(32)+'\n')
key=keyfile.read_text().strip()
assert len(key)==64
(r/'relay.env').write_text('RELAY_KEY='+key+'\n')
for v in ('STREAM_CLIENT_ID','STREAM_CLIENT_SECRET','STREAM_DISCOVERY'):
    assert os.environ.get(v) and 'CHANGE_ME' not in os.environ[v] and 'YOUR-IDP' not in os.environ[v],v
for short,role in [('tx','transmitter'),('rx','receiver')]:
    dest=r/short; (dest/'js').mkdir(exist_ok=True); (dest/'keys').mkdir(exist_ok=True)
    for name in ['storage.yml']: shutil.copyfile(Path('antenna')/role/name,dest/name)
    shutil.copyfile('antenna/custom_events.yml',dest/'custom_events.yml')
    for ext in ('pem','key'): shutil.copyfile(cert/(short+'.'+ext),dest/'keys'/('server.'+ext))
    (dest/'keys'/'trust.pem').write_bytes(Path(os.environ['PUBLIC_CA_BUNDLE']).read_bytes()+b'\n'+(cert/'ca.pem').read_bytes())
    if short=='tx':
        for ext in ('pem','key'): shutil.copyfile(cert/('jwtsigner.'+ext),dest/'keys'/('jwtsigner.'+ext))
        s=Path('antenna/transmitter/transmitter.yml.template').read_text()
        for v in ('STREAM_CLIENT_ID','STREAM_CLIENT_SECRET','STREAM_DISCOVERY'): s=s.replace('__'+v+'__',json.dumps(os.environ[v]))
        (dest/'transmitter.yml').write_text(s)
        shutil.copyfile('antenna/transmitter/js/iai_agent_registry_mapper.js',dest/'js'/'iai_agent_registry_mapper.js')
    else:
        shutil.copyfile('antenna/receiver/receiver.yml',dest/'receiver.yml')
        s=Path('antenna/receiver/js/vault_iai_agent_action.js.template').read_text().replace('__RELAY_KEY__',json.dumps(key))
        (dest/'js'/'vault_iai_agent_action.js').write_text(s)
(r/'allowlist.txt').touch(exist_ok=True)
(r/'logs'/'iai-live.log').touch(exist_ok=True)
print('PASS: rendered Antenna configuration; private keys and credentials stay in runtime/.')
PY
