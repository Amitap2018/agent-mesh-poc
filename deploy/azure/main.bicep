// agent-mesh on Azure: Container Apps jobs (nightly run + reconcile every 10 minutes), a user-assigned
// managed identity, Key Vault for every secret, Azure OpenAI for LLM mode, Log Analytics for audit logs.
// Deploy:  az deployment group create -g <rg> -f main.bicep -p sonarUrl=<url> image=<acr>/agent-mesh:1.0.0
// Note: authored for this PoC but NOT compiled or deployed from the PoC workspace (no Azure access there).

@description('Location for all resources')
param location string = resourceGroup().location
@description('Container image of the mesh (from your ACR)')
param image string
@description('SonarQube base URL reachable from the Container Apps environment')
param sonarUrl string
@description('Azure OpenAI model deployment used for LLM mode')
param modelName string = 'gpt-4o'
param modelVersion string = '2024-11-20'
param namePrefix string = 'agentmesh'

var suffix = uniqueString(resourceGroup().id)

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${namePrefix}-id'
  location: location
}

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${namePrefix}-logs-${suffix}'
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 90
  }
}

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: take('${namePrefix}kv${suffix}', 24)
  location: location
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enablePurgeProtection: true
    softDeleteRetentionInDays: 90
    publicNetworkAccess: 'Disabled'
  }
}

// Key Vault Secrets Officer for the mesh identity (it stores project-scoped Sonar tokens it mints)
resource kvRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: vault
  name: guid(vault.id, identity.id, 'kv-secrets-officer')
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7')
  }
}

resource openai 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: '${namePrefix}-aoai-${suffix}'
  location: location
  kind: 'OpenAI'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: '${namePrefix}-aoai-${suffix}'
    publicNetworkAccess: 'Disabled'
    disableLocalAuth: true            // Entra ID (managed identity) only, no API keys
  }
}

resource model 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openai
  name: 'codegen'
  sku: { name: 'Standard', capacity: 50 }
  properties: {
    model: { format: 'OpenAI', name: modelName, version: modelVersion }
  }
}

// Cognitive Services OpenAI User for the mesh identity
resource aoaiRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: openai
  name: guid(openai.id, identity.id, 'openai-user')
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd')
  }
}

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${namePrefix}-env'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

var meshEnv = [
  { name: 'MESH_SONAR_AGENT_READER', secretRef: 'sonar-agent-reader' }
  { name: 'MESH_SONAR_AGENT_ONBOARDING', secretRef: 'sonar-agent-onboarding' }
  { name: 'MESH_SONAR_AGENT_VERIFIER', secretRef: 'sonar-agent-verifier' }
  { name: 'SONAR_URL', value: sonarUrl }
  { name: 'AZURE_OPENAI_ENDPOINT', value: openai.properties.endpoint }
  { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
]
var kvSecrets = [for s in ['sonar-agent-reader', 'sonar-agent-onboarding', 'sonar-agent-verifier']: {
  name: s
  keyVaultUrl: '${vault.properties.vaultUri}secrets/${s}'
  identity: identity.id
}]

resource runJob 'Microsoft.App/jobs@2024-03-01' = {
  name: '${namePrefix}-run'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identity.id}': {} } }
  properties: {
    environmentId: env.id
    configuration: {
      triggerType: 'Schedule'
      scheduleTriggerConfig: { cronExpression: '17 1 * * *', parallelism: 1, replicaCompletionCount: 1 }
      replicaTimeout: 21600
      replicaRetryLimit: 0
      secrets: kvSecrets
    }
    template: {
      containers: [
        {
          name: 'mesh'
          image: image
          args: ['run', '--config', '/config/mesh.yaml', '--base-dir', '/data']
          env: meshEnv
          resources: { cpu: json('2.0'), memory: '4Gi' }
        }
      ]
    }
  }
}

resource reconcileJob 'Microsoft.App/jobs@2024-03-01' = {
  name: '${namePrefix}-reconcile'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identity.id}': {} } }
  properties: {
    environmentId: env.id
    configuration: {
      triggerType: 'Schedule'
      scheduleTriggerConfig: { cronExpression: '*/10 * * * *', parallelism: 1, replicaCompletionCount: 1 }
      replicaTimeout: 1800
      replicaRetryLimit: 0
      secrets: kvSecrets
    }
    template: {
      containers: [
        {
          name: 'mesh'
          image: image
          args: ['reconcile', '--config', '/config/mesh.yaml', '--base-dir', '/data']
          env: meshEnv
          resources: { cpu: json('0.5'), memory: '1Gi' }
        }
      ]
    }
  }
}

output keyVaultName string = vault.name
output openAiEndpoint string = openai.properties.endpoint
output identityClientId string = identity.properties.clientId
