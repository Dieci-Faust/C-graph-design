#!/usr/bin/env bash
# ============================================================================
# C语起手式（C-Scaffold）Linux / macOS 单文件可执行程序构建与打包脚本
#
# 用法：
#   bash scripts/build_unix.sh [--version v0.7.3] [--skip-smoke] [--no-package]
#
# 产出（与 Windows 的 package_release.ps1 对齐）：
#   dist/C-Scaffold                                            PyInstaller 单文件可执行程序
#   dist/release-<Version>/C-Scaffold-<Version>-<platform>.tar.gz   便携完整包（含教学评测和路线图）
#   dist/release-<Version>/C-Scaffold-<Version>-<platform>          独立可执行文件副本
#   dist/release-<Version>/SHA256SUMS-<platform>.txt / RELEASE_NOTES-<platform>.md
#
# 环境变量：PYTHON=python3 指定带依赖的解释器（需 pip install -r requirements-dev.txt）。
# 说明：PyInstaller 产物与平台/架构绑定（Linux x64 产物不能在 macOS 上运行）；
#       release.yml 用 ubuntu-22.04（glibc 2.35 基线，产物可在 Ubuntu 22.04+ / Debian 12+ 运行）
#       与 macos-latest 分别构建各自平台的原生包。
# ============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON="${PYTHON:-python3}"

VERSION_ARG=""
VERSION_SET=0
SKIP_SMOKE=0
NO_PACKAGE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --version)
      [ $# -ge 2 ] || { echo "[ERROR] --version 需要一个值（如 v0.7.3）" >&2; exit 2; }
      VERSION_ARG="$2"
      VERSION_SET=1
      shift 2
      ;;
    --version=*)
      VERSION_ARG="${1#--version=}"
      VERSION_SET=1
      shift
      ;;
    --skip-smoke)
      SKIP_SMOKE=1
      shift
      ;;
    --no-package)
      NO_PACKAGE=1
      shift
      ;;
    -h|--help)
      sed -n '2,17p' "${BASH_SOURCE[0]}"
      exit 0
      ;;
    *)
      echo "[ERROR] 未知参数：$1（使用 --help 查看用法）" >&2
      exit 2
      ;;
  esac
done

if [ "$VERSION_SET" -eq 1 ] && [ -z "$VERSION_ARG" ]; then
  echo "[ERROR] --version 的值不能为空（示例：--version v0.7.3）" >&2
  exit 2
fi

APP_VERSION="$(sed -n 's/^APP_VERSION = "\([^"]*\)".*/\1/p' "$ROOT_DIR/backend/main.py" | head -n 1)"
if [ -z "$APP_VERSION" ]; then
  echo "[ERROR] 未能从 backend/main.py 读取 APP_VERSION。" >&2
  exit 1
fi
if [ "$VERSION_SET" -eq 1 ]; then
  REQ_VERSION="${VERSION_ARG#v}"
  if ! printf '%s' "$REQ_VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$'; then
    echo "[ERROR] 版本号格式非法：$VERSION_ARG（示例：v0.7.3）" >&2
    exit 1
  fi
  if [ "$REQ_VERSION" != "$APP_VERSION" ]; then
    echo "[ERROR] --version=$VERSION_ARG 与 backend/main.py 的 APP_VERSION=$APP_VERSION 不一致。" >&2
    exit 1
  fi
fi
VERSION="v$APP_VERSION"
EXPECTED_VERSION="$APP_VERSION"

case "$(uname -s)" in
  Linux*) OS_NAME="linux" ;;
  Darwin*) OS_NAME="macos" ;;
  *)
    echo "[ERROR] build_unix.sh 仅支持 Linux 与 macOS（当前：$(uname -s)）；Windows 请使用 scripts\\package_release.ps1。" >&2
    exit 1
    ;;
esac
case "$(uname -m)" in
  x86_64|amd64) ARCH_NAME="x64" ;;
  arm64|aarch64) ARCH_NAME="arm64" ;;
  *) ARCH_NAME="$(uname -m)" ;;
