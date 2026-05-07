param prefix string
param location string
param tags object
param dataSubnetId string
param agentPrincipalId string

// ADLS Gen2 (HNS enabled) for raw docs, embedding cache, subgraph snapshots.
// ZRS replication for region-level resilience without geo-redundancy cost.
var storName = replace(take('${prefix}stor', 24), '-', '')

resource stor 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storName
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: 'Standard_ZRS' }
  properties: {
    isHnsEnabled: true             // ADLS Gen2 hierarchical namespace
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    publicNetworkAccess: 'Disabled'
    // Lifecycle management: set via separate policy resource or portal
    // Cool after 30d, Archive after 180d (§5.3 of arch doc)
  }
}

resource pe 'Microsoft.Network/privateEndpoints@2024-01-01' = {
  name: '${prefix}-stor-pe'
  location: location
  tags: tags
  properties: {
    subnet: { id: dataSubnetId }
    privateLinkServiceConnections: [
      {
        name: 'blob'
        properties: {
          privateLinkServiceId: stor.id
          groupIds: ['blob']
        }
      }
    ]
  }
}

// Storage Blob Data Contributor — allows read/write/delete on blob containers
var blobContribRoleId = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
resource roleAssign 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(stor.id, agentPrincipalId, blobContribRoleId)
  scope: stor
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', blobContribRoleId)
    principalId: agentPrincipalId
    principalType: 'ServicePrincipal'
  }
}

output storageId string = stor.id
output blobEndpoint string = stor.properties.primaryEndpoints.blob
output storName string = stor.name
