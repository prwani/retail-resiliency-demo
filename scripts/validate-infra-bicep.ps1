#requires -Version 7
<#
.SYNOPSIS
Offline validation for the Bicep deployment package (infra-bicep). No Azure calls, no deployment.
Compiles/lints the templates and the example parameter files for both network modes.
#>
[CmdletBinding()]
param([string]$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path)

$ErrorActionPreference = 'Stop'
$bicepDir = Join-Path $Root 'infra-bicep'
$out = Join-Path ([IO.Path]::GetTempPath()) "retail-bicep-validate-$([guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory -Path $out | Out-Null
try {
    $files = @('main.bicep') + (Get-ChildItem (Join-Path $bicepDir 'modules'), (Join-Path $bicepDir 'lib') -Filter *.bicep | ForEach-Object { $_.FullName })
    foreach ($f in $files) {
        $path = if ([IO.Path]::IsPathRooted($f)) { $f } else { Join-Path $bicepDir $f }
        $log = & az bicep build --file $path --outfile (Join-Path $out ([IO.Path]::GetFileNameWithoutExtension($path) + '.json')) 2>&1
        if ($LASTEXITCODE -ne 0) { $log | Write-Error; throw "Bicep build failed: $path" }
        $log | Where-Object { $_ -match 'Warning (BCP|use-|secure-|outputs-)' -and $_ -notmatch 'BCP330' } | ForEach-Object { Write-Warning $_ }
    }
    foreach ($m in 'public', 'private') {
        $param = Join-Path $bicepDir "$m.example.bicepparam"
        $log = & az bicep build-params --file $param --outfile (Join-Path $out "$m.parameters.json") 2>&1
        if ($LASTEXITCODE -ne 0) { $log | Write-Error; throw "Parameter build failed: $param" }
    }
    Write-Host 'Bicep validation passed (build + lint + example parameters).'
}
finally { Remove-Item $out -Recurse -Force -ErrorAction SilentlyContinue }

