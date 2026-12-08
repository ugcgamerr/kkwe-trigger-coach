[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$ErrorActionPreference = 'Stop'
$editors = @(Get-Process -Name WorldEditKKWE,KKWE -ErrorAction SilentlyContinue)
if (!$editors) { Write-Output '[]'; exit 0 }
$ports = @(Get-NetTCPConnection -State Listen | Where-Object { $_.OwningProcess -in $editors.Id })
$items = foreach ($port in $ports) {
    if ($port.LocalAddress -in '127.0.0.1','0.0.0.0','::1','::') {
        $addr = if ($port.LocalAddress.Contains(':')) { '[::1]' } else { '127.0.0.1' }
        [pscustomobject]@{ pid=$port.OwningProcess; url=('http://'+$addr+':'+$port.LocalPort+'/mcp') }
    }
}
ConvertTo-Json -InputObject @($items | Where-Object { $_ }) -Compress
