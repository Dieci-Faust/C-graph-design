"""离线验证桌面启动复用、通道错误分类与评测结果。无需模型密钥或公网。"""

from __future__ import annotations

import asyncio
import contextlib
import http.server
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
with patch("dotenv.load_dotenv"):
    import launcher
    from backend import main as app
    from scripts import benchmark_stability as bench


class LauncherTests(unittest.TestCase):
    def test_reuse_requires_healthy_matching_version_and_installation(self) -> None:
        health = {
            "service": "c-scaffold",
            "status": "ok",
            "version": app.APP_VERSION,
            "installation_id": app.INSTALLATION_ID,
        }
        for changes in ({}, {"version": "0.0.0"}, {"installation_id": "other"}, {"status": "starting"}):
            with self.subTest(changes=changes), patch.object(launcher._LOCAL_OPENER, "open") as fetch:
                res = fetch.return_value.__enter__.return_value
                res.status = 200
                res.read.return_value = json.dumps({**health, **changes}).encode()
                self.assertEqual(launcher.is_c_scaffold_running(8000), not changes)

    def test_port_hint_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "port"
            with patch.object(launcher, "_port_hint_path", return_value=path):
                for bad in ("", "abc", "7999", "8021"):
                    path.write_text(bad, encoding="ascii")
                    self.assertEqual(launcher._read_port_hint(8000), 8000)
                launcher._remember_port(8000, 8010)
                self.assertEqual(launcher._read_port_hint(8000), 8010)
                self.assertEqual(launcher._read_port_hint(65535), 65535)

    def test_busy_port_reuse_and_restart(self) -> None:
        # 用独立源码和用户缓存，验证真实启动全程不读写使用者的 .env 或端口记录。
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as sockets:
            root = Path(tmp)
            shutil.copy2(ROOT / "launcher.py", root)
            (root / "backend").mkdir()
            for src in (ROOT / "backend").glob("*.py"):
                shutil.copy2(src, root / "backend")
            env = {k: v for k, v in os.environ.items() if not k.startswith(("PRIMARY_", "BACKUP_"))}
            env.update(
                MOCK_MODE="true", HOME=tmp, USERPROFILE=tmp, LOCALAPPDATA=tmp, XDG_CACHE_HOME=tmp,
                PYTHONUTF8="1", PYTHONPATH="",
            )
            # 确保完整的避让范围可用，避免首选端口恰好是 65535。
            for _ in range(8):
                busy = sockets.enter_context(socket.socket())
                busy.bind(("127.0.0.1", 0))
                preferred = busy.getsockname()[1]
                if preferred <= 65515:
                    break
            else:
                self.fail("无法获得可验证端口避让的临时端口")
            busy.listen(8)
            command = [sys.executable, "-u", "launcher.py", "--port", str(preferred), "--no-browser"]
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def wait_until_ready(proc: subprocess.Popen) -> int:
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline and proc.poll() is None:
                    files = list(root.rglob(f"*-{preferred}.port"))
                    if files:
                        actual = int(files[0].read_text(encoding="ascii"))
                        self.assertTrue(preferred < actual <= min(65535, preferred + 20))
                        try:
                            with opener.open(f"http://127.0.0.1:{actual}/api/health", timeout=0.5) as response:
                                info = json.load(response)
                            self.assertTrue(info["mock_mode"])
                            self.assertEqual(info["version"], app.APP_VERSION)
                            return actual
                        except OSError:
                            pass
                    time.sleep(0.1)
                self.fail(f"启动失败，进程退出码 {proc.poll()}")

            def start() -> subprocess.Popen:
                return subprocess.Popen(
                    command, cwd=tmp, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                )

            last_port = None
            for _ in range(2):
                with start() as server:
                    try:
                        actual = wait_until_ready(server)
                        if last_port is not None:
                            self.assertEqual(last_port, actual)
                        last_port = actual
                        again = subprocess.run(
                            command, cwd=tmp, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, encoding="utf-8", timeout=15, check=True,
                        )
                        self.assertIn(f"127.0.0.1:{actual}", again.stdout)
                        self.assertIn("已在", again.stdout)
                        self.assertIsNone(server.poll())
                    finally:
                        if server.poll() is None:
                            server.terminate()
                        try:
                            server.communicate(timeout=8)
                        except subprocess.TimeoutExpired:
                            server.kill()
                            server.communicate()
                busy.close()  # 第二轮首选端口已释放，仍需保留原浏览器地址

    def test_explicit_port_reset_and_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, socket.socket() as busy, contextlib.ExitStack() as stack:
            busy.bind(("127.0.0.1", 0))
            port = busy.getsockname()[1]
            if port == 65535:
                self.skipTest("端口上限没有避让空间")
            path = Path(tmp) / "test.port"
            stack.enter_context(patch.object(launcher, "_port_hint_path", return_value=path))
            stack.enter_context(patch.object(launcher, "is_c_scaffold_running", return_value=False))
            stack.enter_context(patch.object(launcher, "_configure_stdio_utf8"))
            stack.enter_context(patch.object(launcher, "set_console_title"))
            stack.enter_context(patch.object(launcher, "print_banner"))
            stack.enter_context(patch.object(sys, "argv", ["launcher", "--port", str(port), "--reset-port", "--no-browser"]))
            stack.enter_context(patch.dict(os.environ, {"MOCK_MODE": "true"}))
            run = stack.enter_context(patch.object(launcher.uvicorn.Server, "run"))
            launcher._remember_port(port, port + 1)
            with self.assertRaises(SystemExit) as failure, contextlib.redirect_stderr(io.StringIO()):
                launcher.run()
            self.assertEqual(failure.exception.code, 2)
            self.assertEqual(launcher._read_port_hint(port), port + 1)
            run.assert_not_called()
            busy.close()
            with contextlib.redirect_stdout(io.StringIO()):
                launcher.run()
            run.assert_called_once()
            self.assertEqual(launcher._read_port_hint(port), port)


