// Grants the web identity access to an existing, approved Foundry project (may live in another resource group).
param projectResourceId string
param principalId string

var segments = split(projectResourceId, '/')

resource account 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = {
  name: segments[8]
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' existing = {
  parent: account
  name: segments[10]
}

// Azure AI User
resource aiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(project.id, principalId, '53ca6127-db72-4b80-b1b0-d745d6d5456d')
  scope: project
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '53ca6127-db72-4b80-b1b0-d745d6d5456d')
    principalId: principalId
    principalType: 'ServicePrincipal'
  }
}
