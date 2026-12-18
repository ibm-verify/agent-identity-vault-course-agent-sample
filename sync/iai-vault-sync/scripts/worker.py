"""Mac/host single writer. Reads current IAI state via authenticated HTTPS and
reconciles only explicitly allowlisted managed Vault identities. No credentials in relay."""
import os, sys, json, ssl, urllib.request, urllib.error, urllib.parse, subprocess, time, uuid, fcntl
from pathlib import Path

def require(v):
    x=os.environ.get(v); assert x, f'Missing {v}'; return x

def safe_id(v):
    if str(uuid.UUID(v))!=v.lower(): raise ValueError('Invalid agent ID')
    return v

class APIError(Exception):
    def __init__(self,method,path,status,data):
        super().__init__(f'{method} {path} HTTP {status}'); self.status=status; self.data=data

def request(base,path,method='GET',payload=None,headers=None,ctx=None):
    h=dict(headers or {})
    if payload is not None: h['Content-Type']='application/json'
    r=urllib.request.Request(base.rstrip('/')+path,data=json.dumps(payload).encode() if payload is not None else None,headers=h,method=method)
    try:
        with urllib.request.urlopen(r,context=ctx,timeout=30) as resp:
            raw=resp.read(); return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw=e.read()
        try: data=json.loads(raw)
        except (ValueError,UnicodeError): data={}
        raise APIError(method,path,e.code,data) from None

def admin_token():
    # CLI reads its own protected login definition; avoids duplicating IdP admin credentials.
    p=subprocess.run(['ibm-agentid','login','-d',require('IAI_LOGIN_FILE'),'--no-save','--print-token'],capture_output=True,text=True,timeout=45)
    t=p.stdout.strip()
    if p.returncode or not t or any(ch.isspace() for ch in t): raise RuntimeError('CLI administrative token request failed; renew/check login configuration')
    return t

def iai_current(agent_id,deleted=False):
    token=admin_token(); headers={'Authorization':'Bearer '+token,'Accept':'application/scim+json'}
    ctx=ssl.create_default_context(cafile=require('IAI_CA_CERT'))
    base=require('IAI')
    try: a=request(base,'/v1.0/Agents/'+agent_id,headers=headers,ctx=ctx)
    except APIError as e:
        if e.status!=404 or not deleted: raise
        # Check management endpoint is reachable/authorized before treating 404 as absence.
        request(base,'/v1.0/Agents',headers=headers,ctx=ctx)
        return None
    if a.get('id')!=agent_id or a.get('status') not in ('ACTIVE','SUSPENDED','UNDER_REVIEW','DRAFT'): raise RuntimeError('IAI response ID or lifecycle state unexpected')
    if a['status']=='ACTIVE':
        # Equivalent to SaaS identity-client association, using the UC3 standalone naming contract.
        cid='identity-'+agent_id
        client=request(base,'/v1.0/oauth_clients/'+cid,headers=headers,ctx=ctx)
        ext=client.get('extension') or {}
        if client.get('client_id')!=cid or client.get('enabled') is not True or ext.get('entity_id')!=agent_id or ext.get('entity_type')!='agent' or 'client_credentials' not in (client.get('grant_types') or []):
            raise RuntimeError('ACTIVE agent has no matching enabled UC3 identity client; review before provisioning')
    return a

class Vault:
    def __init__(self):
        self.base=require('VAULT_ADDR'); self.headers={'X-Vault-Token':require('VAULT_TOKEN')}
        self.ctx=ssl.create_default_context(cafile=os.environ.get('VAULT_CACERT')) if self.base.startswith('https:') else None
    def call(self,path,method='GET',data=None): return request(self.base,'/v1/'+path,method,data,self.headers,self.ctx)
    def optional(self,path,registration=False):
        try: return self.call(path).get('data')
        except APIError as e:
            if e.status==404 or (registration and e.status==400 and 'agent for provided entity id does not exist' in e.data.get('errors',[])): return None
            raise
    def write(self,path,data): return self.call(path,'POST',data)
    def delete(self,path):
        try: self.call(path,'DELETE')
        except APIError as e:
            if e.status!=404: raise

