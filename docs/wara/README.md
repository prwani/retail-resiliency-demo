# WARA (Well-Architected Reliability Assessment) material

Tool: https://github.com/Azure/Well-Architected-Reliability-Assessment (not vendored here).

This folder holds only our analysis (`summary.md`) and a **sanitized** collector config template. Tool output (collector JSON, analyzer XLSX, run logs) and the real collector config contain subscription/tenant IDs, so they are kept **local-only and git-ignored**.

## Run it locally

1. Copy `wara-collector-config.example.txt` to `docs/wara/wara-collector-config.txt` (git-ignored) and replace `<TENANT_ID>`, `<WORKLOAD_SUBSCRIPTION_ID>`, `<HUB_SUBSCRIPTION_ID>` with your real IDs.
2. Sign in with device code, then run the collector from a folder outside the repo:

```powershell
Connect-AzAccount -UseDeviceAuthentication -TenantId <TENANT_ID>
New-Item -ItemType Directory -Force C:\wara\out | Out-Null
Set-Location C:\wara\out
Start-WARACollector -ConfigFile "<path to repo>\docs\wara\wara-collector-config.txt"
```

Module 1.0.6 has no output-path parameter (output lands in the current directory) and has previously ignored the resource-group filter, so filter the results afterwards. Keep outputs outside the repo; publish only sanitized findings.
