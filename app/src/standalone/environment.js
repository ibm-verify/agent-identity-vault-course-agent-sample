// Standalone app reads the root standalone file only; never SaaS app/.env.
const fs=require('fs'),path=require('path'),os=require('os');
function load(){
 const dotenv=require('dotenv');const root=path.resolve(__dirname,'../../..');
 const values=dotenv.parse(fs.readFileSync(path.join(root,'.env.standalone.local')));
 for(const k of new Set([...Object.keys(dotenv.parse(fs.readFileSync(path.join(root,'app/.env.example')))),...Object.keys(dotenv.parse(fs.readFileSync(path.join(root,'.env.standalone.example'))))]))delete process.env[k];
 Object.assign(process.env,values);const e=process.env;
 for(const k of ['VERIFY_ISSUER','VERIFY_JWKS_URI','SUBJECT_CLIENT_ID','SUBJECT_CLIENT_SECRET','AGENT_ID','ACTOR_CLIENT_ID','ACTOR_CLIENT_SECRET','STS_CLIENT_ID','STS_CLIENT_SECRET','CREDENTIAL_CLIENT_ID','CREDENTIAL_CLIENT_SECRET','IAI_ISSUER','IAI_JWKS_URI','IAI_TOKEN_ENDPOINT','IAI_INTROSPECTION_ENDPOINT','IAI_CA_CERT','IAI_SUBJECT_TOKEN_TYPE','IAI_ALLOWED_USERS_JSON','SESSION_SECRET','CREDENTIAL_AUDIENCE'])if(!e[k]||e[k].includes('<'))throw Error('Configure '+k);
 for(const k of ['VERIFY_ISSUER','VERIFY_JWKS_URI','IAI_ISSUER','IAI_JWKS_URI','IAI_TOKEN_ENDPOINT','IAI_INTROSPECTION_ENDPOINT'])if(new URL(e[k]).protocol!=='https:')throw Error('HTTPS required: '+k);
 if(e.IAI_ISSUER===e.VERIFY_ISSUER||e.ACTOR_CLIENT_ID!=='identity-'+e.AGENT_ID||e.STS_CLIENT_ID!=='task-'+e.AGENT_ID||e.CREDENTIAL_CLIENT_ID!=='privileged-'+e.AGENT_ID||e.SESSION_SECRET.length<32)throw Error('Invalid standalone identity configuration');
 if(e.VAULT_ADDR!=='http://127.0.0.1:8200'||e.VAULT_NAMESPACE||e.VAULT_SECRET_API_PATH!=='course-tools/data/premium-enrollment'||e.PREMIUM_API_EXPECTED_KEY!=='course-premium-demo-key-2026'||e.PREMIUM_API_URL!=='http://127.0.0.1:4000/api/premium/enroll'||e.TASK_SCOPE!=='course.enroll'||e.CREDENTIAL_SCOPE!=='vault.read')throw Error('Standalone UC3 is an isolated dummy-key lab only');
 if(!/^[0-9]+$/.test(e.MAX_CREDENTIAL_TTL||'')||Number(e.MAX_CREDENTIAL_TTL)<1||Number(e.MAX_CREDENTIAL_TTL)>3600||String(e.ALLOW_DUMMY_TTL_EXCEPTION||'false').toLowerCase()!=='false')throw Error('Invalid approved credential TTL; use 1–3600 seconds, no bypass');
 const users=JSON.parse(e.IAI_ALLOWED_USERS_JSON);if(!users||Array.isArray(users)||!Object.keys(users).length||Object.values(users).some(x=>typeof x!=='string'||!x))throw Error('Invalid approved users');
 e.WEB_CLIENT_ID=e.SUBJECT_CLIENT_ID;e.WEB_CLIENT_SECRET=e.SUBJECT_CLIENT_SECRET;e.REDIRECT_URI=e.SUBJECT_REDIRECT_URI;e.WEB_SCOPE=e.SUBJECT_SCOPES;e.VERIFY_AGENT_ID=e.AGENT_ID;e.BASE_URL=e.APP_BASE_URL;e.IAI_CA_CERT=e.IAI_CA_CERT.replace(/^~(?=\/)/,os.homedir());
}
module.exports={load};
