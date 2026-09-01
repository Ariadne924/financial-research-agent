[CmdletBinding()]
param(
    [ValidateSet("check", "test", "quality", "web", "pipeline")]
    [string]$Command = "check"
)

$ProjectRoot = (Resolve-Path $PSScriptRoot).Path
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python)) {
    Write-Error "未找到 .venv。请先运行：.\scripts\setup.ps1"
    exit 1
}
& $Python -m tools.dev $Command
exit $LASTEXITCODE
