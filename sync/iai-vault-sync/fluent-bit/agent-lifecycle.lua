function filter_agent_lifecycle(tag, timestamp, record)
    local d = record["data"]
    if record["type"] ~= "audit" or record["event_type"] ~= "management" or type(d) ~= "table" then return -1, timestamp, record end
    if d["resource"] ~= "ai_agent" or d["result"] ~= "success" or type(d["id"]) ~= "string" or type(record["id"]) ~= "string" then return -1, timestamp, record end
    if d["action"] == "created" or d["action"] == "deleted" then return 0, timestamp, record end
    if d["action"] == "modified" and type(d["modified"]) == "table" then
        for _, change in ipairs(d["modified"]) do
            if type(change) == "table" and type(change["status"]) == "table" and type(change["status"]["new"]) == "string" and change["status"]["new"] ~= change["status"]["old"] then return 0, timestamp, record end
        end
    end
    return -1, timestamp, record
end