esac
PLATFORM_TAG="${OS_NAME}-${ARCH_NAME}"

echo "[1/4] 检查 Python 构建依赖（PyInstaller / certifi）..."
"$PYTHON" -X utf8 - <<'PYCHECK'
import sys

try:
    import PyInstaller  # noqa: F401
    import certifi
except Exception as exc:  # noqa: BLE001
    sys.exit(f"[ERROR] 缺少构建依赖（请先执行 pip install -r requirements-dev.txt）：{exc}")

cacert = certifi.where()
import pathlib  # noqa: E402

if not pathlib.Path(cacert).is_file():
    sys.exit(f"[ERROR] certifi CA 证书包缺失：{cacert}")
print(f"[PASS] certifi CA bundle ready: {cacert}")
PYCHECK

echo "[2/4] 使用 PyInstaller 打包 ${PLATFORM_TAG} 单文件可执行程序..."
WORK_DIR="$ROOT_DIR/build/unix-$PLATFORM_TAG"
rm -rf "$WORK_DIR"
mkdir -p "$WORK_DIR/work" "$WORK_DIR/spec"
BUILT_EXE="$ROOT_DIR/dist/C-Scaffold"
rm -f "$BUILT_EXE"

"$PYTHON" -X utf8 -m PyInstaller \
  --noconfirm \
  --clean \
  --noupx \
  --onefile \
  --console \
  --name "C-Scaffold" \
  --distpath "$ROOT_DIR/dist" \
  --workpath "$WORK_DIR/work" \
  --specpath "$WORK_DIR/spec" \
  --paths "$ROOT_DIR" \
  --add-data "$ROOT_DIR/frontend/index.html:frontend" \
  --add-data "$ROOT_DIR/skills:skills" \
  --add-data "$ROOT_DIR/assets/app_icon.ico:assets" \
  --add-data "$ROOT_DIR/assets/app_icon.png:assets" \
  --add-data "$ROOT_DIR/assets/mermaid.min.js:assets" \
  --add-data "$ROOT_DIR/assets/mermaid.LICENSE.txt:assets" \
  --add-data "$ROOT_DIR/assets/tailwind.min.js:assets" \
  --add-data "$ROOT_DIR/assets/tailwind.LICENSE.txt:assets" \
  --add-data "$ROOT_DIR/assets/highlight.min.js:assets" \
  --add-data "$ROOT_DIR/assets/highlight.LICENSE.txt:assets" \
  --collect-data "certifi" \
  --hidden-import "uvicorn.logging" \
  --hidden-import "uvicorn.loops.auto" \
  --hidden-import "uvicorn.protocols.http.auto" \
  --hidden-import "uvicorn.protocols.websockets.auto" \
  --hidden-import "uvicorn.lifespan.on" \
  --hidden-import "anyio._backends._asyncio" \
  "$ROOT_DIR/launcher.py"

if [ ! -f "$BUILT_EXE" ]; then
  echo "[ERROR] PyInstaller 未生成预期产物：$BUILT_EXE" >&2
  exit 1
fi
chmod +x "$BUILT_EXE"
echo "[PASS] 已生成：$BUILT_EXE"

# 冒烟：启动打包后的可执行文件（MOCK_MODE=true、隔离工作目录），校验健康检查/首页 CSP/核心接口
run_smoke() {
  local exe_path="$1"
  local work_dir="$2"
  local label="$3"
  "$PYTHON" -X utf8 - "$exe_path" "$work_dir" "$EXPECTED_VERSION" "$label" <<'PYSMOKE'
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request

exe, workdir, expected_version, label = sys.argv[1:5]
sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.bind(("127.0.0.1", 0))
port = sock.getsockname()[1]
sock.close()

env = dict(os.environ)
env["MOCK_MODE"] = "true"
env["PYTHONUTF8"] = "1"
for key in list(env):
    if key.startswith(("PRIMARY_", "BACKUP_")):
        env.pop(key, None)

log_path = os.path.join(workdir, f"smoke_{label}.log")
log_fh = open(log_path, "w", encoding="utf-8")
proc = subprocess.Popen(
    [exe, "--port", str(port), "--no-browser"],
    cwd=workdir,
    env=env,
    stdin=subprocess.DEVNULL,
    stdout=log_fh,
    stderr=subprocess.STDOUT,
    start_new_session=True,
)
base = f"http://127.0.0.1:{port}"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
failures: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("[PASS] " if cond else "[FAIL] ") + f"[{label}] {name}" + (f" — {detail}" if detail else ""), flush=True)
    if not cond:
        failures.append(name)


