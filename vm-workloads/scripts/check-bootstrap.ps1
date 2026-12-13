# Run from an authorized shell after apply/deploy. A failed Run Command still leaves the ARM deployment "Succeeded",
# so read each required bootstrap run command's instanceView and fail unless it Succeeded with exit code 0.
# Missing run commands, az errors and unparseable output are failures, never skips.
param(
  [Parameter(Mandatory)][string]$Subscription,
  [Parameter(Mandatory)][string]$ResourceGroup,
  [Parameter(Mandatory)][string]$Prefix
)
$ErrorActionPreference = 'Stop'

$acct = az account show --subscription $Subscription -o json 2>$null
if ($LASTEXITCODE -ne 0 -or -not $acct) { throw "Cannot access subscription '$Subscription' with az." }
$subId = ($acct | ConvertFrom-Json).id

$targets = @(@{ Vm = "$Prefix-lysql"; Rc = 'bootstrap-sql' }, @{ Vm = "$Prefix-lyw0"; Rc = 'bootstrap-web' })
$failed = $false
foreach ($t in $targets) {
  $label = "$($t.Vm)/$($t.Rc)"
  $json = az vm run-command show --subscription $subId -g $ResourceGroup --vm-name $t.Vm -n $t.Rc --instance-view -o json 2>&1
  if ($LASTEXITCODE -ne 0 -or -not $json) { Write-Host "FAIL ${label}: az exit $LASTEXITCODE (missing or unreadable): $json"; $failed = $true; continue }
  try { $iv = ($json | ConvertFrom-Json).instanceView } catch { Write-Host "FAIL ${label}: unparseable output"; $failed = $true; continue }
  if (-not $iv) { Write-Host "FAIL ${label}: no instanceView"; $failed = $true; continue }
  $ok = $iv.executionState -eq 'Succeeded' -and $iv.exitCode -eq 0
  Write-Host ("{0} {1}: state={2} exit={3}" -f ($(if ($ok) { 'OK  ' } else { 'FAIL' }), $label, $iv.executionState, $iv.exitCode))
  if (-not $ok) { Write-Host $iv.error; $failed = $true }
}
if ($failed) { throw 'One or more required bootstrap run commands failed or are missing.' }
