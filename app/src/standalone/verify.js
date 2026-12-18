// Separate runtime integration. No IAI secrets are sent to Verify.
'use strict';
const axios=require('axios'),fs=require('fs'),https=require('https'),crypto=require('crypto');
const e=process.env,agent=new https.Agent({ca:fs.readFileSync(e.IAI_CA_CERT),rejectUnauthorized:true});
const access='urn:ietf:params:oauth:token-type:access_token',grant='urn:ietf:params:oauth:grant-type:token-exchange';
const users=JSON.parse(e.IAI_ALLOWED_USERS_JSON),own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
const scopes=x=>Array.isArray(x)?x:typeof x==='string'?x.split(/\s+/):[];
const audience=(x,a,client)=>{const v=Array.isArray(x)?x:[x];return v.includes(a)&&v.every(y=>y===a||y===client);};
const exactScope=(x,s)=>scopes(x).length===1&&scopes(x)[0]===s;
function clean(d){if(!Array.isArray(d)||d.length!==1||!d[0]||typeof d[0]!=='object')throw Error('Expected one RAR');return Object.fromEntries(Object.entries(d[0]).filter(([k])=>k!=='___id___').sort(([a],[b])=>a.localeCompare(b)));}
function exactRAR(a,b){if(JSON.stringify(clean(a))!==JSON.stringify(clean(b)))throw Error('RAR mismatch');}
async function jwt(token,issuer,jwks,local){
 const parts=String(token).split('.');if(parts.length!==3)throw Error('Expected signed JWT');
 const h=JSON.parse(Buffer.from(parts[0],'base64url')),c=JSON.parse(Buffer.from(parts[1],'base64url'));
 if(h.alg!=='RS256'||typeof h.kid!=='string')throw Error('Unsupported signing key');
 const r=await axios.get(jwks,{timeout:15000,maxRedirects:0,...(local?{httpsAgent:agent}:{})});
 const keys=r.data.keys.filter(k=>k.kid===h.kid&&k.kty==='RSA'&&(!k.alg||k.alg==='RS256')&&(!k.use||k.use==='sig'));
 if(keys.length!==1||!crypto.verify('RSA-SHA256',Buffer.from(parts[0]+'.'+parts[1]),crypto.createPublicKey({key:keys[0],format:'jwk'}),Buffer.from(parts[2],'base64url')))throw Error('Invalid JWT signature');
 if(c.iss!==issuer||typeof c.sub!=='string'||!Number.isFinite(c.exp)||c.exp<=Date.now()/1000||(c.nbf!==undefined&&(!Number.isFinite(c.nbf)||c.nbf>Date.now()/1000)))throw Error('Invalid JWT claims');return c;
}
async function validateHuman(token,ids){const c=await jwt(token,e.VERIFY_ISSUER,e.VERIFY_JWKS_URI,false);const observed=ids.preferred_username||ids.email||ids.sub,canonical=users[c.sub];const ascii=x=>typeof x==='string'&&/^[\x00-\x7f]+$/.test(x);
 if(!own(users,c.sub)||ids.sub!==c.sub||typeof observed!=='string'||(observed!==canonical&&!(ascii(observed)&&ascii(canonical)&&observed.toLowerCase()===canonical.toLowerCase()))||!(Array.isArray(c.aud)?c.aud:[c.aud]).includes(e.SUBJECT_CLIENT_ID)||c.may_act?.sub!==e.AGENT_ID||!scopes(c.scope).includes(e.TASK_SCOPE))throw Error('Human identity or delegation is not approved');return c;}