def get(path: str):
    with opener.open(base + path, timeout=10) as resp:
        return resp.status, dict(resp.headers), resp.read()


def post_json(path: str, payload: dict):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        base + path, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    with opener.open(req, timeout=60) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


try:
    deadline = time.time() + 90
    health = None
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            with opener.open(base + "/api/health", timeout=2) as resp:
                health = json.loads(resp.read().decode("utf-8"))
            break
        except Exception:
            time.sleep(0.35)
    check("server health OK (mock)", bool(health), f"port={port}")
    if not health:
        raise RuntimeError(f"服务未在 90s 内就绪（进程退出码={proc.poll()}）")
    installation = hashlib.sha256(os.fsencode(os.path.dirname(os.path.realpath(exe)))).hexdigest()[:24]
    check("health service/version/mock/skills/installation", (
        health.get("service") == "c-scaffold" and health.get("version") == expected_version
        and health.get("mock_mode") is True and health.get("skills_ready") is True
        and health.get("installation_id") == installation
    ), f"version={health.get('version')} skills_ready={health.get('skills_ready')}")
    if failures:
        raise RuntimeError("健康检查与本次构建不符，停止接口测试")

    status, _hdrs, body = get("/api/chapters")
    chapters = json.loads(body.decode("utf-8"))
    chapter_list = chapters.get("chapters") if isinstance(chapters, dict) else chapters
    check("/api/chapters returns 11 chapters", status == 200 and isinstance(chapter_list, list) and len(chapter_list) == 11, f"n={len(chapter_list) if isinstance(chapter_list, list) else '?'}")

    status, _, data = get("/api/offline-exercises")
    catalog = json.loads(data)
    check("offline exercises cover all chapters", status == 200 and len({e["chapter"] for e in catalog}) == 11)
    sample = next(e for e in catalog if e["exercise_id"] == "drill-seats")
    status, body = post_json("/api/scaffold", {"chapter": sample["chapter"], "problem": sample["problem"],
                                             "selected_topics": sample["required_topics"]})
    check("offline drill scaffold", status == 200 and len(body.get("blanks", [])) >= 2
          and "[空1:" in body["skeleton_code"] and "seats" in body["skeleton_code"])

    status, headers, body = get("/")
    html = body.decode("utf-8", errors="replace")
    csp = headers.get("Content-Security-Policy") or headers.get("content-security-policy") or ""
    import re as _re

    nonce_m = _re.search(r"'nonce-([A-Za-z0-9_-]{16,64})'", csp)
    nonce = nonce_m.group(1) if nonce_m else ""
    check("GET / serves strict nonce CSP page", status == 200 and bool(nonce) and "'unsafe-inline'" not in csp.split("style-src-attr")[0] and f'nonce="{nonce}"' in html, f"nonce_len={len(nonce)}")

    static_ok = True
    static_detail = []
    for asset_path in ("/favicon.ico", "/assets/app_icon.png", "/assets/tailwind.min.js", "/assets/highlight.min.js", "/assets/mermaid.min.js"):
        try:
            st, _h, asset_body = get(asset_path)
        except Exception as asset_exc:  # noqa: BLE001
            st, asset_body = 0, b""
            static_detail.append(f"{asset_path}=ERR({asset_exc})")
        else:
            static_detail.append(f"{asset_path}={st}/{len(asset_body)}")
        if st != 200 or len(asset_body) < 100:
            static_ok = False
    check("bundled static assets served (/favicon.ico + js)", static_ok, ", ".join(static_detail))

    status, _h, cfg_body = get("/api/config")
    cfg = json.loads(cfg_body.decode("utf-8"))
    check("/api/config responds sanitized config", status == 200 and isinstance(cfg, dict) and "api_key_masked" in cfg, f"keys={len(cfg) if isinstance(cfg, dict) else '?'}")

    status, body = post_json("/api/transfer", {"chapter": "第4章 循环结构", "problem": "输入一批正整数求和", "mode": "textbook"})
    check("/api/transfer textbook mode works", status == 200 and body.get("source_mode") == "textbook" and bool(body.get("exercise_id")), str(body.get("exercise_id")))

    status, body = post_json("/api/scaffold", {"chapter": "第4章 循环结构", "problem": "输入 n，求 1 到 n 的偶数和。"})
    check("/api/scaffold mock contract works", status == 200 and body.get("rejected") is False and "[空" in body.get("skeleton_code", "") and len(body.get("blanks", [])) >= 2, f"blanks={len(body.get('blanks', []))}")
    status, body = post_json("/api/check", {
        "chapter": "第4章 循环结构", "problem": "输入 n，求 1 到 n 的偶数和。",
        "skeleton_code": body["skeleton_code"],
        "answers": {"1": "i <= n", "2": "i % 2 == 0", "3": "sum += i"},
    })
    check("/api/check accepts the sample", status == 200 and body.get("all_passed") is True)
    status, body = post_json("/api/transfer", {
        "chapter": "第10章 函数与程序结构", "selected_topics": ["10.3"], "mode": "textbook",
    })
    check("drill stays in 10.3", status == 200 and body.get("topics") == ["10.3"] and "自编" in body.get("source_label", ""))
