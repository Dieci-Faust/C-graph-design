"""
C语起手式（C-Scaffold）一键桌面启动器（.exe 入口）
功能：
  1. 智能防多开：优先沿用该安装目录上次的监听端口，仅复用同版本的运行实例；
  2. 自动避让冲突端口（8000~8020）；
  3. 零配置即开即用：默认启用免 Key 的 Pollinations 公共免费通道；仅在显式配置了需 Key 通道却未提供 Key 时自动回退离线演示；
  4. 服务就绪后自动打开默认浏览器，中文控制台窗口常驻，关闭窗口即干净退出服务。
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import socket
import sys
import tempfile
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
                return (
                    data.get("service") == "c-scaffold"
                    and data.get("status") == "ok"
                    and data.get("version") == app_module.APP_VERSION
                    and data.get("installation_id") == app_module.INSTALLATION_ID
                )
    except Exception:
        return False
    return False


def _port_hint_path(preferred: int) -> Path:
    """按用户、安装目录和启动参数隔离，仅保存端口号，不要求发行目录可写。"""
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        cache = Path(os.environ["LOCALAPPDATA"])
    elif sys.platform == "darwin":
        cache = Path.home() / "Library" / "Caches"
    else:
        cache = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache"))
    return cache / "C-Scaffold" / f"{app_module.INSTALLATION_ID}-{preferred}.port"


def _read_port_hint(preferred: int) -> int:
    try:
        port = int(_port_hint_path(preferred).read_text(encoding="ascii"))
        if preferred <= port <= min(preferred + 20, 65535):
            return port
    except (ValueError, OSError, RuntimeError):
        pass
    return preferred


def _remember_port(preferred: int, port: int) -> None:
    # 仅在实际端口发生变化时调用。并行启动不能读到截断的端口号。
    try:
        path = _port_hint_path(preferred)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        try:
            with tmp:
                tmp.write(str(port).encode("ascii"))
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    except (OSError, RuntimeError):
        print("无法记住本次端口。下次启动时请确认访问地址与本次相同。")


def _configure_stdio_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _pause_if_interactive() -> None:
    if getattr(sys, "frozen", False) and sys.stdin is not None and sys.stdin.isatty():
        try:
            input("\n按回车键关闭窗口...")
        except EOFError:
            pass


def _apply_exclusive_bind_option(sock: socket.socket) -> None:
    if os.name == "nt":
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)


def is_port_free(port: int) -> bool:
    if not (1 <= port <= 65535):
        return False
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        _apply_exclusive_bind_option(sock)
        sock.bind((HOST, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def _select_port(preferred: int, first: int, *, reuse: bool, exact: bool = False) -> tuple[int, socket.socket | None]:
    if not (1 <= preferred <= 65535):
        raise ValueError(f"端口号超出有效范围（1-65535）：{preferred}")
    end_port = preferred if exact else min(preferred + 20, 65535)
    candidates = [first] + [p for p in range(preferred, end_port + 1) if p != first]
    for port in candidates:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            _apply_exclusive_bind_option(sock)
            sock.bind((HOST, port))
            sock.listen(128)
            return port, sock
        except OSError:
            sock.close()
            if reuse and is_c_scaffold_running(port):
                return port, None
    if exact:
        raise RuntimeError(f"目标端口 {preferred} 正被占用，未更改上次记录的端口。")
    raise RuntimeError(f"未找到可用的本地端口（{preferred}-{end_port} 均被占用）。")


def pick_port_socket(preferred: int = DEFAULT_PORT) -> tuple[int, socket.socket]:
    port, sock = _select_port(preferred, preferred, reuse=False)
    assert sock is not None
    return port, sock


def pick_port(preferred: int = DEFAULT_PORT) -> int:
    port, sock = pick_port_socket(preferred)
    sock.close()
    return port


def wait_and_open_browser(url: str, stop_event: threading.Event) -> None:
    port = int(url.rsplit(":", 1)[1])
    deadline = time.time() + 12.0
    while time.time() < deadline and not stop_event.is_set():
        try:
            if is_c_scaffold_running(port):
                webbrowser.open(url)
                return
        except Exception:
            pass
        time.sleep(0.15)


def ensure_friendly_first_run_mode() -> bool:
    """
    若用户显式设置了需 Key 通道却未提供 API Key（导致可用通道列表为空）且未指定 MOCK_MODE，
    则自动回退到离线演示模式防止启动即报错；默认零配置会直接启用 Pollinations 免 Key 免费通道。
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
    mock_mode = app_module._is_mock_mode()
    if mock_mode:
        mode_text = "离线演示模式 (Mock — 零 API Key 可体验全流程)"
    elif not providers:
        mode_text = "未配置可用 AI 通道（共 0 路 — 请立即检查配置）"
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
        print("  [提示] 当前通道缺少可用 API Key，已自动回退为离线演示模式；可在网页右上角「API 接入」重新配置。")
    elif not mock_mode and not providers:
        print("-" * 64)
        print("  [警告] 当前未配置任何可用的 API 通道，在线生成功能将不可用！")
        print("  请在网页右上角点击「API 接入」填写 API Key 或切换为免费/离线演示模式。")
    print("-" * 64)
    print("  浏览器将自动打开；使用期间请保持本窗口开启，关闭本窗口即可退出。")
    print("=" * 64)
    if sys.stdout is not None:
        sys.stdout.flush()


