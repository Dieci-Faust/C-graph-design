# ============================================================================
# C语起手式（C-Scaffold）Release 一键构建与校验脚本
# 用法（PowerShell）：
#   .\scripts\package_release.ps1 -Version "v0.7.3"
# 产出（位于 dist\release-<Version>\）：
#   1. C-Scaffold-<Version>-windows-x64.zip  (便携完整包：含 C语起手式.exe、skills/、.env.example、README、LICENSE)
#   2. C-Scaffold-<Version>-windows-x64.exe  (单文件绿色版，纯 ASCII 文件名适配 GitHub Releases)
#   3. SHA256SUMS.txt                        (校验文件)
#   4. RELEASE_NOTES.md                      (可直接粘贴到 GitHub Release 的发布说明)
# ============================================================================

param(
    [string]$Version = "v0.7.3",
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

if ($Version -notmatch '^v\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$') {
    throw "非法版本号格式：'$Version'。必须严格匹配 vX.Y.Z 或 vX.Y.Z-prerelease。"
}
$ExpectedVersion = $Version.TrimStart("v")

function Get-FreeLoopbackPort {
    param(
        [int[]]$ExcludePorts = @()
    )
    $heldListeners = New-Object 'System.Collections.Generic.List[System.Net.Sockets.TcpListener]'
    try {
        for ($try = 0; $try -lt 20; $try++) {
            $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
            $listener.Start()
            $candidate = ([System.Net.IPEndPoint]$listener.LocalEndpoint).Port
            if ($ExcludePorts -notcontains $candidate) {
                $listener.Stop()
                return $candidate
            }
            $heldListeners.Add($listener)
        }
        throw "无法分配不在排除列表中的空闲回环端口。"
    } finally {
        foreach ($l in $heldListeners) {
            try { $l.Stop() } catch {}
        }
    }
}

function Stop-SmokeProcessTree {
    param(
        [System.Diagnostics.Process]$Process,
        [string]$DirectoryPrefix
    )
    if ($Process -and -not $Process.HasExited) {
        try {
            & taskkill /PID $Process.Id /T /F 2>$null | Out-Null
        } catch {
            Stop-Process -Id $Process.Id -Force -ErrorAction SilentlyContinue
        }
        $global:LASTEXITCODE = 0
    }
    if ($DirectoryPrefix) {
        $NormalizedPrefix = [System.IO.Path]::GetFullPath($DirectoryPrefix).TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
        Get-Process -ErrorAction SilentlyContinue | Where-Object {
            if (-not $_.Path) { return $false }
            try {
                $ProcPath = [System.IO.Path]::GetFullPath($_.Path)
                return $ProcPath.StartsWith($NormalizedPrefix, [System.StringComparison]::OrdinalIgnoreCase)
            } catch {
                return $false
            }
        } | Stop-Process -Force -ErrorAction SilentlyContinue
    }
}

$SmokeIsolatedEnvVars = @(
    "MOCK_MODE",
    "PRIMARY_API_KEY",
    "PRIMARY_BASE_URL",
    "PRIMARY_MODEL",
    "BACKUP_API_KEY",
    "BACKUP_BASE_URL",
    "BACKUP_MODEL"
)

function Enter-SmokeEnv {
    $saved = @{}
    foreach ($name in $SmokeIsolatedEnvVars) {
        $saved[$name] = [System.Environment]::GetEnvironmentVariable($name, "Process")
    }
    [System.Environment]::SetEnvironmentVariable("MOCK_MODE", "true", "Process")
    foreach ($name in $SmokeIsolatedEnvVars) {
        if ($name -ne "MOCK_MODE") {
            [System.Environment]::SetEnvironmentVariable($name, $null, "Process")
        }
    }
    return $saved
}

function Restore-SmokeEnv {
    param([hashtable]$Saved)
    if (-not $Saved) { return }
    foreach ($name in $Saved.Keys) {
        [System.Environment]::SetEnvironmentVariable($name, $Saved[$name], "Process")
    }
}

function Invoke-SmokeCheckWithRetry {
    param(
        [string]$ExePath,
        [string]$WorkingDir,
        [string]$SmokePyPath,
        [string]$ExpectedVersion,
        [string]$CleanupPrefix,
        [string]$FailureMessage,
        [int[]]$ExcludePorts = @()
    )
    $lastExit = 1
    $usedPorts = @($ExcludePorts)
    for ($attempt = 1; $attempt -le 2; $attempt++) {
        $port = Get-FreeLoopbackPort -ExcludePorts $usedPorts
        $usedPorts += $port
        $proc = $null
        try {
            $proc = Start-Process -FilePath $ExePath -ArgumentList @("--port", "$port", "--no-browser") -WorkingDirectory $WorkingDir -PassThru -WindowStyle Hidden
            & $Python -X utf8 $SmokePyPath "$port" "$ExpectedVersion" "$WorkingDir" "$RootDir"
            $lastExit = $LASTEXITCODE
            if ($lastExit -eq 0) {
                return
            }
            if ($attempt -eq 1) {
                Write-Host "[WARN] 冒烟端口 $port 启动校验失败，重新分配空闲端口重试 1 次..." -ForegroundColor Yellow
            }
        } finally {
            Stop-SmokeProcessTree -Process $proc -DirectoryPrefix $CleanupPrefix
            if ($attempt -eq 1 -and $lastExit -ne 0) {
                Start-Sleep -Milliseconds 300
            }
        }
    }
    throw "$FailureMessage（已重试 1 次，退出码：$lastExit）"
}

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

# Pre-build: 快速校验目标版本号与 backend.main.APP_VERSION 一致，避免浪费完整打包时间
$AppVersionRaw = & $Python -X utf8 -c "import sys; sys.path.insert(0, sys.argv[1]); from backend.main import APP_VERSION; print(APP_VERSION)" $RootDir
if ($LASTEXITCODE -ne 0 -or -not $AppVersionRaw) {
    throw "无法读取 backend.main.APP_VERSION，终止打包。"
}
$AppVersion = ($AppVersionRaw | Out-String).Trim()
if ($AppVersion -ne $ExpectedVersion) {
    throw "版本号不一致：参数 -Version 为 '$Version'（期望 '$ExpectedVersion'），但 backend.main.APP_VERSION 为 '$AppVersion'。请先同步版本号后重试。"
}
Write-Host "[PASS] 版本号预检一致：APP_VERSION=$AppVersion" -ForegroundColor Green

# Step 1: 离线契约、防泄密与全链路稳定性门禁
Write-Host "`n[1/5] 运行七组离线回归与 Windows 编译器超时专项..." -ForegroundColor Cyan
& $Python -X utf8 (Join-Path $RootDir "scripts\verify_v05.py")
if ($LASTEXITCODE -ne 0) { throw "verify_v05.py 校验失败，终止打包。" }
& $Python -X utf8 (Join-Path $RootDir "scripts\verify_stability.py")
if ($LASTEXITCODE -ne 0) { throw "verify_stability.py 稳定性门禁失败，终止打包。" }

foreach ($testScript in @("verify_grading.py", "verify_transfer.py", "verify_runtime.py", "verify_offline.py", "verify_teaching.py")) {
    & $Python -X utf8 (Join-Path $RootDir "scripts\$testScript")
    if ($LASTEXITCODE -ne 0) { throw "$testScript 校验失败，终止打包。" }
}

& $Python -X utf8 (Join-Path $RootDir "scripts\verify_windows_timeout.py") --require-windows
if ($LASTEXITCODE -ne 0) { throw "Windows 编译器进程回收校验失败，终止打包。" }

# Step 2: 打包最新 C语起手式.exe
if (-not $SkipBuild) {
    Write-Host "`n[2/5] 校验 certifi CA 证书并构建最新 Windows .exe..." -ForegroundColor Cyan
    & $Python -X utf8 -c "import certifi, pathlib; p = pathlib.Path(certifi.where()); assert p.is_file(), f'certifi cacert.pem missing: {p}'; print(f'[PASS] certifi CA bundle ready: {p}')"
    if ($LASTEXITCODE -ne 0) { throw "缺少 certifi CA 证书包（cacert.pem），无法打包 HTTPS 依赖。" }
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

$SmokePy = Join-Path $SmokeDir "smoke_check.py"
$SmokeCode = @'
import hashlib, json, os, sys, time, urllib.request
from pathlib import Path

port = sys.argv[1]
expected_version = sys.argv[2]
base = f"http://127.0.0.1:{port}"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

ready = False
health = {}
deadline = time.monotonic() + 90
while time.monotonic() < deadline:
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
    raise SystemExit("Smoke test failed: server did not become ready within 90s")

installation = hashlib.sha256(os.fsencode(os.path.normcase(os.path.realpath(sys.argv[3])))).hexdigest()[:24]
assert health.get("installation_id") == installation and health.get("mock_mode") is True, "Unexpected smoke server"
assert health.get("version") == expected_version, f"Version mismatch: expected {expected_version}, got {health.get('version')}"

with opener.open(f"{base}/", timeout=3) as resp:
    html = resp.read().decode("utf-8")
    assert resp.status == 200 and "font-synthesis" in html and "api-config-btn" in html and "C语起手式" in html, "Bundled frontend check failed"
    assert "/assets/mermaid.min.js" in html, "Frontend must use the bundled diagram library"

with opener.open(f"{base}/api/offline-exercises", timeout=3) as resp:
    catalog = json.load(resp)
    assert len({item["chapter"] for item in catalog}) == 11, "Missing offline exercises"
sample = catalog[0]
task = dict(chapter=sample["chapter"], problem=sample["problem"], selected_topics=sample["required_topics"])
req = urllib.request.Request(f"{base}/api/scaffold", data=json.dumps(task).encode(), headers={"Content-Type": "application/json"})
with opener.open(req, timeout=5) as resp:
    assert resp.headers.get("X-Provider-Used") == "practice" and len(json.load(resp)["blanks"]) >= 2, "Offline drill missing"

for asset_path, min_bytes in (
    ("/assets/mermaid.min.js", 50_000),
    ("/assets/tailwind.min.js", 100_000),
    ("/assets/highlight.min.js", 50_000),
):
    # 单文件程序首次读取大体积导图库可能较慢。只为该资源预留冷读时间。
    started = time.monotonic()
    timeout = 30 if asset_path == "/assets/mermaid.min.js" else 5
    with opener.open(f"{base}{asset_path}", timeout=timeout) as resp:
        data_bytes = resp.read()
        assert resp.status == 200 and resp.headers.get_content_type() == "text/javascript" and len(data_bytes) >= min_bytes, f"Bundled asset invalid: {asset_path}"
    elapsed = time.monotonic() - started
    expected = Path(sys.argv[4], asset_path.lstrip("/")).read_bytes()
    assert data_bytes == expected, f"Bundled asset differs from source: {asset_path}"
    print(f"[PASS] {asset_path} matches source ({len(data_bytes)} bytes, {elapsed:.2f}s)")

for icon_path in ("/assets/app_icon.png", "/favicon.ico"):
    with opener.open(f"{base}{icon_path}", timeout=3) as resp:
        icon_bytes = resp.read()
        assert resp.status == 200 and len(icon_bytes) > 0, f"Bundled icon invalid: {icon_path}"

with opener.open(f"{base}/api/config", timeout=3) as resp:
    cfg = json.loads(resp.read().decode("utf-8"))
    assert cfg.get("preset") == "pollinations" and cfg.get("requires_key") is False, f"Unexpected default config: {cfg}"

payload = json.dumps({"chapter": "第4章 循环结构", "problem": "求 1 到 n 的偶数之和"}, ensure_ascii=False).encode("utf-8")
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

check_payload = json.dumps({
    "chapter": "第4章 循环结构",
    "problem": "求 1 到 n 的偶数之和",
    "skeleton_code": data["skeleton_code"],
    "answers": {"1": "i <= n", "2": "i % 2 == 0", "3": "sum += i"},
}, ensure_ascii=False).encode("utf-8")
check_req = urllib.request.Request(
    f"{base}/api/check",
    data=check_payload,
    headers={"Content-Type": "application/json; charset=utf-8"},
    method="POST",
)
# 编译器首次探测和语法核查各有独立时限，给进程回收预留时间。
with opener.open(check_req, timeout=15) as resp:
    chk = json.loads(resp.read().decode("utf-8"))
    assert resp.status == 200 and chk.get("all_passed") is True, f"Unexpected check response: {chk}"

transfer_payload = json.dumps({
    "chapter": "第4章 循环结构",
    "problem": "求 1 到 n 的偶数之和",
    "mode": "textbook",
}, ensure_ascii=False).encode("utf-8")
transfer_req = urllib.request.Request(
    f"{base}/api/transfer",
    data=transfer_payload,
    headers={"Content-Type": "application/json; charset=utf-8"},
    method="POST",
)
with opener.open(transfer_req, timeout=5) as resp:
    tr = json.loads(resp.read().decode("utf-8"))
    assert resp.status == 200 and tr.get("source_mode") == "textbook" and bool(tr.get("problem")), f"Unexpected transfer response: {tr}"

drill_req = urllib.request.Request(
    f"{base}/api/transfer",
    data=json.dumps({"chapter": "第10章 函数与程序结构", "selected_topics": ["10.3"], "mode": "textbook"}).encode(),
    headers={"Content-Type": "application/json"},
)
with opener.open(drill_req, timeout=5) as resp:
    drill = json.load(resp)
    assert drill["topics"] == ["10.3"] and "自编" in drill["source_label"], "Drill must stay in scope"

print(f"[PASS] Smoke test OK (provider={provider}, default_preset={cfg['preset']}, blanks={len(data['blanks'])}, check=pass, transfer={tr.get('exercise_id')})")
'@
[System.IO.File]::WriteAllText($SmokePy, $SmokeCode, $Utf8NoBom)

$SavedSmokeEnv = $null
try {
    # 隔离冒烟强制以 Mock 模式执行并清空宿主机 PRIMARY_*/BACKUP_* 环境变量，确保 /api/config 验证默认 Pollinations 免费预设
    $SavedSmokeEnv = Enter-SmokeEnv
    Invoke-SmokeCheckWithRetry -ExePath $SmokeExe -WorkingDir $SmokeDir -SmokePyPath $SmokePy -ExpectedVersion $ExpectedVersion -CleanupPrefix $SmokeDir -FailureMessage "独立 .exe 隔离冒烟校验失败。"
} finally {
    Restore-SmokeEnv -Saved $SavedSmokeEnv
    Start-Sleep -Milliseconds 500
    Remove-Item -LiteralPath $SmokeExe, $SmokePy -Force -ErrorAction SilentlyContinue
    if (-not (Get-ChildItem -LiteralPath $SmokeDir -Force -ErrorAction SilentlyContinue)) {
        Remove-Item -LiteralPath $SmokeDir -ErrorAction SilentlyContinue
    }
}

# Step 4: 组装 Release 交付目录与 UTF-8 便携压缩包（绝不含 .env）
Write-Host "`n[4/5] 组装 Release 交付产物（单文件版 + 便携 ZIP + SHA256）..." -ForegroundColor Cyan
$DistDir = [System.IO.Path]::GetFullPath((Join-Path $RootDir "dist"))
$ReleaseDir = [System.IO.Path]::GetFullPath((Join-Path $DistDir "release-$Version"))
if (-not [System.IO.Path]::GetDirectoryName($ReleaseDir).Equals($DistDir, [System.StringComparison]::OrdinalIgnoreCase)) { throw "发行目录必须位于 dist 下。" }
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
    (root / "docs" / "roadmap.md", f"{folder}/docs/roadmap.md"),
    (root / "docs" / "teaching-evaluation.md", f"{folder}/docs/teaching-evaluation.md"),
    (root / "docs" / "preview.png", f"{folder}/docs/preview.png"),
    (root / "assets" / "app_icon.png", f"{folder}/assets/app_icon.png"),
    (root / "LICENSE", f"{folder}/LICENSE"),
    (root / "assets" / "mermaid.LICENSE.txt", f"{folder}/Mermaid-LICENSE.txt"),
    (root / "assets" / "tailwind.LICENSE.txt", f"{folder}/Tailwind-LICENSE.txt"),
    (root / "assets" / "highlight.LICENSE.txt", f"{folder}/Highlight-LICENSE.txt"),
    (root / "skills" / "SKILL.md", f"{folder}/skills/SKILL.md"),
    (root / "skills" / "syllabus_rules.md", f"{folder}/skills/syllabus_rules.md"),
    (root / "skills" / "examples.md", f"{folder}/skills/examples.md"),
    (root / "skills" / "check_and_transfer.md", f"{folder}/skills/check_and_transfer.md"),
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
    & $Python -X utf8 $ZipPy $RootDir $BuiltExe $ZipPath "C-Scaffold-$Version"
    if ($LASTEXITCODE -ne 0) { throw "便携 ZIP 打包失败。" }
} finally {
    Remove-Item -Force $ZipPy -ErrorAction SilentlyContinue
}

# Step 4.5: 解压便携 ZIP 到干净临时目录执行端到端冒烟（验证外部 skills/ 完整性与 /api/check /api/transfer）
Write-Host "`n[4.5/5] 解压便携 ZIP 冒烟验证（含外部 skills/ 与全接口）..." -ForegroundColor Cyan
$ZipSmokeRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("c-scaffold-zipsmoke-" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $ZipSmokeRoot | Out-Null
$ZipSavedEnv = $null
try {
    $ExtractCode = @'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as zf:
    zf.extractall(sys.argv[2])
'@
    & $Python -X utf8 -c $ExtractCode $ZipPath $ZipSmokeRoot
    if ($LASTEXITCODE -ne 0) { throw "便携 ZIP 解压失败。" }
    $ZipBundleDir = Join-Path $ZipSmokeRoot "C-Scaffold-$Version"
    $ZipSmokeExe = Join-Path $ZipBundleDir "C语起手式.exe"
    $ZipSmokePy = Join-Path $ZipSmokeRoot "smoke_check.py"
    [System.IO.File]::WriteAllText($ZipSmokePy, $SmokeCode, $Utf8NoBom)
    foreach ($doc in @("README.md", "docs/roadmap.md", "docs/teaching-evaluation.md", "docs/preview.png", "assets/app_icon.png")) {
        if (-not (Test-Path -LiteralPath (Join-Path $ZipBundleDir $doc) -PathType Leaf)) { throw "便携 ZIP 缺少文档或图片：$doc" }
    }
    foreach ($reqSkill in @("SKILL.md", "syllabus_rules.md", "examples.md", "check_and_transfer.md")) {
        $skillPath = Join-Path $ZipBundleDir "skills\$reqSkill"
        if (-not (Test-Path $skillPath)) { throw "便携 ZIP 缺少规则文件：$reqSkill" }
    }
    foreach ($reqLic in @("LICENSE", "Mermaid-LICENSE.txt", "Tailwind-LICENSE.txt", "Highlight-LICENSE.txt")) {
        $licPath = Join-Path $ZipBundleDir $reqLic
        if (-not (Test-Path $licPath)) { throw "便携 ZIP 缺少许可文件：$reqLic" }
    }
    $ZipSavedEnv = Enter-SmokeEnv
    Invoke-SmokeCheckWithRetry -ExePath $ZipSmokeExe -WorkingDir $ZipBundleDir -SmokePyPath $ZipSmokePy -ExpectedVersion $ExpectedVersion -CleanupPrefix $ZipSmokeRoot -FailureMessage "便携 ZIP 解压态冒烟校验失败。"
} finally {
    Restore-SmokeEnv -Saved $ZipSavedEnv
    Start-Sleep -Milliseconds 500
    Remove-Item -LiteralPath $ZipSmokeRoot -Recurse -Force -ErrorAction SilentlyContinue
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

面向 C99 初学者的桌面练习工作台。便携包无需安装 Python。可下载 Windows x64、Linux x64 和 macOS arm64 版。

### Windows x64

| 发行包 | 大小 | 适用场景 |
| :--- | :---: | :--- |
| **`__ZIP_NAME__`**（推荐） | __ZIP_MB__ MB | 解压后双击 `C语起手式.exe` 启动。附带配置示例与可编辑的 `skills/` 规则目录。 |
| **`__EXE_NAME__`** | __EXE_MB__ MB | 双击启动。可在「API 接入」中配置模型或开启离线演示。 |

### Linux x64 与 macOS arm64

- Linux x64 请选择 `C-Scaffold-__VERSION__-linux-x64.tar.gz`，构建环境和运行库要求见随包说明。使用 `SHA256SUMS-linux-x64.txt` 核对文件。
- Apple 芯片 Mac 请选择 `C-Scaffold-__VERSION__-macos-arm64.tar.gz`。使用 `SHA256SUMS-macos-arm64.txt` 核对文件。程序未经 Apple 签名与公证，首次打开请留意系统提示。
- 解压后进入 `C-Scaffold-__VERSION__` 目录，运行 `./C-Scaffold`。若只下载单文件，请先赋予执行权限。

### 本次更新

- 离线模式新增 11 道按章练习。带入迁移题前可以看到本题能否离线核查。
- 用同一浏览器配置和地址重开工作台，可继续最近一次练习，保留填写内容、有效点评和换题进度。在共用电脑上离开前，请分别清除练习、草稿和错题本。
- 同范围连续练习优先推荐未见题。错题按章节、题目和所选细则分别记录，第一次订正通过后进入「待巩固」。
- 智谱 `glm-4-flash` 生成的代码会检查关键空位。核查时由模型独立推断候选写法，工作台在本地比对。无法可靠判断时提示核查未完成，本次不计错。AI 迁移会拦截部分改变原题算法和难度的变式。
- Windows 编译器探测和语法检查分别限时 3 秒和 5 秒。超时后回收本次任务及其派生进程。

**教学提醒**　真实模型评测仍发现生成失败、判错和迁移题难度偏高的情况。请结合原题、测试输入和编译结果复核，不要依赖 AI 自动评分。样本和限制见便携包中的 `docs/teaching-evaluation.md`。

升级时请先退出旧版并备份个人配置。沿用原浏览器和端口以访问历史记录。自行维护教学规则的用户请同步 `skills/check_and_transfer.md` 中任务 B 的 `topics` 字段。

### Windows 文件校验（SHA-256）

```text
__ZIP_HASH__  __ZIP_NAME__
__EXE_HASH__  __EXE_NAME__
```
'@

if ($Version -ne "v0.7.3") {
    Write-Warning "当前 RELEASE_NOTES.md 模板（`$NotesTemplate）仍为 v0.7.3 更新说明，请确认发布说明与目标版本 $Version 匹配。"
}

$Notes = $NotesTemplate.
    Replace("__VERSION__", $Version).
    Replace("__ZIP_NAME__", $ZipName).
    Replace("__EXE_NAME__", $StandaloneExeName).
    Replace("__ZIP_MB__", "$ZipMB").
    Replace("__EXE_MB__", "$ExeMB").
    Replace("__ZIP_HASH__", $ZipHash).
    Replace("__EXE_HASH__", $ExeHash)
$Notes = ($Notes -replace "\r\n|\r", "`n").TrimEnd("`n") + "`n"

[System.IO.File]::WriteAllText((Join-Path $ReleaseDir "RELEASE_NOTES.md"), $Notes, $Utf8NoBom)

Write-Host "`n============================================================" -ForegroundColor Green
Write-Host "  Release $Version 打包与冒烟验证全部完成！" -ForegroundColor Green
Write-Host "  输出目录：$ReleaseDir" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
Get-ChildItem $ReleaseDir | Select-Object Name, @{n='SizeMB';e={[math]::Round($_.Length/1MB, 2)}}
