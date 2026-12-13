// Optional Microsoft Defender for Cloud plans (subscription scope). Off unless listed in main.bicep defender_plans.
targetScope = 'subscription'

@description('Plan names, e.g. ["Arm","KeyVaults","StorageAccounts","Containers"]. Priced per resource/transaction; see docs/production-architecture.md.')
param plans array = []

resource pricing 'Microsoft.Security/pricings@2024-01-01' = [for p in plans: {
  name: p
  properties: { pricingTier: 'Standard' }
}]