except Exception as exc:  # noqa: BLE001
    check("smoke flow completed without exception", False, f"{type(exc).__name__}: {exc}")
finally:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=5)
    except ProcessLookupError:
        proc.wait(timeout=5)
    log_fh.close()

if failures:
    print(f"[FAIL] [{label}] 冒烟失败 {len(failures)} 项：{failures}", flush=True)
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
            print(fh.read()[-2000:], flush=True)
    except OSError:
        pass
    sys.exit(1)
PYSMOKE
}

SMOKE_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/c-scaffold-unix-smoke-XXXXXX")"
trap 'rm -rf "$SMOKE_ROOT"' EXIT

if [ "$SKIP_SMOKE" -eq 1 ]; then
  echo "[3/4] 已指定 --skip-smoke，跳过独立可执行文件冒烟。"
else
  echo "[3/4] 独立可执行文件隔离冒烟（仅复制单个可执行文件到空目录）..."
  mkdir -p "$SMOKE_ROOT/isolated"
  cp "$BUILT_EXE" "$SMOKE_ROOT/isolated/C-Scaffold"
  chmod +x "$SMOKE_ROOT/isolated/C-Scaffold"
  run_smoke "$SMOKE_ROOT/isolated/C-Scaffold" "$SMOKE_ROOT/isolated" "isolated-exe"
fi

if [ "$NO_PACKAGE" -eq 1 ]; then
  echo "[4/4] 已指定 --no-package，跳过便携包组装（产物：$BUILT_EXE）。"
  exit 0
fi

echo "[4/4] 组装便携完整包（tar.gz）+ SHA256SUMS + RELEASE_NOTES..."
RELEASE_DIR="$ROOT_DIR/dist/release-$VERSION"
mkdir -p "$RELEASE_DIR"
PKG_ROOT="$SMOKE_ROOT/pkg"
BUNDLE_NAME="C-Scaffold-$VERSION"
BUNDLE_DIR="$PKG_ROOT/$BUNDLE_NAME"
STANDALONE_NAME="C-Scaffold-$VERSION-$PLATFORM_TAG"
ARCHIVE_NAME="${STANDALONE_NAME}.tar.gz"
STANDALONE_PATH="$RELEASE_DIR/$STANDALONE_NAME"
ARCHIVE_PATH="$RELEASE_DIR/$ARCHIVE_NAME"

