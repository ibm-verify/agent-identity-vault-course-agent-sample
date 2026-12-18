# Copyright IBM Corp. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Provision only UC3-specific resources; never replace existing objects or provider settings."""
import argparse
import base64
import json
import os
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote
import httpx
from standalone.environment import ROOT, load_environment, allowed_users

EXCHANGE = 'urn:ietf:params:oauth:grant-type:token-exchange'
ACCESS = 'urn:ietf:params:oauth:token-type:access_token'

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

def cli(*args):
    p = subprocess.run(['ibm-agentid', *args], capture_output=True, text=True, check=True)
    return json.loads(p.stdout)

def create_cli(kind, data, directory):
    p = directory / (kind + '.json')
    p.write_text(json.dumps(data), encoding='utf-8')
    p.chmod(0o600)
    try:
        return cli('create', kind, '-d', str(p), '-o', 'json')
    finally:
        p.unlink(missing_ok=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Create missing UC3 objects after verification')
    args = parser.parse_args()
    os.umask(0o077)
    load_environment()
    e = os.environ
    users = allowed_users()
    base = e['IAI_ISSUER'].rstrip('/').removesuffix('/oauth2')
    require(e.get('IAI', '').rstrip('/') == base, 'IAI CLI connection must match standalone issuer')
    require(e['ACTOR_CLIENT_ID'] == 'identity-' + e['AGENT_ID'] and e['STS_CLIENT_ID'] == 'task-' + e['AGENT_ID'], 'Use dedicated identity- and task-<AgentID> clients')
    require(e['ACTOR_CLIENT_SECRET'] != e['STS_CLIENT_SECRET'], 'Use distinct client secrets')
    require(all(len(e[k]) >= 32 for k in ('ACTOR_CLIENT_SECRET','STS_CLIENT_SECRET')), 'Generate separate random client secrets')
    require(e.get('IAI_CONTEXT') and e.get('IAI_LOGIN_FILE'), 'Source CLI connection.env first')
    subprocess.run(['ibm-agentid','context','use',e['IAI_CONTEXT']], check=True)
    admin = subprocess.check_output(['ibm-agentid','login','-d',e['IAI_LOGIN_FILE'],'--no-save','--print-token'], text=True).strip()
    require(bool(admin), 'No admin token')
    import ssl
    tls = ssl.create_default_context(cafile=os.path.expanduser(e['IAI_CA_CERT']))
    with httpx.Client(verify=tls, timeout=30, headers={'Authorization':'Bearer '+admin}) as mgmt, httpx.Client(verify=tls, timeout=30) as iaid, httpx.Client(timeout=30) as human:
        def get(path):
            r=mgmt.get(base+'/v1.0/'+path); r.raise_for_status(); return r.json()
        def post(path,data):
            r=mgmt.post(base+'/v1.0/'+path,json=data)
            require(r.status_code==201, f'Create {path} failed: HTTP {r.status_code}; inspect management logs')
        def discovery(client, prefix, mapping):
            issuer=e[prefix+'_ISSUER'].rstrip('/')
            r=client.get(issuer+'/.well-known/openid-configuration'); r.raise_for_status(); d=r.json()
            require(d.get('issuer')==issuer, f'{prefix} issuer mismatch')
            for field,key in mapping.items(): require(d.get(field)==e[key], f'{prefix} discovery mismatch: {field}')
            return d
        discovery(human,'VERIFY',{'authorization_endpoint':'VERIFY_AUTHORIZATION_ENDPOINT','token_endpoint':'VERIFY_TOKEN_ENDPOINT','jwks_uri':'VERIFY_JWKS_URI'})
        discovery(iaid,'IAI',{'token_endpoint':'IAI_TOKEN_ENDPOINT','jwks_uri':'IAI_JWKS_URI','introspection_endpoint':'IAI_INTROSPECTION_ENDPOINT'})
        a=get('Agents/'+quote(e['AGENT_ID'],safe=''))
        require(a.get('status')=='ACTIVE' and a.get('id')==e['AGENT_ID'], 'UC3 agent is not ACTIVE')
        require(any(o.get('value') in users and o.get('type')=='User' for o in a.get('owners',[])), 'Agent must have an approved SCIM user owner')
        p=get('oauth_providers/default')['token_settings']
        require(p.get('access_token_type')=='jwt' and p.get('signing_algorithm')=='RS256' and p.get('signing_key_store') and p.get('signing_key_label') and {'client_credentials',EXCHANGE}.issubset(p.get('grant_types',[])), 'Provider signing or grants not ready')
        ttl=p.get('access_token_lifetime_seconds')
        require(type(ttl) is int and 0<ttl<=int(e['MAX_CREDENTIAL_TTL']), 'Provider lifetime exceeds approved standalone maximum; review provider settings with administrator')
        print(f'PASS: Provider access token lifetime {ttl} seconds (maximum {e["MAX_CREDENTIAL_TTL"]})')
        keys=iaid.get(e['IAI_JWKS_URI']); keys.raise_for_status()
        require(any(k.get('kid')==p['signing_key_label'] for k in keys.json().get('keys',[])), 'Provider signing key missing from JWKS')
        reg=get('config/registry')['ownerValidation']; conn=p.get('user_registry_connection')
        require(conn and reg.get('enforcement')=='strict' and reg.get('serverConnection')==conn and reg.get('searchType')=='get_users', 'Registry/provider directory connection not ready')
        c=cli('get','server-connections','--name',conn,'-o','json')['http']
        require(c.get('base_url','').rstrip('/')==e['VERIFY_ISSUER'].rstrip('/').removesuffix('/oauth2') and all(c.get('searches',{}).get(k,{}).get('path')=='/v2.0/Users/{value}' and c['searches'][k].get('method')=='GET' for k in ('get_users','user_by_id')), 'Directory searches or Verify tenant mismatch')
        if p.get('pre_mapping_rule_id') or p.get('post_mapping_rule_id') or p.get('enrich_request_rule_id') or p.get('token_access_policy_id'):
            print('NOTICE: shared provider rules exist; inspect their effects. No provider settings will be changed.')
        # Verify each approved human is active and mapped to the intended exact identity.
        res=human.post(e['VERIFY_TOKEN_ENDPOINT'],data={'grant_type':'client_credentials','client_id':e['VERIFY_MANAGEMENT_CLIENT_ID'],'client_secret':e['VERIFY_MANAGEMENT_CLIENT_SECRET'],**({'scope':e['VERIFY_MANAGEMENT_SCOPES']} if e.get('VERIFY_MANAGEMENT_SCOPES') else {})}); res.raise_for_status()
        token=res.json()['access_token']
        for uid,label in users.items():
            u=human.get(c['base_url'].rstrip('/')+'/v2.0/Users/'+quote(uid,safe=''),headers={'Authorization':'Bearer '+token}); u.raise_for_status(); u=u.json()
            require(u.get('id')==uid and u.get('active') is True, 'Approved human is not an active SCIM user')
        print('PASS: discovery, signing, grants, directory and agent readiness')
        adt=e['AGENT_ADT_TYPE']; actor=e['ACTOR_CLIENT_ID']; task=e['STS_CLIENT_ID']; ag=e['AGENT_ID']; typ=e['IAI_SUBJECT_TOKEN_TYPE']
        schemas={adt:json.dumps(json.loads((ROOT/'verify/adt/course-task.schema.json').read_text()),separators=(',',':')),'vault:path_access':json.dumps(json.loads((ROOT/'verify/adt/vault-path-access.schema.json').read_text()),separators=(',',':'))}
        expected={'users':users,'agent':ag,'humanIssuer':e['VERIFY_ISSUER'].rstrip('/'),'humanClient':e['SUBJECT_CLIENT_ID'],'iaiIssuer':e['IAI_ISSUER'].rstrip('/'),'actorClient':actor,'taskClient':task,'credentialClient':e['CREDENTIAL_CLIENT_ID'],'grant':EXCHANGE,'adt':adt,'audience':'course-api','taskScope':'course.enroll','credentialScope':'vault.read','credentialAudience':e['CREDENTIAL_AUDIENCE'],'path':e['VAULT_SECRET_API_PATH']}
        rule_names={k:'uc3-'+k+'-'+ag for k in ('task-enrichment','task-access','credential-enrichment','credential-access')}
        rule_sources={k:'var expected = '+json.dumps(expected,separators=(',',':'))+';\n'+(ROOT/'standalone/policies/common.js').read_text()+'\n'+(ROOT/f'standalone/policies/{k}.js').read_text() for k in rule_names}
        actor_config={'client_id':actor,'client_secret':e['ACTOR_CLIENT_SECRET'],'client_name':'UC3 Identity client','grant_types':['client_credentials'],'token_endpoint_auth_method':'client_secret_basic','enabled':True,'extension':{'entity_id':ag,'entity_type':'agent'}}
        def exchange_config(name,secret,token_type,scope,aud,detail,stage):
            return {'client_id':name,'client_secret':secret,'client_name':'UC3 '+stage+' client','grant_types':[EXCHANGE],'authorization_details_types':[detail],'token_endpoint_auth_method':'client_secret_basic','enabled':True,'audience':[aud],'scopes':[scope],'extension':{'entity_id':ag,'entity_type':'agent','subject_token_types':[token_type],'actor_token_types':[ACCESS],'requested_token_types':[ACCESS],'actor_token_required':True,'skip_default_may_act_validation':False,'restrict_scopes':True,'restrict_authorization_details_types':True,'ignore_unknown_authorization_details_types':False,'authorization_details_type_filters':[{'type':detail,'option':'none'}],'enrich_request_rule_id':rule_names[stage+'-enrichment'],'token_access_policy_id':rule_names[stage+'-access']}}
        task_config=exchange_config(task,e['STS_CLIENT_SECRET'],typ,'course.enroll','course-api',adt,'task')
        credential_config=exchange_config(e['CREDENTIAL_CLIENT_ID'],e['CREDENTIAL_CLIENT_SECRET'],ACCESS,'vault.read',e['CREDENTIAL_AUDIENCE'],'vault:path_access','credential')
        configs=(actor_config,task_config,credential_config)
        fragment='var uc3Expected = '+json.dumps(expected,separators=(',',':'))+';\n'+(ROOT/'standalone/policies/provider-mapping.js').read_text()
        print('Provider pre-mapping fragment is generated on --apply; administrator must review and attach it without changing other clients.')
        def find(items,key,value):
            matches=[x for x in items if x.get(key)==value]; require(len(matches)<=1,'Duplicate '+value); return matches[0] if matches else None
        def match_type(t):
            require(t.get('issuer')==expected['humanIssuer'] and t.get('validate',{}).get('jwksUri')==e['VERIFY_JWKS_URI'] and t.get('validate',{}).get('allowedSigningAlgs')==['RS256'] and all(t.get('identityMapping',{}).get(k)==v for k,v in {'entityType':'user','searchBy':'id','subjectId':'sub'}.items()),'Existing external JWT type is incompatible')
        def match_adt(t,detail): require(json.loads(t['schema'])==json.loads(schemas[detail]) and t.get('type')==detail,'Existing ADT schema is incompatible: '+detail)
        def match_rule(t,k): require(t.get('source')==rule_sources[k] and t.get('class')==('mappingrule' if k.endswith('enrichment') else 'accesspolicy'),'Existing UC3 rule differs; do not overwrite')
        def match_client(t, cfg):
            for k in ('client_id','enabled','token_endpoint_auth_method','grant_types'):
                require(t.get(k)==cfg[k],f'{cfg["client_id"]}: incompatible {k}')
            ext=t.get('extension',{})
            for k,v in cfg['extension'].items():
                require(ext.get(k)==v,f'{cfg["client_id"]}: missing or incompatible extension {k}')
            for k in ('audience','scopes','authorization_details_types'):
                if k in cfg:
                    actual=t.get(k)
                    if k=='scopes' and actual is None: actual=t.get('scope')
                    if k=='scopes' and isinstance(actual,str): actual=actual.split()
                    require(isinstance(actual,list) and set(actual)==set(cfg[k]),f'{cfg["client_id"]}: incompatible {k}')
        types=cli('get','custom-token-types','--search',typ,'-o','json'); t=find(types,'name',typ)
        if t: match_type(cli('get','custom-token-types',t['id'],'-o','json'))
        adts=cli('get','auth-detail-types','-o','json')
        existing_adts={detail:find(adts,'type',detail) for detail in schemas}
        def detail_id(detail): return base64.urlsafe_b64encode(detail.encode()).decode().rstrip('=')
        for detail,found in existing_adts.items():
            if found: match_adt(cli('get','auth-detail-types',detail_id(detail),'-o','json'),detail)
        # GET by exact identifier; never infer absence from a paginated inventory.
        def optional(path):
            r=mgmt.get(base+'/v1.0/'+path)
            if r.status_code==404: return None
            r.raise_for_status(); return r.json()
        rules={k:optional('rules/'+n) for k,n in rule_names.items()}
        clients={cfg['client_id']:optional('oauth_clients/'+quote(cfg['client_id'],safe='')) for cfg in configs}
        for k,v in rules.items():
            if v: match_rule(v,k)
        for cfg in configs:
            if clients[cfg['client_id']]: match_client(clients[cfg['client_id']],cfg)
        print('Plan:', 'reuse' if t else 'create', 'human trust;', {k:'reuse' if v else 'create' for k,v in existing_adts.items()}, 'ADTs;', {k:'reuse' if v else 'create' for k,v in rules.items()}, {k:'reuse' if v else 'create' for k,v in clients.items()})
        if not args.apply:
            print('Dry run: no resources created. Run again with --apply after review.'); return
        with tempfile.TemporaryDirectory(prefix='uc3-') as td:
            td=Path(td)
            if not t:
                created=create_cli('custom-token-types',{'name':typ,'type':'urn:ietf:params:oauth:token-type:jwt','issuer':expected['humanIssuer'],'validate':{'jwksUri':e['VERIFY_JWKS_URI'],'allowedSigningAlgs':['RS256']},'identityMapping':{'entityType':'user','searchBy':'id','subjectId':'sub'}},td)
                match_type(cli('get','custom-token-types',created['id'],'-o','json'))
            for detail,found in existing_adts.items():
                if not found:
                    create_cli('auth-detail-types',{'type':detail,'description':'UC3 authorization','schema':schemas[detail],'signatureStrategy':'full_hash'},td)
                match_adt(cli('get','auth-detail-types',detail_id(detail),'-o','json'),detail)
            for k,n in rule_names.items():
                if not rules[k]: create_cli('rules',{'name':n,'class':'mappingrule' if k.endswith('enrichment') else 'accesspolicy','source':rule_sources[k]},td)
                match_rule(get('rules/'+n),k)
            for cfg in configs:
                if not clients[cfg['client_id']]:
                    if cfg is actor_config: create_cli('clients',cfg,td)
                    else: post('oauth_clients',cfg)
                match_client(get('oauth_clients/'+quote(cfg['client_id'],safe='')),cfg)
        target=ROOT/'.runtime'/('uc3-provider-fragment-'+ag+'.js'); target.parent.mkdir(mode=0o700,exist_ok=True); target.write_text(fragment); target.chmod(0o600); print('Provider fragment:',target)
        print('PASS: UC3 resource read-back. Validate runtime before publishing. Existing client secrets must be the original issued secrets.')

if __name__=='__main__':
    try: main()
    except Exception as exc:
        # No response bodies or credentials printed.
        raise SystemExit(f'UC3 provisioning stopped: {type(exc).__name__}: {exc}')
