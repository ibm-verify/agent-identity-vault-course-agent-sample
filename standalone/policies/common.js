// UC3_RC2_CONTEXT: use RC2 request context with legacy fallback.
var requestContext = typeof rctx !== 'undefined' ? rctx : requestContext;
var subject_token = requestContext && requestContext.subject_token ? requestContext.subject_token : subject_token;
var actor_token = requestContext && requestContext.actor_token ? requestContext.actor_token : actor_token;
function scopes(v){return Array.isArray(v)?v:(typeof v==='string'?v.split(/\s+/):[]);}
function one(v,x){return Array.isArray(v)&&v.length===1&&v[0]===x;}
function validMetadata(v){
    if (!v || typeof v !== 'object') return false;
    if (Object.prototype.hasOwnProperty.call(v,'approvalMode') && ['auto_grant','pre_approved','on_request'].indexOf(v.approvalMode)<0) return false;
    if (Object.prototype.hasOwnProperty.call(v,'required') && typeof v.required!=='boolean') return false;
    return true;
}
function keys(v,k){return validMetadata(v)&&v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).filter(function(x){return x!=='___id___'&&x!=='approvalMode'&&x!=='required';}).sort().join(',')===k;}
function task(ds){return Array.isArray(ds)&&ds.length===1&&keys(ds[0],'action,courseId,reference,type')&&ds[0].type===expected.adt&&ds[0].action==='premium_enroll'&&ds[0].courseId==='PREM-801'&&typeof ds[0].reference==='string'&&ds[0].reference.length>0;}
function vault(ds){return Array.isArray(ds)&&ds.length===1&&keys(ds[0],'capabilities,path,type')&&ds[0].type==='vault:path_access'&&ds[0].path===expected.path&&one(ds[0].capabilities,'read');}
function audience(v,resource,clientId){var a=Array.isArray(v)?v:[v];return a.indexOf(resource)>=0&&a.every(function(x){return x===resource||x===clientId;});}
function actorOK(){return typeof actor_token!=='undefined'&&actor_token&&actor_token.iss===expected.iaiIssuer&&actor_token.sub===expected.agent&&actor_token.client_id===expected.actorClient;}
function requestOK(cid,scope,aud){return typeof client!=='undefined'&&client&&requestContext&&(client.client_id||client.id)===cid&&one(requestContext.grant_type,expected.grant)&&one(requestContext.scope,scope)&&(typeof requestContext.audience==='undefined'||requestContext.audience===aud||one(requestContext.audience,aud));}
function taskOK(){if(typeof subject_token==='undefined'||!subject_token)return false;var s=subject_token,a=Array.isArray(s.aud)?s.aud:[s.aud];return Object.prototype.hasOwnProperty.call(expected.users,s.sub)&&s.iss===expected.humanIssuer&&a.indexOf(expected.humanClient)>=0&&s.may_act&&s.may_act.sub===expected.agent&&scopes(s.scope).indexOf(expected.taskScope)>=0&&actorOK()&&requestOK(expected.taskClient,expected.taskScope,expected.audience)&&task(requestContext.authorization_details);}
function credentialOK(){if(typeof subject_token==='undefined'||!subject_token)return false;var s=subject_token;return Object.prototype.hasOwnProperty.call(expected.users,s.sub)&&s.iss===expected.iaiIssuer&&s.client_id===expected.taskClient&&s.act&&s.act.sub===expected.agent&&s.may_act&&s.may_act.sub===expected.agent&&audience(s.aud,expected.audience,expected.taskClient)&&one(scopes(s.scope),expected.taskScope)&&task(s.authorization_details)&&actorOK()&&requestOK(expected.credentialClient,expected.credentialScope,expected.credentialAudience)&&vault(requestContext.authorization_details);}
function approvedConsent(scope,validate){if(typeof consentItems==='undefined'||!Array.isArray(consentItems)||consentItems.length!==2)return false;var ss=consentItems.filter(function(x){return x===scope||(x&&x.type==='oauth_scope'&&x.scope===scope);});var ds=consentItems.filter(function(x){return x&&typeof x==='object'&&x.type!=='oauth_scope';});if(ss.length!==1||!validate(ds))return false;var original=requestContext.authorization_details[0];return Object.keys(original).filter(function(k){return k!=='___id___';}).every(function(k){return JSON.stringify(original[k])===JSON.stringify(ds[0][k]);});}
