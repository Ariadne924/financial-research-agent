[CmdletBinding()]
param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 8506
)

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $isAdmin) {
    Write-Error "请右键 PowerShell 选择‘以管理员身份运行’，再执行此脚本。"
    exit 1
}

$ruleName = "ResearchAgent-Streamlit-$Port"
$existing = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
if ($existing) {
    Set-NetFirewallRule `
        -DisplayName $ruleName `
        -Enabled True `
        -Direction Inbound `
        -Action Allow `
        -Profile Any
    Set-NetFirewallAddressFilter `
        -AssociatedNetFirewallRule $existing `
        -RemoteAddress LocalSubnet
    Set-NetFirewallPortFilter `
        -AssociatedNetFirewallRule $existing `
        -Protocol TCP `
        -LocalPort $Port
} else {
    New-NetFirewallRule `
        -DisplayName $ruleName `
        -Description "仅允许同一局域网访问金融投研智能体 Streamlit 前端。" `
        -Enabled True `
        -Direction Inbound `
        -Action Allow `
        -Profile Any `
        -Protocol TCP `
        -LocalPort $Port `
        -RemoteAddress LocalSubnet | Out-Null
}

Write-Host "[完成] 已允许本地子网访问 TCP $Port。"
Write-Host "关闭共享时可执行："
Write-Host "  Disable-NetFirewallRule -DisplayName '$ruleName'"
