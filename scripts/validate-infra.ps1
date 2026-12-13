[CmdletBinding()]
param(
    [switch]$Initialize,
    [switch]$RequireSecurityScan
)

$ErrorActionPreference = 'Stop'
$infra = Join-Path (Split-Path $PSScriptRoot -Parent) 'infra'
if (-not (Get-Command terraform -ErrorAction SilentlyContinue)) {
    throw 'Terraform >= 1.11 is required. No cloud login or installation will be attempted.'
}

function Invoke-Terraform([string[]]$Arguments) {
    & terraform "-chdir=$infra" @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Terraform failed: $($Arguments -join ' ')" }
}

if ($Initialize) {
    Invoke-Terraform -Arguments @('init', '-backend=false', '-input=false', '-no-color')
}
Invoke-Terraform -Arguments @('fmt', '-check', '-recursive')
Invoke-Terraform -Arguments @('validate', '-no-color')
# Every test run uses command=plan and a mocked Azure provider; random is ephemeral/local only.
Invoke-Terraform -Arguments @('test', '-no-color')

$scanner = Get-Command checkov -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
$localPython = Join-Path $infra '.checkov\Scripts\python.exe'
$localScanner = Join-Path $infra '.checkov\Scripts\checkov'
if (-not $scanner -and (Test-Path -LiteralPath $localPython) -and (Test-Path -LiteralPath $localScanner)) {
    & $localPython $localScanner -d $infra --framework terraform --skip-download --compact --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Checkov findings require review; deployment remains blocked.' }
} elseif ($scanner) {
    & $scanner -d $infra --framework terraform --skip-download --compact --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Checkov findings require review; deployment remains blocked.' }
} elseif ($RequireSecurityScan) {
    throw 'Checkov is unavailable. The security gate has NOT passed.'
} else {
    Write-Warning 'Checkov unavailable: schema/mocked-plan checks are NOT a security-scan pass.'
}
Write-Output 'Local-only validation complete. No Azure credentials, state backend, live plan or deployment were accessed.'
