"""
C语起手式（C-Scaffold）一键桌面启动器（.exe 入口）
功能：
  1. 智能防多开：若本机 8000 端口已有 C-Scaffold 运行，直接拉起浏览器窗口而不重复启进程；
  2. 自动避让冲突端口（8000~8020）；
  3. 零配置友好启动：未检测到 .env 密钥且未显式关闭时，自动以离线演示模式启动并提示配置方式；
  4. 服务就绪后自动打开默认浏览器，中文控制台窗口常驻，关闭窗口即干净退出服务。
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from backend import main as app_module

HOST = "127.0.0.1"
DEFAULT_PORT = 8000
# 本地回环健康检查强制直连，避免用户开启 Clash/系统代理时误拦截 127.0.0.1
_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def set_console_title(title: str) -> None:
    if os.name == "nt":
        try:
            ctypes.windll.kernel32.SetConsoleTitleW(title)
        except Exception:
            pass


def is_c_scaffold_running(port: int) -> bool:
    url = f"http://{HOST}:{port}/api/health"
    try:
        with _LOCAL_OPENER.open(url, timeout=0.5) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                return data.get("service") == "c-scaffold"
    except Exception:
        return False
    return False


def is_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
            return True
        except OSError:
            return False


def pick_port(preferred: int = DEFAULT_PORT) -> int:
    for port in range(preferred, preferred + 21):
        if is_port_free(port):
            return port
    raise RuntimeError("未找到可用的本地端口（8000-8020 均被占用）。")


def wait_and_open_browser(url: str, stop_event: threading.Event) -> None:
    health_url = f"{url}/api/health"
    deadline = time.time() + 12.0
    while time.time() < deadline and not stop_event.is_set():
        try:
            with _LOCAL_OPENER.open(health_url, timeout=0.5) as resp:
                if resp.status == 200:
                    webbrowser.open(url)
                    return
        except Exception:
            time.sleep(0.15)


def ensure_friendly_first_run_mode() -> bool:
    """
    若用户未配置 .env 密钥且未显式指定 MOCK_MODE，则自动开启离线演示模式，
    让首次双击 .exe 即可零门槛体验完整页面；一旦配置了 .env 则严格按 .env 运行。
    返回是否为自动兜底开启的 Mock 模式。
    """
    if "MOCK_MODE" in os.environ and os.environ["MOCK_MODE"].strip() != "":
        return False
    if app_module.get_configured_providers():
        return False
    os.environ["MOCK_MODE"] = "true"
    return True


def print_banner(url: str, auto_mock: bool) -> None:
    providers = app_module.get_configured_providers()
    skills_dir = app_module.resolve_resource("skills")
    if app_module._is_mock_mode():
        mode_text = "离线演示模式 (Mock — 零 API Key 可体验全流程)"
    else:
        _k, p_url, p_model = app_module._get_effective_primary()
        label = app_module._provider_display_label(p_url, p_model)
        mode_text = f"真实 AI 模式（{label}，共 {len(providers)} 路）"

    print("=" * 64)
    print(f"  C语起手式（C-Scaffold）v{app_module.APP_VERSION}  —  大一 C99 思维脚手架助手")
    print("=" * 64)
    print(f"  访问地址 : {url}")
    print(f"  运行模式 : {mode_text}")
    print(f"  规则目录 : {skills_dir}")
    print("  切换模型 : 可直接在网页右上角点击「API 接入」免重启切换")
    if auto_mock:
        print("-" * 64)
        print("  [提示] 当前处于离线演示模式；如需接入真实大模型，请点击网页右上角「API 接入」。")
    print("-" * 64)
    print("  浏览器将自动打开；使用期间请保持本窗口开启，关闭本窗口即可退出。")
    print("=" * 64)
    sys.stdout.flush()


def run() -> None:
    parser = argparse.ArgumentParser(description="C语起手式（C-Scaffold）一键启动器")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="首选本地监听端口（默认 8000）")
    parser.add_argument("--no-browser", action="store_true", help="启动服务但不自动打开浏览器")
    args = parser.parse_args()

    set_console_title("C语起手式 (C-Scaffold) 运行中")

    # 1. 若首选端口已有 C-Scaffold 运行，直接复用并打开页面，避免端口冲突
    if is_c_scaffold_running(args.port):
        url = f"http://{HOST}:{args.port}"
        print(f"检测到「C语起手式」已在 {url} 运行，直接为您打开页面...")
        if not args.no_browser:
            webbrowser.open(url)
        time.sleep(1.5)
        return

    # 2. 自动选择空闲端口 & 首次零配置模式识别
    port = pick_port(args.port)
    url = f"http://{HOST}:{port}"
    auto_mock = ensure_friendly_first_run_mode()
    print_banner(url, auto_mock)

    stop_event = threading.Event()
    if not args.no_browser:
        threading.Thread(target=wait_and_open_browser, args=(url, stop_event), daemon=True).start()

    try:
        config = uvicorn.Config(
            app=app_module.app,
            host=HOST,
            port=port,
            log_level="warning",
        )
        server = uvicorn.Server(config)
        server.run()
    finally:
        stop_event.set()


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(f"\n[启动失败] {exc}")
        import traceback

        traceback.print_exc()
        if getattr(sys, "frozen", False):
            input("\n按回车键关闭窗口...")
        sys.exit(1)