def run() -> None:
    _configure_stdio_utf8()
    parser = argparse.ArgumentParser(description="C语起手式（C-Scaffold）一键启动器")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="首选本地监听端口（默认 8000）")
    parser.add_argument("--reset-port", action="store_true", help="恢复首选端口并记住该地址，如被占用则停止")
    parser.add_argument("--no-browser", action="store_true", help="启动服务但不自动打开浏览器")
    args = parser.parse_args()
    if not (1 <= args.port <= 65535):
        parser.error("端口号必须在 1 到 65535 之间。")

    set_console_title("C语起手式 (C-Scaffold) 运行中")

    # localStorage 按来源隔离。即使首选端口恢复空闲，也沿用上次避让后的端口。
    previous = _read_port_hint(args.port)
    if args.reset_port and previous != args.port and is_c_scaffold_running(previous):
        parser.error(f"请先关闭在端口 {previous} 运行的本程序，再恢复首选端口。")
    try:
        port, sock = _select_port(
            args.port, args.port if args.reset_port else previous, reuse=True, exact=args.reset_port
        )
    except RuntimeError as exc:
        parser.error(str(exc))
    url = f"http://{HOST}:{port}"
    if port != previous:
        _remember_port(args.port, port)
        if args.reset_port:
            print(f"已恢复首选地址 {url}。之前在端口 {previous} 保存的草稿和错题仍留在原端口。")
        else:
            print(f"原端口 {previous} 已被占用，本次使用 {url}。浏览器中的草稿和错题仍保留在原地址。")
    if sock is None:
        print(f"检测到「C语起手式」已在 {url} 运行，复用现有服务。")
        if not args.no_browser:
            webbrowser.open(url)
            time.sleep(1.5)
        return

    prev_listen_port = os.environ.get("C_SCAFFOLD_LISTEN_PORT")
    os.environ["C_SCAFFOLD_LISTEN_PORT"] = str(port)
    stop_event = threading.Event()
    try:
        auto_mock = ensure_friendly_first_run_mode()
        print_banner(url, auto_mock)

        if not args.no_browser:
            threading.Thread(target=wait_and_open_browser, args=(url, stop_event), daemon=True).start()

        config = uvicorn.Config(
            app=app_module.app,
            host=HOST,
            port=port,
            log_level="warning",
        )
        server = uvicorn.Server(config)
        server.run(sockets=[sock])
    finally:
        stop_event.set()
        if prev_listen_port is None:
            os.environ.pop("C_SCAFFOLD_LISTEN_PORT", None)
        else:
            os.environ["C_SCAFFOLD_LISTEN_PORT"] = prev_listen_port
        sock.close()


if __name__ == "__main__":
    _configure_stdio_utf8()
    try:
        run()
    except KeyboardInterrupt:
        pass
    except SystemExit as exc:
        if exc.code not in (None, 0):
            _pause_if_interactive()
        raise
    except Exception as exc:
        print(f"\n[启动失败] {exc}")
        import traceback

        traceback.print_exc()
        _pause_if_interactive()
        sys.exit(1)
