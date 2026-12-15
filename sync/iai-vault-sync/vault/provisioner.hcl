# Lab writer: paths necessary for reconciliation. Identity APIs cannot be scoped by name alone.
path "identity/entity" { capabilities = ["create", "update"] }
path "identity/entity/name/iai-agent-*" { capabilities = ["read"] }
path "identity/entity/id/*" { capabilities = ["read", "update", "delete"] }
path "identity/entity-alias" { capabilities = ["create", "update"] }
path "identity/entity-alias/id/*" { capabilities = ["read", "delete"] }
path "identity/lookup/entity" { capabilities = ["update"] }
path "agent-registry/register" { capabilities = ["create", "update"] }
path "agent-registry/registration/entity-id/*" { capabilities = ["read"] }
path "agent-registry/registration/id/*" { capabilities = ["read", "update", "delete"] }
path "sys/config/oauth-resource-server/iai" { capabilities = ["read"] }
