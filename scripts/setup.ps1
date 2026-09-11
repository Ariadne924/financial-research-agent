[CmdletBinding()]
param([switch]$RuntimeOnly, [switch]$UpgradeLocks)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

function Find-SupportedPython {
    foreach ($Command in @("py", "python")) {
        if (Get-Command $Command -ErrorAction SilentlyContinue) {
            if ($Command -eq "py") {
                foreach ($Version in @("-3.12", "-3.11")) {
                    & py $Version -c "import sys; raise SystemExit(0 if (3,11) <= sys.version_info[:2] < (3,13) else 1)" 2>$null
                    if ($LASTEXITCODE -eq 0) { return @("py", $Version) }
                }
            } else {
                & python -c "import sys; raise SystemExit(0 if (3,11) <= sys.version_info[:2] < (3,13) else 1)"
                if ($LASTEXITCODE -eq 0) { return @("python") }
            }
        }
    }
    throw "未找到受支持的 Python。请安装 Python 3.11 或 3.12，并勾选 Add Python to PATH。"
}

Set-Location $ProjectRoot
if (-not (Test-Path -LiteralPath $VenvPython)) {
    $Python = Find-SupportedPython
    Write-Host "[setup] 创建 .venv"
    if ($Python.Count -eq 2) { & $Python[0] $Python[1] -m venv .venv } else { & $Python[0] -m venv .venv }
    if ($LASTEXITCODE -ne 0) { throw "虚拟环境创建失败。请确认 Python venv 组件可用。" }
}

& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip 升级失败，请检查网络或代理设置。" }
Write-Host "[setup] 安装 requirements.lock"
& $VenvPython -m pip install -r requirements.lock
if ($LASTEXITCODE -ne 0) { throw "运行时依赖安装失败。请检查网络后重试；现有 .venv 不会被删除。" }
if (-not $RuntimeOnly) {
    Write-Host "[setup] 安装 requirements-dev.lock"
    & $VenvPython -m pip install -r requirements-dev.lock
    if ($LASTEXITCODE -ne 0) { throw "开发依赖安装失败。请检查网络后重试；现有 .venv 不会被删除。" }
}

if ($UpgradeLocks) {
    & $VenvPython -m piptools compile requirements.in -o requirements.lock --strip-extras --generate-hashes --allow-unsafe
    if ($LASTEXITCODE -ne 0) { throw "运行时锁文件升级失败。" }
    & $VenvPython -m piptools compile requirements-dev.in -o requirements-dev.lock --strip-extras --generate-hashes --allow-unsafe
    if ($LASTEXITCODE -ne 0) { throw "开发锁文件升级失败。" }
    Write-Host "[setup] 安装更新后的依赖锁"
    & $VenvPython -m pip install -r requirements.lock
    if ($LASTEXITCODE -ne 0) { throw "更新后的运行时依赖安装失败。" }
    if (-not $RuntimeOnly) {
        & $VenvPython -m pip install -r requirements-dev.lock
        if ($LASTEXITCODE -ne 0) { throw "更新后的开发依赖安装失败。" }
    }
}

& $VenvPython -m tools.dev check
exit $LASTEXITCODE
