param([int]$Seconds = 600, [string]$Out = "probe.csv")
# Steady-state probe: Front Door storefront liveness every 5 s. Anonymous / returns 401 by design (EasyAuth).
$fd = 'https://retailbcp01-edge-fwdkfqfegug2avff.b01.azurefd.net'
$end = (Get-Date).AddSeconds($Seconds)
'utc,healthz_code,healthz_s,root_code,root_s' | Set-Content $Out
while ((Get-Date) -lt $end) {
    $h = (curl.exe -s -o NUL -m 10 -w '%{http_code},%{time_total}' "$fd/healthz")
    $r = (curl.exe -s -o NUL -m 10 -w '%{http_code},%{time_total}' "$fd/")
    '{0},{1},{2}' -f (Get-Date).ToUniversalTime().ToString('HH:mm:ss'), $h, $r | Add-Content $Out
    Start-Sleep 5
}
