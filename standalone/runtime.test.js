const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const e={IAI_CA_CERT:'dummy',IAI_ALLOWED_USERS_JSON:'{"human":"scott"}',IAI_ISSUER:'https://iai/oauth2',AGENT_ID:'agent',MAX_CREDENTIAL_TTL:'3600'};
const box={module:{exports:{}},process:{env:e},require(n){if(n==='fs')return {readFileSync:()=>''};if(n==='https')return {Agent:class{}};if(n==='axios'||n==='crypto')return {};throw Error(n);},Buffer,URLSearchParams,Date,console};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../app/src/standalone/verify.js'),'utf8')+'\nmodule.exports.checkStage=checkStage;',box);
const check=box.module.exports.checkStage,iat=Math.floor(Date.now()/1000),rar=[{type:'vault:path_access',path:'course-tools/data/premium-enrollment',capabilities:['read']}];
const base={iss:e.IAI_ISSUER,sub:'agent',act:{sub:'agent',act:{sub:'agent'}},client_id:'privileged-agent',aud:['vault-course-tools','privileged-agent'],scope:'vault.read',authorization_details:rar,iat,exp:iat+3600};
const run=c=>check(c,'agent','privileged-agent','vault-course-tools','vault.read',rar,'credential');
assert.doesNotThrow(()=>run(base));assert.throws(()=>run({...base,exp:iat+3601}),/TTL/);e.MAX_CREDENTIAL_TTL='300';assert.throws(()=>run(base),/TTL/);assert.doesNotThrow(()=>run({...base,exp:iat+300}));e.MAX_CREDENTIAL_TTL='3600';
assert.throws(()=>run({...base,aud:['wrong']}),/claim/);assert.throws(()=>run({...base,scope:'vault.read other'}),/claim/);assert.throws(()=>run({...base,sub:'human'}),/claim/);assert.throws(()=>run({...base,authorization_details:[{...rar[0],capabilities:['write']}]}),/RAR/);assert.throws(()=>run({...base,iat:undefined}),/TTL/);console.log('PASS: 9 standalone credential-claim and TTL checks (simulated)');
