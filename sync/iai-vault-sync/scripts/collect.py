import fcntl, json, subprocess, sys
from pathlib import Path
lock=open('runtime/collector.lock','w'); fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
# Durable spool of only agent audit records. Preserve all management agent records so Fluent Bit performs lifecycle filtering.
# Replaying docker's retained history on restart avoids a start-time gap; historical events are scoped by allowlist in worker.
p=subprocess.Popen(['docker','logs','--follow',sys.argv[1]],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
try:
    with open('runtime/logs/iai-live.log','a',buffering=1) as out:
        for line in p.stdout:
            try: r=json.loads(line)
            except ValueError: continue
            if isinstance(r,dict) and r.get('type')=='audit' and r.get('event_type')=='management' and isinstance(r.get('data'),dict) and r['data'].get('resource')=='ai_agent': out.write(json.dumps(r,separators=(',',':'))+'\n')
    rc=p.wait(); raise SystemExit(rc or 1)
except KeyboardInterrupt: pass
finally:
    if p.poll() is None: p.terminate(); p.wait(timeout=10)
