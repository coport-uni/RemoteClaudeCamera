<#
.SYNOPSIS
    Allow inbound TCP to the wincam port from one client IP only.

.DESCRIPTION
    Spec section 5 and stage 6: the inbound rule is limited to the Private
    network profile and to the IP address of the Claude Code machine.
    Running the script again updates the same rule instead of adding a
    second one. It also lists other inbound allow rules that could open the
    port wider, such as the rules Windows adds when someone clicks "Allow"
    for python.exe; it reports them and changes nothing.

    Run from an elevated (administrator) PowerShell.

.PARAMETER RemoteAddress
    IP address of the Claude Code machine.

.PARAMETER Port
    TCP port of the wincam server. Default 8579.

.PARAMETER MakeNetworkPrivate
    Also set the current network profile to Private. Without it the
    script only warns when the network is Public, because a Private-only
    rule does not apply on a Public network.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File utils\scripts\firewall.ps1 `
        -RemoteAddress 192.168.1.16 -MakeNetworkPrivate
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$RemoteAddress,
    [int]$Port = 8579,
    [switch]$MakeNetworkPrivate
)

$ErrorActionPreference = 'Stop'
$ruleName = "wincam $Port"

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]$identity
$adminRole = [Security.Principal.WindowsBuiltInRole]::Administrator
if (-not $principal.IsInRole($adminRole)) {
    Write-Error 'Run this script from an administrator PowerShell.'
}

# Reject anything that is not a single IPv4 or IPv6 address, so a typo
# such as "Any" cannot open the port to everyone.
$parsedAddress = $null
if (-not [System.Net.IPAddress]::TryParse($RemoteAddress,
        [ref]$parsedAddress)) {
    Write-Error "Not a single IP address: $RemoteAddress"
}

foreach ($connection in Get-NetConnectionProfile) {
    if ($connection.NetworkCategory -eq 'Private') {
        continue
    }
    if ($MakeNetworkPrivate) {
        Set-NetConnectionProfile -InterfaceIndex $connection.InterfaceIndex `
            -NetworkCategory Private
        Write-Output ("Network '{0}' set to Private" -f $connection.Name)
    } else {
        $message = ("Network '{0}' is {1}; the rule only applies on " +
            'Private networks. Rerun with -MakeNetworkPrivate.')
        Write-Warning ($message -f $connection.Name,
            $connection.NetworkCategory)
    }
}

$existing = Get-NetFirewallRule -DisplayName $ruleName `
    -ErrorAction SilentlyContinue
if ($existing) {
    Set-NetFirewallRule -DisplayName $ruleName -Direction Inbound `
        -Action Allow -Profile Private -Enabled True
    $existing | Get-NetFirewallPortFilter |
        Set-NetFirewallPortFilter -Protocol TCP -LocalPort $Port
    $existing | Get-NetFirewallAddressFilter |
        Set-NetFirewallAddressFilter -RemoteAddress $RemoteAddress
    Write-Output "Updated rule '$ruleName'"
} else {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound `
        -Action Allow -Protocol TCP -LocalPort $Port -Profile Private `
        -RemoteAddress $RemoteAddress `
        -Description 'wincam webcam server (RemoteClaudeCamera)' |
        Out-Null
    Write-Output "Added rule '$ruleName'"
}

$rule = Get-NetFirewallRule -DisplayName $ruleName
$portFilter = $rule | Get-NetFirewallPortFilter
$addressFilter = $rule | Get-NetFirewallAddressFilter
Write-Output ("  profile={0} protocol={1} port={2} remote={3}" -f
    $rule.Profile, $portFilter.Protocol, $portFilter.LocalPort,
    ($addressFilter.RemoteAddress -join ','))

# Other enabled inbound allow rules for Python or for this port would let
# more addresses in than the rule above. List them for the user to review.
$wider = Get-NetFirewallRule -Direction Inbound -Action Allow -Enabled True |
    Where-Object { $_.DisplayName -ne $ruleName } |
    Where-Object {
        $program = ($_ | Get-NetFirewallApplicationFilter).Program
        $ports = ($_ | Get-NetFirewallPortFilter).LocalPort
        ($program -match 'python|uv\.exe') -or ($ports -contains "$Port")
    }
if ($wider) {
    Write-Warning 'Other inbound allow rules may also reach the server:'
    foreach ($other in $wider) {
        $program = ($other | Get-NetFirewallApplicationFilter).Program
        Write-Output ("  '{0}' profile={1} program={2}" -f
            $other.DisplayName, $other.Profile, $program)
    }
    Write-Output '  Review them in wf.msc; this script leaves them as is.'
} else {
    Write-Output 'No other inbound allow rule for Python or this port.'
}
