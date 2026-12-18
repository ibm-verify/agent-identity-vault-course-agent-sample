"""Private lab HTTP adapter: Fluent Bit JSON batch -> individual Antenna ingress;
Antenna receiver -> durable reconciliation queue. No Vault or IAI credential here."""
import os, json, sqlite3, ssl, urllib.request, time, hmac, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import closing

KEY=os.environ['RELAY_KEY']
DB=os.environ.get('RELAY_DB','/state/jobs.db')
TX=os.environ.get('TX_URL','https://antenna-transmitter:9044/sources/iai_agent_events/events')
CA=os.environ.get('TX_CA','/certs/ca.pem')
MAX=8*1024*1024

def connect():
    c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row; return c

def init():
    with closing(connect()) as c, c:
        c.execute('PRAGMA journal_mode=WAL')
        c.execute('CREATE TABLE IF NOT EXISTS jobs (audit_id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, payload TEXT NOT NULL, state TEXT NOT NULL DEFAULT "pending", attempts INTEGER NOT NULL DEFAULT 0, retry_at REAL NOT NULL DEFAULT 0, detail TEXT NOT NULL DEFAULT "", created REAL NOT NULL)')

def valid_uuid(v):
    try: return str(uuid.UUID(v))==v.lower()
    except (ValueError,AttributeError,TypeError): return False

def event_ok(e):
    return isinstance(e,dict) and valid_uuid(e.get('agent_id')) and valid_uuid(e.get('audit_id')) and e.get('action') in ('created','modified','deleted') and isinstance(e.get('event_time'),str) and bool(e['event_time'])

def ingest_ok(r):
    if not isinstance(r,dict): return False
    d=r.get('data')
    return isinstance(d,dict) and r.get('type')=='audit' and r.get('event_type')=='management' and d.get('resource')=='ai_agent' and d.get('result')=='success' and event_ok(dict(agent_id=d.get('id'),audit_id=r.get('id'),action=d.get('action'),event_time=r.get('time')))

class Handler(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args): pass
    def send_json(self,code,data):
        payload=json.dumps(data).encode(); self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(payload))); self.end_headers(); self.wfile.write(payload)
    def authorized(self):
        if not hmac.compare_digest(self.headers.get('X-Lab-Key',''),KEY): self.send_json(403,{'error':'forbidden'}); return False
        return True
    def do_GET(self):
        if self.path=='/health': return self.send_json(200,{'status':'ok'})
        if not self.authorized(): return
        with closing(connect()) as c:
            if self.path=='/next':
                row=c.execute("SELECT payload FROM jobs WHERE state='pending' AND retry_at<=? ORDER BY created,audit_id LIMIT 1",(time.time(),)).fetchone()
                return self.send_json(200,{'job':json.loads(row['payload']) if row else None})
            if self.path=='/status':
                counts=[dict(x) for x in c.execute('SELECT state,count(*) AS count FROM jobs GROUP BY state')]
                recent=[dict(x) for x in c.execute('SELECT audit_id,agent_id,state,attempts,detail FROM jobs ORDER BY created DESC LIMIT 20')]
                return self.send_json(200,{'counts':counts,'recent':recent})
        self.send_json(404,{'error':'not found'})
    def do_POST(self):
        if not self.authorized(): return
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=MAX: return self.send_json(413,{'error':'invalid size'})
            data=json.loads(self.rfile.read(n))
        except (ValueError,UnicodeError): return self.send_json(400,{'error':'invalid JSON'})
        try:
            if self.path=='/ingest':
                records=data if isinstance(data,list) else [data]
                if not records or not all(ingest_ok(r) for r in records): return self.send_json(400,{'error':'invalid audit record'})
                # Antenna expects one JSON object; no dependency on its batch ingress support.
                ctx=ssl.create_default_context(cafile=CA)
                for r in records:
                    req=urllib.request.Request(TX,data=json.dumps(r).encode(),headers={'Content-Type':'application/json'},method='POST')
                    with urllib.request.urlopen(req,context=ctx,timeout=20) as resp:
                        if not 200<=resp.status<300: raise RuntimeError('Antenna rejected event')
                    print('forwarded',r['id'],flush=True)
                return self.send_json(200,{'forwarded':len(records)})
            if self.path=='/reconcile':
                if not event_ok(data): return self.send_json(400,{'error':'invalid lifecycle event'})
                payload=json.dumps(data,sort_keys=True,separators=(',',':'))
                with closing(connect()) as c,c:
                    existing=c.execute('SELECT payload FROM jobs WHERE audit_id=?',(data['audit_id'],)).fetchone()
                    if existing and existing['payload']!=payload: return self.send_json(409,{'error':'audit ID collision'})
                    c.execute('INSERT OR IGNORE INTO jobs(audit_id,agent_id,payload,created) VALUES(?,?,?,?)',(data['audit_id'],data['agent_id'],payload,time.time()))
                print('queued',data['audit_id'],flush=True)
                return self.send_json(200,{'queued':True})
            if self.path=='/ack':
                if not isinstance(data,dict) or not valid_uuid(data.get('audit_id')) or data.get('state') not in ('done','ignored','retry'): return self.send_json(400,{'error':'invalid acknowledgement'})
                with closing(connect()) as c,c:
                    row=c.execute('SELECT attempts FROM jobs WHERE audit_id=? AND state="pending"',(data['audit_id'],)).fetchone()
                    if not row: return self.send_json(409,{'error':'job not pending'})
                    attempts=row['attempts']+1; state=data['state']
                    c.execute('UPDATE jobs SET state=?,attempts=?,retry_at=?,detail=? WHERE audit_id=?',('pending' if state=='retry' else state,attempts,time.time()+min(120,2**min(attempts,7)) if state=='retry' else 0,str(data.get('detail',''))[:250],data['audit_id']))
                return self.send_json(200,{'ack':True})
        except Exception as e:
            print('relay failure',type(e).__name__,str(e)[:200],flush=True)
            return self.send_json(503,{'error':'retryable relay failure'})
        self.send_json(404,{'error':'not found'})

if __name__=='__main__':
    init(); ThreadingHTTPServer(('0.0.0.0',8080),Handler).serve_forever()
