param prefix string
param location string
param tags object

// Single user-assigned managed identity for the agent API container.
// Role assignments are made in the resource-specific modules so each module
// owns its own permissions (easier to audit and remove).
resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-agent-id'
  location: location
  tags: tags
}

output identityId string = identity.id
output agentPrincipalId string = identity.properties.principalId
output clientId string = identity.properties.clientId