mkdir -p "$BUNDLE_DIR/skills" "$BUNDLE_DIR/docs" "$BUNDLE_DIR/assets"
cp "$BUILT_EXE" "$BUNDLE_DIR/C-Scaffold"
chmod +x "$BUNDLE_DIR/C-Scaffold"
cp "$ROOT_DIR/.env.example" "$BUNDLE_DIR/.env.example"
cp "$ROOT_DIR/README.md" "$BUNDLE_DIR/README.md"
for doc in roadmap.md teaching-evaluation.md preview.png; do
  cp "$ROOT_DIR/docs/$doc" "$BUNDLE_DIR/docs/$doc"
done
cp "$ROOT_DIR/assets/app_icon.png" "$BUNDLE_DIR/assets/app_icon.png"
cp "$ROOT_DIR/LICENSE" "$BUNDLE_DIR/LICENSE"
cp "$ROOT_DIR/assets/mermaid.LICENSE.txt" "$BUNDLE_DIR/Mermaid-LICENSE.txt"
cp "$ROOT_DIR/assets/tailwind.LICENSE.txt" "$BUNDLE_DIR/Tailwind-LICENSE.txt"
cp "$ROOT_DIR/assets/highlight.LICENSE.txt" "$BUNDLE_DIR/Highlight-LICENSE.txt"
for skill in SKILL.md syllabus_rules.md examples.md check_and_transfer.md; do
  cp "$ROOT_DIR/skills/$skill" "$BUNDLE_DIR/skills/$skill"
done

tar -czf "$ARCHIVE_PATH" -C "$PKG_ROOT" "$BUNDLE_NAME"
cp "$BUILT_EXE" "$STANDALONE_PATH"
chmod +x "$STANDALONE_PATH"

if [ "$SKIP_SMOKE" -eq 0 ]; then
  echo "[4.5/4] 解压便携包到干净目录做端到端冒烟（校验外部 skills/ 与许可文件）..."
  mkdir -p "$SMOKE_ROOT/extracted"
  tar -xzf "$ARCHIVE_PATH" -C "$SMOKE_ROOT/extracted"
  EXTRACTED_BUNDLE="$SMOKE_ROOT/extracted/$BUNDLE_NAME"
  missing=0
  for rel in "skills/SKILL.md" "skills/syllabus_rules.md" "skills/examples.md" "skills/check_and_transfer.md" \
      ".env.example" "README.md" "docs/roadmap.md" "docs/teaching-evaluation.md" "docs/preview.png" "assets/app_icon.png" \
      "LICENSE" "Mermaid-LICENSE.txt" "Tailwind-LICENSE.txt" "Highlight-LICENSE.txt"; do
    if [ ! -f "$EXTRACTED_BUNDLE/$rel" ]; then
      echo "[FAIL] 便携包缺少文件：$rel" >&2
      missing=1
    fi
  done
  if [ "$missing" -ne 0 ]; then
    exit 1
  fi
  run_smoke "$EXTRACTED_BUNDLE/C-Scaffold" "$EXTRACTED_BUNDLE" "portable-tar"
fi

"$PYTHON" -X utf8 - "$RELEASE_DIR" "$ARCHIVE_NAME" "$STANDALONE_NAME" "$VERSION" "$PLATFORM_TAG" <<'PYNOTES'
import hashlib
import pathlib
import platform
import sys

release_dir = pathlib.Path(sys.argv[1])
archive_name, standalone_name, version, platform_tag = sys.argv[2:6]


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


archive_hash = sha256(release_dir / archive_name)
standalone_hash = sha256(release_dir / standalone_name)
sums_name = f"SHA256SUMS-{platform_tag}.txt"
notes_name = f"RELEASE_NOTES-{platform_tag}.md"
(release_dir / sums_name).write_text(
    f"{archive_hash}  {archive_name}\n{standalone_hash}  {standalone_name}\n", encoding="utf-8", newline="\n"
)

