"""可选：使用 Playwright 对本地 mock 服务做多浏览器 E2E 验证。

用法：
  pip install playwright && python -m playwright install chromium
  python -X utf8 scripts/verify_browser_e2e.py [--browser chromium] [--require-browser] [--update-preview]

说明：
  - 本地缺少 Playwright 时默认跳过，CI 使用 --require-browser 强制执行；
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
ARG_PARSER.add_argument("--browser", choices=("chromium", "chrome", "msedge", "webkit", "firefox"), default="chromium")
ARG_PARSER.add_argument("--require-browser", action="store_true", help="缺少浏览器或 Playwright 时以非零状态退出")
ARG_PARSER.add_argument("--update-preview", action="store_true", help="把本次全页截图写入 docs/preview.png")
ARG_PARSER.add_argument("--port", type=int, default=0, help="调试用端口（默认 0 = 自动挑选空闲端口）")
ARGS = ARG_PARSER.parse_args()

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - 可选依赖
    if ARGS.require_browser:
        raise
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
        if ARGS.browser in {"chrome", "msedge"}:
            browser = pw.chromium.launch(channel=ARGS.browser)
        else:
            browser = getattr(pw, ARGS.browser).launch()
        print(f"[INFO] {ARGS.browser} {browser.version}", flush=True)
    except Exception as exc:
        if not ARGS.require_browser and any(marker in str(exc).lower() for marker in _missing_browser_markers):
            print(f"[SKIP] 无法启动 {ARGS.browser}，请先安装对应浏览器：{exc}", flush=True)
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

    # 在有错题角标时缩小视口，再恢复桌面。不能只测首次窄屏加载。
    for width in (320, 375):
        page.set_viewport_size({"width": width, "height": 812})
        page.wait_for_timeout(350)
        metrics = page.evaluate("""() => {
          const box = sel => document.querySelector(sel).getBoundingClientRect();
          return {
            gap: box('#mistake-book-btn').left - box('h1').right,
            svg: box('#mermaid-render-box svg').width,
            viewport: box('#mermaid-viewport').width,
            overflow: document.documentElement.scrollWidth - innerWidth
          };
        }""")
        check(f"header and diagram fit after resize to {width}px",
              metrics["gap"] >= 0 and 100 < metrics["svg"] <= metrics["viewport"] and metrics["overflow"] <= 0,
              str(metrics))
    page.set_viewport_size({"width": 1440, "height": 900})

    # 先取回真正的响应，暂缓 JSON 交给页面。这样无需依赖定时器或网速，
    # 还能复现请求已结束、取消网络请求也无法阻止回写的时序。
    def fill_even() -> None:
        for n, value in enumerate(("i <= n", "i % 2 == 0", "sum += i")):
            blank_inputs.nth(n).fill(value)

    fill_even()
    check("editing invalidates previous feedback", page.locator("#check-feedback-panel").is_hidden())
    page.evaluate("""() => {
      const original = window.fetch;
      window.fetch = async (...args) => {
        const response = await original(...args);
        if (args[0] === '/api/check') {
          window.fetch = original;
          const result = await response.json();
          response.json = () => new Promise(resolve => {
            window.releaseCheck = () => resolve(result);
          });
        }
        return response;
      };
    }""")
    page.locator("#check-blanks-btn").click()
    if not wait_until(lambda: page.evaluate("typeof window.releaseCheck === 'function'")):
        raise RuntimeError("未收到待释放的核查结果")
    page.locator("#reset-blanks-btn").click()
    page.evaluate("window.releaseCheck()")
    page.wait_for_timeout(200)
    check("late response ignored after reset",
          all(blank_inputs.nth(i).input_value() == "" for i in range(3))
          and page.locator("#check-feedback-panel").is_hidden() and mistake_badge.is_visible()
          and page.locator("#transfer-content").is_hidden() and page.locator("#check-blanks-btn").is_enabled())
    with page.expect_download() as cleared_info:
        page.locator("#export-review-btn").click()
    cleared_text = Path(cleared_info.value.path()).read_text(encoding="utf-8")
    check("cleared export contains no previous grade", "总体结论" not in cleared_text and "______" in cleared_text)
    page.locator('#chapter-topics-list [data-topic-id="4.1"]').click()
    context_hint = page.locator("#practice-context")
    check("edited draft identifies the active problem and original topics",
          context_hint.is_visible() and problem_val in context_hint.inner_text() and "4.1" in context_hint.inner_text())

    # --- correct answers -> all pass (conditionally verify L2 compiler badge) ---
    fill_even()
    page.wait_for_timeout(150)
    with page.expect_response(lambda r: r.url.endswith("/api/check") and r.request.method == "POST", timeout=15000) as chk_resp_info:
        page.locator("#check-blanks-btn").click()
    chk_resp = chk_resp_info.value
    chk_body = chk_resp.json()
    check("check uses original topics after editing draft", "4.1" in chk_resp.request.post_data_json["selected_topics"])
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
    elif host_cname and host_cpath and "跳过语法体检" in chk_body.get("model_advisory", ""):
        check(
            "missing toolchain explained without a compiler success badge",
            "跳过语法体检" in page.locator("#check-advisory-box").inner_text() and "语法体检" not in source_ok,
            f"badge={source_ok!r}",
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
    with page.expect_request("**/api/transfer") as transfer_request:
        page.locator("#transfer-refresh-btn").click()
    check("transfer uses original topics", "4.1" in transfer_request.value.post_data_json["selected_topics"])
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
    check("review preserves original topic snapshot", any("4.1" in line and "细则" in line for line in md_text.splitlines()))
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

    # --- apply transfer -> new scaffold submission ---
    def norm_ws(t: str) -> str:
        return re.sub(r"\s+", " ", t or "").strip()

    def saved_input() -> dict:
        draft = page.evaluate("JSON.parse(localStorage.getItem('c_scaffold_draft'))")
        return {"chapter": draft["chapter"], "problem": draft["problem"],
                "selected_topics": draft["topicsByChapter"][draft["chapter"]]}

    def fail_next_response(endpoint: str) -> None:
        # 在页面收到成功响应后模拟一次服务不可用，不屏蔽任何实际的 HTTP 或控制台报错。
        page.evaluate("""endpoint => {
          const original = window.fetch;
          window.fetch = async (...args) => {
            if (args[0] !== endpoint) return original(...args);
            window.fetch = original;
            const response = await original(...args);
            if (!response.ok) return response;
            return new Response(JSON.stringify({message: '模拟服务暂时不可用'}), {status: 503});
          };
        }""", endpoint)

    transfer_problem_text = page.locator("#transfer-problem").inner_text()
    with page.expect_request("**/api/scaffold") as applied:
        page.locator("#transfer-apply-btn").click()
    check("transfer restores original topics in request, editor and draft",
          applied.value.post_data_json == saved_input()
          and "4.1" in applied.value.post_data_json["selected_topics"]
          and page.locator('[data-topic-id="4.1"]').get_attribute("aria-checked") == "true")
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
    page.locator("#transfer-content").wait_for(timeout=15000)
    banner_visible = page.locator("#transfer-only-banner").is_visible()
    transfer_content_visible = page.locator("#transfer-content").is_visible()
    check("mistake-book 同构迁移 enters transfer-only-mode with banner + transfer card", banner_visible and transfer_content_visible, f"banner={banner_visible} transfer_visible={transfer_content_visible}")

    fail_next_response("/api/transfer")
    page.locator("#transfer-refresh-btn").click()
    page.locator("#transfer-error").wait_for(timeout=15000)
    check("failed refresh clears transfer card, source and loading state",
          page.locator("#transfer-source-badge").is_hidden() and page.locator("#transfer-content").is_hidden()
          and page.locator("#transfer-apply-btn").is_disabled() and page.locator("#transfer-loading").is_hidden()
          and page.locator("#stepper-step-5").get_attribute("data-status") == "error")
    page.locator("#transfer-refresh-btn").click()
    page.locator("#transfer-content").wait_for(timeout=15000)
    check("transfer recovers after retry", page.locator("#transfer-source-badge").is_visible()
          and page.locator("#transfer-error").is_hidden()
          and page.locator("#stepper-step-5").get_attribute("data-status") == "done")

    original_input = saved_input()
    page.locator('[data-topic-id="4.1"]').click()
    fail_next_response("/api/scaffold")
    with page.expect_request("**/api/scaffold") as failed_scaffold:
        page.locator("#transfer-only-scaffold-btn").click()
    page.locator("#notice-retry-btn").wait_for(timeout=15000)
    check("regenerating from mistake restores original draft and scope",
          saved_input() == failed_scaffold.value.post_data_json == original_input and "4.1" in original_input["selected_topics"])
    page.locator('[data-topic-id="4.1"]').click()
    page.locator("#problem-input").fill("输入半径，计算圆周长。")
    edited_input = saved_input()
    with page.expect_request("**/api/scaffold") as retried:
        page.locator("#notice-retry-btn").click()
    wait_until(lambda: page.locator("#state-result:not(.hidden)").count() == 1 and not page.locator("#state-result").evaluate("el => el.classList.contains('transfer-only-mode')") and page.locator("#mermaid-render-box svg").count() == 1, timeout=30)
    page.wait_for_timeout(500)
    check("retry repeats original request and preserves newer draft",
          retried.value.post_data_json == original_input and saved_input() == edited_input
          and "4.1" not in edited_input["selected_topics"] and page.input_value("#problem-input") == edited_input["problem"]
          and context_hint.is_visible() and original_input["problem"] in context_hint.inner_text())
    check("transfer-only 用原题生成脚手架 restores scaffold", page.locator("#mermaid-render-box svg").count() == 1 and "挖空" in page.locator("#meta-blanks").inner_text() and page.locator("#transfer-only-banner").is_hidden(), f"meta={page.locator('#meta-blanks').inner_text()!r}")

    # 通用演示不能被当成原题的评分依据，错题本和复盘也要一致。
    book_before = page.evaluate("localStorage.getItem('c_scaffold_mistake_book_v1')")
    page.locator("#sample-buttons button", has_text="闰年判断").first.click()
    page.locator("#submit-btn").click()
    page.locator("#demo-only-banner").wait_for(state="visible")
    fill_even()
    page.locator("#check-blanks-btn").click()
    page.wait_for_selector('#check-overall-badge[data-status="warn"]')
    check("unrelated sample stays ungraded", page.locator("#transfer-content").is_hidden()
          and page.evaluate("localStorage.getItem('c_scaffold_mistake_book_v1')") == book_before)
    with page.expect_download() as demo_info:
        page.locator("#export-review-btn").click()
    demo_text = Path(demo_info.value.path()).read_text(encoding="utf-8")
    check("demo export is labelled and isolated", "离线演示" in demo_text and "偶数求和" in demo_text
          and "闰年" not in demo_text and "全部通过" not in demo_text)

    page.locator("#chapter-list button", has_text="第6章").click()
    topic = page.locator('[data-topic-id="6.2"]')
    topic.click()
    page.locator("#practice-menu summary").click()
    page.locator("#practice-samples button", has_text="数字后读字符").click()
    check("sample explains missing topic without enabling it",
          topic.get_attribute("aria-checked") == "false" and "6.2" not in saved_input()["selected_topics"]
          and page.locator("#input-alert").is_visible() and "6.2" in page.locator("#input-alert-text").inner_text())
    before = len(all_requests)
    page.locator("#submit-btn").click()
    check("missing prerequisite stays visible on submit without sending the exercise",
          page.locator("#input-alert").is_visible() and "6.2" in page.locator("#input-alert-text").inner_text()
          and not any("/api/scaffold" in url for url in all_requests[before:]))
    topic.click()
    with page.expect_response("**/api/scaffold") as local:
        page.locator("#submit-btn").click()
    page.wait_for_selector("#state-result:not(.hidden)")
    check("enabling the requested topic restores offline practice",
          local.value.headers.get("x-provider-used") == "practice" and page.locator("#demo-only-banner").is_hidden())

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
        if ARGS.update_preview:
            # 截图工具会注入临时样式。使用独立页面，原测试页的所有错误仍完整计入断言。
            preview = browser.new_page(viewport={"width": 1440, "height": 900}, locale="zh-CN")
            preview_errors: list[str] = []
            preview.on("console", lambda m: preview_errors.append(m.text) if m.type == "error" else None)
            preview.on("pageerror", lambda e: preview_errors.append(str(e)))
            preview.goto(BASE + "/", wait_until="networkidle")
            preview.locator("#sample-buttons button", has_text="偶数求和").first.click()
            preview.locator("#submit-btn").click()
            preview.locator("#mermaid-render-box svg").wait_for()
            for i, answer in enumerate(("i <= n", "i % 2 == 0", "sum += i")):
                preview.locator("#skeleton-code-tbody .blank-inline-input").nth(i).fill(answer)
            preview.locator("#check-blanks-btn").click()
            preview.locator("#transfer-content").wait_for()
            preview.wait_for_timeout(700)
            preview.evaluate("window.scrollTo(0, 0)")
            preview.wait_for_timeout(400)
            if preview_errors:
                raise RuntimeError(f"预览页加载错误：{preview_errors}")
            preview.screenshot(path=str(PREVIEW_FULL), full_page=True)
            preview.close()
            if preview_errors:
                print(f"[INFO] 预览截图阶段控制台信息：{preview_errors}", flush=True)
                if ARGS.browser != "webkit" or any("Refused to apply a stylesheet" not in e for e in preview_errors):
                    raise RuntimeError("预览截图失败")
            shutil.copyfile(PREVIEW_FULL, REPO / "docs" / "preview.png")
            print(f"[INFO] 已用本次全页截图更新 docs/preview.png（{PREVIEW_FULL.stat().st_size} bytes）", flush=True)
        succeeded = True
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
