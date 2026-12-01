# Read-only network report. The previous version changed the first active
# adapter to a hard-coded address and could disrupt the HSE laptop.
Write-Host "Roztash HSE network check (read-only)" -ForegroundColor Cyan
Write-Host "No IP, route, DNS, firewall, or DHCP settings will be changed."

$adapters = Get-NetIPConfiguration | Where-Object {
    $_.NetAdapter.Status -eq "Up" -and
    $_.NetAdapter.InterfaceDescription -match '(?i)Ethernet|802\.3|GbE|Gigabit|W5500'
}

if (-not $adapters) {
    Write-Host "No active Ethernet adapter was found." -ForegroundColor Yellow
} else {
    foreach ($adapter in $adapters) {
        $addresses = @($adapter.IPv4Address | ForEach-Object {
            "{0}/{1}" -f $_.IPAddress, $_.PrefixLength
        })
        $gateways = @($adapter.IPv4DefaultGateway | ForEach-Object { $_.NextHop })
        Write-Host ("`n" + $adapter.InterfaceAlias + " - " +
                    $adapter.NetAdapter.InterfaceDescription)
        Write-Host ("IPv4: " + ($addresses -join ", "))
        Write-Host ("Gateway: " + ($gateways -join ", "))
    }
}

foreach ($port in @(1884, 8726)) {
    $test = Test-NetConnection -ComputerName 127.0.0.1 -Port $port `
        -InformationLevel Quiet -WarningAction SilentlyContinue
    $state = if ($test) { "open" } else { "closed" }
    Write-Host ("Local TCP port " + $port + ": " + $state)
}

Write-Host "`nA plain switch does not provide DHCP. Connect the gateway LAN to an existing DHCP-enabled network."