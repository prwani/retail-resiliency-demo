// DR drill client simulator runner: one public ACI that runs the MCR Playwright image.
// Resource-group scope. No ACR and no storage account: the ACR is private-only (a public ACI cannot pull from it)
// and the subscription policy disables storage shared-key auth (ACI Azure Files mounts need a key).
// The simulator code (a small tar.gz, stdlib only) is delivered as an ACI secret volume; the playwright Python
// package is pip-installed at start from the approved PyPI feed (the MCR image ships browsers but not the pip package).
// The run ledger lives on an emptyDir under /data (survives container restarts in the group, lost if the group is deleted).
// The runner only calls the public storefront URL; it needs no workload data-plane access.
targetScope = 'resourceGroup'

@description('Prefix for the container group (<name>-sim).')
param name string

@description('Runner region; use a region other than the one being failed over for the failover drill.')
param location string = 'swedencentral'

param mcr_image string = 'mcr.microsoft.com/playwright/python:v1.58.0-noble'

@description('Base64 of a tar.gz holding the simulator/ package (see simulator/README.md).')
param code_archive_b64 string

@description('Non-secret test-user sign-in names, in order.')
param test_user_names array = []
@description('Passwords keyed by 1-based index, e.g. {"1":"..."}; supplied at deploy time from Key Vault, never stored in git.')
@secure()
param test_user_passwords object = {}

@description('Storefront base URL.')
param base_url string
param run_id string
@allowed(['baseline', 'during-drill', 'post-failback'])
param phase string = 'baseline'
param users int = 5
param duration_seconds int = 86400
param think_seconds int = 20
param ramp_seconds int = 120
@allowed(['chromium', 'firefox'])
param browser string = 'firefox'

@description('Optional workspace-based App Insights connection string; supply via the deployment command, never a file in git.')
@secure()
param appinsights_connection_string string = ''

var baseEnv = [
  { name: 'SIM_BASE_URL', value: base_url }
  { name: 'SIM_RUN_ID', value: run_id }
  { name: 'SIM_PHASE', value: phase }
  { name: 'SIM_USERS', value: string(users) }
  { name: 'SIM_DURATION', value: string(duration_seconds) }
  { name: 'SIM_THINK', value: string(think_seconds) }
  { name: 'SIM_RAMP', value: string(ramp_seconds) }
  { name: 'SIM_BROWSER', value: browser }
  { name: 'SIM_OUT', value: '/data/runs' }
]
var nameEnv = [for (n, i) in test_user_names: {
  name: 'SIM_USER_${i + 1}_NAME'
  value: n
}]
var passwordEnv = [for (n, i) in test_user_names: {
  name: 'SIM_USER_${i + 1}_PASSWORD'
  secureValue: test_user_passwords['${i + 1}']
}]
var insightsEnv = empty(appinsights_connection_string) ? [] : [
  { name: 'SIM_APPINSIGHTS', value: 'true' }
  { name: 'SIM_APPINSIGHTS_CONNECTION_STRING', secureValue: appinsights_connection_string }
]

resource group 'Microsoft.ContainerInstance/containerGroups@2023-05-01' = {
  name: '${name}-sim'
  location: location
  properties: {
    osType: 'Linux'
    // OnFailure restarts resume the same run; a finished run exits 0 and is not restarted.
    restartPolicy: 'OnFailure'
    containers: [{
      name: 'simulator'
      properties: {
        image: mcr_image
        command: ['/bin/sh', '-c', 'pip install -q --no-cache-dir --index-url https://packagefeedproxy.microsoft.io/pypi/simple playwright==1.58.0 && mkdir -p /app /data/runs && tar xzf /code/code.tgz -C /app && cd /app && exec python -m simulator.container']
        // about 1 vCPU and 1.5 GB per concurrent browser
        resources: { requests: { cpu: max(2, users), memoryInGB: max(4, users * 3 / 2 + 1) } }
        environmentVariables: concat(baseEnv, nameEnv, passwordEnv, insightsEnv)
        volumeMounts: [
          { name: 'data', mountPath: '/data' }
          { name: 'code', mountPath: '/code', readOnly: true }
        ]
      }
    }]
    volumes: [
      { name: 'data', emptyDir: {} }
      { name: 'code', secret: { 'code.tgz': code_archive_b64 } }
    ]
  }
}

output container_group string = group.name
