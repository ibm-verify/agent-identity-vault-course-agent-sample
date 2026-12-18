import os,sys,tempfile,threading,urllib.request,urllib.error,json,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'relay'));os.environ['RELAY_KEY']='test-key';import relay
class Test(unittest.TestCase):
    def test_queue(self):
        with tempfile.TemporaryDirectory() as d:
            relay.DB=d+'/test.db';relay.init();server=relay.ThreadingHTTPServer(('127.0.0.1',0),relay.Handler);t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            url='http://127.0.0.1:'+str(server.server_port)
            def call(path,data=None,key='test-key'):
                r=urllib.request.Request(url+path,headers={'X-Lab-Key':key,'Content-Type':'application/json'},data=json.dumps(data).encode() if data is not None else None)
                with urllib.request.urlopen(r,timeout=2) as f:return json.load(f)
            e={'agent_id':'01a2540a-debc-7495-9231-c2903b836fa6','audit_id':'7f06799e-aad8-4121-991d-2f39880a76c8','action':'modified','event_time':'2026-12-08T05:05:47Z'}
            try:
                with self.assertRaises(urllib.error.HTTPError) as err:call('/reconcile',e,'wrong');
                self.assertEqual(err.exception.code,403)
                call('/reconcile',e);call('/reconcile',e);self.assertEqual(call('/next')['job'],e)
                self.assertEqual(call('/status')['counts'],[{'state':'pending','count':1}])
                call('/ack',{'audit_id':e['audit_id'],'state':'done','detail':'verified'});self.assertIsNone(call('/next')['job'])
                self.assertEqual(call('/status')['counts'],[{'state':'done','count':1}])
            finally:server.shutdown();server.server_close();t.join()
if __name__=='__main__':unittest.main(verbosity=2)
