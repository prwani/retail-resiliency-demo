targetScope = 'subscription'

@maxValue(0)
@description('Number of violated approval gates; must be 0 or validation fails. See failedGates in the deployment parameters for which ones.')
param failedGateCount int

@description('Violated gate names/messages (diagnostic only).')
param failedGates string = ''


