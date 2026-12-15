"""Manual standalone reconciliation for the disposable loopback Vault lab. Not an event transport."""
import argparse,json,os,subprocess,ssl
import httpx
from standalone.environment import ROOT,load_environment

def need(ok,message):
 if not ok:raise RuntimeError(message)
def main():
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');a=p.parse_args();os.umask(0o077);load_environment();e=os.environ;ag=e['AGENT_ID'];name='iai-agent-'+ag;policy='uc3-'+ag;path=e['VAULT_SECRET_API_PATH'];profile=e['VAULT_OAUTH_PROFILE'];issuer=e['IAI_ISSUER'];vbase=e['VAULT_ADDR']+'/v1/';token=os.environ.get('VAULT_TOKEN');need(token,'Set Vault administrator token in shell')
 need(e['IAI'].rstrip('/')==issuer.removesuffix('/oauth2'),'Wrong IAI server');subprocess.run(['ibm-agentid','context','use',e['IAI_CONTEXT']],check=True)
 agent=json.loads(subprocess.check_output(['ibm-agentid','get','agents',ag,'-o','json'],text=True));need(agent.get('id')==ag and agent.get('displayName','').startswith('UC3 Course Agent '),'Not the dedicated UC3 agent')
 status=agent.get('status');need(status in ('ACTIVE','SUSPENDED','UNDER_REVIEW'),'Unexpected agent status')
 with httpx.Client(timeout=30,headers={'X-Vault-Token':token}) as c:
  def get(p,missing=False):
   r=c.get(vbase+p)
   if missing and r.status_code==404:return None
   r.raise_for_status();return r.json().get('data',{})
  def write(p,payload):r=c.post(vbase+p,json=payload);r.raise_for_status();return r.json().get('data',{}) if r.content else {}
  prof=get('sys/config/oauth-resource-server/'+profile,True)
  if not prof:raise RuntimeError('Create/reuse IAI profile first (see guide); never create duplicate issuer trust')
  need(prof.get('issuer_id')==issuer and prof.get('jwks_uri')==e['IAI_JWKS_URI'] and prof.get('enabled') is True and prof.get('user_claim')=='sub' and prof.get('actor_claim')=='act.sub' and prof.get('optional_authorization_details') is False,'Incompatible Vault profile')
  need(not prof.get('audiences') or e['CREDENTIAL_AUDIENCE'] in prof['audiences'],'Vault audience incompatible')
  ent=get('identity/entity/name/'+name,True)
  if ent:need(ent.get('metadata',{}).get('iai_agent_id')==ag and ent.get('metadata',{}).get('source')=='ibm-agent-identity' and ent.get('metadata',{}).get('uc')=='UC3','Entity ownership mismatch')
  print('Agent',ag,status,'Vault entity',ent.get('id') if ent else 'absent','Policy',policy)
  if not a.apply:print('Dry run; no writes');return
  if status!='ACTIVE':
   if ent:write('identity/entity/id/'+ent['id'],{'disabled':True});need(get('identity/entity/id/'+ent['id']).get('disabled') is True,'Disable read-back failed')
   print('PASS: non-ACTIVE agent disabled in Vault');return
  mounts=get('sys/mounts');need(mounts.get('course-tools/',{}).get('type')=='kv' and mounts['course-tools/'].get('options',{}).get('version')=='2','Create KV v2 mount first')
  secret=get(path);need(secret.get('data',{}).get(e['VAULT_SECRET_FIELD'])==e['PREMIUM_API_EXPECTED_KEY'],'Expected dummy secret missing or mismatched')
  hcl='path "'+path+'" { capabilities = ["read"] }'
  prior=get('sys/policies/acl/'+policy,True)
  if prior:need(prior.get('policy','').strip()==hcl,'Dedicated policy conflict')
  else:write('sys/policies/acl/'+policy,{'policy':hcl})
  if not ent:write('identity/entity',{'name':name,'disabled':True,'policies':[policy],'metadata':{'source':'ibm-agent-identity','iai_agent_id':ag,'uc':'UC3'}});ent=get('identity/entity/name/'+name)
  eid=ent['id'];need(set(ent.get('policies') or [])=={policy},'Unexpected extra entity policy');aliases=ent.get('aliases') or [];need(len(aliases)<=1,'Unexpected multiple aliases')
  # Do not create another alias when a binding already exists elsewhere.
  if not aliases:
   lookup=c.post(vbase+'identity/lookup/entity',json={'alias_name':ag,'alias_mount_accessor':prof.get('mount_accessor') or 'oauth-resource-server_root_'+prof['config_id']})
   if lookup.status_code not in (200,404):lookup.raise_for_status()
   if lookup.status_code==200:need(not lookup.json().get('data'),'Another entity owns this alias')
   write('identity/entity-alias',{'name':ag,'canonical_id':eid,'issuer':issuer,'external_id':ag,'custom_metadata':{'source':'ibm-agent-identity','iai_agent_id':ag}});ent=get('identity/entity/id/'+eid);aliases=ent.get('aliases') or []
  need(len(aliases)==1,'Missing alias');alias=get('identity/entity-alias/id/'+aliases[0]['id']);need(alias.get('canonical_id')==eid and alias.get('name')==ag and alias.get('external_id')==ag and alias.get('issuer')==issuer and alias.get('mount_accessor')==(prof.get('mount_accessor') or 'oauth-resource-server_root_'+prof['config_id']),'Alias mismatch')
  reg=get('agent-registry/registration/entity-id/'+eid,True)
  if not reg:write('agent-registry/register',{'display_name':name,'entity_id':eid,'description':'UC3 standalone dummy credential read','owner':next(iter(json.loads(e['IAI_ALLOWED_USERS_JSON']))),'ceiling_policies':[policy],'optional_authorization_details':False});reg=get('agent-registry/registration/entity-id/'+eid)
  need(reg.get('entity_id')==eid and policy in reg.get('ceiling_policies',[]) and reg.get('optional_authorization_details') is False,'Registration mismatch');need(set(reg.get('ceiling_policies') or [])<={policy,'default'},'Unexpected ceiling policy')
  # Re-read agent before enabling.
  current=json.loads(subprocess.check_output(['ibm-agentid','get','agents',ag,'-o','json'],text=True));need(current.get('status')=='ACTIVE' and current.get('id')==ag,'Agent no longer active')
  write('identity/entity/id/'+eid,{'disabled':False});need(get('identity/entity/id/'+eid).get('disabled') is False,'Enable read-back failed');print('PASS: enabled issuer-bound entity, alias, registration, ACL and ceiling',eid)
if __name__=='__main__':
 try:main()
 except Exception as exc:raise SystemExit('Vault sync stopped: '+type(exc).__name__+': '+str(exc))
