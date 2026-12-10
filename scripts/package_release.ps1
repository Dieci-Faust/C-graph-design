# ============================================================================
# C语起手式（C-Scaffold）Release 一键构建与校验脚本
# 用法（PowerShell）：
#   .\scripts\package_release.ps1 -Version "v0.6.0"
# 产出（位于 dist\release-<Version>\）：
#   1. C-Scaffold-<Version>-windows-x64.zip  (便携完整包：含 C语起手式.exe、skills/、.env.example、README、LICENSE)
#   2. C-Scaffold-<Version>-windows-x64.exe  (单文件绿色版，纯 ASCII 文件名适配 GitHub Releases)
#   3. SHA256SUMS.txt                        (校验文件)
#   4. RELEASE_NOTES.md                      (可直接粘贴到 GitHub Release 的发布说明)
# ============================================================================

param(
    [string]$Version = "v0.6.0",
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

$RootDir = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RootDir ".venv\Scripts\python.exe"
if (Test-Path $VenvPython) {
    $Python = $VenvPython
} else {
    $PythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCmd) {
        throw "未找到 Python 解释器，请先创建 .venv 或确保 python 在 PATH 中。"
    }
    $Python = $PythonCmd.Source
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  C语起手式（C-Scaffold）Release 打包流水线  ($Version)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# Step 1: 离线契约与防泄密全检
Write-Host "`n[1/5] 运行离线契约与安全校验 (verify_v05.py)..." -ForegroundColor Cyan
& $Python (Join-Path $RootDir "scripts\verify_v05.py")
if ($LASTEXITCODE -ne 0) { throw "verify_v05.py 校验失败，终止打包。" }

# Step 2: 打包最新 C语起手式.exe
if (-not $SkipBuild) {
    Write-Host "`n[2/5] 构建最新 Windows .exe..." -ForegroundColor Cyan
    & (Join-Path $RootDir "scripts\build_exe.ps1")
    if ($LASTEXITCODE -ne 0) { throw "build_exe.ps1 构建失败。" }
} else {
    Write-Host "`n[2/5] 跳过重新编译，复用已构建的 dist\C语起手式.exe..." -ForegroundColor Yellow
}

$BuiltExe = Join-Path $RootDir "dist\C语起手式.exe"
if (-not (Test-Path $BuiltExe)) { throw "未找到构建产物：$BuiltExe" }

# Step 3: 在隔离临时目录冒烟验证独立 .exe（无外部 frontend/ 与 skills/）
Write-Host "`n[3/5] 隔离目录冒烟验证独立 .exe（验证内置资源完整性）..." -ForegroundColor Cyan
$SmokeDir = Join-Path ([System.IO.Path]::GetTempPath()) ("c-scaffold-smoke-" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $SmokeDir | Out-Null
$SmokeExe = Join-Path $SmokeDir "C语起手式.exe"
Copy-Item -Force $BuiltExe $SmokeExe

$SmokePort = 8019
$SmokePy = Join-Path $SmokeDir "smoke_check.py"
$SmokeCode = @'
import json, sys, time, urllib.request

port = sys.argv[1]
base = f"http://127.0.0.1:{port}"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

ready = False
for _ in range(50):
    time.sleep(0.25)
    try:
        with opener.open(f"{base}/api/health", timeout=2) as resp:
            health = json.loads(resp.read().decode("utf-8"))
            if health.get("service") == "c-scaffold" and health.get("skills_ready") is True:
                ready = True
                break
    except Exception:
        pass

if not ready:
    raise SystemExit("Smoke test failed: server did not become ready within 12.5s")

with opener.open(f"{base}/", timeout=3) as resp:
    html = resp.read().decode("utf-8")
    assert resp.status == 200 and "font-synthesis" in html and "api-config-btn" in html and "C语起手式" in html, "Bundled frontend check failed"
    assert "/assets/mermaid.min.js" in html, "Frontend must use the bundled diagram library"

with opener.open(f"{base}/assets/mermaid.min.js", timeout=5) as resp:
    assert resp.status == 200 and resp.headers.get_content_type() == "text/javascript" and bool(resp.read(1)), "Bundled Mermaid library missing"

with opener.open(f"{base}/api/config", timeout=3) as resp:
    cfg = json.loads(resp.read().decode("utf-8"))
    assert cfg.get("preset") == "pollinations" and cfg.get("requires_key") is False, f"Unexpected default config: {cfg}"

payload = json.dumps({"chapter": "循环", "problem": "求 1 到 n 的偶数之和"}, ensure_ascii=False).encode("utf-8")
req = urllib.request.Request(
    f"{base}/api/scaffold",
    data=payload,
    headers={"Content-Type": "application/json; charset=utf-8"},
    method="POST",
)
with opener.open(req, timeout=5) as resp:
    data = json.loads(resp.read().decode("utf-8"))
    provider = resp.headers.get("X-Provider-Used", "")
    assert resp.status == 200 and data.get("rejected") is False, f"Unexpected scaffold response: {data}"
    assert len(data.get("blanks", [])) >= 2, "Missing blanks"
    assert "思考空1" in data.get("mermaid", ""), f"Heuristic mermaid missing: {data.get('mermaid')}"

print(f"[PASS] Isolated exe smoke test OK (provider={provider}, default_preset={cfg['preset']}, blanks={len(data['blanks'])})")
'@
[System.IO.File]::WriteAllText($SmokePy, $SmokeCode, $Utf8NoBom)

$Proc = $null
$PrevMock = $env:MOCK_MODE
try {
    # 隔离冒烟强制以 Mock 模式执行，确保 CI 100% 离线稳定，同时仍验证 /api/config 默认 Pollinations 免费预设
    $env:MOCK_MODE = "true"
    $Proc = Start-Process -FilePath $SmokeExe -ArgumentList @("--port", "$SmokePort", "--no-browser") -WorkingDirectory $SmokeDir -PassThru -WindowStyle Hidden
    & $Python $SmokePy "$SmokePort"
    if ($LASTEXITCODE -ne 0) { throw "独立 .exe 隔离冒烟校验失败。" }
} finally {
    if ($null -eq $PrevMock) { Remove-Item Env:MOCK_MODE -ErrorAction SilentlyContinue } else { $env:MOCK_MODE = $PrevMock }
    if ($Proc -and -not $Proc.HasExited) {
        Stop-Process -Id $Proc.Id -Force -ErrorAction SilentlyContinue
    }
    Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $SmokeExe } | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
    Remove-Item -LiteralPath $SmokeExe, $SmokePy -Force -ErrorAction SilentlyContinue
    if (-not (Get-ChildItem -LiteralPath $SmokeDir -Force -ErrorAction SilentlyContinue)) {
        Remove-Item -LiteralPath $SmokeDir -ErrorAction SilentlyContinue
    }
}

# Step 4: 组装 Release 交付目录与 UTF-8 便携压缩包（绝不含 .env）
Write-Host "`n[4/5] 组装 Release 交付产物（单文件版 + 便携 ZIP + SHA256）..." -ForegroundColor Cyan
$DistDir = Join-Path $RootDir "dist"
$ReleaseDir = [System.IO.Path]::GetFullPath((Join-Path $DistDir "release-$Version"))
if ([System.IO.Path]::GetDirectoryName($ReleaseDir) -ne $DistDir) { throw "发行目录必须位于 dist 下。" }
New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null

$StandaloneExeName = "C-Scaffold-$Version-windows-x64.exe"
$ZipName = "C-Scaffold-$Version-windows-x64.zip"
$StandaloneExePath = Join-Path $ReleaseDir $StandaloneExeName
$ZipPath = Join-Path $ReleaseDir $ZipName

Copy-Item -Force $BuiltExe $StandaloneExePath

$ZipPy = Join-Path ([System.IO.Path]::GetTempPath()) ("c-scaffold-zip-" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8) + ".py")
$ZipCode = @'
import sys, zipfile
from pathlib import Path

