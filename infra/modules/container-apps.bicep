param prefix string
param location string
param tags object
param appsSubnetId string
param identityId string
param identityClientId string
param openaiEndpoint string
param searchEndpoint string
param redisHostName string
param logAnalyticsWorkspaceId string
param logAnalyticsKey string

// Managed Container Apps environment — delegates networking to the apps subnet.
resource cae 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${prefix}-cae'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: reference(logAnalyticsWorkspaceId, '2023-09-01').customerId
        sharedKey: logAnalyticsKey
      }
    }
    vnetConfiguration: {
      infrastructureSubnetId: appsSubnetId
      // internal: true would hide the ingress from the public internet.
      // Set to false here; Front Door + WAF sits in front in full topology.
      internal: false
    }
  }
}

// ── agent-api — the FastAPI agent loop ────────────────────────────────────────
resource agentApi 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-agent-api'
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identityId}': {} }
  }
  properties: {
    managedEnvironmentId: cae.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8000
        transport: 'http'
        // Add allowInsecure: false (default) — TLS enforced by Container Apps ingress
      }
      // No secrets block — all sensitive values come from Key Vault references
      // or Managed Identity token exchange (OpenAI, AI Search).
    }
    template: {
      scale: {
        minReplicas: 1          // Keep one warm to avoid cold-start latency
        maxReplicas: 10
        rules: [
          {
            name: 'http-concurrency'
            http: { metadata: { concurrentRequests: '20' } }
          }
        ]
      }
      containers: [
        {
          name: 'agent-api'
          // Replace with your ACR image after first build:
          //   <acr>.azurecr.io/kg-agent-api:latest
          image: 'mcr.microsoft.com/azuredocs/containerapps-helloworld:latest'
          resources: { cpu: json('1.0'), memory: '2Gi' }
          env: [
            { name: 'AZURE_CLIENT_ID',        value: identityClientId }
            { name: 'AZURE_OPENAI_ENDPOINT',  value: openaiEndpoint }
            { name: 'AI_SEARCH_ENDPOINT',     value: searchEndpoint }
            // Redis TLS URL — key injected via Key Vault secret reference at runtime
            { name: 'REDIS_URL',              value: 'rediss://${redisHostName}:6380' }
            { name: 'FRONTIER_DEPLOYMENT',    value: 'gpt-4-1' }
            { name: 'MINI_DEPLOYMENT',        value: 'gpt-4-1-mini' }
            { name: 'EMBEDDING_DEPLOYMENT',   value: 'text-embedding-3-large' }
            { name: 'QUERY_TIMEOUT_MS',       value: '8000' }
            { name: 'QUERY_ROW_LIMIT',        value: '500' }
            { name: 'SUBGRAPH_NODE_LIMIT',    value: '500' }
            // NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD should be Key Vault references
            // Add them as secrets in the configuration block and reference here
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: { path: '/health', port: 8000 }
              initialDelaySeconds: 15
              periodSeconds: 30
              failureThreshold: 3
            }
            {
              type: 'Readiness'
              httpGet: { path: '/health', port: 8000 }
              initialDelaySeconds: 5
              periodSeconds: 10
            }
          ]
        }
      ]
    }
  }
}

// ── worker — async export / embedding refresh jobs ────────────────────────────
// KEDA-scaled on Service Bus; min replicas = 0 so it costs nothing when idle.
// Add a Service Bus namespace + queue and wire KEDA trigger here when needed.

output agentApiUrl string = 'https://${agentApi.properties.configuration.ingress.fqdn}'
output agentApiId string = agentApi.id