async function post(endpoint,cid,secret,params){const r=await axios.post(endpoint,new URLSearchParams(params).toString(),{auth:{username:cid,password:secret},headers:{'Content-Type':'application/x-www-form-urlencoded'},httpsAgent:agent,timeout:15000,maxRedirects:0});return r.data;}
async function checkActor(token){const c=await jwt(token,e.IAI_ISSUER,e.IAI_JWKS_URI,true);if(c.sub!==e.AGENT_ID||c.client_id!==e.ACTOR_CLIENT_ID)throw Error('Actor mismatch');return c;}
async function getActorToken(){const r=await post(e.IAI_TOKEN_ENDPOINT,e.ACTOR_CLIENT_ID,e.ACTOR_CLIENT_SECRET,{grant_type:'client_credentials'});await checkActor(r.access_token);return r.access_token;}
function buildVaultAuthorizationDetails(){return [{type:'vault:path_access',path:e.VAULT_SECRET_API_PATH,capabilities:['read']}];}
async function exchange(subject,actor,cid,secret,typ,aud,scope,rar){const r=await post(e.IAI_TOKEN_ENDPOINT,cid,secret,{grant_type:grant,subject_token:subject,subject_token_type:typ,actor_token:actor,actor_token_type:access,requested_token_type:access,audience:aud,scope,authorization_details:JSON.stringify(rar)});if(!r.access_token||r.refresh_token)throw Error('Unexpected token response');return r.access_token;}
function checkStage(c,subject,cid,aud,scope,rar,stage){if(c.iss!==e.IAI_ISSUER||c.sub!==subject||c.act?.sub!==e.AGENT_ID||c.client_id!==cid||!Number.isFinite(c.exp)||c.exp<=Date.now()/1000||!audience(c.aud,aud,cid)||!exactScope(c.scope,scope))throw Error(stage+' claim mismatch');exactRAR(c.authorization_details,rar);if(stage==='task'&&c.may_act?.sub!==e.AGENT_ID)throw Error('Task may_act missing; inspect provider mapping');if(stage==='credential'){const ttl=c.exp-c.iat;if(!Number.isFinite(ttl)||ttl<=0)throw Error('Invalid credential TTL');const max=Number(e.MAX_CREDENTIAL_TTL);if(!Number.isInteger(max)||max<1||max>3600||ttl>max)throw Error('Credential TTL exceeds approved maximum; no Vault read permitted');}}
async function validateStage(token,subject,cid,secret,aud,scope,rar,stage){const c=await jwt(token,e.IAI_ISSUER,e.IAI_JWKS_URI,true);checkStage(c,subject,cid,aud,scope,rar,stage);const i=await post(e.IAI_INTROSPECTION_ENDPOINT,cid,secret,{token,token_type_hint:'access_token'});if(i.active!==true)throw Error('Inactive token');checkStage(i,subject,cid,aud,scope,rar,stage);return c;}
async function exchangeForOboToken(human,actor,task,ids){const h=await validateHuman(human,ids);await checkActor(actor);if(task.courseId!=='PREM-801'||!task.reference)throw Error('Invalid task');const td=[{type:'urn:ibm:demo:verify:course_credential_task',action:'premium_enroll',courseId:task.courseId,reference:task.reference}];const tt=await exchange(human,actor,e.STS_CLIENT_ID,e.STS_CLIENT_SECRET,e.IAI_SUBJECT_TOKEN_TYPE,'course-api',e.TASK_SCOPE,td);const tc=await validateStage(tt,h.sub,e.STS_CLIENT_ID,e.STS_CLIENT_SECRET,'course-api',e.TASK_SCOPE,td,'task');const vd=buildVaultAuthorizationDetails();const ct=await exchange(tt,actor,e.CREDENTIAL_CLIENT_ID,e.CREDENTIAL_CLIENT_SECRET,access,e.CREDENTIAL_AUDIENCE,e.CREDENTIAL_SCOPE,vd);const cc=await validateStage(ct,e.AGENT_ID,e.CREDENTIAL_CLIENT_ID,e.CREDENTIAL_CLIENT_SECRET,e.CREDENTIAL_AUDIENCE,e.CREDENTIAL_SCOPE,vd,'credential');const {safeClaims}=require('../utils/jwt');return {accessToken:ct,authorizationDetails:vd,taskClaims:safeClaims(tt),exchangedClaims:safeClaims(ct),actorClaims:safeClaims(actor)};}
module.exports={getActorToken,exchangeForOboToken,validateHuman,buildVaultAuthorizationDetails};