def reconcile(v,agent_id,agent,deleted=False):
    safe_id(agent_id); name='iai-agent-'+agent_id
    profile=v.call('sys/config/oauth-resource-server/'+require('VAULT_PROFILE'))['data']
    saved=json.loads(Path('runtime/profile.json').read_text())['data']
    accessor=profile.get('mount_accessor') or 'oauth-resource-server_root_'+profile['config_id']
    if profile.get('config_id')!=saved.get('config_id') or profile.get('issuer_id')!=saved.get('issuer_id') or profile.get('enabled') is not True or profile.get('user_claim')!='sub' or (os.environ.get('VAULT_BASELINE_POLICY') and (profile.get('actor_claim')!='act.sub' or profile.get('optional_authorization_details') is not False)): raise RuntimeError('Vault profile changed; rerun profile preparation and review')
    entity=v.optional('identity/entity/name/'+name)
    if entity and (entity.get('metadata',{}).get('source')!='ibm-agent-identity' or entity.get('metadata',{}).get('iai_agent_id')!=agent_id): raise RuntimeError('Refusing to alter unmanaged Vault entity')
    if not agent or agent['status']!='ACTIVE':
        if not entity: return 'no entity required'
        eid=entity['id']; v.write('identity/entity/id/'+eid,{'disabled':True})
        reg=v.optional('agent-registry/registration/entity-id/'+eid,True)
        if reg: v.delete('agent-registry/registration/id/'+reg['id'])
        # Only delete our exact alias if requested. Keep other identity bindings untouched.
        if os.environ.get('REMOVE_ALIAS_ON_SUSPEND','false')=='true' or (not agent and os.environ.get('PURGE_ON_DELETE','false')=='true'):
            for a in entity.get('aliases') or []:
                if a.get('name')==agent_id and a.get('mount_accessor')==accessor: v.delete('identity/entity-alias/id/'+a['id'])
        if not agent and deleted and os.environ.get('PURGE_ON_DELETE','false')=='true':
            # Never purge an entity with other aliases or group memberships.
            current=v.optional('identity/entity/id/'+eid)
            if current and (current.get('aliases') or current.get('group_ids') or current.get('direct_group_ids') or current.get('inherited_group_ids')): raise RuntimeError('Entity still has aliases/groups; refusing purge')
            v.delete('identity/entity/id/'+eid); return 'deleted '+eid
        return 'disabled '+eid
    meta={'source':'ibm-agent-identity','iai_agent_id':agent_id,'iai_agent_status':'ACTIVE'}
    baseline=os.environ.get('VAULT_BASELINE_POLICY')
    if baseline: meta['uc']='UC3'
    if baseline and entity and set(entity.get('policies') or []) not in (set(),{baseline}): raise RuntimeError('Unexpected entity ACL; review before adopting existing entity')
    if entity:
        eid=entity['id']
        for alias in entity.get('aliases') or []:
            if alias.get('mount_accessor')==accessor and alias.get('name')!=agent_id: raise RuntimeError('Unexpected alias on target profile; manual reconciliation required')
    else:
        eid=v.write('identity/entity',{'name':name,'disabled':True,'metadata':meta,**({'policies':[baseline]} if baseline else {})})['data']['id']
    # The alias lookup must never reassign another entity's alias.
    try: found=v.write('identity/lookup/entity',{'alias_name':agent_id,'alias_mount_accessor':accessor}).get('data')
    except APIError as e:
        if e.status!=404: raise
        found=None
    if found and found.get('id')!=eid: raise RuntimeError('Agent alias already belongs to another Vault entity')
    if not found:
        v.write('identity/entity-alias',{'name':agent_id,'canonical_id':eid,'issuer':profile['issuer_id'],'external_id':agent_id,'custom_metadata':{'source':'ibm-agent-identity','iai_agent_id':agent_id}})
    current=v.call('identity/entity/id/'+eid)['data']
    matching=[a for a in current.get('aliases') or [] if a.get('name')==agent_id and a.get('mount_accessor')==accessor]
    if len(matching)!=1: raise RuntimeError('Expected exactly one agent alias; review manually')
    alias=v.call('identity/entity-alias/id/'+matching[0]['id'])['data']
    if alias.get('issuer')!=profile['issuer_id'] or alias.get('external_id')!=agent_id or alias.get('canonical_id')!=eid:
        raise RuntimeError('OAuth alias issuer/external_id mismatch; manual repair required')
    owner=(agent.get('owners') or [{}])[0]; owner=owner.get('value') or owner.get('id') if isinstance(owner,dict) else str(owner)
    # Unique registration name avoids duplicate display-name conflict for two distinct IAI IDs.
    payload={'display_name':name,'entity_id':eid,'description':agent.get('description') or 'IAI managed agent','owner':owner or 'ibm-agent-identity','ceiling_policies':[json.loads(os.environ.get('VAULT_AGENT_POLICIES','{}')).get(agent_id,require('VAULT_POLICY'))],'optional_authorization_details':False}
    reg=v.optional('agent-registry/registration/entity-id/'+eid,True)
    if reg:
        if reg.get('entity_id')!=eid: raise RuntimeError('Registration entity mismatch')
        v.write('agent-registry/registration/id/'+reg['id'],payload)
    else: v.write('agent-registry/register',payload)
    # Enable last; a new entity remains disabled if alias or registration creation fails.
    v.write('identity/entity/id/'+eid,{'disabled':False,'metadata':meta,**({'policies':[baseline]} if baseline else {})})
    return 'enabled '+eid

def allowed(agent_id): return agent_id in Path('runtime/allowlist.txt').read_text().splitlines()

def process(job,v):
    agent_id=safe_id(job['agent_id'])
    if not allowed(agent_id): return 'ignored','not allowlisted'
    deleted=job['action']=='deleted'
    agent=iai_current(agent_id,deleted)
    return 'done',reconcile(v,agent_id,agent,deleted)

def main():
    lock=open('runtime/worker.lock','w'); fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    v=Vault(); base='http://127.0.0.1:'+require('RELAY_PORT'); headers={'X-Lab-Key':Path('runtime/relay.key').read_text().strip()}
    if len(sys.argv)==3 and sys.argv[1]=='--bootstrap':
        id=safe_id(sys.argv[2]); assert allowed(id),'Agent must be allowlisted'; print('BOOTSTRAP:',reconcile(v,id,iai_current(id))); return
    print('Worker started; only allowlisted IAI IDs will be changed.',flush=True)
    while True:
        try:
            job=request(base,'/next',headers=headers)['job']
            if not job: time.sleep(2); continue
            try: state,detail=process(job,v)
            except Exception as e: state,detail='retry',str(e)[:200]
            request(base,'/ack','POST',{'audit_id':job['audit_id'],'state':state,'detail':detail},headers)
            print(state,job['agent_id'],job['audit_id'],detail,flush=True)
        except Exception as e: print('Worker loop error:',type(e).__name__,str(e)[:180],flush=True); time.sleep(5)

if __name__=='__main__':
    try: main()
    except KeyboardInterrupt: pass
