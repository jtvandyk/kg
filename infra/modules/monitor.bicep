param prefix string
param location string
param tags object

// Log Analytics workspace — backing store for all Container Apps logs and
// the App Insights workspace-based component.
resource law 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-law'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

// Workspace-based Application Insights — trace every agent run here.
// Emit structured JSON log lines from the FastAPI app; KQL queries over
// traces give per-tenant latency, retry rates, and token spend.
resource ai 'Microsoft.Insights/components@2020-02-02' = {
  name: '${prefix}-appinsights'
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: law.id
    // Disable sampling during development so every agent run is traced
    SamplingPercentage: 100
  }
}

output logAnalyticsWorkspaceId string = law.id
output logAnalyticsKey string = listKeys(law.id, '2023-09-01').primarySharedKey
output appInsightsConnectionString string = ai.properties.ConnectionString
output appInsightsInstrumentationKey string = ai.properties.InstrumentationKey
