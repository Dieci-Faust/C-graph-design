"""本机 POSIX 编译器（gcc）的真实 L2 语法体检与超时进程组清理验证。

用法（POSIX，需本机已安装 gcc 与 pgrep/pkill）：
  python -X utf8 scripts/verify_l2_gcc.py
Windows、缺少 gcc 或实际为 clang（如 macOS /usr/bin/gcc）时默认跳过；传入 --require-gcc 则失败。
"""
from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ARG_PARSER = argparse.ArgumentParser(description="真实 gcc L2 语法体检与超时进程组清理验证（POSIX）")
ARG_PARSER.add_argument("--require-gcc", action="store_true", help="缺少 GCC 或测试环境时失败，供 Linux CI 使用")
ARGS = ARG_PARSER.parse_args()


def unavailable(message: str) -> None:
    if ARGS.require_gcc and os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::error title=GCC preflight::{message}")
    print(("[FAIL] " if ARGS.require_gcc else "[SKIP] ") + message)
    sys.exit(1 if ARGS.require_gcc else 0)

REPO = Path(__file__).resolve().parent.parent
os.chdir(REPO)
sys.path.insert(0, str(REPO))
os.environ["MOCK_MODE"] = "true"

if os.name == "nt":
    unavailable("仅支持 POSIX（Linux/macOS），Windows 请在 MinGW 环境下另行验证。")

PGREP = shutil.which("pgrep") or ""
PKILL = shutil.which("pkill") or ""
SLEEP_BIN = shutil.which("sleep")
if not (PGREP and PKILL and SLEEP_BIN):
    unavailable("缺少 pgrep/pkill 或 sleep，无法检查孤儿进程。")

from fastapi.testclient import TestClient  # noqa: E402
from backend import main as m  # noqa: E402
from backend.practice_cases import PRACTICE_CASES  # noqa: E402

results: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, bool(cond), detail))
    if not cond and os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::error title=GCC regression::{name}")
    print(("PASS " if cond else "FAIL ") + name + (f" | {detail}" if detail else ""))


# --- 1. compiler discovery -------------------------------------------------
if ARGS.require_gcc:
    # 专项测试显式选择 GCC。CI 镜像可能在系统 GCC 之前提供另一套 Clang。
    # 只改变本测试进程的搜索顺序，仍通过应用自身的路径筛选和实际类型探测。
    gcc = shutil.which("gcc")
    if gcc and os.path.isabs(gcc):
        os.environ["PATH"] = os.path.dirname(gcc) + os.pathsep + os.environ.get("PATH", "")
name, path = m._find_safe_compiler()
if name != "gcc" or not path:
    unavailable(f"未在安全 PATH 中找到 gcc（当前 name={name!r}）。")
kind = m._probe_compiler_kind(path, name)
if kind != "gcc":
    unavailable(f"探测到编译器实际类型为 {kind!r}，本脚本仅针对 gcc 实测。")

# --- 2. direct compile scenarios ------------------------------------------
good = '#include <stdio.h>\nint main(void) { int x = 0; scanf("%d", &x); printf("%d\\n", x * 2); return 0; }'
checked, cname, diags, has_err = m._run_local_c_syntax_check_impl(good)
check("valid C99 compiles clean", checked and cname == "gcc" and not has_err and not m._has_compiler_errors(diags), f"diags={diags}")

warn_only = "int main(void) { int unused_var; return 0; }"
checked, cname, diags, has_err = m._run_local_c_syntax_check_impl(warn_only)
check(
    "warning-only not treated as error",
    checked and not has_err and any("warning:" in d for d in diags) and not m._has_compiler_errors(diags),
    f"diags={diags}",
)
ap, _ = m._apply_compiler_error_guard(True, "ok", checked, cname, diags, compiler_failed=has_err)
check("guard keeps pass on warning-only", ap is True)

bad = "int main(void) { int x = ; return x; }"
checked, cname, diags, has_err = m._run_local_c_syntax_check_impl(bad)
check("syntax error detected by real gcc", checked and has_err and m._has_compiler_errors(diags), f"diags={diags[:2]}")
ap, summary = m._apply_compiler_error_guard(True, "ok", checked, cname, diags, compiler_failed=has_err)
check("guard blocks all_passed on real error", ap is False and "gcc" in summary, summary)

leak = '#include <stdio.h>\nint main(void){ printf("%d", nope); return 0; }'
_, _, diags2, _ = m._run_local_c_syntax_check_impl(leak)
check("diagnostics contain no host abs path", all("/usr/" not in d and "/tmp/" not in d for d in diags2), f"diags={diags2[:2]}")

