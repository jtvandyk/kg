/**
 * Azure topology — §5 of the architecture doc.
 *
 * Deployment order (Bicep resolves dependencies automatically):
 *   networking → identity → monitor
 *     → openai (role on identity)
 *     → ai-search (private endpoint on data subnet)
 *     → redis    (private endpoint on data subnet)
 *     → storage  (private endpoint on data subnet)
 *     → container-apps (references all of the above)
 *
 * Deploy:
 *   az deployment sub create \
 *     --location eastus2 \
 *     --template-file infra/main.bicep \
 *     --parameters @infra/main.parameters.json
 */
targetScope = 'subscription'

@description('Short base name used as a prefix for every resource.')
param appName string = 'kg'

@description('Primary Azure region.')
param location string = 'eastus2'

@allowed(['dev', 'staging', 'prod'])
param env string = 'dev'

var prefix = '${appName}-${env}'
var tags = { app: appName, env: env, managedBy: 'bicep' }

// ── Resource group ─────────────────────────────────────────────────────────────
resource rg 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: '${prefix}-rg'
  location: location
  tags: tags
}

// ── Shared infra (no inter-module deps) ────────────────────────────────────────
module networking 'modules/networking.bicep' = {
  name: 'networking'
  scope: rg
  params: { prefix: prefix, location: location, tags: tags }
}

module identity 'modules/identity.bicep' = {
  name: 'identity'
  scope: rg
  params: { prefix: prefix, location: location, tags: tags }
}

module monitor 'modules/monitor.bicep' = {
  name: 'monitor'
  scope: rg
  params: { prefix: prefix, location: location, tags: tags }
}

// ── AI tier ────────────────────────────────────────────────────────────────────
module openai 'modules/openai.bicep' = {
  name: 'openai'
  scope: rg
  params: {
    prefix: prefix
    location: location
    tags: tags
    agentPrincipalId: identity.outputs.agentPrincipalId
  }
}

// ── Data tier (all behind private endpoints) ───────────────────────────────────
module search 'modules/ai-search.bicep' = {
  name: 'ai-search'
  scope: rg
  params: {
    prefix: prefix
    location: location
    tags: tags
    dataSubnetId: networking.outputs.dataSubnetId
    agentPrincipalId: identity.outputs.agentPrincipalId
  }
}

module redis 'modules/redis.bicep' = {
  name: 'redis'
  scope: rg
  params: {
    prefix: prefix
    location: location
    tags: tags
    dataSubnetId: networking.outputs.dataSubnetId
  }
}

module storage 'modules/storage.bicep' = {
  name: 'storage'
  scope: rg
  params: {
    prefix: prefix
    location: location
    tags: tags
    dataSubnetId: networking.outputs.dataSubnetId
    agentPrincipalId: identity.outputs.agentPrincipalId
  }
}

// ── Application tier ───────────────────────────────────────────────────────────
module containerApps 'modules/container-apps.bicep' = {
  name: 'container-apps'
  scope: rg
  params: {
    prefix: prefix
    location: location
    tags: tags
    appsSubnetId: networking.outputs.appsSubnetId
    identityId: identity.outputs.identityId
    identityClientId: identity.outputs.clientId
    openaiEndpoint: openai.outputs.endpoint
    searchEndpoint: search.outputs.endpoint
    redisHostName: redis.outputs.hostName
    logAnalyticsWorkspaceId: monitor.outputs.logAnalyticsWorkspaceId
    logAnalyticsKey: monitor.outputs.logAnalyticsKey
  }
}

// ── Outputs ────────────────────────────────────────────────────────────────────
output agentApiUrl string = containerApps.outputs.agentApiUrl
output appInsightsConnectionString string = monitor.outputs.appInsightsConnectionString
