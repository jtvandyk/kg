param prefix string
param location string
param tags object
param dataSubnetId string
param agentPrincipalId string

// Standard SKU is the minimum that supports private endpoints and semantic ranking.
resource search 'Microsoft.Search/searchServices@2024-03-01-preview' = {
  name: '${prefix}-search'
  location: location
  tags: tags
  sku: { name: 'standard' }
  properties: {
    replicaCount: 1
    partitionCount: 1
    hostingMode: 'default'
    publicNetworkAccess: 'disabled'
    // Semantic ranking improves entity disambiguation reranking quality
    semanticSearch: 'standard'
  }
}

resource pe 'Microsoft.Network/privateEndpoints@2024-01-01' = {
  name: '${prefix}-search-pe'
  location: location
  tags: tags
  properties: {
    subnet: { id: dataSubnetId }
    privateLinkServiceConnections: [
      {
        name: 'search'
        properties: {
          privateLinkServiceId: search.id
          groupIds: ['searchService']
        }
      }
    ]
  }
}

// Grant "Search Index Data Contributor" — needed to read/write index documents.
// The agent only reads; use "Search Index Data Reader" (1407120a-...) for least-privilege.
var searchContribRoleId = '8ebe5a00-799e-43f5-93ac-243d3dce84a7'
resource roleAssign 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, agentPrincipalId, searchContribRoleId)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchContribRoleId)
    principalId: agentPrincipalId
    principalType: 'ServicePrincipal'
  }
}

output endpoint string = 'https://${search.name}.search.windows.net'
output searchName string = search.name
