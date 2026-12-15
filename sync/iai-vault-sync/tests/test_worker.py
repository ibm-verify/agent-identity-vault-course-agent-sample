import sys,os,tempfile,json,copy,unittest
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import worker
ID='01a2540a-debc-7495-9231-c2903b836fa6'; E='vault-id'; A='oauth-resource-server_root_cfg'; P={'config_id':'cfg','issuer_id':'https://localhost:8436/oauth2','enabled':True,'user_claim':'sub','actor_claim':'act.sub','optional_authorization_details':False,'mount_accessor':A}
class FakeVault:
    def __init__(self): self.entity=None;self.reg=None;self.writes=[];self.alias_conflict=False
    def call(self,p):
        if p.startswith('sys/'): return {'data':P}
        if p.startswith('identity/entity/id/'): return {'data':copy.deepcopy(self.entity)}
        if p.startswith('identity/entity-alias/id/'): return {'data':copy.deepcopy(self.entity['aliases'][0])}
        raise AssertionError(p)
    def optional(self,p,registration=False):
        if p.startswith('identity/entity/'): return copy.deepcopy(self.entity)
        if p.startswith('agent-registry/'): return copy.deepcopy(self.reg)
        raise AssertionError(p)
    def write(self,p,d):
        self.writes.append((p,copy.deepcopy(d)))
        if p=='identity/entity': self.entity={**d,'id':E,'aliases':[]};return {'data':{'id':E}}
        if p.startswith('identity/entity/id/'): self.entity.update(d);return {}
        if p=='identity/lookup/entity':
            if self.alias_conflict: return {'data':{'id':'other'}}
            return {'data':{'id':E}} if self.entity['aliases'] else {}
        if p=='identity/entity-alias': self.entity['aliases'].append({**d,'id':'alias-id','mount_accessor':A});return {}
        if p.startswith('agent-registry/'): self.reg={**d,'id':'reg-id'};return {}
        raise AssertionError(p)
    def delete(self,p):
        self.writes.append((p,'DELETE'))
        if p.startswith('agent-registry/'): self.reg=None
        elif p.startswith('identity/entity-alias/'): self.entity['aliases']=[]
        elif p.startswith('identity/entity/id/'): self.entity=None
        else: raise AssertionError(p)
class Tests(unittest.TestCase):
    def setUp(self):
        self.cwd=Path.cwd();self.tmp=tempfile.TemporaryDirectory();os.chdir(self.tmp.name);Path('runtime').mkdir();Path('runtime/profile.json').write_text(json.dumps({'data':P}));Path('runtime/allowlist.txt').write_text(ID+'\n')
        os.environ.update(VAULT_PROFILE='iai',VAULT_POLICY='iai-agent-ceiling',REMOVE_ALIAS_ON_SUSPEND='false',PURGE_ON_DELETE='false',VAULT_AGENT_POLICIES='{}',VAULT_BASELINE_POLICY='');self.v=FakeVault();self.agent={'id':ID,'status':'ACTIVE','displayName':'test','owners':[{'value':'owner'}]}
    def tearDown(self):os.chdir(self.cwd);self.tmp.cleanup()
    def test_lifecycle(self):
        worker.reconcile(self.v,ID,{**self.agent,'status':'UNDER_REVIEW'});self.assertIsNone(self.v.entity)
        worker.reconcile(self.v,ID,self.agent);self.assertFalse(self.v.entity['disabled']);self.assertEqual(self.v.reg['entity_id'],E);self.assertEqual(self.v.entity['aliases'][0]['name'],ID)
        worker.reconcile(self.v,ID,self.agent);self.assertEqual(len(self.v.entity['aliases']),1)
        worker.reconcile(self.v,ID,{**self.agent,'status':'SUSPENDED'});self.assertTrue(self.v.entity['disabled']);self.assertIsNone(self.v.reg);self.assertEqual(len(self.v.entity['aliases']),1)
        worker.reconcile(self.v,ID,self.agent);self.assertEqual(self.v.entity['id'],E);self.assertFalse(self.v.entity['disabled']);self.assertIsNotNone(self.v.reg)
        worker.reconcile(self.v,ID,None,True);self.assertTrue(self.v.entity['disabled']);self.assertIsNone(self.v.reg)
    def test_oauth_binding_and_policy_override(self):
        os.environ['VAULT_AGENT_POLICIES']=json.dumps({ID:'dedicated-task5'})
        worker.reconcile(self.v,ID,self.agent)
        self.assertEqual(self.v.entity['aliases'][0]['issuer'],P['issuer_id'])
        self.assertEqual(self.v.entity['aliases'][0]['external_id'],ID)
        self.assertEqual(self.v.reg['ceiling_policies'],['dedicated-task5'])
        self.v.entity['aliases'][0]['issuer']=''
        with self.assertRaisesRegex(RuntimeError,'issuer/external_id'):worker.reconcile(self.v,ID,self.agent)
    def test_identity_client_eligibility(self):
        os.environ.update(IAI='https://localhost:8436',IAI_CA_CERT='unused')
        client={'client_id':'identity-'+ID,'enabled':True,'grant_types':['client_credentials'],'extension':{'entity_id':ID,'entity_type':'agent'}}
        with patch.object(worker,'admin_token',return_value='test'), patch.object(worker.ssl,'create_default_context'), patch.object(worker,'request',side_effect=[self.agent,client]):
            self.assertEqual(worker.iai_current(ID),self.agent)
        with patch.object(worker,'admin_token',return_value='test'), patch.object(worker.ssl,'create_default_context'), patch.object(worker,'request',side_effect=[self.agent,{**client,'enabled':False}]):
            with self.assertRaisesRegex(RuntimeError,'no matching enabled'):worker.iai_current(ID)
    def test_uc3_baseline(self):
        os.environ['VAULT_BASELINE_POLICY']='uc3-standalone-subject'
        worker.reconcile(self.v,ID,self.agent)
        self.assertEqual(self.v.entity['policies'],['uc3-standalone-subject'])
        self.assertEqual(self.v.entity['metadata']['uc'],'UC3')
        self.v.entity['policies']=['other']
        with self.assertRaisesRegex(RuntimeError,'Unexpected entity ACL'):worker.reconcile(self.v,ID,self.agent)
    def test_alias_removal_and_purge(self):
        os.environ.update(REMOVE_ALIAS_ON_SUSPEND='true',PURGE_ON_DELETE='true');worker.reconcile(self.v,ID,self.agent);worker.reconcile(self.v,ID,{**self.agent,'status':'SUSPENDED'});self.assertEqual(self.v.entity['aliases'],[]);worker.reconcile(self.v,ID,self.agent);self.assertEqual(len(self.v.entity['aliases']),1);worker.reconcile(self.v,ID,None,True);self.assertIsNone(self.v.entity)
    def test_conflict(self):
        self.v.alias_conflict=True
        with self.assertRaisesRegex(RuntimeError,'another'):worker.reconcile(self.v,ID,self.agent)
        self.assertTrue(self.v.entity['disabled']);self.assertIsNone(self.v.reg)
    def test_unmanaged(self):
        self.v.entity={'id':E,'metadata':{}}
        with self.assertRaisesRegex(RuntimeError,'unmanaged'):worker.reconcile(self.v,ID,self.agent)
        self.assertEqual(self.v.writes,[])
    def test_unallowlisted(self):
        Path('runtime/allowlist.txt').write_text('');self.assertEqual(worker.process({'agent_id':ID,'action':'created'},self.v),('ignored','not allowlisted'));self.assertEqual(self.v.writes,[])
if __name__=='__main__': unittest.main(verbosity=2)
