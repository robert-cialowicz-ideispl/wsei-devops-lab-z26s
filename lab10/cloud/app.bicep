param location string = resourceGroup().location
param prefix string
param registryHost string
param environmentId string
param identityId string
param image string
param version string
@allowed(['students', 'ai'])
param side string
@secure()
param token string
resource shop 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-${side}'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identityId}': {} }
  }
  properties: {
    managedEnvironmentId: environmentId
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        allowInsecure: false
        targetPort: 8080
      }
      registries: [{server: registryHost, identity: identityId}]
      secrets: [{name: 'control-token', value: token}]
    }
    template: {
      containers: [{
        name: 'shop'
        image: image
        resources: { cpu: json('0.25'), memory: '0.5Gi' }
        env: [
          {name: 'LAB10_ROLE', value: side}
          {name: 'LAB10_VERSION', value: version}
          {name: 'LAB10_TOKEN', secretRef: 'control-token'}
        ]
        probes: [
          {type: 'Readiness', httpGet: {path: '/health', port: 8080}, periodSeconds: 3}
          {type: 'Liveness', httpGet: {path: '/health', port: 8080}, periodSeconds: 10}
        ]
      }]
      scale: {minReplicas: 1, maxReplicas: 1}
    }
  }
}
output url string = 'https://${shop.properties.configuration.ingress.fqdn}'