rej = {
    "include outside whitelist": '#include "/etc/passwd"\nint main(void){return 0;}',
    "unistd.h not whitelisted": "#include <unistd.h>\nint main(void){return 0;}",
    "pragma operator": '_Pragma("GCC error \\"x\\"")\nint main(void){return 0;}',
    "exponential macro bomb": "#define E(x) ((x) + (x))\nint main(void){return E(E(E(E(E(E(E(E(E(E(E(E(E(E(E(E(1))))))))))))))));}",
}
for label, src in rej.items():
    checked, cname, diags, has_err = m._run_local_c_syntax_check_impl(src)
    check(f"policy blocks {label}", checked and cname == "policy-guard" and has_err and "error:" in (diags[0] if diags else ""), f"{cname} {diags[:1]}")
multi = '#include <stdio.h>\n#include <stdlib.h>\n#include <math.h>\n#include <stdbool.h>\nint main(void){ bool ok = true; double r = sqrt(4.0); printf("%.1f %d\\n", r, ok); return 0; }'
checked, cname, diags, has_err = m._run_local_c_syntax_check_impl(multi)
check("whitelisted std headers compile via gcc", checked and cname == "gcc" and not has_err, f"diags={diags[:2]}")

# --- 3. /api/check through TestClient with real gcc (mock mode) -----------
client = TestClient(m.app, base_url="http://127.0.0.1")
arr_case = next(c for c in PRACTICE_CASES if c["chapter"] == "第7章 数组")
payload = {
    "chapter": arr_case["chapter"],
    "selected_topics": arr_case["required_topics"],
    "problem": arr_case["problem"],
    "skeleton_code": arr_case["skeleton_code"],
    "answers": {"1": "i < size", "2": "values[0]", "3": "values[i] > largest"},
}
r = client.post("/api/check", json=payload)
body = r.json()
check(
    "API practice-rule + real gcc all_passed",
    r.status_code == 200 and body.get("all_passed") is True and body.get("compiler_checked") is True and body.get("compiler_name") == "gcc" and body.get("check_source") == "practice-rule",
    f"status={r.status_code} all_passed={body.get('all_passed')} checked={body.get('compiler_checked')} name={body.get('compiler_name')} diags={body.get('compiler_diagnostics')}",
)

custom_skel = '#include <stdio.h>\n\nint main(void) {\n    int n;\n    scanf("%d", &n);\n    int result = /* [空1: 用 n 计算两倍] */ ______;\n    printf("%d\\n", result);\n    return 0;\n}\n'
custom = {"chapter": "第4章 循环结构", "selected_topics": None, "problem": "读入整数并输出其两倍", "skeleton_code": custom_skel, "answers": {"1": "n * 2"}}
r2 = client.post("/api/check", json=custom)
b2 = r2.json()
check(
    "API generic path runs real gcc (valid code)",
    r2.status_code == 200 and b2.get("compiler_checked") is True and b2.get("compiler_name") == "gcc" and not b2.get("compiler_diagnostics"),
    f"status={r2.status_code} checked={b2.get('compiler_checked')} name={b2.get('compiler_name')} diags={b2.get('compiler_diagnostics')}",
)

custom_bad = dict(custom, answers={"1": "n *"})
r3 = client.post("/api/check", json=custom_bad)
b3 = r3.json()
check(
    "API generic path surfaces real gcc error",
    r3.status_code == 200 and b3.get("compiler_checked") is True and b3.get("compiler_name") == "gcc" and any("error:" in d for d in b3.get("compiler_diagnostics", [])) and b3.get("all_passed") is False,
    f"status={r3.status_code} diags={b3.get('compiler_diagnostics')} summary={b3.get('summary','')[:80]}",
)

orig_path = os.environ.get("PATH", "")
empty_dir: Path | None = None
try:
    empty_dir = Path(tempfile.mkdtemp(prefix="cs_empty_bin_"))
    os.environ["PATH"] = str(empty_dir)
    found = m._find_safe_compiler()
    r4 = client.post("/api/check", json=custom)
    b4 = r4.json()
    check("no compiler -> graceful skip", found == ("", "") and b4.get("compiler_checked") is False and b4.get("compiler_diagnostics") == [], f"found={found} checked={b4.get('compiler_checked')}")
finally:
    os.environ["PATH"] = orig_path
    if empty_dir is not None:
        shutil.rmtree(empty_dir, ignore_errors=True)

