# ============================================================================
# C语起手式（C-Scaffold）Release 一键构建与校验脚本
# 用法（PowerShell）：
#   .\scripts\package_release.ps1 -Version "v0.5.0"
# 产出（位于 dist\release-<Version>\）：
#   1. C-Scaffold-<Version>-windows-x64.zip  (便携完整包：含 C语起手式.exe、skills/、.env.example、README、LICENSE)
#   2. C-Scaffold-<Version>-windows-x64.exe  (单文件绿色版，纯 ASCII 文件名适配 GitHub Releases)
#   3. SHA256SUMS.txt                        (校验文件)
#   4. RELEASE_NOTES.md                      (可直接粘贴到 GitHub Release 的发布说明)
# ============================================================================

param(
    [string]$Version = "v0.5.0",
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
New-Item -ItemType Directory -Force -Path $SmokeDir | Out-Null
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
    Remove-Item -Recurse -Force $SmokeDir -ErrorAction SilentlyContinue
}

# Step 4: 组装 Release 交付目录与 UTF-8 便携压缩包（绝不含 .env）
Write-Host "`n[4/5] 组装 Release 交付产物（单文件版 + 便携 ZIP + SHA256）..." -ForegroundColor Cyan
$ReleaseDir = Join-Path $RootDir "dist\release-$Version"
if (Test-Path $ReleaseDir) { Remove-Item -Recurse -Force $ReleaseDir }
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
| **`__ZIP_NAME__`**（推荐） | __ZIP_MB__ MB | 解压后双击 `C语起手式.exe` 启动；内置 `.env.example` 与可热编辑的 `skills/*.md` 规则目录，方便接入自己的 DeepSeek / 通义千问 / 智谱 / Ollama API Key 或调优提示词 |
| **`__EXE_NAME__`** | __EXE_MB__ MB | 单文件免解压体验版，双击即以**离线演示模式**打开工作台体验全流程 |

### 本版本核心特性

- **开箱即用的免费 AI + 界面 API 接入口**：默认内置 **Pollinations 免 Key 免费公共通道**（双击即用，约 45 秒/次限频），并可在网页右上角点击 **「API 接入」** 一键切换至 **智谱 `glm-4-flash`（官方永久免费）**、**硅基流动 `Qwen/Qwen3-8B`**、**DeepSeek**、**本地 Ollama** 或自定义 OpenAI 兼容接口，支持实时连通测速与离线演示模式切换。
- **四件套思维脚手架**：核心变量规划 + 启发式 Mermaid 逻辑导图 + C99 挖空骨架（仅挖 `3~5` 处核心逻辑 + 一键复制）+ 默认折叠的逐空思考锦囊。
- **启发式导图与交互**：用 `[思考空X]` 卡片节点代替直接代码翻译，支持 `50%–250%` 缩放、滚轮缩放、拖拽平移、全屏查看，渲染异常自动降级为编号文字步骤。
- **Linear 风格暗色工作台**：`Inter` + `MiSans` + `JetBrains Mono` 字体排版精修，内置右上角设置面板一键开关微毛玻璃动效。
- **三重工程防线**：0-Token 前置拦截（空输入 / >500 字 / 非法章节）+ 严格章节红线与防套话拒答 + 后端二次防泄密校验 + 主/备 20s 自动容错切换。
- **桌面启动器增强**：自动防多开复用已运行实例、8000–8020 端口自动避让、本地回环健康检查强制直连不受系统代理干扰。

### 高频使用切换自有免费 Key（推荐）

1. 双击 `C语起手式.exe` 打开工作台后，点击右上角 **「API 接入」**。
2. 选择 **智谱 BigModel（官方永久免费 `glm-4-flash`）** 或 **硅基流动（免费 `Qwen/Qwen3-8B`）**，粘贴免费注册领取的 API Key。
3. 点击 **「测试连接」** → **「保存并生效」**，立即热切换且自动保存至本机 `.env`。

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
