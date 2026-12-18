// Append this isolated IIFE to the existing provider pre-mapping rule, after review.
(function(){
 function getClaims(v){if(Array.isArray(v)&&v.length===1)v=v[0];if(typeof v==='string'){try{v=JSON.parse(v);}catch(e){return null;}}return v&&typeof v==='object'&&!Array.isArray(v)?v:null;}
 var cid=String(oauth_client.getClientId());
 if(cid!==uc3Expected.taskClient&&cid!==uc3Expected.credentialClient)return;
 var ctx=stsuu.getContextAttributes(),s=getClaims(ctx.getAttributeValueByName('subject_token')),a=getClaims(ctx.getAttributeValueByName('actor_token'));
 if(!s||!a||!Object.prototype.hasOwnProperty.call(uc3Expected.users,s.sub)||a.iss!==uc3Expected.iaiIssuer||a.sub!==uc3Expected.agent||a.client_id!==uc3Expected.actorClient)return;
 if(cid===uc3Expected.taskClient&&s.iss===uc3Expected.humanIssuer&&s.may_act&&s.may_act.sub===uc3Expected.agent){tokenData['may_act']={sub:a.sub};}
 if(cid===uc3Expected.credentialClient&&s.iss===uc3Expected.iaiIssuer&&s.client_id===uc3Expected.taskClient&&s.act&&s.act.sub===uc3Expected.agent&&s.may_act&&s.may_act.sub===uc3Expected.agent){tokenData['sub']=a.sub;tokenData['act']={sub:a.sub};}
})();