# --- 4. timeout + process-tree kill with fake hung compiler ---------------
fake_bin = Path(tempfile.mkdtemp(prefix="cs_fake_compiler_")).resolve()
fake_gcc = fake_bin / "gcc"
# 唯一的绝对路径 + 完整命令行匹配，避免探测或清理系统中无关的 sleep 进程。
# 显式后台启动并 wait，避免 sh 对最后一条命令做 exec 优化而根本没创建子进程。
# BusyBox 等多命令程序按 argv[0] 的文件名选择命令。用唯一目录隔离，保留 sleep 原名。
test_sleep = fake_bin / "sleep"
test_sleep.symlink_to(os.path.abspath(SLEEP_BIN))
pid_file = fake_bin / "child.pid"
fake_gcc.write_text(
    "#!/bin/sh\n"
    f"{shlex.quote(str(test_sleep))} 61 </dev/null >/dev/null 2>&1 &\n"
    f'echo "$!" >> {shlex.quote(str(pid_file))}\n'
    'wait "$!"\n',
    encoding="utf-8",
)
fake_gcc.chmod(0o755)
_SLEEP_PATTERN = re.escape(str(test_sleep)) + " 61"


def test_sleep_pids(*, cleanup: bool = False) -> list[str]:
    proc = subprocess.run(
        [PKILL if cleanup else PGREP, "-f", "-x", _SLEEP_PATTERN],
        capture_output=True, text=True, timeout=5,
    )
    # 1 表示无匹配；不能把命令自身的异常误当成「无残留」。
    if proc.returncode not in (0, 1):
        raise RuntimeError(f"检查测试子进程失败：{proc.stderr}")
    return proc.stdout.splitlines()


try:
    # 先确认监测工具能看到活着的测试进程，避免把匹配失败当成成功清理。
    with subprocess.Popen([str(test_sleep), "61"]) as sleeper:
        try:
            if str(sleeper.pid) not in test_sleep_pids() or sleeper.poll() is not None:
                if os.environ.get("GITHUB_ACTIONS") == "true":
                    print("::error title=GCC preflight::无法用 pgrep 识别本次测试的 sleep 子进程。")
                raise RuntimeError("无法用 pgrep 识别本次测试的 sleep 子进程。")
        finally:
            if sleeper.poll() is None:
                sleeper.kill()

    os.environ["PATH"] = str(fake_bin)
    m._COMPILER_KIND_CACHE.clear()
    t0 = time.monotonic()
    found = m._find_safe_compiler()
    check("fake compiler found", bool(found[1]) and Path(found[1]).resolve() == fake_gcc.resolve(), f"found={found}")
    probe_kind = m._probe_compiler_kind(str(fake_gcc), "timeout-fallback")
    probe_elapsed = time.monotonic() - t0
    probe_cached = str(fake_gcc) in m._COMPILER_KIND_CACHE
    probe_children = pid_file.read_text(encoding="ascii").splitlines() if pid_file.exists() else []
    time.sleep(0.3)
    leftover_after_probe = test_sleep_pids()
    if leftover_after_probe:
        test_sleep_pids(cleanup=True)

    t1 = time.monotonic()
    checked, cname, diags, has_err = m._run_local_c_syntax_check_impl("int main(void){return 0;}")
    run_elapsed = time.monotonic() - t1
    time.sleep(0.3)
    leftover_after_run = test_sleep_pids()
    run_children = pid_file.read_text(encoding="ascii").splitlines()[len(probe_children):] if pid_file.exists() else []
    check(
        "hung compiler compile times out and is skipped",
        checked is False and cname == "" and diags == [] and has_err is False and 4.0 <= run_elapsed <= 12.0,
        f"elapsed={run_elapsed:.2f}s result={(checked, cname, diags, has_err)}",
    )
    check(
        "process-tree kill leaves no orphan sleep after compile timeout",
        bool(run_children) and not leftover_after_run,
        f"children={run_children} leftover={leftover_after_run}",
    )
    check(
        "probe timeout (~3s) leaves no orphan sleep and skips cache",
        probe_kind == "timeout-fallback"
        and 2.0 <= probe_elapsed <= 6.0
        and not probe_cached
        and bool(probe_children)
        and not leftover_after_probe,
        f"probe_elapsed={probe_elapsed:.2f}s kind={probe_kind} cached={probe_cached} children={probe_children} leftover_after_probe={leftover_after_probe}",
    )
finally:
    os.environ["PATH"] = orig_path
    m._COMPILER_KIND_CACHE.clear()
    if test_sleep_pids():
        test_sleep_pids(cleanup=True)
    shutil.rmtree(fake_bin, ignore_errors=True)

failed = [r for r in results if not r[1]]
print(f"\n=== real-gcc L2: {len(results) - len(failed)}/{len(results)} passed ===")
sys.exit(1 if failed else 0)
