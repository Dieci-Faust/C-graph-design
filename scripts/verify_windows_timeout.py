"""Windows 实机超时回归。使用本地 Python 创建有子进程的测试编译器，无需安装 GCC。"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

if os.name == "nt":
    import _winapi

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    with patch("dotenv.load_dotenv", return_value=False):
        from backend import main


# 让编译器驱动和后代都持有输出管道。第三种情形中，驱动先退出，子进程仍未关闭管道。
# 使用系统解释器，避免在 venv 下启动额外的转发进程；测试完成前通过握手文件确认可观测性。
_FIXTURE = """
import os, subprocess, sys, time
from pathlib import Path

folder = Path(__file__).parent
mode, args = sys.argv[1], sys.argv[2:]
if mode == 'syntax' and args == ['--version']:
    print('gcc test driver')
    sys.exit(0)
if mode == 'syntax':
    assert '-fsyntax-only' in args and sys.stdin.read() == 'int value;'
else:
    assert args == ['--version']
    print('gcc test driver', flush=True)

child = subprocess.Popen(
    [sys.executable, '-I', '-S', '-c', 'import time; time.sleep(20)'],
    stdin=subprocess.DEVNULL, stdout=sys.stdout, stderr=sys.stderr,
)
pids = folder / 'driver.tmp'
pids.write_text(f'{os.getppid()} {os.getpid()} {child.pid}', encoding='ascii')
pids.rename(folder / 'driver.pid')
if mode == 'early_exit':
    deadline = time.monotonic() + 2.0
    while not (folder / 'observed').exists() and time.monotonic() < deadline:
        time.sleep(0.01)
else:
    child.wait(timeout=22)
"""


@unittest.skipUnless(os.name == "nt", "Windows 专项")
class WindowsTimeoutTests(unittest.TestCase):
    def _exercise(self, mode: str, timeout: float) -> None:
        python = Path(sys._base_executable)
        with tempfile.TemporaryDirectory(prefix="C Scaffold timeout ") as tmp:
            folder = Path(tmp)
            driver = folder / "driver.cmd"
            driver.write_text(
                f'@echo off\n"{python.name}" -I -S "%~dp0fixture.py" {mode} %*\n',
                encoding="ascii",
            )
            (folder / "fixture.py").write_text(_FIXTURE, encoding="ascii")
            pid_file = folder / "driver.pid"
            self.addCleanup(main._COMPILER_KIND_CACHE.pop, str(driver), None)
            self.addCleanup(main._COMPILER_KIND_META.pop, str(driver), None)

            def run() -> object:
                if mode != "syntax":
                    return main._probe_compiler_kind(str(driver), "fallback")
                # 只替换查找结果，编译器探测、Popen、管道及进程组均走应用原路径。
                with patch.object(main, "_find_safe_compiler", return_value=("gcc", str(driver))):
                    return main._run_local_c_syntax_check_impl("int value;")

            with patch.dict(os.environ, {"PATH": str(python.parent) + os.pathsep + os.environ["PATH"]}):
                with ThreadPoolExecutor(max_workers=1) as pool:
                    # 同一解释器启动、但不属于本次编译任务的对照进程必须继续存活。
                    control = subprocess.Popen(
                        [str(python), "-I", "-S", "-c", "import time; time.sleep(20)"],
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                    handles: list[int] = []
                    try:
                        started = time.monotonic()
                        future = pool.submit(run)
                        while not pid_file.exists() and not future.done() and time.monotonic() - started < timeout:
                            time.sleep(0.01)
                        self.assertTrue(pid_file.exists(), f"{mode}: 测试驱动没有启动，请检查编译器隔离设置")
                        for pid in map(int, pid_file.read_text(encoding="ascii").split()):
                            # 仅跟踪本次启动时打开的句柄，不按名称或已退出的 PID 查杀。
                            handle = _winapi.OpenProcess(0x00100001, False, pid)  # SYNCHRONIZE | PROCESS_TERMINATE
                            handles.append(handle)
                            self.assertEqual(_winapi.WaitForSingleObject(handle, 0), _winapi.WAIT_TIMEOUT)
                        self.assertEqual(len(handles), 3)
                        (folder / "observed").touch()
                        if mode == "early_exit":
                            self.assertEqual(_winapi.WaitForSingleObject(handles[0], 1800), _winapi.WAIT_OBJECT_0)
                            self.assertEqual(_winapi.WaitForSingleObject(handles[-1], 0), _winapi.WAIT_TIMEOUT)
                        result = future.result(timeout=timeout + 3.0)
                        elapsed = time.monotonic() - started
                        self.assertTrue(timeout - 0.3 <= elapsed <= timeout + 3.0, f"耗时 {elapsed:.2f} 秒")
                        if mode == "syntax":
                            self.assertEqual(result, (False, "", [], False))
                            self.assertEqual(main._COMPILER_KIND_CACHE.get(str(driver)), "gcc")
                        else:
                            self.assertEqual(result, "fallback")
                            self.assertNotIn(str(driver), main._COMPILER_KIND_CACHE)
                        for handle in handles:
                            self.assertEqual(_winapi.WaitForSingleObject(handle, 1000), _winapi.WAIT_OBJECT_0)
                        self.assertIsNone(control.poll())
                        print(f"[PASS] {mode}: {elapsed:.2f}s，驱动及后代均已退出，对照进程未受影响", flush=True)
                    finally:
                        for handle in handles:
                            try:
                                if _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT:
                                    _winapi.TerminateProcess(handle, 1)
                                    _winapi.WaitForSingleObject(handle, 2000)
                            finally:
                                _winapi.CloseHandle(handle)
                        control.kill()
                        control.wait(timeout=2.0)

    def test_probe_timeout(self) -> None:
        self._exercise("probe", 3.0)

    def test_syntax_timeout(self) -> None:
        self._exercise("syntax", 5.0)

    def test_inherited_pipe_after_driver_exit(self) -> None:
        self._exercise("early_exit", 3.0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-windows", action="store_true", help="非 Windows 平台返回非零状态")
    if parser.parse_args().require_windows and os.name != "nt":
        parser.error("该专项需要 Windows")
    unittest.main(argv=[sys.argv[0]])
