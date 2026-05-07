param prefix string
param location string
param tags object
param agentPrincipalId string

// Azure OpenAI account — same region as Container Apps to minimise latency.
// Two chat deployments (frontier + mini) and one embedding deployment.
// Serial dependsOn prevents quota conflicts during deployment.
resource account 'Microsoft.CognitiveServices/accounts@2024-04-01-preview' = {
  name: '${prefix}-oai'
  location: location
  tags: tags
  kind: 'OpenAI'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: '${prefix}-oai'
    // For production: set to 'Disabled' and add a private endpoint
    publicNetworkAccess: 'Enabled'
  }
}

// Frontier model: GPT-4.1 for Cypher generation
resource frontier 'Microsoft.CognitiveServices/accounts/deployments@2024-04-01-preview' = {
  parent: account
  name: 'gpt-4-1'
  sku: { name: 'GlobalStandard', capacity: 50 }
  properties: {
    model: { format: 'OpenAI', name: 'gpt-4.1', version: '2025-04-14' }
    raiPolicyName: 'Microsoft.Default'
  }
}

// Mini model: GPT-4.1-mini for entity extraction, intent, synthesis
resource mini 'Microsoft.CognitiveServices/accounts/deployments@2024-04-01-preview' = {
  parent: account
  name: 'gpt-4-1-mini'
  sku: { name: 'GlobalStandard', capacity: 100 }
  properties: {
    model: { format: 'OpenAI', name: 'gpt-4o-mini', version: '2024-07-18' }
    raiPolicyName: 'Microsoft.Default'
  }
  dependsOn: [frontier]
}

// Embedding model for schema and entity index
resource embedding 'Microsoft.CognitiveServices/accounts/deployments@2024-04-01-preview' = {
  parent: account
  name: 'text-embedding-3-large'
  sku: { name: 'Standard', capacity: 30 }
  properties: {
    model: { format: 'OpenAI', name: 'text-embedding-3-large', version: '1' }
    raiPolicyName: 'Microsoft.Default'
  }
  dependsOn: [mini]
}

// Grant the agent managed identity "Cognitive Services User" on this account.
// This covers both chat completions and embeddings endpoints.
var cogSvcUserRoleId = 'a97b65f3-24c7-4dfa-a485-87c0aef9cce4'
resource roleAssign 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(account.id, agentPrincipalId, cogSvcUserRoleId)
  scope: account
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cogSvcUserRoleId)
    principalId: agentPrincipalId
    principalType: 'ServicePrincipal'
  }
}

output endpoint string = account.properties.endpoint
output accountName string = account.name