root = Path(sys.argv[1])
built_exe = Path(sys.argv[2])
zip_path = Path(sys.argv[3])
folder = sys.argv[4]

items = [
    (built_exe, f"{folder}/C语起手式.exe"),
    (root / ".env.example", f"{folder}/.env.example"),
    (root / "README.md", f"{folder}/README.md"),
    (root / "LICENSE", f"{folder}/LICENSE"),
    (root / "assets" / "mermaid.LICENSE.txt", f"{folder}/Mermaid-LICENSE.txt"),
    (root / "skills" / "SKILL.md", f"{folder}/skills/SKILL.md"),
    (root / "skills" / "syllabus_rules.md", f"{folder}/skills/syllabus_rules.md"),
    (root / "skills" / "examples.md", f"{folder}/skills/examples.md"),
]

with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    for src, arcname in items:
        assert src.is_file(), f"Missing release file: {src}"
        assert src.name != ".env", "Refusing to bundle .env secret file!"
        zf.write(src, arcname)

print(f"[PASS] UTF-8 ZIP created cleanly with {len(items)} files: {zip_path}")
'@
[System.IO.File]::WriteAllText($ZipPy, $ZipCode, $Utf8NoBom)
try {
    & $Python $ZipPy $RootDir $BuiltExe $ZipPath "C-Scaffold-$Version"
    if ($LASTEXITCODE -ne 0) { throw "便携 ZIP 打包失败。" }
} finally {
    Remove-Item -Force $ZipPy -ErrorAction SilentlyContinue
}

