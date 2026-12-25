# ============================================================================
# C语起手式（C-Scaffold）Windows .exe 一键构建脚本
# 用法（PowerShell）：.\scripts\build_exe.ps1
# 产出：项目根目录下的 C语起手式.exe（双击即用，自带高辨识度自定义图标）
# ============================================================================

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"

$RootDir = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RootDir ".venv\Scripts\python.exe"
if (Test-Path $VenvPython) {
    $Python = $VenvPython
} else {
    $PythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCmd) {
        throw "未找到 .venv\Scripts\python.exe 或系统 PATH 中的 python，请先安装 Python 与依赖。"
    }
    $Python = $PythonCmd.Source
}
$ExeName = "C语起手式"

Write-Host "[1/3] 正在生成高辨识度多尺寸应用图标..." -ForegroundColor Cyan
& $Python -X utf8 (Join-Path $RootDir "assets\generate_icon.py")
if ($LASTEXITCODE -ne 0) { throw "图标生成失败" }

& $Python -X utf8 -c "import certifi, pathlib; p = pathlib.Path(certifi.where()); assert p.is_file(), f'certifi cacert.pem missing: {p}'; print(f'[PASS] certifi CA bundle ready: {p}')"
if ($LASTEXITCODE -ne 0) { throw "缺少 certifi CA 证书包（cacert.pem），无法打包 HTTPS 依赖。" }

Write-Host "[2/3] 正在使用 PyInstaller 打包原生 Windows .exe..." -ForegroundColor Cyan
Push-Location $RootDir
try {
    & $Python -X utf8 -m PyInstaller `
        --noconfirm `
        --clean `
        --noupx `
        --onefile `
        --console `
        --name $ExeName `
        --icon "assets\app_icon.ico" `
        --add-data "frontend\index.html;frontend" `
        --add-data "skills;skills" `
        --add-data "assets\app_icon.ico;assets" `
        --add-data "assets\app_icon.png;assets" `
        --add-data "assets\mermaid.min.js;assets" `
        --add-data "assets\mermaid.LICENSE.txt;assets" `
        --add-data "assets\tailwind.min.js;assets" `
        --add-data "assets\tailwind.LICENSE.txt;assets" `
        --add-data "assets\highlight.min.js;assets" `
        --add-data "assets\highlight.LICENSE.txt;assets" `
        --collect-data "certifi" `
        --hidden-import "uvicorn.logging" `
        --hidden-import "uvicorn.loops.auto" `
        --hidden-import "uvicorn.protocols.http.auto" `
        --hidden-import "uvicorn.protocols.websockets.auto" `
        --hidden-import "uvicorn.lifespan.on" `
        --hidden-import "anyio._backends._asyncio" `
        "launcher.py"
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败" }
} finally {
    Pop-Location
}

Write-Host "[3/3] 正在复制可执行文件到项目根目录..." -ForegroundColor Cyan
$BuiltExe = Join-Path $RootDir "dist\$ExeName.exe"
$TargetExe = Join-Path $RootDir "$ExeName.exe"
try {
    Copy-Item -Force $BuiltExe $TargetExe
} catch {
    throw "无法覆盖 $TargetExe，文件可能正在运行或被占用（请先关闭正在运行的 C语起手式.exe 后重试）。原始错误：$($_.Exception.Message)"
}

$SizeMB = [math]::Round((Get-Item $TargetExe).Length / 1MB, 1)
Write-Host "打包完成：$TargetExe（大小：${SizeMB} MB）" -ForegroundColor Green
