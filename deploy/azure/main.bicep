// Azure deployment sketch for P41: Container Apps (API internal, UI external), PostgreSQL Flexible Server,
// Log Analytics. Azure OpenAI and an OTLP backend are optional and not wired here (fixture mode by default).
// NOT VALIDATED in this build: no Azure CLI or Bicep compiler was available. Run `az bicep build` first.
@description('Prefix for resource names.')
param namePrefix string = 'p41'

param location string = resourceGroup().location

@description('Container image for the API (built from backend/Dockerfile, target runtime).')
param apiImage string

@description('Container image for the UI (built from frontend/Dockerfile, target runtime).')
param uiImage string

@secure()
@description('PostgreSQL administrator password. Store it in Key Vault in a real deployment.')
param postgresAdminPassword string

@secure()
@description('JSON object mapping each X-API-Key to tenant, caller and role. Never commit real values.')
param authKeysJson string

@description('Optional OTLP/HTTP endpoint of a collector, for example https://collector.example.com:4318')
param otlpEndpoint string = ''

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${namePrefix}-logs'
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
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

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2023-12-01-preview' = {
  name: '${namePrefix}-pg'
  location: location
  sku: {
    name: 'Standard_B1ms'
    tier: 'Burstable'
  }
  properties: {
    version: '16'
    administratorLogin: 'p41admin'
    administratorLoginPassword: postgresAdminPassword
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
    network: { publicNetworkAccess: 'Enabled' }
  }
}

resource database 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2023-12-01-preview' = {
  parent: postgres
  name: 'p41'
  properties: {}
}

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${namePrefix}-api'
  location: location
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      ingress: {
        external: false
        targetPort: 8000
        transport: 'http'
      }
      secrets: [
        { name: 'database-url', value: 'postgresql+asyncpg://p41admin:${postgresAdminPassword}@${postgres.properties.fullyQualifiedDomainName}:5432/p41?ssl=require' }
        { name: 'auth-keys', value: authKeysJson }
      ]
    }
    template: {
      containers: [
        {
          name: 'api'
          image: apiImage
          env: [
            { name: 'DATABASE_URL', secretRef: 'database-url' }
            { name: 'AUTH_KEYS', secretRef: 'auth-keys' }
            { name: 'MODEL_PROVIDER', value: 'fixture' }
            { name: 'OTEL_EXPORTER_OTLP_ENDPOINT', value: otlpEndpoint }
          ]
          resources: { cpu: json('0.5'), memory: '1Gi' }
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 2 }
    }
  }
}

resource ui 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${namePrefix}-ui'
  location: location
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8080
        transport: 'http'
      }
    }
    template: {
      containers: [
        {
          name: 'ui'
          image: uiImage
          env: [
            { name: 'BACKEND_UPSTREAM', value: 'https://${api.properties.configuration.ingress.fqdn}' }
          ]
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

output uiUrl string = 'https://${ui.properties.configuration.ingress.fqdn}'
