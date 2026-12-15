importClass(logger);
var outputData = {ssfEvents: []};
var input = JSON.parse(eventStr);
var CREATE = "urn:ietf:params:scim:event:prov:create:full";
var PATCH = "urn:ietf:params:scim:event:prov:patch:full";
var EVENT = "https://example.invalid/events/iai-agent-lifecycle";
var uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
(Array.isArray(input) ? input : [input]).forEach(function(r) {
    var d = r.data || {};
    if (r.type !== "audit" || r.event_type !== "management" || d.resource !== "ai_agent" || d.result !== "success") return;
    if (["created", "modified", "deleted"].indexOf(d.action) < 0) return;
    if (d.action === "modified" && (!Array.isArray(d.modified) || !d.modified.some(function(c) {
        return c && c.status && typeof c.status.new === "string" && c.status.old !== c.status.new;
    }))) return;
    if (!uuid.test(d.id || "") || !uuid.test(r.id || "") || typeof r.time !== "string" || !r.time) throw "Invalid agent audit identifiers";
    var set = {sub_id:{format:"opaque",id:d.id,uri:"/Agents/"+d.id},txn:r.id,events:{}};
    if (d.action === "created") {
        var resource = {id:d.id,schemas:["urn:ietf:params:scim:schemas:core:ibm:2.0:Agent"]};
        // Audit record is a projection; receiver worker fetches authoritative current state.
        ["status","displayName","description","owners","externalIds","tags"].forEach(function(k) {
            if (Object.prototype.hasOwnProperty.call(d,k)) resource[k]=d[k];
        });
        set.events[CREATE] = {data:resource,audit_time:r.time};
    } else if (d.action === "modified") {
        var operations = d.modified.filter(function(c) { return c && c.status && typeof c.status.new === "string" && c.status.old !== c.status.new; }).map(function(c) { return {op:"replace",path:"status",value:c.status.new}; });
        set.events[PATCH] = {data:{schemas:["urn:ietf:params:scim:api:messages:2.0:PatchOp"],Operations:operations},audit_time:r.time};
    } else {
        set.events[EVENT] = {agent_id:d.id,audit_id:r.id,action:d.action,event_time:r.time};
    }
    outputData.ssfEvents.push(set);
    logger.info("IAI mapped agent="+d.id+" action="+d.action+" audit="+r.id);
});