archive_mb = round((release_dir / archive_name).stat().st_size / (1024 * 1024), 1)
standalone_mb = round((release_dir / standalone_name).stat().st_size / (1024 * 1024), 1)

if platform_tag.startswith("linux"):
    libc = " ".join(platform.libc_ver()).strip() or "未知 libc"
    platform_note = (
        f"> 本包的构建环境为 {platform_tag}，使用 {libc}。建议在相同架构、相同或更新版本的运行库上使用。"
        "其他平台可按 README 从源码运行。"
    )
elif platform_tag.startswith("macos"):
    platform_note = (
        "> 该可执行文件由 PyInstaller 在 macOS 上构建，仅适用于 " + platform_tag + " 架构；未做 Apple 开发者签名与公证，"
        "首次运行请核验来源与 SHA-256，并参考 macOS「隐私与安全性」中的系统提示。"
    )
else:
    platform_note = "> 该可执行文件由 PyInstaller 在 " + platform_tag + " 平台构建，仅适用于对应操作系统与 CPU 架构。"

notes = f"""## C语起手式（C-Scaffold）{version}（{platform_tag}）

面向大一 C99 初学者的**「白话思路 → 思维脚手架」**桌面工作台。无需安装 Python。

### 下载说明（二选一）

| 发行包 | 大小 | 适用场景 |
| :--- | :---: | :--- |
| **`{archive_name}`**（推荐） | {archive_mb} MB | 解压后在终端执行 `./C-Scaffold` 启动。附带配置示例与可编辑的 `skills/` 规则目录。 |
| **`{standalone_name}`** | {standalone_mb} MB | 单文件可执行程序，`chmod +x` 后执行 `./{standalone_name}` 启动。可在「API 接入」中配置模型或开启离线演示。 |

{platform_note}

### 本次更新

- 离线模式新增 11 道按章练习。带入迁移题前可以看到本题能否离线核查。
- 用同一浏览器配置和地址重开工作台，可继续最近一次练习，保留填写内容、有效点评和换题进度。在共用电脑上离开前，请分别清除练习、草稿和错题本。
- 同范围连续练习优先推荐未见题。错题按章节、题目和所选细则分别记录，第一次订正通过后进入「待巩固」。
- 智谱 `glm-4-flash` 生成的代码会检查关键空位。核查时由模型独立推断候选写法，工作台在本地比对。无法可靠判断时提示核查未完成，本次不计错。AI 迁移会拦截部分改变原题算法和难度的变式。
- Windows 编译器探测和语法检查分别限时 3 秒和 5 秒。超时后回收本次任务及其派生进程。

**教学提醒**　真实模型评测仍发现生成失败、判错和迁移题难度偏高的情况。请结合原题、测试输入和编译结果复核，不要依赖 AI 自动评分。样本和限制见便携包中的 `docs/teaching-evaluation.md`。

### 文件校验（SHA-256）

```text
{archive_hash}  {archive_name}
{standalone_hash}  {standalone_name}
```
"""
(release_dir / notes_name).write_text(notes, encoding="utf-8", newline="\n")
if version != "v0.7.3":
    print(f"[WARN] {notes_name} 模板仍为 v0.7.3 文案，请确认发布说明与 {version} 匹配", file=sys.stderr)
print(f"[PASS] {sums_name} / {notes_name} 已生成：{release_dir}")
PYNOTES

SIZE_MB="$("$PYTHON" -c "import os,sys; print(round(os.path.getsize(sys.argv[1])/1048576, 1))" "$STANDALONE_PATH")"
echo ""
echo "============================================================"
if [ "$SKIP_SMOKE" -eq 1 ]; then
  echo "  Release $VERSION ($PLATFORM_TAG) 打包完成，已跳过冒烟验证。"
else
  echo "  Release $VERSION ($PLATFORM_TAG) 打包与冒烟验证全部完成！"
fi
echo "  独立可执行文件：$STANDALONE_PATH（${SIZE_MB} MB）"
echo "  便携完整包    ：$ARCHIVE_PATH"
echo "  目录          ：$RELEASE_DIR"
echo "============================================================"
