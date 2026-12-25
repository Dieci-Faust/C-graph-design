"""可选：无头 Chromium（Playwright）对本地 mock 服务做全流程浏览器 E2E 冒烟。

用法：
  pip install playwright && python -m playwright install chromium
  python -X utf8 scripts/verify_browser_e2e.py [--update-preview]

说明：
  - 不进入 CI 默认门禁；未安装 playwright 时打印 [SKIP] 并以退出码 0 结束；
  - 自动挑选空闲端口并在临时目录中写入日志/导出文件，不污染仓库；
  - --update-preview 会把本次通过后的全页截图写入 docs/preview.png（离线演示模式）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ARG_PARSER = argparse.ArgumentParser(description="C语起手式无头浏览器 E2E 冒烟（mock 模式）")
ARG_PARSER.add_argument("--update-preview", action="store_true", help="把本次全页截图写入 docs/preview.png")
ARG_PARSER.add_argument("--port", type=int, default=0, help="调试用端口（默认 0 = 自动挑选空闲端口）")
ARGS = ARG_PARSER.parse_args()

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - 可选依赖
    print("[SKIP] 未安装 playwright（pip install playwright && python -m playwright install chromium），跳过浏览器 E2E。")
    sys.exit(0)

REPO = Path(__file__).resolve().parent.parent
os.chdir(REPO)
sys.path.insert(0, str(REPO))
from backend import main as app_module  # noqa: E402

EXPECTED_APP_VERSION = app_module.APP_VERSION


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


PORT = ARGS.port or _pick_free_port()
BASE = f"http://127.0.0.1:{PORT}"
TMP_DIR = Path(tempfile.mkdtemp(prefix="cs_e2e_"))
PREVIEW_OUT = TMP_DIR / "preview_viewport.png"
PREVIEW_FULL = TMP_DIR / "e2e_full.png"

results: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f" | {detail}" if detail else ""), flush=True)


def wait_until(fn, timeout: float = 15.0, interval: float = 0.2) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if fn():
                return True
        except Exception:
            pass
        time.sleep(interval)
    return False


env = dict(os.environ)
env["MOCK_MODE"] = "true"
env["PYTHONUTF8"] = "1"
log_path = TMP_DIR / "uvicorn_e2e.log"
log_fh = log_path.open("w", encoding="utf-8")
srv = subprocess.Popen(
    [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
    cwd=str(REPO), env=env, stdout=log_fh, stderr=subprocess.STDOUT,
)

pw = None
browser = None
succeeded = False
skipped_no_chromium = False

try:
    deadline = time.time() + 40
    health = None
    server_exited = False
    # 显式禁用代理：避免 HTTP_PROXY 环境变量把 127.0.0.1 健康检查转发到代理
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while time.time() < deadline:
        if srv.poll() is not None:
            server_exited = True
            break
        try:
            with opener.open(f"{BASE}/api/health", timeout=2) as resp:
                health = json.loads(resp.read().decode("utf-8"))
                break
        except Exception:
            time.sleep(0.4)
    if server_exited:
        check("server health OK (mock)", False, f"uvicorn exited early with code {srv.returncode}; log={log_path}")
        sys.exit(1)
    check("server health OK (mock)", bool(health) and health.get("mock_mode") is True and health.get("version") == EXPECTED_APP_VERSION, f"version={health.get('version') if health else None} expected={EXPECTED_APP_VERSION} mock={health.get('mock_mode') if health else None}")

    # 把 Playwright 自身的临时目录（profile / artifacts）也收拢到 TMP_DIR 之下，成功时随 TMP_DIR 一并清理
    pw_tmp = TMP_DIR / "pw_tmp"
    pw_tmp.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(pw_tmp)
    os.environ["TMP"] = str(pw_tmp)
    os.environ["TEMP"] = str(pw_tmp)
    tempfile.tempdir = str(pw_tmp)
    pw = sync_playwright().start()
    _missing_browser_markers = (
        "executable doesn't exist",
        "executables don't exist",
        "browsertype.launch: executable",
        "playwright install",
    )
    try:
        browser = pw.chromium.launch(args=["--no-sandbox"])
    except Exception as exc:
        if any(marker in str(exc).lower() for marker in _missing_browser_markers):
            print(f"[SKIP] 无法启动 Chromium（请先执行 python -m playwright install chromium）：{exc}", flush=True)
            skipped_no_chromium = True
            sys.exit(0)
        raise
    context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN", accept_downloads=True)
    page = context.new_page()

    console_errors: list[str] = []
    console_warnings: list[str] = []
    page_errors: list[str] = []
    failed_reqs: list[str] = []
    bad_responses: list[str] = []
    external_reqs: list[str] = []
    all_requests: list[str] = []

    def on_console(msg):
        try:
            if msg.type == "error":
                console_errors.append(msg.text)
            elif msg.type == "warning":
                console_warnings.append(msg.text)
        except Exception:
            pass

    page.on("console", on_console)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("requestfailed", lambda r: failed_reqs.append(f"{r.method} {r.url} :: {r.failure}"))
    page.on("response", lambda r: bad_responses.append(f"{r.status} {r.url}") if r.status >= 400 and "favicon" not in r.url else None)
    page.on("request", lambda r: (all_requests.append(r.url), external_reqs.append(r.url) if not (r.url == BASE or r.url.startswith(BASE + "/") or r.url.startswith("data:") or r.url.startswith("blob:")) else None))

    page.goto(BASE + "/", wait_until="load", timeout=60000)
    wait_until(lambda: page.locator("#chapter-list button").count() >= 11 and page.locator("#chapter-topics-list > *").count() >= 1, timeout=25)
    page.wait_for_timeout(500)

    chapter_count = page.locator("#chapter-list button").count()
    step_count = page.locator("#workbench-stepper [id^='stepper-step-']").count()
    check("page boots: 11 chapters + 5-step stepper", chapter_count == 11 and step_count == 5, f"chapters={chapter_count} steps={step_count}")
    check("health badge populated", "mock" in page.locator("#health-text").inner_text().lower() or "演示" in page.locator("#health-text").inner_text() or "离线" in page.locator("#health-text").inner_text(), page.locator("#health-text").inner_text())
    topic_count = page.locator("#chapter-topics-list > *").count()
    check("chapter topics rendered", topic_count >= 1, f"topics={topic_count}")

    # --- Step 1/2: pick sample + submit ---
    page.locator("#sample-buttons button", has_text="偶数求和").first.click()
    problem_val = page.input_value("#problem-input")
    check("sample fills problem input", "偶数" in problem_val and "累加" in problem_val and 10 <= len(problem_val.strip()) <= 500, f"len={len(problem_val)} {problem_val[:40]}")
    stepper_after_input = page.locator("#stepper-step-2").get_attribute("data-status") or ""
    check("stepper step 2 marked done after sample input", stepper_after_input == "done", f"data-status={stepper_after_input!r}")
    sample_practice = page.locator("#practice-samples button").count()
    check("practice sample menu loaded from API", sample_practice >= 3, f"practice_samples={sample_practice}")

    page.locator("#submit-btn").click()
    page.wait_for_selector("#state-result:not(.hidden)", timeout=30000)
    page.wait_for_selector("#mermaid-render-box svg", timeout=25000)
    page.wait_for_timeout(600)

    result_text = page.locator("#state-result").inner_text()
    check("scaffold result rendered (mock)", "逐空思考" in result_text and "思考空" in result_text, f"len={len(result_text)}")
    check("meta shows 3 blanks", re.search(r"挖空\s*3\s*处", page.locator("#meta-blanks").inner_text()) is not None, page.locator("#meta-blanks").inner_text())
    check("mermaid SVG rendered (not degraded)", page.locator("#mermaid-render-box svg").count() == 1 and page.locator("#mermaid-degraded-banner").is_hidden(), f"svg={page.locator('#mermaid-render-box svg').count()} degraded_visible={page.locator('#mermaid-degraded-banner').is_visible()}")
    svg_box = page.locator("#mermaid-render-box svg").bounding_box()
    check("mermaid SVG has non-trivial size", bool(svg_box) and svg_box["width"] > 100 and svg_box["height"] > 100, str(svg_box))
    svg_html = page.locator("#mermaid-render-box svg").inner_html()
    check("mermaid SVG contains blank-target controls and edge markers", "data-blank-target" in svg_html and re.search(r"<marker\b", svg_html, re.I) is not None and re.search(r"<path\b", svg_html, re.I) is not None, f"blank_targets={svg_html.count('data-blank-target')}")

    blank_inputs = page.locator("#skeleton-code-tbody .blank-inline-input")
    check("3 inline blank inputs rendered", blank_inputs.count() == 3, f"inputs={blank_inputs.count()}")

    # --- blank <-> hint linkage ---
    first_target = page.locator("#mermaid-render-box [data-blank-target='1']").first
    first_target.click(force=True)
    page.wait_for_timeout(200)
    link_status = page.locator("#blank-link-status").inner_text()
    current_rows = page.locator("#skeleton-code-tbody tr.is-current-blank").count()
    check("clicking 思考空 in diagram links code row + hint", "空 1" in link_status and current_rows == 1, f"status={link_status!r} rows={current_rows}")

    # hint accordion opens
    page.locator("#scaffold-hint-1 summary").click()
    page.wait_for_timeout(150)
    check("hint accordion opens", page.locator("#scaffold-hint-1[open]").count() == 1, "")

    # --- wrong answers -> check fails & mistake notebook records ---
    blank_inputs.nth(0).fill("i < n")
    blank_inputs.nth(1).fill("i % 2 = 0")
    blank_inputs.nth(2).fill("sum = i")
    page.wait_for_timeout(150)
    check("blank fill progress updates", re.search(r"已填写\s*3\s*/\s*3\b", page.locator("#blank-fill-progress").inner_text()) is not None, page.locator("#blank-fill-progress").inner_text())
    page.locator("#check-blanks-btn").click()
    page.wait_for_selector("#check-feedback-panel:not(.hidden)", timeout=15000)
    page.wait_for_selector("#check-blanks-btn:not([disabled])", timeout=15000)
    page.wait_for_timeout(300)
    badge_wrong = page.locator("#check-overall-badge").inner_text()
    items_wrong = page.locator("#check-items-list > *").count()
    check("wrong answers flagged (L1.5/precheck+rule)", "待调整" in badge_wrong and items_wrong == 3, f"badge={badge_wrong!r} items={items_wrong} source={page.locator('#check-source-badge').inner_text()!r}")
    mistake_badge = page.locator("#mistake-book-count")
    check("mistake notebook badge shows 1 pending", mistake_badge.is_visible() and mistake_badge.inner_text().strip() == "1", f"text={mistake_badge.inner_text()!r} vis={mistake_badge.is_visible()}")

    # --- correct answers -> all pass (conditionally verify L2 compiler badge) ---
    blank_inputs.nth(0).fill("i <= n")
    blank_inputs.nth(1).fill("i % 2 == 0")
    blank_inputs.nth(2).fill("sum += i")
    page.wait_for_timeout(150)
    with page.expect_response(lambda r: r.url.endswith("/api/check") and r.request.method == "POST", timeout=15000) as chk_resp_info:
        page.locator("#check-blanks-btn").click()
    chk_resp = chk_resp_info.value
    chk_body = chk_resp.json()
    page.locator("#check-overall-badge", has_text="全部核查通过").wait_for(timeout=15000)
    page.wait_for_selector("#check-blanks-btn:not([disabled])", timeout=15000)
    page.wait_for_timeout(300)
    badge_ok = page.locator("#check-overall-badge").inner_text()
    source_ok = page.locator("#check-source-badge").inner_text()
    check("correct answers pass all checks", chk_resp.status == 200 and "全部核查通过" in badge_ok, f"http={chk_resp.status} badge={badge_ok!r}")
    host_cname, host_cpath = app_module._find_safe_compiler()
    if chk_body.get("compiler_checked"):
        actual_cname = str(chk_body.get("compiler_name") or "").strip().lower()
        check(
            "L2 compiler reported in check source badge",
            actual_cname in ("gcc", "clang") and actual_cname in source_ok.lower() and "语法体检" in source_ok,
            f"compiler={actual_cname!r} badge={source_ok!r}",
        )
    elif host_cname and host_cpath:
        check(
            "L2 compiler unexpectedly skipped despite host compiler",
            False,
            f"host_compiler={host_cname!r} path={host_cpath!r} badge={source_ok!r}",
        )
    else:
        print(f"[INFO] 当前主机未检测到安全 PATH 下的 gcc/clang，跳过 L2 编译器徽章强断言（badge={source_ok!r}）。", flush=True)
        check(
            "no compiler error suffix when L2 unavailable",
            "error" not in source_ok.lower() and "语法体检" not in source_ok,
            f"badge={source_ok!r}",
        )
    check("mistake entry marked mastered (badge hidden)", not mistake_badge.is_visible(), f"vis={mistake_badge.is_visible()}")

    # --- transfer panel auto-loads after pass ---
    page.wait_for_selector("#transfer-content:not(.hidden)", timeout=15000)
    title1 = page.locator("#transfer-title").inner_text()
    src_badge1 = page.locator("#transfer-source-badge").inner_text()
    check("transfer auto-loads after pass (textbook default in mock)", bool(title1.strip()) and "课本" in src_badge1, f"title={title1!r} badge={src_badge1!r}")
    page.locator("#transfer-refresh-btn").click()
    wait_until(lambda: page.locator("#transfer-title").inner_text().strip() not in ("", title1.strip()), timeout=15)
    title2 = page.locator("#transfer-title").inner_text()
    check("transfer 换一道 gives different exercise", title2 != title1 and bool(title2.strip()), f"{title1!r} -> {title2!r}")
    page.locator("#transfer-mode-ai").click()
    page.locator("#transfer-source-badge", has_text="AI").wait_for(timeout=15000)
    src_ai = page.locator("#transfer-source-badge").inner_text()
    check("transfer AI mode switch works (mock fallback)", "AI" in src_ai, src_ai)
    page.locator("#transfer-mode-textbook").click()
    page.locator("#transfer-source-badge", has_text="课本").wait_for(timeout=15000)

    # --- fullscreen flow modal ---
    page.locator("#flow-expand-btn").click()
    page.wait_for_selector("#flow-modal:not(.hidden)", timeout=5000)
    page.wait_for_timeout(400)
    modal_svg = page.locator("#modal-mermaid-canvas svg").count()
    check("fullscreen flow modal opens with SVG", modal_svg == 1, f"modal_svg={modal_svg}")
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    check("Escape closes flow modal", page.locator("#flow-modal").is_hidden(), f"hidden={page.locator('#flow-modal').is_hidden()}")

    # --- export study review Markdown ---
    with page.expect_download(timeout=10000) as dl_info:
        page.locator("#export-review-btn").click()
    dl = dl_info.value
    dl_path = TMP_DIR / "export_review.md"
    dl.save_as(str(dl_path))
    md_text = dl_path.read_text(encoding="utf-8")
    check("export review downloads .md", dl.suggested_filename.endswith(".md"), dl.suggested_filename)
    check("exported markdown has expected sections", all(k in md_text for k in ("C语起手式学习复盘笔记", "题目与中文思路", "核心变量规划", "启发式逻辑导图", "我的 C99 补全代码", "在线核查诊断", "逐空思考锦囊", "sum += i")), f"len={len(md_text)}")

    # --- mistake book modal ---
    page.locator("#mistake-book-btn").click()
    page.wait_for_selector("#mistake-book-modal:not(.hidden)", timeout=5000)
    page.wait_for_timeout(300)
    page.locator("#mistake-filter-all").click()
    page.wait_for_timeout(200)
    cards_all = page.locator("#mistake-book-list > div").count()
    stats = page.locator("#mistake-stats-summary").inner_text()
    page.locator("#mistake-filter-mastered").click()
    page.wait_for_timeout(200)
    cards_mastered = page.locator("#mistake-book-list > div").count()
    check("mistake book modal lists mastered entry", cards_all == 1 and cards_mastered == 1 and "已掌握 1" in stats, f"all={cards_all} mastered={cards_mastered} stats={stats!r}")
    page.locator("#mistake-modal-close-btn").click()
    page.wait_for_timeout(300)
    check("mistake book modal closes", page.locator("#mistake-book-modal").is_hidden(), "")

    # --- screenshot for docs/preview.png (viewport top, after success + transfer) ---
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(400)
    page.screenshot(path=str(PREVIEW_OUT), full_page=False)
    page.screenshot(path=str(PREVIEW_FULL), full_page=True)

    # --- apply transfer -> new scaffold submission ---
    def norm_ws(t: str) -> str:
        return re.sub(r"\s+", " ", t or "").strip()

    transfer_problem_text = page.locator("#transfer-problem").inner_text()
    page.locator("#transfer-apply-btn").click()
    page.wait_for_timeout(300)
    wait_until(lambda: norm_ws(page.input_value("#problem-input")) == norm_ws(transfer_problem_text) and page.locator("#state-result:not(.hidden)").count() == 1 and page.locator("#skeleton-code-tbody .blank-inline-input").count() == 3 and page.locator("#mermaid-render-box svg").count() == 1, timeout=30)
    page.wait_for_timeout(500)
    input_matches = norm_ws(page.input_value("#problem-input")) == norm_ws(transfer_problem_text)
    check("transfer apply re-submits new problem scaffold", input_matches and page.locator("#skeleton-code-tbody .blank-inline-input").count() == 3 and page.locator("#mermaid-render-box svg").count() == 1, f"input_matches={input_matches} len={len(transfer_problem_text)} inputs={page.locator('#skeleton-code-tbody .blank-inline-input').count()} svg={page.locator('#mermaid-render-box svg').count()}")

    # --- mistake book 同构迁移 -> transfer-only-mode, then 用原题生成脚手架 ---
    page.locator("#mistake-book-btn").click()
    page.wait_for_selector("#mistake-book-modal:not(.hidden)", timeout=5000)
    page.locator("#mistake-filter-all").click()
    page.wait_for_timeout(200)
    page.locator("#mistake-book-list .mistake-transfer-btn").first.click()
    page.wait_for_selector("#state-result.transfer-only-mode", timeout=15000)
    page.wait_for_timeout(800)
    banner_visible = page.locator("#transfer-only-banner").is_visible()
    transfer_content_visible = page.locator("#transfer-content").is_visible()
    check("mistake-book 同构迁移 enters transfer-only-mode with banner + transfer card", banner_visible and transfer_content_visible, f"banner={banner_visible} transfer_visible={transfer_content_visible}")

    page.locator("#transfer-only-scaffold-btn").click()
    wait_until(lambda: page.locator("#state-result:not(.hidden)").count() == 1 and not page.locator("#state-result").evaluate("el => el.classList.contains('transfer-only-mode')") and page.locator("#mermaid-render-box svg").count() == 1, timeout=30)
    page.wait_for_timeout(500)
    check("transfer-only 用原题生成脚手架 restores scaffold", page.locator("#mermaid-render-box svg").count() == 1 and "挖空" in page.locator("#meta-blanks").inner_text() and page.locator("#transfer-only-banner").is_hidden(), f"meta={page.locator('#meta-blanks').inner_text()!r}")

    # --- network hygiene ---
    check("no external network requests (zero-CDN)", len(external_reqs) == 0, f"external={external_reqs[:5]} total_reqs={len(all_requests)}")
    check("no console errors", len(console_errors) == 0, f"errors={console_errors[:5]}")
    check("no uncaught page errors", len(page_errors) == 0, f"pageerrors={page_errors[:5]}")
    check("no failed requests", len(failed_reqs) == 0, f"failed={failed_reqs[:5]}")
    check("no HTTP >=400 responses", len(bad_responses) == 0, f"bad={bad_responses[:5]}")
    if console_warnings:
        print("CONSOLE WARNINGS:", json.dumps(console_warnings[:10], ensure_ascii=False), flush=True)

    failed = [r for r in results if not r[1]]
    if not failed:
        succeeded = True
        if ARGS.update_preview:
            shutil.copyfile(PREVIEW_FULL, REPO / "docs" / "preview.png")
            print(f"[INFO] 已用本次全页截图更新 docs/preview.png（{PREVIEW_FULL.stat().st_size} bytes）", flush=True)
    print(f"\n=== browser E2E: {len(results) - len(failed)}/{len(results)} passed ===", flush=True)
    sys.exit(1 if failed else 0)
finally:
    if browser is not None:
        try:
            browser.close()
        except Exception:
            pass
    if pw is not None:
        try:
            pw.stop()
        except Exception:
            pass
    srv.terminate()
    try:
        srv.wait(timeout=8)
    except Exception:
        srv.kill()
    log_fh.close()
    if succeeded or skipped_no_chromium:
        shutil.rmtree(TMP_DIR, ignore_errors=True)
    else:
        print(f"[INFO] 临时目录保留用于排查：{TMP_DIR}", flush=True)
