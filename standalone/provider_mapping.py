"""Plan/apply a new dedicated composite provider rule; preserve original rule and backup pointer."""
import argparse,json,os,ssl,subprocess
from pathlib import Path
import httpx
from standalone.environment import ROOT,load_environment

def main():
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--reviewed',action='store_true');a=p.parse_args()
 os.umask(0o077);load_environment();e=os.environ;ag=e['AGENT_ID'];base=e['IAI_ISSUER'].removesuffix('/oauth2');assert e['IAI'].rstrip('/')==base
 token=subprocess.check_output(['ibm-agentid','login','-d',e['IAI_LOGIN_FILE'],'--no-save','--print-token'],text=True).strip()
 folder=ROOT/'.runtime';fragment=(folder/('uc3-provider-fragment-'+ag+'.js')).read_text();name='uc3-provider-'+ag
 with httpx.Client(verify=ssl.create_default_context(cafile=os.path.expanduser(e['IAI_CA_CERT'])),timeout=30,headers={'Authorization':'Bearer '+token}) as c:
  url=base+'/v1.0/oauth_providers/default';rules=base+'/v1.0/rules/'
  def get(u):r=c.get(u);r.raise_for_status();return r.json()
  provider=get(url);old=provider['token_settings'].get('pre_mapping_rule_id');backup=folder/('uc3-provider-before-'+ag+'.json');plan=folder/('uc3-provider-composed-'+ag+'.js')
  if old==name:
   if not backup.exists() or not plan.exists() or get(rules+name)['source']!=plan.read_text():raise RuntimeError('Existing UC3 mapping cannot be verified')
   print('PASS: dedicated composed provider rule already attached');return
  prior=get(rules+old)['source'] if old else ''
  # A preexisting UC3 composition must be removed in reverse deployment order.
  if old and old.startswith('uc3-provider-'):raise RuntimeError('Another UC3 provider composition is active; clean it first')
  composed=prior+'\n;\n'+fragment
  if not a.apply:
   if backup.exists() and json.loads(backup.read_text())!=provider:raise RuntimeError('Provider changed since plan; review backup before regenerating')
   backup.write_text(json.dumps(provider,indent=2));plan.write_text(composed);print('Prior rule:',old,'New rule:',name,'Review:',plan);print('Dry run only; inspect all source and test existing client behavior before --apply --reviewed');return
  if not a.reviewed or not backup.exists() or not plan.exists() or json.loads(backup.read_text())!=provider or plan.read_text()!=composed:raise RuntimeError('Provider/source changed or plan not approved; rerun dry run and review')
  r=c.get(rules+name)
  if r.status_code==404:
   r=c.post(base+'/v1.0/rules',json={'name':name,'class':'mappingrule','source':composed});r.raise_for_status()
  elif r.status_code!=200: r.raise_for_status()
  if get(rules+name)['source']!=composed:raise RuntimeError('Existing rule differs')
  if get(url)!=provider:raise RuntimeError('Concurrent provider change; stop')
  updated=json.loads(json.dumps(provider));updated['token_settings']['pre_mapping_rule_id']=name
  for k in ('created_at','updated_at','version'):updated.pop(k,None)
  r=c.put(url,json=updated);r.raise_for_status();current=get(url)
  if current['token_settings']!=updated['token_settings']:raise RuntimeError('Unexpected provider read-back; inspect and restore from backup')
  print('PASS: composed provider rule attached; original rule retained. Backup:',backup)
if __name__=='__main__':
 try:main()
 except Exception as exc:raise SystemExit('Provider mapping stopped: '+type(exc).__name__+'; inspect configuration/plan locally')
