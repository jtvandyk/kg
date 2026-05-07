param prefix string
param location string
param tags object
param dataSubnetId string

// Basic C1 — sufficient for query-result caching and session state.
// Upgrade to Standard for zone-redundant HA in production.
resource cache 'Microsoft.Cache/redis@2024-03-01' = {
  name: '${prefix}-redis'
  location: location
  tags: tags
  properties: {
    sku: { name: 'Basic', family: 'C', capacity: 1 }
    enableNonSslPort: false
    minimumTlsVersion: '1.2'
    redisConfiguration: {
      // LRU eviction: when memory is full, drop the least-recently-used key.
      // Appropriate for a results cache where any key can be recomputed.
      'maxmemory-policy': 'allkeys-lru'
    }
  }
}

resource pe 'Microsoft.Network/privateEndpoints@2024-01-01' = {
  name: '${prefix}-redis-pe'
  location: location
  tags: tags
  properties: {
    subnet: { id: dataSubnetId }
    privateLinkServiceConnections: [
      {
        name: 'redis'
        properties: {
          privateLinkServiceId: cache.id
          groupIds: ['redisCache']
        }
      }
    ]
  }
}

// Redis does not have RBAC data-plane roles; the connection string (from Key Vault)
// carries the auth key.  Access key retrieval: listKeys(cache.id, '2024-03-01').primaryKey
output hostName string = cache.properties.hostName
// Construct the rediss:// URL consumed by the agent container
output url string = 'rediss://${cache.name}.redis.cache.windows.net:6380'