# 生成 SHA256SUMS.txt
$ExeHash = (Get-FileHash -Algorithm SHA256 -Path $StandaloneExePath).Hash.ToLower()
$ZipHash = (Get-FileHash -Algorithm SHA256 -Path $ZipPath).Hash.ToLower()
$ShaContent = "$ZipHash  $ZipName`n$ExeHash  $StandaloneExeName`n"
[System.IO.File]::WriteAllText((Join-Path $ReleaseDir "SHA256SUMS.txt"), $ShaContent, $Utf8NoBom)

# Step 5: 生成标准 Release Notes
Write-Host "`n[5/5] 生成 RELEASE_NOTES.md..." -ForegroundColor Cyan
$ExeMB = [math]::Round((Get-Item $StandaloneExePath).Length / 1MB, 1)
$ZipMB = [math]::Round((Get-Item $ZipPath).Length / 1MB, 1)

$NotesTemplate = @'
## C语起手式（C-Scaffold）__VERSION__

面向大一 C99 初学者的**「白话思路 → 思维脚手架」**桌面工作台发布版。双击即用，无需安装 Python 环境。

### 下载说明（二选一）

| 发行包 | 大小 | 适用场景 |
| :--- | :---: | :--- |
| **`__ZIP_NAME__`**（推荐） | __ZIP_MB__ MB | 解压后双击 `C语起手式.exe` 启动。附带配置示例与可编辑的 `skills/` 规则目录。 |
| **`__EXE_NAME__`** | __EXE_MB__ MB | 双击启动。可在「API 接入」中配置模型或开启离线演示。 |

### 本次更新

- **练习工作台**。加宽顶栏、章节区和题目输入区，界面按选章节、输入题目、生成骨架、逐空思考排列。区块标题采用楷体风格，代码保留等宽字体和语法配色。
- **彩色导图**。紫色实线表示主路径，灰色实线表示其他分支，金色虚线表示返回前步。图例和分支文字帮助学生跟上阅读顺序。
- **代码与锦囊联动**。点导图中的「思考空」，对应代码行和锦囊会高亮。锦囊由学生按需展开。
- **内置导图组件**。Mermaid 随桌面应用提供。图语法有误时自动显示带连线的编号指引，代码定位仍可使用。

打开「API 接入」后可测试模型连接、保存模型配置或启用离线演示。在线生成的可用性与额度取决于所选服务商。

### 文件校验（SHA-256）

```text
__ZIP_HASH__  __ZIP_NAME__
__EXE_HASH__  __EXE_NAME__
```
'@

$Notes = $NotesTemplate.
    Replace("__VERSION__", $Version).
    Replace("__ZIP_NAME__", $ZipName).
    Replace("__EXE_NAME__", $StandaloneExeName).
    Replace("__ZIP_MB__", "$ZipMB").
    Replace("__EXE_MB__", "$ExeMB").
    Replace("__ZIP_HASH__", $ZipHash).
    Replace("__EXE_HASH__", $ExeHash)

[System.IO.File]::WriteAllText((Join-Path $ReleaseDir "RELEASE_NOTES.md"), $Notes, $Utf8NoBom)

Write-Host "`n============================================================" -ForegroundColor Green
Write-Host "  Release $Version 打包与冒烟验证全部完成！" -ForegroundColor Green
Write-Host "  输出目录：$ReleaseDir" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
Get-ChildItem $ReleaseDir | Select-Object Name, @{n='SizeMB';e={[math]::Round($_.Length/1MB, 2)}}