class LocalModelTests(unittest.TestCase):
    def test_loopback_works_with_http_proxy(self) -> None:
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_POST(self) -> None:
                self.rfile.read(int(self.headers["Content-Length"]))
                if self.path != "/v1/chat/completions":
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"choices":[{"index":0,"message":{"role":"assistant","content":"OK"}}]}')

        # 代理同样指向本机。若请求经代理转发，路径会变成绝对 URL，测试服务将拒绝。
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            base = f"http://127.0.0.1:{server.server_port}"
            proxy_env = {"http_proxy": base, "HTTP_PROXY": base, "no_proxy": "", "NO_PROXY": ""}
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.dict(os.environ, proxy_env), TestClient(app.app, base_url="http://127.0.0.1") as client:
                    r = client.post("/api/config/test", json={"base_url": base + "/v1", "model": "local"})
                    self.assertTrue(r.json()["ok"], r.text)
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_only_local_models_skip_proxy_configuration(self) -> None:
        with patch.object(app.httpx, "AsyncClient") as factory:
            for host in ("127.0.0.1", "localhost", "[::1]", "example.invalid"):
                app._provider_http_client(f"http://{host}:11434/v1", 12)
                factory.assert_called_with(follow_redirects=False, timeout=12, trust_env=host == "example.invalid")


class ProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.primary = app.ProviderConfig("primary", "fixture", "https://example.invalid/v1", "test")
        self.backup = app.ProviderConfig("backup", "fixture", "https://backup.invalid/v1", "test")
        self.client = TestClient(app.app, base_url="http://127.0.0.1")
        self.addCleanup(self.client.close)
        self.problem = {"chapter": "第4章 循环结构", "problem": "求偶数和"}
        self.config = {"base_url": self.primary.base_url, "model": self.primary.model, "api_key": "fixture"}
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(os.environ, {"MOCK_MODE": "false"}))
        stack.enter_context(patch.object(app, "get_configured_providers", return_value=[self.primary]))
        stack.enter_context(patch.object(app, "_persist_env_updates"))
        self.sdk = stack.enter_context(patch.object(app, "AsyncOpenAI"))

    def test_dns_error_does_not_trigger_repair_or_claim_bad_model_output(self) -> None:
        check = {
            **self.problem,
            "skeleton_code": "int main(void){int a=/* [空1: 初值] */ ______;return 0;}",
            "answers": {"1": "0"},
        }
        for route, payload in (
            ("scaffold", self.problem), ("check", check), ("transfer", {**self.problem, "mode": "ai"}),
        ):
            with self.subTest(route=route), patch.object(
                app, "_run_compiler_check_async", return_value=(False, "", [], False)
            ), patch.object(socket, "getaddrinfo", side_effect=socket.gaierror("offline")) as lookup:
                response = self.client.post(f"/api/{route}", json=payload)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["error"], "ALL_PROVIDERS_FAILED")
                self.assertIn("域名", response.json()["message"])
                self.assertEqual(lookup.call_count, 1)
                self.sdk.assert_not_called()

    def test_dns_timeout_is_classified_on_python_310_and_later(self) -> None:
        with patch.object(socket, "getaddrinfo", side_effect=asyncio.TimeoutError()):
            response = self.client.post("/api/config/test", json=self.config)
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.json()["ok"])
            self.assertIn("解析超时", response.json()["message"])
            self.assertEqual(self.client.post("/api/config", json=self.config).status_code, 200)
            self.sdk.assert_not_called()

    def test_connectivity_requires_nonempty_text(self) -> None:
        chat = self.sdk.return_value.__aenter__.return_value.chat.completions
        for content in ("", "  ", None, [], "OK"):
            with self.subTest(content=content), patch.object(
                app, "_validate_outbound_url_runtime", return_value=(True, 200, "")
            ):
                choice = SimpleNamespace(message=SimpleNamespace(content=content))
                chat.create = AsyncMock(return_value=SimpleNamespace(choices=[choice]))
                response = self.client.post("/api/config/test", json=self.config)
                self.assertEqual(response.json()["ok"], content == "OK")

    def test_public_prompt_budget_with_maximum_length_chinese_problem(self) -> None:
        system = app.load_system_prompt()
        problem = "题" * app.MAX_PROBLEM_LENGTH
        for ch in app.CHAPTER_DEFINITIONS:
            ids = [t["id"] for t in ch["topics"]]
            for size in range(1, len(ids) + 1):
                for selection in combinations(ids, size):
                    selected, excluded = app.resolve_selected_topics(ch["name"], list(selection))
                    message = app._scaffold_user_message(ch["name"], problem, selected, excluded)
                    self.assertIn(problem, message)
                    self.assertLessEqual(len(system) + len(message), 16000, selection)

    def test_rate_limit_wait_hint(self) -> None:
        limited = RuntimeError("429")
        limited.response = SimpleNamespace(headers={"Retry-After": "79"})
        check = {
            **self.problem,
            "skeleton_code": "int main(void){int a=/* [空1: 初值] */ ______;return 0;}",
            "answers": {"1": "0"},
        }
        for route, method, payload in (
            ("scaffold", "call_single_provider", self.problem),
            ("check", "call_provider_for_check", check),
            ("transfer", "call_provider_for_transfer", {**self.problem, "mode": "ai"}),
        ):
            with self.subTest(route=route), patch.object(
                app, "_run_compiler_check_async", return_value=(False, "", [], False)
            ), patch.object(app, method, side_effect=limited):
                response = self.client.post(f"/api/{route}", json=payload)
                self.assertEqual(response.status_code, 429)
                self.assertEqual(response.headers["Retry-After"], "79")
                self.assertIn("79 秒", response.json()["message"])
        limited.response.headers["Retry-After"] = "Wed, 01 Jan 2025 00:00:00 GMT"
        with patch.object(app.time, "time", return_value=1735689570):
            self.assertEqual(app._retry_after_seconds(limited), 30)
        limited.response.headers["Retry-After"] = "n/a"
        self.assertEqual(app._retry_after_seconds(limited), 0)

    def test_total_attempts_and_pass_at_two(self) -> None:
        sample = app.build_mock_response(**self.problem)
        case = bench.load_suite_cases("quick")[0]
        for failures in ([], [ConnectionError()], [ValueError(), ValueError()]):
            with self.subTest(failures=len(failures)), patch.object(
                app, "get_configured_providers", return_value=[self.primary, self.backup]
            ), patch.object(app, "call_single_provider", side_effect=[*failures, sample]) as call:
                response = self.client.post("/api/scaffold", json=self.problem)
                self.assertEqual(response.headers["X-Attempts"], "1")
                self.assertEqual(int(response.headers["X-Total-Attempts"]), call.call_count)
                record = bench._evaluate_single_response(response, False, 1.0)
                record.update(case_id=case["id"], chapter=case["chapter"], expect_reject=False)
                report = bench.summarize_records("quick", 1, [case], [record], "fixture")
                self.assertEqual(report["summary"]["normal_pass_at_1_rate"], 0 if failures else 100)
                self.assertEqual(report["summary"]["normal_final_pass_rate"], 100)
                expected = 0 if len(failures) >= 2 else 100
                self.assertEqual(report["summary"]["normal_pass_at_2_rate"], expected)
                for group in ("per_case", "by_chapter"):
                    self.assertEqual(report[group][0]["pass_at_2_rate"], expected)

    def test_mock_benchmark_fails_on_http_errors_and_saves_report(self) -> None:
        fail = SimpleNamespace(status_code=503, headers={}, json=lambda: {"error": "UNAVAILABLE"})
        with tempfile.TemporaryDirectory() as out:
            argv = ["benchmark_stability.py", "--suite", "quick", "--runs", "1", "--mock", "--out-dir", out]
            with (
                patch.object(sys, "argv", argv),
                patch.object(bench.client, "post", return_value=fail),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(bench.main(), 4)
            report = json.loads(next(Path(out).glob("*.json")).read_text(encoding="utf-8"))
            self.assertTrue(report["records"])
            self.assertTrue(all(not row["passed"] for row in report["records"]))

    def test_pass_at_two_regression_and_legacy_reports(self) -> None:
        row = {"id": "one", "pass_rate": 100, "pass_at_1_rate": 0}
        old = {"summary": {}, "per_case": [row]}
        base = {"summary": {}, "per_case": [dict(row, pass_at_2_rate=100)]}
        candidate = {"summary": {}, "per_case": [dict(row, pass_at_2_rate=0)]}
        self.assertEqual(bench.compare_reports(old, candidate)["regression_count"], 0)
        self.assertEqual(bench.compare_reports(base, old)["regression_count"], 0)
        self.assertEqual(bench.compare_reports(candidate, base)["improvements"][0]["reason"], "pass_at_2")
        with tempfile.TemporaryDirectory() as tmp:
            args = ["benchmark_stability.py", "--fail-on-regression", "--diff-only"]
            for name, report in (("baseline", base), ("candidate", candidate)):
                path = Path(tmp) / (name + ".json")
                path.write_text(json.dumps(report), encoding="utf-8")
                args.append(str(path))
            with patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(bench.main(), 2)
            self.assertEqual(json.loads(out.getvalue())["regressions"][0]["reason"], "pass_at_2")


if __name__ == "__main__":
    unittest.main(verbosity=2)
