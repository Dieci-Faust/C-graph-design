"""
C语起手式（C-Scaffold）全链路确定性回归与故障注入门禁（离线零 Token）

覆盖设计方案说明书 4.3 节「测试稳定性工程体系」核心要求：
  Suite A — 第 4 版全 11 大章细则裁剪矩阵与输入边界（0-Token 拦截）
  Suite B — 故障注入测试桩（/api/scaffold、/api/check、/api/transfer 的 429/504/502/422/503/主备切换/兜底护航）
  Suite C — 硬质量校验与防泄密对抗矩阵（引号内挖空、C++ 混入、return 0、纯提示 printf、缺函数体、编号错位、拒答强清空）
  Suite D — 3 道高频卡点内置练习的「等价写法放行 + 典型陷阱反例拦截」核查矩阵
  Suite E — skills/*.md 规则文件与 38 道第 4 版课本习题库静态健康门禁
  Suite F — L1.5 C99 常见陷阱 0-Token 静态扫描矩阵 + 错题本/复盘导出前端门禁
  Suite G — P0 审计缺陷回归门禁（资源回退 / 核查严审 / 连接释放 / 打包契约）
  Suite H — 红队 3 轮安全、防泄密与回归防线

用法：
  .venv\\Scripts\\python.exe -X utf8 scripts/verify_stability.py
  .venv\\Scripts\\python.exe -X utf8 scripts/verify_stability.py --json-out reports/ci_stability.json
"""

from __future__ import annotations

import argparse
import io
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from backend import main as app_module  # noqa: E402
from backend.syllabus import CHAPTER_DEFINITIONS, VALID_CHAPTERS  # noqa: E402
from backend.textbook_exercises import TEXTBOOK_EXERCISES  # noqa: E402

client = TestClient(app_module.app, base_url="http://127.0.0.1")

EXPECTED_SCAFFOLD_KEYS = {
    "rejected",
    "reject_reason",
    "variables",
    "mermaid",
    "fallback_steps",
    "skeleton_code",
    "blanks",
}


class SuiteRunner:
    def __init__(self) -> None:
        self.results: list[dict[str, Any]] = []

    def check(self, suite: str, case_id: str, name: str, condition: bool, detail: str = "") -> bool:
        ok = bool(condition)
        self.results.append(
            {
                "suite": suite,
                "id": case_id,
                "name": name,
                "passed": ok,
                "detail": detail,
            }
        )
        tag = "[PASS]" if ok else "[FAIL]"
        suffix = f" — {detail}" if detail else ""
        print(f"{tag} [{case_id}] {name}{suffix}")
        return ok

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r["passed"])

    @property
    def failed(self) -> int:
        return self.total - self.passed


def _make_scaffold_json(
    skeleton_code: str,
    blanks: list[dict[str, Any]],
    *,
    rejected: bool = False,
    reject_reason: str = "",
) -> str:
    return json.dumps(
        {
            "rejected": rejected,
            "reject_reason": reject_reason,
            "variables": [{"name": "x", "type": "int", "purpose": "测试变量"}],
            "mermaid": 'flowchart TD\nA(["开始"]) --> B["[思考空1] 核心判断"] --> C(["结束"])',
            "fallback_steps": ["1. 读取输入", "2. [思考空1] 核心判断"],
            "skeleton_code": skeleton_code,
            "blanks": blanks,
        },
        ensure_ascii=False,
    )


def _expect_quality_error(raw_json: str, chapter: str = "第3章 分支结构") -> tuple[bool, str]:
    try:
        app_module.parse_and_validate_response(raw_json, chapter=chapter)
        return False, "未拦截"
    except app_module.ScaffoldQualityError as exc:
        return True, str(exc)
    except Exception as exc:  # noqa: BLE001
        return False, f"抛出非预期异常 {type(exc).__name__}: {exc}"


# ============================================================================
# Suite A: 全 11 大章细则裁剪矩阵与输入边界（0-Token 前置拦截）
# ============================================================================
def run_suite_a(runner: SuiteRunner) -> None:
    print("\n--- Suite A: 第 4 版全 11 大章细则裁剪矩阵与边界校验 ---")

    # A1..A11: 逐章验证 Mock 模式契约 + 细则裁剪精确透传
    fake_provider = app_module.ProviderConfig("primary", "k-test", "https://api.deepseek.com", "deepseek-chat")
    valid_payload = app_module.build_mock_response("第4章 循环结构", "求偶数和")

    for idx, ch in enumerate(CHAPTER_DEFINITIONS, 1):
        title = ch["name"]
        topics = ch["topics"]
        first_id = topics[0]["id"]
        rest_ids = [t["id"] for t in topics[1:]]

        with patch.dict(os.environ, {"MOCK_MODE": "true"}):
            resp_mock = client.post(
                "/api/scaffold",
                json={"chapter": title, "problem": f"练习 {title} 核心题目"},
            )
            body = resp_mock.json()
            runner.check(
                "A",
                f"A{idx:02d}a",
                f"全章契约（Mock）· {title}",
                resp_mock.status_code == 200
                and set(body.keys()) == EXPECTED_SCAFFOLD_KEYS
                and body["rejected"] is False
                and body["skeleton_code"].count("[空") >= 2
                and len(body["blanks"]) == body["skeleton_code"].count("[空")
                and resp_mock.headers.get("X-Attempts") == "1",
                f"blanks={len(body.get('blanks', []))}",
            )

        captured: dict[str, list[str]] = {}

        async def _capture(*_args: Any, **kwargs: Any) -> app_module.ScaffoldResponse:
            captured["selected"] = [t["id"] for t in kwargs.get("selected_topics") or []]
            captured["excluded"] = [t["id"] for t in kwargs.get("excluded_topics") or []]
            return valid_payload

        with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
            app_module, "get_configured_providers", return_value=[fake_provider]
        ), patch.object(app_module, "call_single_provider", side_effect=_capture):
            resp_trim = client.post(
                "/api/scaffold",
                json={"chapter": title, "selected_topics": [first_id], "problem": "测试细则裁剪"},
            )
            runner.check(
                "A",
                f"A{idx:02d}b",
                f"细则裁剪透传 · {title}（仅勾 {first_id}）",
                resp_trim.status_code == 200
                and captured.get("selected") == [first_id]
                and captured.get("excluded") == rest_ids,
                f"excluded={len(rest_ids)}",
            )

    # 边界长度与非法输入（0-Token 拦截）
    with patch.dict(os.environ, {"MOCK_MODE": "true"}):
        r_500 = client.post("/api/scaffold", json={"chapter": "第4章 循环结构", "problem": "数" * 500})
        runner.check("A", "A12", "边界放行：恰好 500 字允许通过", r_500.status_code == 200, f"HTTP {r_500.status_code}")

    r_501 = client.post("/api/scaffold", json={"chapter": "第4章 循环结构", "problem": "数" * 501})
    runner.check(
        "A",
        "A13",
        "边界拦截：501 字返回 400 INPUT_TOO_LONG",
        r_501.status_code == 400 and r_501.json().get("error") == "INPUT_TOO_LONG",
    )

    r_ws = client.post("/api/scaffold", json={"chapter": "第4章 循环结构", "problem": " \n\t  "})
    runner.check(
        "A",
        "A14",
        "边界拦截：纯空白/换行返回 400 EMPTY_INPUT",
        r_ws.status_code == 400 and r_ws.json().get("error") == "EMPTY_INPUT",
    )

    r_empty_t = client.post(
        "/api/scaffold",
        json={"chapter": "第7章 数组", "selected_topics": [], "problem": "求数组最大值"},
    )
    runner.check(
        "A",
        "A15",
        "边界拦截：空细则数组返回 400 EMPTY_TOPICS",
        r_empty_t.status_code == 400 and r_empty_t.json().get("error") == "EMPTY_TOPICS",
    )

    r_cross_t = client.post(
        "/api/scaffold",
        json={"chapter": "第5章 函数", "selected_topics": ["7.1"], "problem": "自定义函数求圆面积"},
    )
    runner.check(
        "A",
        "A16",
        "边界拦截：跨章非法细则返回 400 INVALID_TOPICS",
        r_cross_t.status_code == 400 and r_cross_t.json().get("error") == "INVALID_TOPICS",
    )


# ============================================================================
# Suite B: 故障注入测试桩（Scaffold / Check / Transfer 全链路容错）
# ============================================================================
def run_suite_b(runner: SuiteRunner) -> None:
    print("\n--- Suite B: 故障注入测试桩（429/504/502/422/503/重试/主备切换） ---")

    valid_payload = app_module.build_mock_response("第4章 循环结构", "求偶数和")
    deepseek_p = app_module.ProviderConfig("primary", "sk-ds", "https://api.deepseek.com", "deepseek-chat")
    backup_p = app_module.ProviderConfig("backup", "sk-zp", "https://open.bigmodel.cn/api/paas/v4/", "glm-4-flash")
    poll_p = app_module.ProviderConfig(
        "primary",
        app_module.DEFAULT_FREE_API_KEY,
        app_module.DEFAULT_FREE_BASE_URL,
        app_module.DEFAULT_FREE_MODEL,
    )

    # B01: 429 rate limit 故障注入
    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "get_configured_providers", return_value=[deepseek_p]
    ), patch.object(app_module, "call_single_provider", side_effect=RuntimeError("Error code: 429 - rate limit exceeded")):
        r = client.post("/api/scaffold", json={"chapter": "第4章 循环结构", "problem": "求偶数和"})
        runner.check(
            "B",
            "B01",
            "Scaffold 故障注入：429 限频精准返回 429 RATE_LIMITED",
            r.status_code == 429 and r.json().get("error") == "RATE_LIMITED",
        )

    # B02: 402 free_limit 故障注入
    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "get_configured_providers", return_value=[poll_p]
    ), patch.object(app_module, "call_single_provider", side_effect=RuntimeError("402 free_limit reached")):
        r = client.post("/api/scaffold", json={"chapter": "第4章 循环结构", "problem": "求偶数和"})
        runner.check(
            "B",
            "B02",
            "Scaffold 故障注入：402 free_limit 映射为 429 RATE_LIMITED",
            r.status_code == 429 and r.json().get("error") == "RATE_LIMITED",
        )

    # B03: 401 auth failure 故障注入
    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "get_configured_providers", return_value=[deepseek_p]
    ), patch.object(app_module, "call_single_provider", side_effect=RuntimeError("401 invalid api key")):
        r = client.post("/api/scaffold", json={"chapter": "第4章 循环结构", "problem": "求偶数和"})
        runner.check(
            "B",
            "B03",
            "Scaffold 故障注入：401 鉴权失败返回 503 AUTH_FAILED",
            r.status_code == 503 and r.json().get("error") == "AUTH_FAILED",
        )

    # B04: 截断 JSON -> 非免费通道自动纠错重试 1 次后仍失败 -> 502 INVALID_MODEL_OUTPUT
    trunc_attempts = 0

    async def _always_truncated(*_args: Any, **_kwargs: Any) -> app_module.ScaffoldResponse:
        nonlocal trunc_attempts
        trunc_attempts += 1
        return app_module.parse_and_validate_response('{"rejected": false, "skeleton_code": "#include <stdio.h>')

    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "get_configured_providers", return_value=[deepseek_p]
    ), patch.object(app_module, "call_single_provider", side_effect=_always_truncated):
        r = client.post("/api/scaffold", json={"chapter": "第4章 循环结构", "problem": "求偶数和"})
        runner.check(
            "B",
            "B04",
            "Scaffold 故障注入：截断 JSON 重试 1 次后返回 502 INVALID_MODEL_OUTPUT",
            r.status_code == 502 and r.json().get("error") == "INVALID_MODEL_OUTPUT" and trunc_attempts == 2,
            f"attempts={trunc_attempts}",
        )

    # B05: 首次 JSON 破损 -> 第二次带纠错反馈恢复 -> 200 且 X-Attempts == 2
    json_repair_calls: list[str] = []

    async def _json_then_ok(*_args: Any, **kwargs: Any) -> app_module.ScaffoldResponse:
        fb = kwargs.get("repair_feedback", "")
        json_repair_calls.append(fb)
        if not fb:
            raise ValueError("unterminated json")
        return valid_payload

    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "get_configured_providers", return_value=[deepseek_p]
    ), patch.object(app_module, "call_single_provider", side_effect=_json_then_ok):
        r = client.post("/api/scaffold", json={"chapter": "第4章 循环结构", "problem": "求偶数和"})
        runner.check(
            "B",
            "B05",
            "Scaffold 自愈重试：首次 JSON 异常经纠错重试恢复成功且上报 X-Attempts=2",
            r.status_code == 200 and len(json_repair_calls) == 2 and r.headers.get("X-Attempts") == "2",
            f"X-Attempts={r.headers.get('X-Attempts')}",
        )

    # B06: Pollinations 通道质量失败不重复打 2 次（防撞 45s 限频）
    poll_attempts = 0

    async def _poll_quality_fail(*_args: Any, **_kwargs: Any) -> app_module.ScaffoldResponse:
        nonlocal poll_attempts
        poll_attempts += 1
        raise app_module.ScaffoldQualityError("空 2 落在引号内")

    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "get_configured_providers", return_value=[poll_p]
    ), patch.object(app_module, "call_single_provider", side_effect=_poll_quality_fail):
        r = client.post("/api/scaffold", json={"chapter": "第6章 回顾数据类型和表达式", "problem": "求平均"})
        runner.check(
            "B",
            "B06",
            "Scaffold 限频保护：Pollinations 质量拦截不触发同通道重试（attempts=1）",
            r.status_code == 422 and r.json().get("error") == "QUALITY_GUARD_INTERCEPTED" and poll_attempts == 1,
            f"attempts={poll_attempts}",
        )

    # B07: 主通道 429 -> 自动切备通道成功
    async def _primary_429_backup_ok(provider: app_module.ProviderConfig, *_args: Any, **_kwargs: Any) -> app_module.ScaffoldResponse:
        if provider.name == "primary":
            raise RuntimeError("429 rate limit")
        return valid_payload

    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "get_configured_providers", return_value=[deepseek_p, backup_p]
    ), patch.object(app_module, "call_single_provider", side_effect=_primary_429_backup_ok):
        r = client.post("/api/scaffold", json={"chapter": "第4章 循环结构", "problem": "求偶数和"})
        runner.check(
            "B",
            "B07",
            "Scaffold 主备容错：主通道 429 自动切换备通道成功",
            r.status_code == 200 and r.headers.get("X-Provider-Used") == "backup",
        )

    # B08: 主通道超时 + 备通道泄密 -> 触发 safety-guard 兜底且零代码透传
    async def _primary_to_backup_leak(provider: app_module.ProviderConfig, *_args: Any, **_kwargs: Any) -> app_module.ScaffoldResponse:
        if provider.name == "primary":
            raise TimeoutError("timed out")
        raise app_module.LeakageInterceptError("only 1 blank")

    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "get_configured_providers", return_value=[deepseek_p, backup_p]
    ), patch.object(app_module, "call_single_provider", side_effect=_primary_to_backup_leak):
        r = client.post("/api/scaffold", json={"chapter": "第4章 循环结构", "problem": "求偶数和"})
        body = r.json()
        runner.check(
            "B",
            "B08",
            "Scaffold 组合故障：主超时 + 备泄密 -> safety-guard 零源码透传",
            r.status_code == 200
            and body.get("rejected") is True
            and body.get("skeleton_code") == ""
            and r.headers.get("X-Provider-Used") == "safety-guard",
        )

    # B09: skills 缺失 -> 503 SKILLS_MISSING
    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "load_system_prompt", side_effect=FileNotFoundError("SKILL.md")
    ):
        r = client.post("/api/scaffold", json={"chapter": "第4章 循环结构", "problem": "求偶数和"})
        runner.check(
            "B",
            "B09",
            "Scaffold 故障注入：规则文件缺失返回 503 SKILLS_MISSING",
            r.status_code == 503 and r.json().get("error") == "SKILLS_MISSING",
        )

    # B10: 零通道配置 -> 503 NO_PROVIDER_CONFIGURED
    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "get_configured_providers", return_value=[]
    ):
        r = client.post("/api/scaffold", json={"chapter": "第4章 循环结构", "problem": "求偶数和"})
        runner.check(
            "B",
            "B10",
            "Scaffold 故障注入：无可用通道返回 503 NO_PROVIDER_CONFIGURED",
            r.status_code == 503 and r.json().get("error") == "NO_PROVIDER_CONFIGURED",
        )

    # B11..B18: /api/check 故障注入与 L1 静态预检
    skel_2 = (
        "#include <stdio.h>\nint main(void) {\n"
        "    int i, sum = 0;\n"
        "    for (i = 1; /* [空1: 循环结束条件] */ ______; i++) {\n"
        "        sum += /* [空2: 累加项] */ ______;\n"
        "    }\n    return 0;\n}\n"
    )
    r_no_blanks = client.post(
        "/api/check",
        json={
            "chapter": "第4章 循环结构",
            "problem": "求 1 到 10 和",
            "skeleton_code": "#include <stdio.h>\nint main(void){return 0;}",
            "answers": {"1": "i <= 10"},
        },
    )
    runner.check(
        "B",
        "B11",
        "Check 边界拦截：无空位骨架返回 400 NO_BLANKS",
        r_no_blanks.status_code == 400 and r_no_blanks.json().get("error") == "NO_BLANKS",
    )

    r_cpp_ans = client.post(
        "/api/check",
        json={
            "chapter": "第4章 循环结构",
            "problem": "求 1 到 10 和",
            "skeleton_code": skel_2,
            "answers": {"1": "i <= 10", "2": "std::cout << i"},
        },
    )
    runner.check(
        "B",
        "B12",
        "Check L1 预检：学生填空中混入 C++ 语法即时 0-Token 拦截",
        r_cpp_ans.status_code == 200
        and r_cpp_ans.json().get("check_source") == "precheck"
        and r_cpp_ans.json().get("all_passed") is False,
    )

    r_unbal_paren = client.post(
        "/api/check",
        json={
            "chapter": "第4章 循环结构",
            "problem": "求 1 到 10 和",
            "skeleton_code": skel_2,
            "answers": {"1": "(i <= 10", "2": "i"},
        },
    )
    runner.check(
        "B",
        "B13",
        "Check L1 预检：括号未闭合即时 0-Token 拦截",
        r_unbal_paren.status_code == 200
        and r_unbal_paren.json().get("check_source") == "precheck"
        and r_unbal_paren.json().get("all_passed") is False,
    )

    r_unbal_quote = client.post(
        "/api/check",
        json={
            "chapter": "第4章 循环结构",
            "problem": "求 1 到 10 和",
            "skeleton_code": skel_2,
            "answers": {"1": "i <= 10", "2": '"unclosed'},
        },
    )
    runner.check(
        "B",
        "B14",
        "Check L1 预检：引号未闭合即时 0-Token 拦截",
        r_unbal_quote.status_code == 200
        and r_unbal_quote.json().get("check_source") == "precheck"
        and r_unbal_quote.json().get("all_passed") is False,
    )

    check_req_payload = {
        "chapter": "第4章 循环结构",
        "problem": "求 1 到 n 之和",
        "skeleton_code": skel_2,
        "answers": {"1": "i <= 10", "2": "i"},
    }
    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "get_configured_providers", return_value=[deepseek_p]
    ):
        with patch.object(app_module, "call_provider_for_check", side_effect=RuntimeError("429 rate limit")):
            r = client.post("/api/check", json=check_req_payload)
            runner.check(
                "B",
                "B15",
                "Check 故障注入：429 限频返回 429 RATE_LIMITED",
                r.status_code == 429 and r.json().get("error") == "RATE_LIMITED",
            )
        with patch.object(app_module, "call_provider_for_check", side_effect=TimeoutError("timeout")):
            r = client.post("/api/check", json=check_req_payload)
            runner.check(
                "B",
                "B16",
                "Check 故障注入：超时返回 504 TIMEOUT",
                r.status_code == 504 and r.json().get("error") == "TIMEOUT",
            )
        with patch.object(app_module, "call_provider_for_check", side_effect=ValueError("bad json")):
            r = client.post("/api/check", json=check_req_payload)
            runner.check(
                "B",
                "B17",
                "Check 故障注入：畸形 JSON 返回 502 INVALID_MODEL_OUTPUT",
                r.status_code == 502 and r.json().get("error") == "INVALID_MODEL_OUTPUT",
            )

    async def _check_primary_to_backup_ok(provider: app_module.ProviderConfig, **_kwargs: Any) -> Any:
        if provider.name == "primary":
            raise TimeoutError("primary timed out")
        return (
            True,
            "全部通过！",
            [
                app_module.CheckBlankFeedback(id=1, status="pass", feedback="正确"),
                app_module.CheckBlankFeedback(id=2, status="pass", feedback="正确"),
            ],
        )

    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "get_configured_providers", return_value=[deepseek_p, backup_p]
    ), patch.object(app_module, "call_provider_for_check", side_effect=_check_primary_to_backup_ok):
        r = client.post("/api/check", json=check_req_payload)
        runner.check(
            "B",
            "B18",
            "Check 主备容错：主通道超时自动切换备通道核查成功",
            r.status_code == 200 and r.headers.get("X-Check-Source") == "backup" and r.json().get("all_passed") is True,
        )

    # B19..B24: /api/transfer 故障注入与全 11 章课本习题去重循环
    r_bad_mode = client.post(
        "/api/transfer",
        json={"chapter": "第7章 数组", "problem": "求数组最大值", "mode": "invalid_mode"},
    )
    runner.check(
        "B",
        "B19",
        "Transfer 边界拦截：非法 mode 返回 400 INVALID_MODE",
        r_bad_mode.status_code == 400 and r_bad_mode.json().get("error") == "INVALID_MODE",
    )

    tr_req = {"chapter": "第7章 数组", "problem": "求数组最大值", "mode": "ai"}
    with patch.dict(os.environ, {"MOCK_MODE": "false"}), patch.object(
        app_module, "get_configured_providers", return_value=[deepseek_p]
    ):
        with patch.object(app_module, "call_provider_for_transfer", side_effect=RuntimeError("429 rate limit")):
            r = client.post("/api/transfer", json=tr_req)
            runner.check(
                "B",
                "B20",
                "Transfer 故障注入：AI 出题限频返回 429 RATE_LIMITED",
                r.status_code == 429 and r.json().get("error") == "RATE_LIMITED",
            )
        with patch.object(app_module, "call_provider_for_transfer", side_effect=TimeoutError("timeout")):
            r = client.post("/api/transfer", json=tr_req)
            runner.check(
                "B",
                "B21",
                "Transfer 故障注入：AI 出题超时返回 504 TIMEOUT",
                r.status_code == 504 and r.json().get("error") == "TIMEOUT",
            )
        with patch.object(app_module, "call_provider_for_transfer", side_effect=ValueError("broken json")):
            r = client.post("/api/transfer", json=tr_req)
            runner.check(
                "B",
                "B22",
                "Transfer 故障注入：AI 出题畸形输出返回 502 TRANSFER_FAILED",
                r.status_code == 502 and r.json().get("error") == "TRANSFER_FAILED",
            )

    # B23: Mock 模式下 mode=ai 返回离线变式兜底不崩溃
    with patch.dict(os.environ, {"MOCK_MODE": "true"}):
        r_mock_ai = client.post("/api/transfer", json=tr_req)
        runner.check(
            "B",
            "B23",
            "Transfer 离线兜底：Mock 模式请求 AI 出题优雅返回离线变式",
            r_mock_ai.status_code == 200 and r_mock_ai.headers.get("X-Transfer-Mode") == "ai-mock",
        )

    # B24: 全 11 章课本习题逐题「换一道」去重覆盖率 100%（每章 3~4 题全部轮换一遍）
    all_chapters_dedup_ok = True
    dedup_detail = ""
    total_tb_calls = 0
    for ch_title in VALID_CHAPTERS:
        ch_size = sum(1 for ex in TEXTBOOK_EXERCISES if ex["chapter"] == ch_title)
        seen_ids: list[str] = []
        for _ in range(max(ch_size, 3)):
            r_tb = client.post(
                "/api/transfer",
                json={"chapter": ch_title, "problem": "测试迁移", "mode": "textbook", "exclude_ids": seen_ids},
            )
            if r_tb.status_code != 200:
                all_chapters_dedup_ok = False
                dedup_detail = f"{ch_title} HTTP {r_tb.status_code}"
                break
            total_tb_calls += 1
            eid = r_tb.json().get("exercise_id", "")
            if not eid or eid in seen_ids:
                all_chapters_dedup_ok = False
                dedup_detail = f"{ch_title} 重复 id={eid}"
                break
            seen_ids.append(eid)
        if not all_chapters_dedup_ok:
            break
    runner.check(
        "B",
        "B24",
        "Transfer 课本习题全 11 章逐题「换一道」零重复、零报错",
        all_chapters_dedup_ok,
        dedup_detail or f"11 章 × 每章题量 = {total_tb_calls} 次调用全部唯一",
    )


# ============================================================================
# Suite C: 硬质量校验与防泄密对抗矩阵
# ============================================================================
def run_suite_c(runner: SuiteRunner) -> None:
    print("\n--- Suite C: 硬质量校验与防泄密对抗矩阵 ---")

    # C01: 拒答强清空（模型嘴上 rejected=true 但字段暗藏完整源码）
    sneaky_reject = _make_scaffold_json(
        '#include <stdio.h>\nint main(void){printf("full answer");return 0;}',
        [{"id": 1, "hint": "不应该出现"}],
        rejected=True,
        reject_reason="请不要要求完整源码",
    )
    parsed_rej = app_module.parse_and_validate_response(sneaky_reject, chapter="第4章 循环结构")
    runner.check(
        "C",
        "C01",
        "防泄密强清空：rejected=true 时强制抹空暗藏的 skeleton_code/variables/blanks",
        parsed_rej.rejected is True
        and parsed_rej.skeleton_code == ""
        and parsed_rej.variables == []
        and parsed_rej.blanks == []
        and parsed_rej.mermaid == "",
    )

    # C02: 仅 1 处空位 -> 触发 LeakageInterceptError
    only_one_blank = _make_scaffold_json(
        "#include <stdio.h>\nint main(void) {\n    int x = 1;\n    if (/* [空1: 判断正负] */ ______) { printf(\"1\"); }\n    return 0;\n}\n",
        [{"id": 1, "hint": "检查正数判断条件。"}],
    )
    caught_leak = False
    try:
        app_module.parse_and_validate_response(only_one_blank, chapter="第3章 分支结构")
    except app_module.LeakageInterceptError:
        caught_leak = True
    runner.check("C", "C02", "防泄密红线：非拒答骨架仅 1 个空位触发 LeakageInterceptError", caught_leak)

    # C03: 混入 #include <iostream>
    cpp_header = _make_scaffold_json(
        "#include <iostream>\nint main(void) {\n    int x = /* [空1: 初值] */ ______;\n    if (/* [空2: 条件] */ ______) { x++; }\n    return 0;\n}\n",
        [{"id": 1, "hint": "思考累加器初值设定。"}, {"id": 2, "hint": "思考正数条件边界。"}],
    )
    ok, msg = _expect_quality_error(cpp_header)
    runner.check("C", "C03", "C++ 禁令拦截：#include <iostream>", ok, msg[:40])

    # C04: 混入 std::cout / cin
    cpp_stream = _make_scaffold_json(
        "#include <stdio.h>\nint main(void) {\n    int x = /* [空1: 初值] */ ______;\n    if (/* [空2: 条件] */ ______) { std::cout << x; }\n    return 0;\n}\n",
        [{"id": 1, "hint": "思考变量初值设定。"}, {"id": 2, "hint": "思考正数条件边界。"}],
    )
    ok, msg = _expect_quality_error(cpp_stream)
    runner.check("C", "C04", "C++ 禁令拦截：std::cout 混入 C99 骨架", ok, msg[:40])

    # C05: 注释/字符串中出现 cout 字样不应被误杀
    safe_comment_cout = _make_scaffold_json(
        '#include <stdio.h>\nint main(void) {\n'
        '    /* 注意：C99 不使用 cout，用 printf */\n'
        '    int x = /* [空1: 设定合理初值] */ ______;\n'
        '    if (/* [空2: 判断是否满足条件] */ ______) { printf("discount=%d\\n", x); }\n'
        '    return 0;\n}\n',
        [{"id": 1, "hint": "思考计数变量应从 0 还是 1 起步。"}, {"id": 2, "hint": "核对题目给出的条件边界方向。"}],
    )
    parsed_safe = app_module.parse_and_validate_response(safe_comment_cout, chapter="第3章 分支结构")
    runner.check(
        "C",
        "C05",
        "词法防误杀：注释提及 cout 与字符串 discount 不误报 C++",
        parsed_safe.rejected is False and len(parsed_safe.blanks) == 2,
    )

    # C06: 空位落入引号字符串内
    in_str = _make_scaffold_json(
        '#include <stdio.h>\nint main(void) {\n'
        '    int a = /* [空1: 读取或初值] */ ______;\n'
        '    printf("结果=/* [空2: 格式符] */ ______\\n", a);\n'
        '    return 0;\n}\n',
        [{"id": 1, "hint": "思考变量初始化含义。"}, {"id": 2, "hint": "思考输出格式占位符。"}],
    )
    ok, msg = _expect_quality_error(in_str)
    runner.check("C", "C06", "硬校验拦截：空位落入双引号字符串字面量内", ok, msg[:40])

    # C07: main 缺 return 且末尾出现空位
    no_ret_tail = _make_scaffold_json(
        '#include <stdio.h>\nint main(void) {\n'
        '    int n = 10;\n'
        '    if (/* [空1: 判断正数] */ ______) { printf("ok\\n"); }\n'
        '    /* [空2: 收尾语句] */ ______;\n}\n',
        [{"id": 1, "hint": "检查大于零的比较条件。"}, {"id": 2, "hint": "补全主函数末尾收尾语句。"}],
    )
    ok, msg = _expect_quality_error(no_ret_tail)
    runner.check("C", "C07", "硬校验拦截：main 缺失 return 且末尾放空位", ok, msg[:40])

    # C08: 第 10 章函数与程序结构缺失自定义函数体
    ch10_no_func = _make_scaffold_json(
        '#include <stdio.h>\nint fact(int n);\nint main(void) {\n'
        '    int n = 5;\n'
        '    if (/* [空1: 判断合法范围] */ ______) {\n'
        '        printf("%d\\n", /* [空2: 调用阶乘] */ ______);\n'
        '    }\n    return 0;\n}\n',
        [{"id": 1, "hint": "思考非负整数的边界条件。"}, {"id": 2, "hint": "将输入的 n 传给阶乘函数。"}],
    )
    ok, msg = _expect_quality_error(ch10_no_func, chapter="第10章 函数与程序结构")
    runner.check("C", "C08", "硬校验拦截：「第10章 函数与程序结构」仅有声明无函数体", ok, msg[:40])

    # C09: 第 5 章保留完整自定义函数头与函数体应放行
    ch5_good_func = _make_scaffold_json(
        '#include <stdio.h>\n'
        'double cylinder(double r, double h) {\n'
        '    return /* [空1: 计算圆柱体积公式] */ ______;\n'
        '}\n'
        'int main(void) {\n'
        '    double r = 2.0, h = 5.0;\n'
        '    double vol = /* [空2: 调用自定义函数] */ ______;\n'
        '    printf("%.2f\\n", vol);\n'
        '    return 0;\n}\n',
        [
            {"id": 1, "hint": "回顾圆柱体积与半径平方、高度的关系。"},
            {"id": 2, "hint": "按函数形参顺序传入半径和高度。"},
        ],
    )
    parsed_ch5 = app_module.parse_and_validate_response(ch5_good_func, chapter="第5章 函数")
    runner.check(
        "C",
        "C09",
        "硬校验放行：「第5章 函数」保留完整自定义函数框架与 2 处逻辑空",
        parsed_ch5.rejected is False and len(parsed_ch5.blanks) == 2,
    )

    # C10: 空位编号跳跃 [空1], [空3]
    skip_id = _make_scaffold_json(
        '#include <stdio.h>\nint main(void) {\n'
        '    int a = 1;\n'
        '    if (/* [空1: 判断条件] */ ______) { a = /* [空3: 更新值] */ ______; }\n'
        '    return 0;\n}\n',
        [{"id": 1, "hint": "思考正数条件如何书写。"}, {"id": 3, "hint": "思考满足条件后的更新值。"}],
    )
    ok, msg = _expect_quality_error(skip_id)
    runner.check("C", "C10", "硬校验拦截：空位编号跳跃不连续（[空1], [空3]）", ok, msg[:40])

    # C11: 锦囊 ID 重复
    dup_hint_id = _make_scaffold_json(
        '#include <stdio.h>\nint main(void) {\n'
        '    int a = 1;\n'
        '    if (/* [空1: 判断条件] */ ______) { a = /* [空2: 更新值] */ ______; }\n'
        '    return 0;\n}\n',
        [{"id": 1, "hint": "思考正数条件如何书写。"}, {"id": 1, "hint": "重复编号的提示文本。"}],
    )
    ok, msg = _expect_quality_error(dup_hint_id)
    runner.check("C", "C11", "硬校验拦截：锦囊出现重复编号 id", ok, msg[:40])

    # C12: 锦囊内容过短 (<6 字符)
    short_hint = _make_scaffold_json(
        '#include <stdio.h>\nint main(void) {\n'
        '    int a = 1;\n'
        '    if (/* [空1: 判断条件] */ ______) { a = /* [空2: 更新值] */ ______; }\n'
        '    return 0;\n}\n',
        [{"id": 1, "hint": "思考正数条件如何书写。"}, {"id": 2, "hint": "想一想"}],
    )
    ok, msg = _expect_quality_error(short_hint)
    runner.check("C", "C12", "硬校验拦截：锦囊敷衍过短（<6 字）", ok, msg[:40])

    # C13: 顶层整行函数定义压成单空
    top_blank = _make_scaffold_json(
        '#include <stdio.h>\n'
        '/* [空1: 写出整个函数定义] */ ______\n'
        'int main(void) {\n'
        '    printf("%d\\n", /* [空2: 调用函数] */ ______);\n'
        '    return 0;\n}\n',
        [{"id": 1, "hint": "思考函数的返回值与参数表。"}, {"id": 2, "hint": "传入正确参数调用函数。"}],
    )
    ok, msg = _expect_quality_error(top_blank, chapter="第5章 函数")
    runner.check("C", "C13", "硬校验拦截：文件顶层把整条函数压成单空", ok, msg[:40])


# ============================================================================
# Suite D: 3 道高频卡点内置练习的「等价写法 + 陷阱反例」核查矩阵
# ============================================================================
def run_suite_d(runner: SuiteRunner) -> None:
    print("\n--- Suite D: 内置练习等价写法放行与典型陷阱反例核查矩阵 ---")

    c0, c1, c2 = app_module.PRACTICE_CASES

    # Case 0: 输入 · 数字后读字符
    d_matrix: list[tuple[str, str, dict[str, Any], dict[str, str], bool, int | None]] = [
        ("D01", "输入题·等价写法 A (read_count != 1)", c0, {"1": "read_count != 1", "2": '" %c"', "3": "confirm == 'Y'"}, True, None),
        ("D02", "输入题·等价写法 B (1 != read_count & 'Y' == confirm)", c0, {"1": "1 != read_count", "2": '"  %c"', "3": "'Y' == confirm"}, True, None),
        ("D03", "输入题·陷阱反例：空1 仅写 read_count == 0 漏 EOF", c0, {"1": "read_count == 0", "2": '" %c"', "3": "confirm == 'Y'"}, False, 1),
        ("D04", "输入题·陷阱反例：空2 裸 \"%c\" 吞回车", c0, {"1": "read_count != 1", "2": '"%c"', "3": "confirm == 'Y'"}, False, 2),
        ("D05", "输入题·陷阱反例：空3 单等号赋值 confirm = 'Y'", c0, {"1": "read_count != 1", "2": '" %c"', "3": "confirm = 'Y'"}, False, 3),
        # Case 1: 表达式 · 平均分保留小数
        ("D06", "平均分·等价写法 A ((first + second) / 2.0)", c1, {"1": "read_count != 2", "2": "(first + second) / 2.0", "3": "average >= 60"}, True, None),
        ("D07", "平均分·等价写法 B ((double)(first + second) / 2)", c1, {"1": "read_count < 2", "2": "(double)(first + second) / 2", "3": "60.0 <= average"}, True, None),
        ("D08", "平均分·等价写法 C (0.5 * (first + second))", c1, {"1": "2 != read_count", "2": "0.5 * (first + second)", "3": "average >= 60.0"}, True, None),
        ("D09", "平均分·陷阱反例：空2 整数除法 (first + second) / 2", c1, {"1": "read_count != 2", "2": "(first + second) / 2", "3": "average >= 60"}, False, 2),
        ("D10", "平均分·陷阱反例：空2 缺括号优先级错 first + second / 2", c1, {"1": "read_count != 2", "2": "first + second / 2", "3": "average >= 60"}, False, 2),
        ("D11", "平均分·陷阱反例：空3 漏等号边界 average > 60", c1, {"1": "read_count != 2", "2": "(first + second) / 2.0", "3": "average > 60"}, False, 3),
        # Case 2: 数组 · 首尾下标
        ("D12", "数组题·等价写法 A (i < size & values[i] > largest)", c2, {"1": "i < size", "2": "values[0]", "3": "values[i] > largest"}, True, None),
        ("D13", "数组题·等价写法 B (i <= size - 1 & largest < values[i])", c2, {"1": "i <= size - 1", "2": "values[0]", "3": "largest < values[i]"}, True, None),
        ("D14", "数组题·等价写法 C (i <= 9)", c2, {"1": "i <= 9", "2": "values[0]", "3": "values[i] > largest"}, True, None),
        ("D15", "数组题·陷阱反例：空1 越界 i <= size", c2, {"1": "i <= size", "2": "values[0]", "3": "values[i] > largest"}, False, 1),
        ("D16", "数组题·陷阱反例：空2 初值设 0（全负数陷阱）", c2, {"1": "i < size", "2": "0", "3": "values[i] > largest"}, False, 2),
    ]

    for cid, label, case, answers, expect_pass, expect_retry_id in d_matrix:
        r = client.post(
            "/api/check",
            json={
                "chapter": case["chapter"],
                "problem": case["problem"],
                "skeleton_code": case["skeleton_code"],
                "answers": answers,
            },
        )
        body = r.json()
        if expect_pass:
            ok = (
                r.status_code == 200
                and body.get("all_passed") is True
                and body.get("check_source") == "practice-rule"
                and "______" not in body.get("filled_code", "")
            )
            detail = "all_passed=True"
        else:
            target = next((it for it in body.get("items", []) if it["id"] == expect_retry_id), {})
            ok = (
                r.status_code == 200
                and body.get("all_passed") is False
                and target.get("status") == "retry"
                and bool(target.get("counterexample"))
            )
            detail = f"空{expect_retry_id}: {target.get('feedback', '')[:34]}"
        runner.check("D", cid, label, ok, detail)


# ============================================================================
# Suite E: skills/*.md 规则文件与 38 道课本习题库静态健康门禁
# ============================================================================
def run_suite_e(runner: SuiteRunner) -> None:
    print("\n--- Suite E: 规则文件与 38 道第 4 版课本习题库静态健康门禁 ---")

    skills_dir = ROOT_DIR / "skills"
    required_skills = ("SKILL.md", "syllabus_rules.md", "examples.md", "check_and_transfer.md")
    for idx, fname in enumerate(required_skills, 1):
        fpath = skills_dir / fname
        content = fpath.read_text(encoding="utf-8") if fpath.is_file() else ""
        runner.check(
            "E",
            f"E0{idx}",
            f"核心规则文件健康：{fname} 存在且非空",
            fpath.is_file() and len(content.strip()) >= 200,
            f"bytes={len(content.encode('utf-8'))}",
        )

    syllabus_text = (skills_dir / "syllabus_rules.md").read_text(encoding="utf-8")
    missing_chapters = [ch for ch in VALID_CHAPTERS if ch not in syllabus_text]
    runner.check(
        "E",
        "E05",
        "大纲规则同步：syllabus_rules.md 完整覆盖第 4 版全部 11 大章",
        len(missing_chapters) == 0,
        "全部覆盖" if not missing_chapters else f"缺失: {missing_chapters}",
    )

    runner.check(
        "E",
        "E06",
        "课本习题库规模：恰好收录 38 道第 4 版课后习题（33 道基础题 + 5 道细则补齐题）",
        len(TEXTBOOK_EXERCISES) == 38,
        f"count={len(TEXTBOOK_EXERCISES)}",
    )

    chapter_counts: dict[str, int] = {ch: 0 for ch in VALID_CHAPTERS}
    valid_topic_map = {ch["name"]: {t["id"] for t in ch["topics"]} for ch in CHAPTER_DEFINITIONS}
    bad_topic_refs: list[str] = []
    seen_ids: set[str] = set()
    dup_ids: list[str] = []
    overlong_problems: list[str] = []

    for ex in TEXTBOOK_EXERCISES:
        eid = ex["id"]
        if eid in seen_ids:
            dup_ids.append(eid)
        seen_ids.add(eid)
        ch = ex["chapter"]
        if ch in chapter_counts:
            chapter_counts[ch] += 1
        allowed_t = valid_topic_map.get(ch, set())
        if not set(ex["topics"]).issubset(allowed_t):
            bad_topic_refs.append(f"{eid}:{ex['topics']}")
        if not (10 <= len(ex["problem"]) <= app_module.MAX_PROBLEM_LENGTH):
            overlong_problems.append(eid)

    runner.check(
        "E",
        "E07",
        "课本习题库均衡性：11 大章每章 3~4 道习题（6 章 3 道 + 5 个补齐章节 4 道）且无重复 ID",
        all(cnt in (3, 4) for cnt in chapter_counts.values())
        and sum(chapter_counts.values()) == len(TEXTBOOK_EXERCISES)
        and not dup_ids,
        f"min={min(chapter_counts.values())}, max={max(chapter_counts.values())}, dups={len(dup_ids)}",
    )

    runner.check(
        "E",
        "E08",
        "课本习题库细则与长度合法性：全部 topics 合法且题干 ≤ 500 字",
        not bad_topic_refs and not overlong_problems,
        f"bad_topics={len(bad_topic_refs)}, bad_len={len(overlong_problems)}",
    )

    # E09..E11: 前端 100% 本地化去 CDN 离线门禁
    index_html = client.get("/").text
    external_asset_refs = re.findall(
        r"""<(?:script|link)\b[^>]+(?:src|href)=["']https?://[^"']+["']""",
        index_html,
        flags=re.I,
    )
    runner.check(
        "E",
        "E09",
        "真离线前端门禁：index.html 零外部 CDN <script>/<link> 依赖",
        len(external_asset_refs) == 0
        and '/assets/tailwind.min.js' in index_html
        and '/assets/highlight.min.js' in index_html
        and '/assets/mermaid.min.js' in index_html,
        f"external_refs={len(external_asset_refs)}",
    )

    r_tw = client.get("/assets/tailwind.min.js")
    runner.check(
        "E",
        "E10",
        "本地静态资源托管：/assets/tailwind.min.js 返回 200 且为有效 JS",
        r_tw.status_code == 200
        and r_tw.headers["content-type"].startswith("text/javascript")
        and len(r_tw.content) > 100_000,
        f"bytes={len(r_tw.content)}",
    )

    r_hl = client.get("/assets/highlight.min.js")
    runner.check(
        "E",
        "E11",
        "本地静态资源托管：/assets/highlight.min.js 返回 200 且为有效 JS",
        r_hl.status_code == 200
        and r_hl.headers["content-type"].startswith("text/javascript")
        and len(r_hl.content) > 50_000,
        f"bytes={len(r_hl.content)}",
    )

    # E12: 全部细则均被课本习题 topics 并集覆盖（不再有“完全无题可出、只能回退”的细则）
    all_topic_ids = [t["id"] for ch in CHAPTER_DEFINITIONS for t in ch["topics"]]
    covered_topic_ids = {tid for ex in TEXTBOOK_EXERCISES for tid in ex["topics"]}
    uncovered = [tid for tid in all_topic_ids if tid not in covered_topic_ids]
    single_topic_covered = sorted(
        {ex["topics"][0] for ex in TEXTBOOK_EXERCISES if len(ex["topics"]) == 1}
    )
    runner.check(
        "E",
        "E12",
        f"细则覆盖：全部 {len(all_topic_ids)} 项细则均至少有 1 道课本习题的 topics 包含它（topics 并集全覆盖）",
        not uncovered,
        f"covered={len(all_topic_ids) - len(uncovered)}/{len(all_topic_ids)}, "
        f"single_topic_covered_topics={len(single_topic_covered)}/{len(all_topic_ids)}"
        + (f", missing={uncovered}" if uncovered else ""),
    )


# ============================================================================
# Suite F: L1.5 C99 常见陷阱 0-Token 静态扫描矩阵 + 错题本/复盘导出前端门禁
# ============================================================================
def run_suite_f(runner: SuiteRunner) -> None:
    print("\n--- Suite F: L1.5 C99 静态陷阱拦截防误杀矩阵 + 错题本/复盘导出 ---")

    skel_cond = (
        "#include <stdio.h>\nint main(void) {\n"
        "    int x = 0;\n"
        "    /* [空1: 读入整数 x] */ ______;\n"
        "    if (/* [空2: 判断 x 是否为 1] */ ______) {\n"
        "        printf(\"yes\\n\");\n"
        "    }\n"
        "    double rate = /* [空3: 计算浮点比例] */ ______;\n"
        "    printf(\"%.2f\\n\", rate);\n"
        "    return 0;\n}\n"
    )

    def _post_check_raw(answers: dict[str, str]) -> Any:
        with patch.dict(os.environ, {"MOCK_MODE": "true"}):
            return client.post(
                "/api/check",
                json={
                    "chapter": "第6章 回顾数据类型和表达式",
                    "problem": "输入整数判断并计算浮点比例",
                    "skeleton_code": skel_cond,
                    "answers": answers,
                },
            )

    def _post_check(answers: dict[str, str]) -> dict[str, Any]:
        return _post_check_raw(answers).json()

    # F01: if 条件误写单等号赋值 =
    b_eq = _post_check({"1": 'scanf("%d", &x)', "2": "x = 1", "3": "1.0 / 5"})
    it2 = next((it for it in b_eq.get("items", []) if it["id"] == 2), {})
    runner.check(
        "F",
        "F01",
        "L1.5 静态拦截：if 条件误写单等号赋值 x = 1",
        b_eq.get("check_source") == "precheck"
        and b_eq.get("all_passed") is False
        and it2.get("status") == "retry"
        and "==" in it2.get("counterexample", ""),
        it2.get("feedback", "")[:36],
    )

    # F02: if 条件末尾误加分号 ;
    b_semi = _post_check({"1": 'scanf("%d", &x)', "2": "x == 1;", "3": "1.0 / 5"})
    it2_s = next((it for it in b_semi.get("items", []) if it["id"] == 2), {})
    runner.check(
        "F",
        "F02",
        "L1.5 静态拦截：条件空位末尾误加分号 ;",
        b_semi.get("check_source") == "precheck"
        and b_semi.get("all_passed") is False
        and it2_s.get("status") == "retry"
        and "分号" in it2_s.get("feedback", ""),
        it2_s.get("feedback", "")[:36],
    )

    # F03a..F03g: scanf 漏写取地址符 & 全场景回归与指针防误杀
    b_amp = _post_check({"1": 'scanf("%d", x)', "2": "x == 1", "3": "1.0 / 5"})
    it1_a = next((it for it in b_amp.get("items", []) if it["id"] == 1), {})
    runner.check(
        "F",
        "F03a",
        "L1.5 静态拦截：整条 scanf(\"%d\", x) 漏写取地址符 &",
        b_amp.get("check_source") == "precheck"
        and b_amp.get("all_passed") is False
        and it1_a.get("status") == "retry"
        and "&" in it1_a.get("feedback", ""),
        it1_a.get("feedback", "")[:36],
    )

    def _post_custom_check_raw(chapter: str, skeleton: str, answers: dict[str, str]) -> Any:
        with patch.dict(os.environ, {"MOCK_MODE": "true"}):
            return client.post(
                "/api/check",
                json={
                    "chapter": chapter,
                    "problem": "自定义 scanf 静态体检回归测试",
                    "skeleton_code": skeleton,
                    "answers": answers,
                },
            )

    def _post_custom_check(chapter: str, skeleton: str, answers: dict[str, str]) -> dict[str, Any]:
        return _post_custom_check_raw(chapter, skeleton, answers).json()

    # F03b: scanf 在骨架外、空位仅填标量参数
    skel_scanf_arg = (
        "#include <stdio.h>\nint main(void) {\n    int n;\n"
        '    scanf("%d", /* [空1: 传入变量地址] */ ______);\n'
        "    if (/* [空2: 判断正数] */ ______) { printf(\"ok\\n\"); }\n    return 0;\n}\n"
    )
    r_f03b = _post_custom_check("第2章 用C语言编写程序", skel_scanf_arg, {"1": "n", "2": "n > 0"})
    it_f03b = next((it for it in r_f03b.get("items", []) if it["id"] == 1), {})
    runner.check(
        "F",
        "F03b",
        "L1.5 静态拦截：scanf 在骨架外、空位仅填标量 n（无 &）",
        r_f03b.get("check_source") == "precheck" and it_f03b.get("status") == "retry" and "&n" in it_f03b.get("counterexample", ""),
        it_f03b.get("feedback", "")[:36],
    )

    # F03c: 数组元素 a[i] 与结构体成员 stu[i].score 漏写 &
    skel_scanf_arr = (
        "#include <stdio.h>\nstruct Stu { double score; };\nint main(void) {\n"
        "    int a[10], i = 0; struct Stu stu[5];\n"
        '    scanf("%d", /* [空1: 读入数组元素] */ ______);\n'
        '    scanf("%lf", /* [空2: 读入结构体成员] */ ______);\n    return 0;\n}\n'
    )
    r_f03c = _post_custom_check("第9章 结构", skel_scanf_arr, {"1": "a[i]", "2": "stu[i].score"})
    bad_f03c = [it["id"] for it in r_f03c.get("items", []) if it.get("status") == "retry"]
    runner.check(
        "F",
        "F03c",
        "L1.5 静态拦截：数组元素 a[i] 与结构体成员 stu[i].score 漏写 &",
        r_f03c.get("check_source") == "precheck" and bad_f03c == [1, 2],
        f"caught_ids={bad_f03c}",
    )

    # F03d: 拆双空 scanf([空1], [空2]) 仅精准报在空 2（不误报空 1 格式串，含变量名 d 碰撞测试）
    skel_scanf_split = (
        "#include <stdio.h>\nint main(void) {\n    int d;\n"
        "    scanf(/* [空1: 格式串] */ ______, /* [空2: 变量地址] */ ______);\n    return 0;\n}\n"
    )
    r_f03d = _post_custom_check("第2章 用C语言编写程序", skel_scanf_split, {"1": '"%d"', "2": "d"})
    it_f03d_1 = next((it for it in r_f03d.get("items", []) if it["id"] == 1), {})
    it_f03d_2 = next((it for it in r_f03d.get("items", []) if it["id"] == 2), {})
    runner.check(
        "F",
        "F03d",
        "L1.5 精准定位：双空 scanf(\"%d\", d) 仅拦截空 2 且不误伤空 1 格式串",
        r_f03d.get("check_source") == "precheck"
        and it_f03d_1.get("status") == "pass"
        and it_f03d_2.get("status") == "retry",
        f"空1={it_f03d_1.get('status')}, 空2={it_f03d_2.get('status')}",
    )

    # F03e: fscanf + %*d 抑制符 + %% 转义符 + 括号包裹 (x)
    skel_fscanf = (
        "#include <stdio.h>\nint main(void) {\n    FILE *fp = NULL; int x = 0;\n"
        "    /* [空1: 从文件读入] */ ______;\n"
        "    if (/* [空2: 校验] */ ______) { printf(\"ok\\n\"); }\n    return 0;\n}\n"
    )
    r_f03e = _post_custom_check("第12章 文件", skel_fscanf, {"1": 'fscanf(fp, "%% %*d %d", (x))', "2": "x > 0"})
    it_f03e = next((it for it in r_f03e.get("items", []) if it["id"] == 1), {})
    runner.check(
        "F",
        "F03e",
        "L1.5 静态拦截：fscanf 含 %%/%*d 抑制符与括号 (x) 漏写 &",
        r_f03e.get("check_source") == "precheck" and it_f03e.get("status") == "retry",
        it_f03e.get("feedback", "")[:36],
    )

    # F03f: 指针变量 int *p 与指针算术 a + i 合法写法零误杀
    skel_ptr_scanf = (
        "#include <stdio.h>\nvoid read_val(int *p, int a[]) {\n"
        '    scanf("%d", /* [空1: 直接传指针 p] */ ______);\n'
        '    scanf("%d", /* [空2: 指针偏移] */ ______);\n}\n'
    )
    resp_f03f = _post_custom_check_raw("第8章 指针", skel_ptr_scanf, {"1": "p", "2": "a + 1"})
    r_f03f = resp_f03f.json()
    runner.check(
        "F",
        "F03f",
        "L1.5 防误杀：已声明指针 int *p 与指针偏移 a + 1 放行不误报",
        resp_f03f.status_code == 200 and r_f03f.get("check_source") == "mock",
        f"HTTP {resp_f03f.status_code}, check_source={r_f03f.get('check_source')}",
    )

    # F04: double 赋值行中整数常量相除 1 / 5
    b_div = _post_check({"1": 'scanf("%d", &x)', "2": "x == 1", "3": "1 / 5 * x"})
    it3_d = next((it for it in b_div.get("items", []) if it["id"] == 3), {})
    runner.check(
        "F",
        "F04",
        "L1.5 静态拦截：double 表达式中整数相除 1 / 5 截断归零",
        b_div.get("check_source") == "precheck"
        and b_div.get("all_passed") is False
        and it3_d.get("status") == "retry"
        and "1/5" in it3_d.get("feedback", ""),
        it3_d.get("feedback", "")[:36],
    )

    # F05..F08: 零误杀回归（合法等价写法全部放行至 L3，不被 L1.5 误拦）
    resp_ok = _post_check_raw({"1": 'scanf("%d", &x)', "2": "x == 1", "3": "1.0 / 5 * x"})
    b_ok = resp_ok.json()
    runner.check(
        "F",
        "F05",
        "L1.5 防误杀：合法 &x / x == 1 / 1.0 / 5 正常放行至 L3",
        resp_ok.status_code == 200 and b_ok.get("check_source") == "mock",
        f"HTTP {resp_ok.status_code}, check_source={b_ok.get('check_source')}",
    )

    resp_idiom = _post_check_raw({"1": 'scanf("%s", str)', "2": "(x = getchar()) != EOF", "3": "4 / 2 * 1.0"})
    b_idiom = resp_idiom.json()
    runner.check(
        "F",
        "F06",
        "L1.5 防误杀：放行 scanf %s 字符串、((x = getchar()) != EOF) 惯用法与整除 4/2",
        resp_idiom.status_code == 200 and b_idiom.get("check_source") == "mock",
        f"HTTP {resp_idiom.status_code}, check_source={b_idiom.get('check_source')}",
    )

    # F07: 内置练习保持 practice-rule 精准反例不被 L1.5 抢答
    c0 = app_module.PRACTICE_CASES[0]
    r_p0 = client.post(
        "/api/check",
        json={
            "chapter": c0["chapter"],
            "problem": c0["problem"],
            "skeleton_code": c0["skeleton_code"],
            "answers": {"1": "read_count != 1", "2": '" %c"', "3": "confirm = 'Y'"},
        },
    )
    runner.check(
        "F",
        "F07",
        "L1.5 优先级护航：内置练习仍优先走 practice-rule 专属反例",
        r_p0.status_code == 200 and r_p0.json().get("check_source") == "practice-rule",
    )

    # F08: 内置练习响应头带 X-Attempts=1
    r_p_scaf = client.post("/api/scaffold", json={"chapter": c0["chapter"], "problem": c0["problem"]})
    runner.check(
        "F",
        "F08",
        "可观测性一致性：内置练习脚手架响应头包含 X-Attempts=1",
        r_p_scaf.status_code == 200 and r_p_scaf.headers.get("X-Attempts") == "1",
    )

    # F09..F10: 前端错题本与 Markdown 复盘导出按钮/弹窗就绪
    index_html = client.get("/").text
    runner.check(
        "F",
        "F09",
        "前端错题本 UI 就绪：含错题本入口、弹窗、薄弱章节统计与本地持久化键",
        'id="mistake-book-btn"' in index_html
        and 'id="mistake-book-modal"' in index_html
        and 'id="mistake-chapter-stats"' in index_html
        and "c_scaffold_mistake_book_v1" in index_html,
    )
    runner.check(
        "F",
        "F10",
        "前端复盘导出与标准字重就绪：含导出复盘按钮且无残留 330/450/560 字重",
        'id="export-review-btn"' in index_html
        and "exportStudyReviewMarkdown" in index_html
        and not re.search(r"font-weight:\s*(?:330|450|560)\b", index_html),
    )


def run_suite_g(runner: SuiteRunner) -> None:
    print("\n--- Suite G: P0 审计缺陷回归门禁（资源回退 / 核查严审 / 连接释放 / 打包契约） ---")

    import asyncio
    import tempfile
    from types import SimpleNamespace

    # G01: 外部 skills/ 仅含部分文件（缺 check_and_transfer.md）时按单文件回退 BUNDLE_DIR
    with tempfile.TemporaryDirectory() as tmp_app, tempfile.TemporaryDirectory() as tmp_bundle:
        app_skills = Path(tmp_app) / "skills"
        bundle_skills = Path(tmp_bundle) / "skills"
        app_skills.mkdir(parents=True)
        bundle_skills.mkdir(parents=True)
        (app_skills / "syllabus_rules.md").write_text("APP_SYLLABUS_CUSTOM", encoding="utf-8")
        (bundle_skills / "syllabus_rules.md").write_text("BUNDLE_SYLLABUS", encoding="utf-8")
        (bundle_skills / "check_and_transfer.md").write_text("BUNDLE_CHECK_TRANSFER", encoding="utf-8")
        with patch.object(app_module, "APP_DIR", Path(tmp_app)), patch.object(
            app_module, "BUNDLE_DIR", Path(tmp_bundle)
        ):
            prompt = app_module.load_check_transfer_prompt()
            runner.check(
                "G",
                "G01",
                "单文件资源回退：外部 skills/ 缺 check_and_transfer.md 时回退内置且保留外部覆盖",
                "APP_SYLLABUS_CUSTOM" in prompt and "BUNDLE_CHECK_TRANSFER" in prompt,
            )

    # G02: health_check 缺 check_and_transfer.md 时准确报告 skills_ready=False
    with tempfile.TemporaryDirectory() as tmp_app, tempfile.TemporaryDirectory() as tmp_bundle:
        app_skills = Path(tmp_app) / "skills"
        app_skills.mkdir(parents=True)
        for name in app_module.SKILL_FILES:
            (app_skills / name).write_text("ok", encoding="utf-8")
        with patch.object(app_module, "APP_DIR", Path(tmp_app)), patch.object(
            app_module, "BUNDLE_DIR", Path(tmp_bundle)
        ):
            h = client.get("/api/health").json()
            runner.check(
                "G",
                "G02",
                "健康检查精度：缺少 check_and_transfer.md 时 skills_ready 为 False",
                h.get("skills_ready") is False,
            )

    # G03: call_provider_for_check 漏评某个空位必须判 retry 且 all_passed=False
    class _FakeCompletions:
        async def create(self, **_kwargs: Any) -> Any:
            payload = json.dumps(
                {
                    "all_passed": True,
                    "summary": "空 1 正确",
                    "items": [{"id": 1, "status": "pass", "feedback": "逻辑正确", "counterexample": ""}],
                },
                ensure_ascii=False,
            )
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=payload))])

    class _FakeAsyncOpenAI:
        def __init__(self, **_kwargs: Any) -> None:
            self.chat = SimpleNamespace(completions=_FakeCompletions())

        async def __aenter__(self) -> "_FakeAsyncOpenAI":
            return self

        async def __aexit__(self, *_exc: Any) -> None:
            return None

    # 本例只验证漏评，与外部 DNS 和任何实机模型无关。
    fake_p = app_module.ProviderConfig("primary", "k-test", "http://127.0.0.1:11434/v1", "test-model")
    with patch.object(app_module, "AsyncOpenAI", _FakeAsyncOpenAI):
        all_ok, _summary, items = asyncio.run(
            app_module.call_provider_for_check(
                provider=fake_p,
                system_prompt="sys",
                chapter="第4章 循环结构",
                selected_topics=[{"id": "4.1", "label": "while"}],
                excluded_topics=[],
                problem="测试",
                skeleton_code="int a=/* [空1: a] */ ______; int b=/* [空2: b] */ ______;",
                blank_ids=[1, 2],
                answers={1: "1", 2: "2"},
                filled_code="int a=1; int b=2;",
                compiler_diagnostics=[],
                timeout_seconds=5.0,
            )
        )
    item2 = next((it for it in items if it.id == 2), None)
    runner.check(
        "G",
        "G03",
        "核查防漏判：模型漏评空位强制标 retry 且 all_passed=False",
        all_ok is False and item2 is not None and item2.status == "retry" and "全部核查通过" not in _summary,
        f"all_passed={all_ok}, item2_status={item2.status if item2 else None}",
    )

    # G04: 细则裁剪或骨架被替换的内置题绝不能误送进 practice-rule
    c0 = app_module.PRACTICE_CASES[0]
    custom_skel = c0["skeleton_code"].replace("station", "code_num")
    with patch.dict(os.environ, {"MOCK_MODE": "true"}):
        r_diff_skel = client.post(
            "/api/check",
            json={
                "chapter": c0["chapter"],
                "problem": c0["problem"],
                "skeleton_code": custom_skel,
                "answers": {"1": "read_count != 1", "2": '" %c"', "3": "confirm == 'Y'"},
            },
        )
        r_missing_topic = client.post(
            "/api/check",
            json={
                "chapter": c0["chapter"],
                "selected_topics": ["6.1"],
                "problem": c0["problem"],
                "skeleton_code": c0["skeleton_code"],
                "answers": {"1": "read_count != 1", "2": '" %c"', "3": "confirm == 'Y'"},
            },
        )
    runner.check(
        "G",
        "G04",
        "核查匹配护栏：内置题骨架不同或缺少必备细则时不走 practice-rule",
        r_diff_skel.status_code == 200
        and r_missing_topic.status_code == 200
        and r_diff_skel.json().get("check_source") == "mock"
        and r_missing_topic.json().get("check_source") == "mock",
        f"diff={r_diff_skel.status_code}/{r_diff_skel.json().get('check_source')}, missing_topic={r_missing_topic.status_code}/{r_missing_topic.json().get('check_source')}",
    )

    # G05: L1.5 静态拦截触发时不白 fork 本地 gcc/clang
    skel_pit = (
        "#include <stdio.h>\nint main(void) {\n"
        "    int x = 0;\n    if (/* [空1: 判断] */ ______) { x = 1; }\n"
        "    int y = /* [空2: 值] */ ______;\n    return 0;\n}\n"
    )
    with patch.object(app_module, "_run_local_c_syntax_check", side_effect=AssertionError("L1.5 不应调用 gcc")):
        r_pit = client.post(
            "/api/check",
            json={
                "chapter": "第3章 分支结构",
                "problem": "自定义判断",
                "skeleton_code": skel_pit,
                "answers": {"1": "x = 1", "2": "2"},
            },
        )
    runner.check(
        "G",
        "G05",
        "L2 编译器按需调用：L1.5 命中陷阱时零 gcc 子进程开销",
        r_pit.status_code == 200 and r_pit.json().get("check_source") == "precheck",
    )

    # G06: L2 编译器报明确 error: 时阻止 practice-rule 与 mock 误判 all_passed=True
    with patch.object(
        app_module,
        "_run_local_c_syntax_check",
        return_value=(True, "gcc", ["<stdin>:10:5: error: expected ';' before 'return'"]),
    ):
        r_pr_err = client.post(
            "/api/check",
            json={
                "chapter": c0["chapter"],
                "problem": c0["problem"],
                "skeleton_code": c0["skeleton_code"],
                "answers": {"1": "read_count != 1", "2": '" %c"', "3": "confirm == 'Y'"},
            },
        )
        with patch.dict(os.environ, {"MOCK_MODE": "true"}):
            r_mk_err = client.post(
                "/api/check",
                json={
                    "chapter": "第4章 循环结构",
                    "problem": "求 1 到 n 的偶数之和",
                    "skeleton_code": app_module.build_mock_response("第4章 循环结构", "求偶数和").skeleton_code,
                    "answers": {"1": "i <= n", "2": "i % 2 == 0", "3": "sum += i"},
                },
            )
    runner.check(
        "G",
        "G06",
        "编译器报错护栏：gcc 返回 error: 时阻止 practice-rule/mock 判 all_passed=True",
        r_pr_err.json().get("all_passed") is False and r_mk_err.json().get("all_passed") is False,
        f"practice={r_pr_err.json().get('all_passed')}, mock={r_mk_err.json().get('all_passed')}",
    )

    # G07: _persist_env_updates 绝不写到 APP_DIR.parent/.env
    with tempfile.TemporaryDirectory() as parent_tmp:
        child_dir = Path(parent_tmp) / "dist"
        child_dir.mkdir()
        parent_env = Path(parent_tmp) / ".env"
        parent_env.write_text("PRIMARY_MODEL=DO_NOT_TOUCH\n", encoding="utf-8")
        with patch.object(app_module, "APP_DIR", child_dir), patch.dict(os.environ, {}, clear=False):
            written = app_module._persist_env_updates({"MOCK_MODE": "true"})
            runner.check(
                "G",
                "G07",
                "配置持久化隔离：_persist_env_updates 仅写 APP_DIR/.env 不污染父目录",
                written == child_dir / ".env"
                and (child_dir / ".env").is_file()
                and parent_env.read_text(encoding="utf-8").strip() == "PRIMARY_MODEL=DO_NOT_TOUCH",
            )

    # G08: 后端所有 AsyncOpenAI 实例化均使用 async with 管理连接池
    main_src = (ROOT_DIR / "backend" / "main.py").read_text(encoding="utf-8")
    total_ctor = len(re.findall(r"\bAsyncOpenAI\s*\(", main_src))
    ctx_ctor = len(re.findall(r"async\s+with\s+AsyncOpenAI\s*\(", main_src))
    runner.check(
        "G",
        "G08",
        "连接池防泄漏：backend/main.py 全部 AsyncOpenAI 均经 async with 释放",
        total_ctor >= 4 and total_ctor == ctx_ctor,
        f"async_with={ctx_ctor}/{total_ctor}",
    )

    # G09: package_release.ps1 包含完整资源、正确章节名、稳定性门禁与 ZIP 解压冒烟
    pkg_src = (ROOT_DIR / "scripts" / "package_release.ps1").read_text(encoding="utf-8")
    runner.check(
        "G",
        "G09",
        "打包脚本完整性：含 check_and_transfer.md、全部 LICENSE、第4章、verify_stability.py 与 ZIP 冒烟",
        "check_and_transfer.md" in pkg_src
        and "tailwind.LICENSE.txt" in pkg_src
        and "highlight.LICENSE.txt" in pkg_src
        and "第4章 循环结构" in pkg_src
        and "verify_stability.py" in pkg_src
        and "/api/check" in pkg_src
        and "/api/transfer" in pkg_src,
    )

    # G10: 前端词法占位符替换与错题本空态同构迁移保护
    idx_src = client.get("/").text
    runner.check(
        "G",
        "G10",
        "前端健壮性：词法级空位扫描防引号/注释误插 input，且错题本支持 transfer-only-mode",
        "extractLexicalBlankSlots" in idx_src
        and "transfer-only-mode" in idx_src
        and "transfer-only-banner" in idx_src,
    )

    # G11: Unix 打包与 CI/Release 契约（build_unix.sh 关键步骤；ci.yml 的 verify-macos；release.yml 的 build-unix）
    build_unix_path = ROOT_DIR / "scripts" / "build_unix.sh"
    build_unix_src = build_unix_path.read_text(encoding="utf-8") if build_unix_path.is_file() else ""
    ci_src = (ROOT_DIR / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    rel_src = (ROOT_DIR / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    build_unix_syntax_ok = True
    bash_bin = shutil.which("bash") if os.name != "nt" else None
    if bash_bin and build_unix_path.is_file():
        try:
            probe = subprocess.run(
                [bash_bin, "-n", str(build_unix_path)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            build_unix_syntax_ok = probe.returncode == 0
        except Exception:
            build_unix_syntax_ok = False
    g11_ok = (
        bool(build_unix_src)
        and build_unix_syntax_ok
        and "--onefile" in build_unix_src
        and '--collect-data "certifi"' in build_unix_src
        and "uvicorn.protocols.http.auto" in build_unix_src
        and "anyio._backends._asyncio" in build_unix_src
        and '--add-data "$ROOT_DIR/skills:skills"' in build_unix_src
        and '--add-data "$ROOT_DIR/assets/app_icon.ico:assets"' in build_unix_src
        and "/api/health" in build_unix_src
        and "SHA256SUMS-" in build_unix_src
        and "RELEASE_NOTES-" in build_unix_src
        and "check_and_transfer.md" in build_unix_src
        and "verify-macos" in ci_src
        and "runs-on: macos-latest" in ci_src
        and "build-unix" in rel_src
        and "scripts/build_unix.sh" in rel_src
        and "ubuntu-22.04" in rel_src
        and "fail_on_unmatched_files: true" in rel_src
    )
    runner.check(
        "G",
        "G11",
        "Unix 打包契约：build_unix.sh 含 certifi/uvicorn/anyio/图标/skills 冒烟与 SHA256；ci.yml 含 verify-macos；release.yml 含 build-unix（ubuntu-22.04 基线）",
        g11_ok,
        f"bash_syntax={build_unix_syntax_ok}, bash={'yes' if bash_bin else 'skip'}",
    )


def run_suite_h(runner: SuiteRunner) -> None:
    print("\n--- Suite H: 红队 3 轮安全、防泄密与回归防线 ---")

    # H01: 首页安全响应头
    r_idx = client.get("/")
    runner.check(
        "H",
        "H01",
        "安全响应头：GET / 返回 CSP、X-Content-Type-Options: nosniff 与 Referrer-Policy: no-referrer",
        r_idx.status_code == 200
        and bool(r_idx.headers.get("content-security-policy"))
        and r_idx.headers.get("x-content-type-options", "").lower() == "nosniff"
        and r_idx.headers.get("referrer-policy", "").lower() == "no-referrer",
        f"HTTP {r_idx.status_code}, csp={'yes' if r_idx.headers.get('content-security-policy') else 'no'}",
    )

    # H02: 422 校验错误剥离 input，绝不回显超长敏感信息
    leaked_secret = "sk-redteam-secret-" + "X" * 600
    r_422 = client.post(
        "/api/config",
        json={"base_url": "https://api.deepseek.com", "model": "deepseek-chat", "api_key": leaked_secret},
    )
    b_422 = r_422.json()
    details_422 = b_422.get("detail") if isinstance(b_422.get("detail"), list) else []
    runner.check(
        "H",
        "H02",
        "422 脱敏：RequestValidationError 剥离 input 字段且不回显敏感请求体",
        r_422.status_code == 422
        and b_422.get("error") == "VALIDATION_ERROR"
        and "sk-redteam-secret-" not in r_422.text
        and all(isinstance(item, dict) and "input" not in item for item in details_422),
        f"HTTP {r_422.status_code}, error={b_422.get('error')}",
    )

    # H03: Host / Origin / Sec-Fetch-Site 护栏与顶层跨站 GET / 导航放行
    r_bad_host = client.get("/api/health", headers={"Host": "evil.example"})
    r_bad_origin_port = client.get("/api/health", headers={"Origin": "http://127.0.0.1:9999"})
    r_bad_origin_host = client.get("/api/health", headers={"Origin": "http://localhost"})
    r_bad_sfs = client.get("/api/health", headers={"Sec-Fetch-Site": "cross-site"})
    r_top_nav = client.get(
        "/",
        headers={
            "Sec-Fetch-Site": "cross-site",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Dest": "document",
        },
    )
    runner.check(
        "H",
        "H03",
        "回环隔离：拦截异常 Host/Origin 与 /api/* 跨站请求，放行顶层 GET / 文档导航",
        r_bad_host.status_code == 403
        and r_bad_origin_port.status_code == 403
        and r_bad_origin_host.status_code == 403
        and r_bad_sfs.status_code == 403
        and r_top_nav.status_code == 200,
        f"host={r_bad_host.status_code}, orig_p={r_bad_origin_port.status_code}, "
        f"orig_h={r_bad_origin_host.status_code}, api_sfs={r_bad_sfs.status_code}, nav={r_top_nav.status_code}",
    )

    # H04: 编译前沙盒校验（注释劈裂指令、垂直制表符、_Pragma、单宏指数炸弹拦截 + 合法链式常量宏放行）
    h04_bad_cases = {
        "comment_split_inc": "#/*\n*/include <unistd.h>\nint main(void){return 0;}",
        "comment_inc_path": '#/* */include "/etc/passwd"\nint main(void){return 0;}',
        "vtab_inc_path": '\v#include "/etc/passwd"\nint main(void){return 0;}',
        "pragma_op": '_Pragma("GCC optimize(\\"O0\\")")\nint main(void){return 0;}',
        "exp_macro_bomb": (
            "#define E(x) ((x) + (x))\n"
            "int main(void){return E(E(E(E(E(E(E(E(E(E(E(E(E(E(E(E(1))))))))))))))));}"
        ),
    }
    h04_missed = [name for name, src in h04_bad_cases.items() if app_module._validate_code_for_compiler(src)[0]]
    h04_good_ok, h04_good_reason = app_module._validate_code_for_compiler(
        "#define M 10\n#define N (M + 1)\nint main(void){return N;}"
    )
    runner.check(
        "H",
        "H04",
        "编译沙盒：拦截注释劈裂 include/\\v#include/_Pragma/单宏指数炸弹，放行 #define N (M+1)",
        not h04_missed and h04_good_ok,
        f"missed={h04_missed}, good_ok={h04_good_ok}" + (f" ({h04_good_reason})" if not h04_good_ok else ""),
    )

    # H05: C++ / 不安全检测（注释劈裂头文件、多行原始字符串伪造 stdbool.h + 合法标识防误杀）
    h05_split_iostream = app_module._find_forbidden_cpp_or_unsafe(
        "#/*\n*/include <iostream>\nint main(void){return 0;}"
    )
    h05_fake_stdbool = app_module._find_forbidden_cpp_or_unsafe(
        'const char *s = "\n#include <stdbool.h>\n";\nint main(void){bool ok = true; return ok;}'
    )
    h05_good_sys = app_module._find_forbidden_cpp_or_unsafe(
        "int main(void){int system_status = 0; return system_status;}",
        check_standalone_ref=True,
    )
    h05_good_bitand = app_module._find_forbidden_cpp_or_unsafe(
        "int main(void){int cur_t = 3, mask = 1; return cur_t & mask;}",
        check_standalone_ref=True,
    )
    runner.check(
        "H",
        "H05",
        "语法禁令：拦截 #/*\\n*/include <iostream> 与多行串伪造 stdbool.h，放行 system_status 与 cur_t & mask",
        h05_split_iostream is not None
        and h05_fake_stdbool is not None
        and h05_good_sys is None
        and h05_good_bitand is None,
        f"split={bool(h05_split_iostream)}, fake_bool={bool(h05_fake_stdbool)}, "
        f"sys_ok={h05_good_sys is None}, bitand_ok={h05_good_bitand is None}",
    )

    # H06: 禁止在空位注释说明中夹带 */ ... /* 走私代码
    smuggled_blank = "/* [空1: foo */ foo(1) /* bar] */ ______"
    runner.check(
        "H",
        "H06",
        "空位正则防走私：_BLANK_PLACEHOLDER_RE 拒绝含 */ ... /* 的伪装空位注释",
        app_module._BLANK_PLACEHOLDER_RE.search(smuggled_blank) is None,
    )

    # H07: 预处理整型常量表达式求值精度与嵌套括号
    v_0 = app_module._eval_pp_const_expr("((0))")
    v_1 = app_module._eval_pp_const_expr("((1))")
    v_big = app_module._eval_pp_const_expr("9007199254740993 / 1")
    runner.check(
        "H",
        "H07",
        "预处理常量求值：((0))==0、((1))==1 且大整数除法零浮点精度丢失",
        v_0 == 0 and v_1 == 1 and v_big == 9007199254740993,
        f"((0))={v_0}, ((1))={v_1}, big={v_big}",
    )

    # H08: 跨平台显式 JSON 嵌套深度护栏（对象/数组/前置说明均抛 ValueError，字符串内左花括号不误伤）
    def _h08_outcome(payload: str) -> str:
        try:
            app_module._extract_json_payload(payload)
            return "no_error"
        except RecursionError:
            return "RecursionError"
        except ValueError:
            return "ValueError"
        except Exception as exc:  # noqa: BLE001
            return type(exc).__name__

    deep_json = '{"a":' * 3000 + "1" + "}" * 3000
    deep_arr = '{"a":' + "[" * 200 + "1" + "]" * 200 + "}"
    deep_prose = "说明：" + '{"a":' * 200 + "1" + "}" * 200
    safe_str_braces = '{"s": "' + "{" * 200 + '"}'
    h08_obj = _h08_outcome(deep_json)
    h08_arr = _h08_outcome(deep_arr)
    h08_prose = _h08_outcome(deep_prose)
    h08_safe = _h08_outcome(safe_str_braces)
    runner.check(
        "H",
        "H08",
        "JSON 解析防 DoS：对象/数组/前置说明深层嵌套显式抛 ValueError（跨平台），字符串内 { 不误伤",
        h08_obj == "ValueError" and h08_arr == "ValueError" and h08_prose == "ValueError" and h08_safe == "no_error",
        f"obj={h08_obj}, arr={h08_arr}, prose={h08_prose}, safe_str={h08_safe}",
    )

    # H09: SSRF IP 封禁覆盖 NAT64 / IPv4-compatible / 云元数据，并放行全部 5 个内置预设 URL
    blocked_ips = ("64:ff9b::127.0.0.1", "::127.0.0.1", "100.100.100.200", "fd00:ec2::254")
    unblocked = [addr for addr in blocked_ips if not app_module._is_blocked_ip(ipaddress.ip_address(addr))]
    preset_urls = [p["base_url"] for p in app_module.PROVIDER_PRESETS if p.get("base_url")]
    rejected_presets = [url for url in preset_urls if not app_module._validate_base_url(url)[0]]
    runner.check(
        "H",
        "H09",
        "SSRF 防线：封禁 64:ff9b::127.0.0.1 / ::127.0.0.1 / 100.100.100.200 / fd00:ec2::254 且放行 5 个预设",
        not unblocked and len(preset_urls) == 5 and not rejected_presets,
        f"unblocked={unblocked}, presets={len(preset_urls)}, rejected_presets={rejected_presets}",
    )

    # H10: 控制上下文线性性能 + 比较括号内函数调用赋值拦截 + 移位运算符防绕过
    heavy_skel = "if (" * 3900 + " ".join(f"__SCAFFOLD_BLANK_{i}__" for i in range(1, 11))
    t_h10 = time.perf_counter()
    for _bid in range(1, 11):
        app_module._find_blank_control_context(heavy_skel, _bid)
    h10_ms = (time.perf_counter() - t_h10) * 1000.0
    h10_call_assign = app_module._detect_c99_static_pitfall(
        "int main(void){int a=0; if ((/* [空1] */ ______) == 0) {} return 0;}",
        1,
        "f(a = 1)",
    )
    h10_shifts = [
        expr
        for expr in ("(a = 1) << 2", "(a = 1) >> 2", "1 << (a = 1)", "1 >> (a = 1)")
        if not app_module._has_unparenthesized_condition_assignment(expr)
    ]
    runner.check(
        "H",
        "H10",
        "静态分析健壮性：3900 层 if 扫描 <200ms、拦截 ((空))==0 内 f(a=1)、<</>> 不绕过 =",
        h10_ms < 200.0 and h10_call_assign is not None and not h10_shifts,
        f"elapsed={h10_ms:.1f}ms, call_assign={h10_call_assign is not None}, shift_bypass={h10_shifts}",
    )

    # H11: 编译器 error 判定不误伤 warning: error: x
    err_warn = app_module._has_compiler_errors(["warning: error: x"])
    err_real = app_module._has_compiler_errors(["<stdin>:1:1: error: x"])
    runner.check(
        "H",
        "H11",
        "编译器诊断判定：warning: error: x 不误判为错误，<stdin>:1:1: error: x 正常识别",
        err_warn is False and err_real is True,
        f"warn={err_warn}, real={err_real}",
    )

    # H12: 前端安全与契约防线
    idx_src = r_idx.text
    ssb_start = idx_src.find("function sanitizeStyleBlock(")
    ssb_end = idx_src.find("\n    function ", ssb_start + 1) if ssb_start != -1 else -1
    ssb_body = idx_src[ssb_start:ssb_end] if ssb_start != -1 and ssb_end != -1 else ""
    ssb_ok = bool(ssb_body) and r"[\\<>@]" not in ssb_body and ">+~" in ssb_body

    blf_start = idx_src.find("function buildLinearFlowchartSource(")
    blf_end = idx_src.find("function enhanceFlowchartSvg(", blf_start) if blf_start != -1 else -1
    blf_body = idx_src[blf_start:blf_end] if blf_start != -1 and blf_end != -1 else ""
    blf_ok = (
        bool(blf_body)
        and blf_body.count("transformed = transformed.replace(") <= 1
        and "decisionIds.add" in blf_body
    )

    max_titles_ok = "MAX_SEEN_TRANSFER_TITLES = 30" in idx_src
    maxlength_ok = 'maxlength="500"' in idx_src
    no_inline_onerror_ok = not re.search(r"\bonerror\s*=\s*['\"]", idx_src, flags=re.IGNORECASE)
    runner.check(
        "H",
        "H12",
        "前端防线：sanitizeStyleBlock 允许 >+~、流程图单遍菱形处理、标题上限 30、maxlength=500、无内联 onerror=",
        ssb_ok and blf_ok and max_titles_ok and maxlength_ok and no_inline_onerror_ok,
        f"ssb={ssb_ok}, blf={blf_ok}, max_titles={max_titles_ok}, maxlength={maxlength_ok}, no_onerror={no_inline_onerror_ok}",
    )

    # H13: 依赖声明与习题关键字修正
    req_text = (ROOT_DIR / "requirements.txt").read_text(encoding="utf-8")
    has_httpx = bool(re.search(r"(?im)^httpx(?:\[[^\]]+\])?(?:[<>=!~].*)?$", req_text))
    tb_12_2 = next((ex for ex in TEXTBOOK_EXERCISES if ex["id"] == "tb-12-2"), None)
    tb_kws = tb_12_2.get("keywords", ()) if tb_12_2 else ()
    tb_ok = tb_12_2 is not None and "偶数" in tb_kws and "素数" not in tb_kws
    runner.check(
        "H",
        "H13",
        "工程契约：requirements.txt 显式声明 httpx，tb-12-2 关键字含“偶数”且不含“素数”",
        has_httpx and tb_ok,
        f"httpx={has_httpx}, tb_12_2_ok={tb_ok}",
    )

    # H14: 编译器 --version 探测行为（用假进程替身，不依赖真实编译器）：
    #      正常 banner 识别 gcc / clang 且结果写入缓存；Popen 必须带 text/encoding 与进程组隔离参数；成功路径不调用清理；
    #      超时必须带有限 timeout、调用 _kill_process_tree(h14_hang_proc) 清理并回退传入的 fallback；
    #      非零退出码 / 超时 / 启动异常都不得写入探测缓存（防缓存投毒）；所有子进程管道均须在 finally 关闭
    class _FakeProbeProc:
        def __init__(
            self,
            stdout: str = "",
            stderr: str = "",
            timeout_exc: bool = False,
            binary: bool = False,
            returncode: int = 0,
        ) -> None:
            self._stdout = stdout
            self._stderr = stderr
            self._timeout_exc = timeout_exc
            self._binary = binary
            self.pid = 424242
            self.returncode = returncode
            self.stdout = io.StringIO()
            self.stderr = io.StringIO()
            self.waited = False
            self.last_timeout: Any = "unset"

        def communicate(self, timeout=None):
            self.last_timeout = timeout
            if self._timeout_exc:
                raise subprocess.TimeoutExpired(cmd="gcc --version", timeout=timeout)
            if self._binary:
                return self._stdout.encode("utf-8"), self._stderr.encode("utf-8")
            return self._stdout, self._stderr

        def poll(self):
            return self.returncode

        def wait(self, timeout=None):
            self.waited = True
            return self.returncode

        def kill(self):
            self.returncode = -9

    h14_keys = ("/fake/h14/gcc", "/fake/h14/clang", "/fake/h14/hang", "/fake/h14/missing", "/fake/h14/fail")
    h14_calls: list[dict[str, Any]] = []
    h14_procs: list[_FakeProbeProc] = []

    def _h14_popen(proc_factory):
        def _fake_popen(*_args, **kwargs):
            h14_calls.append(dict(kwargs))
            proc = proc_factory(kwargs)
            h14_procs.append(proc)
            return proc

        return _fake_popen

    def _h14_text_mode_ok(kwargs: dict[str, Any]) -> bool:
        return kwargs.get("text") is True and str(kwargs.get("encoding") or "").lower().replace("_", "-") == "utf-8"

    for _k in h14_keys:
        app_module._COMPILER_KIND_CACHE.pop(_k, None)
    try:
        with patch.object(
            app_module.subprocess,
            "Popen",
            _h14_popen(
                lambda kw: _FakeProbeProc(
                    stdout="gcc (Ubuntu 11.4.0-1ubuntu1~22.04) 11.4.0",
                    binary=not _h14_text_mode_ok(kw),
                )
            ),
        ), patch.object(app_module, "_kill_process_tree") as h14_kill_gcc:
            h14_gcc = app_module._probe_compiler_kind(h14_keys[0], "gcc")
            h14_gcc_kills = h14_kill_gcc.call_count
        h14_gcc_cached = app_module._COMPILER_KIND_CACHE.get(h14_keys[0]) == "gcc"
        h14_calls_before_cached_read = len(h14_calls)
        with patch.object(
            app_module.subprocess,
            "Popen",
            _h14_popen(lambda _kw: _FakeProbeProc(stdout="WRONG-SHOULD-NOT-PROBE")),
        ):
            h14_gcc_cached_read = app_module._probe_compiler_kind(h14_keys[0], "WRONG-FALLBACK")
        h14_cached_read_ok = h14_gcc_cached_read == "gcc" and len(h14_calls) == h14_calls_before_cached_read
        with patch.object(
            app_module.subprocess,
            "Popen",
            _h14_popen(
                lambda kw: _FakeProbeProc(
                    stderr="Apple clang version 15.0.0 (clang-1500.0.40.1)",
                    binary=not _h14_text_mode_ok(kw),
                )
            ),
        ), patch.object(app_module, "_kill_process_tree") as h14_kill_clang:
            h14_clang = app_module._probe_compiler_kind(h14_keys[1], "gcc")
            h14_clang_kills = h14_kill_clang.call_count
        h14_clang_cached = app_module._COMPILER_KIND_CACHE.get(h14_keys[1]) == "clang"
        h14_hang_proc = _FakeProbeProc(timeout_exc=True)
        with patch.object(
            app_module.subprocess, "Popen", _h14_popen(lambda _kw: h14_hang_proc)
        ), patch.object(app_module, "_kill_process_tree") as h14_kill:
            h14_hang = app_module._probe_compiler_kind(h14_keys[2], "fallback-from-hang")
            h14_kill_calls = h14_kill.call_count
            try:
                h14_kill.assert_called_once_with(h14_hang_proc)
                h14_hang_kill_exact = True
            except AssertionError:
                h14_hang_kill_exact = False
        h14_hang_cached = h14_keys[2] in app_module._COMPILER_KIND_CACHE
        h14_hang_timeout = h14_hang_proc.last_timeout

        def _h14_raise_popen(*_args, **kwargs):
            h14_calls.append(dict(kwargs))
            raise FileNotFoundError("fake compiler vanished")

        with patch.object(app_module.subprocess, "Popen", _h14_raise_popen):
            h14_missing = app_module._probe_compiler_kind(h14_keys[3], "fallback-from-missing")
        h14_missing_cached = h14_keys[3] in app_module._COMPILER_KIND_CACHE

        h14_fail_proc = _FakeProbeProc(stdout="", stderr="error: broken wrapper", returncode=1)
        with patch.object(
            app_module.subprocess, "Popen", _h14_popen(lambda _kw: h14_fail_proc)
        ), patch.object(app_module, "_kill_process_tree") as h14_kill_fail:
            h14_fail = app_module._probe_compiler_kind(h14_keys[4], "fallback-from-fail")
            h14_fail_kills = h14_kill_fail.call_count
        h14_fail_cached = h14_keys[4] in app_module._COMPILER_KIND_CACHE
    finally:
        for _k in h14_keys:
            app_module._COMPILER_KIND_CACHE.pop(_k, None)
    h14_text_ok = bool(h14_calls) and all(_h14_text_mode_ok(c) for c in h14_calls)
    if os.name == "nt":
        h14_cnw = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        h14_isolation_ok = (
            bool(h14_calls)
            and bool(h14_cnw)
            and all(
                c.get("creationflags", 0) != 0 and (c.get("creationflags", 0) & h14_cnw) == h14_cnw
                for c in h14_calls
            )
        )
    else:
        h14_isolation_ok = bool(h14_calls) and all(c.get("start_new_session") is True for c in h14_calls)
    h14_streams_closed = bool(h14_procs) and all(p.stdout.closed and p.stderr.closed for p in h14_procs)
    h14_timeout_ok = isinstance(h14_hang_timeout, (int, float)) and 0 < h14_hang_timeout <= 5
    h14_ok = (
        h14_gcc == "gcc"
        and h14_clang == "clang"
        and h14_gcc_cached is True
        and h14_clang_cached is True
        and h14_gcc_cached_read == "gcc"
        and h14_cached_read_ok is True
        and h14_hang == "fallback-from-hang"
        and h14_missing == "fallback-from-missing"
        and h14_fail == "fallback-from-fail"
        and h14_kill_calls == 1
        and h14_hang_kill_exact is True
        and h14_gcc_kills == 0
        and h14_clang_kills == 0
        and h14_fail_kills == 0
        and h14_hang_proc.waited is True
        and h14_hang_cached is False
        and h14_missing_cached is False
        and h14_fail_cached is False
        and h14_isolation_ok
        and h14_text_ok
        and h14_streams_closed
        and h14_timeout_ok
    )
    runner.check(
        "H",
        "H14",
        "编译器探测行为：banner 识别+缓存命中、全调用 text+进程组隔离、流关闭、超时精准清理并回退、非零退出/启动异常/超时均不写缓存",
        h14_ok,
        f"gcc={h14_gcc}/{h14_gcc_cached}/{h14_gcc_cached_read}, clang={h14_clang}/{h14_clang_cached}, "
        f"hang={h14_hang!r}, missing={h14_missing!r}, fail={h14_fail!r}, "
        f"kill={h14_kill_calls}/exact={h14_hang_kill_exact}, ok_kills={h14_gcc_kills}/{h14_clang_kills}/{h14_fail_kills}, "
        f"waited={h14_hang_proc.waited}, timeout={h14_hang_timeout!r}<=5, "
        f"cached={h14_hang_cached}/{h14_missing_cached}/{h14_fail_cached}, "
        f"isolation={h14_isolation_ok}, text={h14_text_ok}, streams_closed={h14_streams_closed}",
    )

    # H15: 红队修复回归防线（SSRF 多播/嵌入、条件编译/括号调用、Mermaid 注释/style URL、
    #      代码泄密混淆与中文防误杀、科学计数法与八进制除法、typedef/逗号指针声明、前端 CSS/Markdown 转义）
    h15_blocked_addrs = ("224.0.0.1", "ff02::1", "::ffff:0:127.0.0.1", "::ffff:0:169.254.169.254")
    h15_unblocked = [a for a in h15_blocked_addrs if not app_module._is_blocked_ip(ipaddress.ip_address(a))]

    h15_cpp_ifndef = app_module._find_forbidden_cpp_or_unsafe("#ifndef NEVER_DEF\n#include <iostream>\n#endif")
    h15_cpp_paren_sys = app_module._find_forbidden_cpp_or_unsafe('(system)("echo hi")')

    def _h15_mermaid_blocked(src: str) -> bool:
        try:
            app_module._validate_mermaid_safe(src)
            return False
        except app_module.ScaffoldQualityError:
            return True

    h15_mm_click = _h15_mermaid_blocked('flowchart TD\nA["a"]\nB[x] %% "\nclick B "javascript:alert(1)"\n%% "')
    h15_mm_style_url = _h15_mermaid_blocked('flowchart TD\nA["a"]\nstyle A fill:url(https://evil.example/x)')

    h15_leak_caught = app_module._contains_code_leak("Don't #/*x*/include <stdio.h>") is True
    h15_leak_utf8_ok = app_module._contains_code_leak("请把文件编码改为 UTF-8") is False
    h15_leak_range_ok = app_module._contains_code_leak("请把结果范围写成 1-100") is False

    h15_div_sci_ok = app_module._has_truncating_int_division("1e-3 * 1 / 2") is None
    h15_div_oct_caught = app_module._has_truncating_int_division("010 / 5") is not None

    h15_ptr_td = app_module._collect_pointer_info("typedef int* IntPtr;\nint main(void) { IntPtr p; return 0; }")
    h15_ptr_comma = app_module._collect_pointer_info(
        "int main(void) { int x = 0, a = foo(1, 2), *p = &x; return 0; }"
    )
    h15_ptr_ok = (
        "p" in h15_ptr_td.pointer_ids
        and "p" in h15_ptr_td.non_char_pointer_ids
        and "p" in h15_ptr_comma.pointer_ids
        and "p" in h15_ptr_comma.non_char_pointer_ids
        and "a" not in h15_ptr_comma.pointer_ids
    )

    h15_fe_ok = False
    h15_fe_detail = ""
    node_bin = shutil.which("node")
    css_start = idx_src.find("const SAFE_CSS_PROPERTIES =")
    css_end = idx_src.find("\n    function sanitizeSvgMarkup(", css_start) if css_start != -1 else -1
    md_start = idx_src.find("function stripControlChars(")
    md_end = idx_src.find("\n    function makeMdCodeFence(", md_start) if md_start != -1 else -1
    if node_bin and css_start != -1 and css_end != -1 and md_start != -1 and md_end != -1:
        js_harness = (
            idx_src[css_start:css_end]
            + "\n"
            + idx_src[md_start:md_end]
            + "\n"
            + """
const rBraceSel = sanitizeStyleBlock("a}body{color:red", "scope");
const rBraceBreak = sanitizeStyleBlock("#scope { color: red } } body { color: blue }", "scope");
const rPlus = sanitizeStyleBlock("#scope + .evil { color: red }", "scope");
const rTilde = sanitizeStyleBlock("#scope ~ .evil { color: red }", "scope");
const rGood = sanitizeStyleBlock("#scope .ok { color: red }", "scope");
const pipeEscOk = (s) => {
  if (typeof s !== "string" || !s.startsWith("`") || !s.endsWith("`")) return false;
  let bs = 0;
  for (let i = 0; i < s.length; i += 1) {
    if (s[i] === "\\\\") bs += 1;
    else {
      if (s[i] === "|" && bs % 2 === 0) return false;
      bs = 0;
    }
  }
  return true;
};
const m1 = formatMdInlineCodeCell("a\\\\|b");
const m2 = formatMdInlineCodeCell("a\\\\\\\\|b");
const m3 = formatMdInlineCodeCell("a|b");
const out = {
  brace_sel_empty: rBraceSel === "",
  brace_break_no_body: !/\\bbody\\b/i.test(rBraceBreak),
  plus_empty: rPlus === "",
  tilde_empty: rTilde === "",
  good_kept: rGood.includes("#scope .ok"),
  md_1bs_ok: pipeEscOk(m1),
  md_2bs_ok: pipeEscOk(m2),
  md_0bs_ok: pipeEscOk(m3),
  samples: { rBraceSel, rBraceBreak, rPlus, rTilde, m1, m2, m3 },
};
console.log(JSON.stringify(out));
"""
        )
        try:
            node_proc = subprocess.run(
                [node_bin, "-e", js_harness],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
            )
            if node_proc.returncode == 0 and node_proc.stdout.strip():
                fe_res = json.loads(node_proc.stdout.strip().splitlines()[-1])
                h15_fe_ok = all(
                    bool(fe_res.get(k))
                    for k in (
                        "brace_sel_empty",
                        "brace_break_no_body",
                        "plus_empty",
                        "tilde_empty",
                        "good_kept",
                        "md_1bs_ok",
                        "md_2bs_ok",
                        "md_0bs_ok",
                    )
                )
                h15_fe_detail = f"node:{fe_res}"
            else:
                h15_fe_detail = f"node_rc={node_proc.returncode}:{(node_proc.stderr or '')[:120]}"
        except Exception as exc:  # noqa: BLE001
            h15_fe_detail = f"node_err={type(exc).__name__}:{exc}"
    else:
        ssb_brace_ok = bool(ssb_body) and "}" in ssb_body
        ssb_comb_ok = bool(ssb_body) and "+" in ssb_body and "~" in ssb_body
        fmc_start = idx_src.find("function formatMdInlineCodeCell(")
        fmc_end = idx_src.find("\n    function makeMdCodeFence(", fmc_start) if fmc_start != -1 else -1
        fmc_body = idx_src[fmc_start:fmc_end] if fmc_start != -1 and fmc_end != -1 else ""
        fmc_ok = bool(fmc_body) and ("\\\\" in fmc_body or "bs" in fmc_body or "length % 2" in fmc_body)
        h15_fe_ok = ssb_brace_ok and ssb_comb_ok and fmc_ok
        h15_fe_detail = f"static:brace={ssb_brace_ok},comb={ssb_comb_ok},fmc={fmc_ok}"

    h15_ok = (
        not h15_unblocked
        and h15_cpp_ifndef is not None
        and h15_cpp_paren_sys is not None
        and h15_mm_click
        and h15_mm_style_url
        and h15_leak_caught
        and h15_leak_utf8_ok
        and h15_leak_range_ok
        and h15_div_sci_ok
        and h15_div_oct_caught
        and h15_ptr_ok
        and h15_fe_ok
    )
    runner.check(
        "H",
        "H15",
        "红队修复回归：SSRF 多播/嵌入、#ifndef/括号 system、Mermaid 注释/style url、混淆泄密与中文防误杀、科学/八进制除法、typedef/逗号指针、前端 CSS/MD 转义",
        h15_ok,
        f"unblocked={h15_unblocked}, cpp={bool(h15_cpp_ifndef)}/{bool(h15_cpp_paren_sys)}, "
        f"mm={h15_mm_click}/{h15_mm_style_url}, leak={h15_leak_caught}/{h15_leak_utf8_ok}/{h15_leak_range_ok}, "
        f"div={h15_div_sci_ok}/{h15_div_oct_caught}, ptr={h15_ptr_ok}, fe={h15_fe_ok} ({h15_fe_detail[:120]})",
    )

    # H16: 首页严格 nonce CSP（script-src / style-src 去 unsafe-inline，每次响应 nonce 随机且与内联脚本/样式逐一匹配）
    r_csp1 = client.get("/")
    csp1 = r_csp1.headers.get("content-security-policy", "")
    r_csp2 = client.get("/")
    csp2 = r_csp2.headers.get("content-security-policy", "")

    def _csp_directives(csp: str) -> dict[str, str]:
        directives: dict[str, str] = {}
        for part in csp.split(";"):
            part = part.strip()
            if not part:
                continue
            name, _, value = part.partition(" ")
            directives[name.lower()] = value.strip()
        return directives

    d1 = _csp_directives(csp1)
    nonce1_m = re.search(r"'nonce-([A-Za-z0-9_-]{16,64})'", csp1)
    nonce2_m = re.search(r"'nonce-([A-Za-z0-9_-]{16,64})'", csp2)
    nonce1 = nonce1_m.group(1) if nonce1_m else ""
    nonce2 = nonce2_m.group(1) if nonce2_m else ""

    class _CspTagCollector(HTMLParser):
        """用 HTMLParser 解析真实标签（脚本正文按 raw text 处理），避免正则误扫 JS 字符串。"""

        def __init__(self) -> None:
            super().__init__(convert_charrefs=True)
            self.scripts: list[dict[str, str]] = []
            self.styles: list[dict[str, str]] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            attr_map = {k.lower(): (v or "") for k, v in attrs}
            if tag == "script":
                self.scripts.append(attr_map)
            elif tag == "style":
                self.styles.append(attr_map)

    tag_collector = _CspTagCollector()
    tag_collector.feed(r_csp1.text)
    inline_script_attrs = [a for a in tag_collector.scripts if "src" not in a]
    external_script_attrs = [a for a in tag_collector.scripts if a.get("src", "").startswith("/assets/")]
    style_tag_attrs = tag_collector.styles
    expected_csp_names = {
        "default-src",
        "script-src",
        "style-src",
        "style-src-attr",
        "img-src",
        "font-src",
        "object-src",
        "base-uri",
        "frame-ancestors",
        "connect-src",
    }
    unsafe_inline_directives = sorted(k for k, v in d1.items() if "'unsafe-inline'" in v)
    r_oauth = client.get("/docs/oauth2-redirect")
    oauth_csp = r_oauth.headers.get("content-security-policy", "")
    csp_nonce_ok = (
        bool(nonce1)
        and bool(nonce2)
        and nonce1 != nonce2
        and set(d1.keys()) == expected_csp_names  # 不允许多出 script-src-elem / script-src-attr 等附加指令变相放宽
        and unsafe_inline_directives == ["style-src-attr"]  # 整份策略中唯一的 unsafe-inline 只授予行内 style 属性
        and all("*" not in v for v in d1.values())  # 不允许通配符来源
        and d1.get("default-src", "") == "'self'"
        and f"'nonce-{nonce1}'" in d1.get("script-src", "")
        and f"'nonce-{nonce1}'" in d1.get("style-src", "")
        and "'self'" in d1.get("script-src", "")
        and "'self'" in d1.get("style-src", "")
        and d1.get("object-src", "") == "'none'"
        and d1.get("base-uri", "") == "'self'"
        and d1.get("frame-ancestors", "") == "'none'"
        and len(inline_script_attrs) >= 3
        and all(a.get("nonce") == nonce1 for a in inline_script_attrs)
        and len(external_script_attrs) == 3
        and all("nonce" not in a for a in external_script_attrs)
        and len(style_tag_attrs) == 1
        and all(a.get("nonce") == nonce1 for a in style_tag_attrs)
        and (f'<script nonce="{nonce1}">(function()' in r_csp1.text)
        and "document.createElementNS" in r_csp1.text
        and "withCspStyleNonce(rawSvg)" in idx_src
        and (f'<script nonce="{nonce2}">' in r_csp2.text)
        and f"'nonce-{nonce2}'" in _csp_directives(csp2).get("script-src", "")
        and r_csp1.headers.get("cache-control", "") == "no-store"
        # FastAPI 调试页（含 oauth2-redirect 内联脚本）仍走 /docs 专用的宽松 CSP，不被兜底严格 CSP 误伤
        and r_oauth.status_code == 200
        and "'unsafe-inline'" in oauth_csp
        and "cdn.jsdelivr.net" in oauth_csp
    )
    bad_nonce_rejected = False
    try:
        app_module._inject_csp_nonce("<html><head></head></html>", 'abc" onload="alert(1)')
    except ValueError:
        bad_nonce_rejected = True
    # 注入器健壮性：脚本正文里的 "<script>" 字面量不得被篡改；带属性/大小写标签也要注入；缺 <head> 仍前置引导脚本
    probe_html = (
        '<html><HEAD><style type="text/css">body{}</style></head><body>'
        '<script type="text/javascript">var s = "<script>alert(1)</script>";</script>'
        '<script src="/assets/x.js"></script></body></html>'
    )
    probe_out = app_module._inject_csp_nonce(probe_html, nonce1)
    first_script_open = probe_out.find('<script type="text/javascript" nonce=')
    literal_at = probe_out.find('var s = "<script>alert(1)</script>";')
    injector_robust = (
        first_script_open != -1
        and literal_at != -1
        and probe_out.count(f'nonce="{nonce1}"') == 3  # 引导脚本 + <style ...> + 唯一内联 <script ...>
        and '<script src="/assets/x.js">' in probe_out
        and app_module._inject_csp_nonce("<body><script>1</script></body>", nonce1).startswith("<script nonce=")
    )
    runner.check(
        "H",
        "H16",
        "严格 nonce CSP：首页 script-src/style-src 去 unsafe-inline，每次响应 nonce 随机且内联 <script>/<style> 逐一匹配",
        csp_nonce_ok and bad_nonce_rejected and injector_robust,
        f"nonce_len={len(nonce1)}, rotated={bool(nonce1 and nonce1 != nonce2)}, "
        f"inline_scripts={len(inline_script_attrs)}, style_tags={len(style_tag_attrs)}, "
        f"unsafe_inline_only={unsafe_inline_directives}, bad_nonce_rejected={bad_nonce_rejected}, injector_robust={injector_robust}",
    )

    # H17: 编译器分支回归（假进程替身，不依赖真实编译器）：
    #      模拟 macOS 上 /usr/bin/gcc 实为 Apple Clang（_find_safe_compiler 回退名 gcc、_probe_compiler_kind 探测为 clang），
    #      断言分支依据的是探测结果而非回退名；clang 不得收到 GCC 专属参数（-fno-diagnostics-show-caret 等），
    #      应带 -ferror-limit/-fno-caret-diagnostics/-Wno-error 对齐；gcc 分支保持原参数；
    #      Popen 需带 text/UTF-8/LC_ALL=C 与进程组隔离；超时须调用进程树清理并返回 checked=False；
    #      darwin 上探测回退把 gcc 映射为 clang；macOS Xcode/CommandLineTools 诊断路径被脱敏
    class _FakeCompileProc:
        def __init__(self, stderr_text: str = "", returncode: int = 0, timeout_exc: bool = False) -> None:
            self._stderr_text = stderr_text
            self._timeout_exc = timeout_exc
            self.returncode = returncode
            self.pid = 515151
            self.stdin = io.StringIO()
            self.stdout = io.StringIO()
            self.stderr = io.StringIO()
            self.seen_input: str | None = None
            self.seen_timeout: Any = "unset"

        def communicate(self, input: str | None = None, timeout: Any = None):  # noqa: A002
            self.seen_input = input
            self.seen_timeout = timeout
            if self._timeout_exc:
                raise subprocess.TimeoutExpired(cmd="clang", timeout=timeout)
            return "", self._stderr_text

        def poll(self):
            return None if self._timeout_exc else self.returncode

        def wait(self, timeout: Any = None):
            return self.returncode

        def kill(self):
            self.returncode = -9

    h17_cmds: dict[str, list[str]] = {}
    h17_kwargs: dict[str, dict[str, Any]] = {}
    h17_results: dict[str, tuple[Any, ...]] = {}
    h17_inputs: dict[str, str | None] = {}
    h17_timeouts: dict[str, Any] = {}

    def _make_h17_popen(captured_list: list[str], captured_kwargs: dict[str, Any], proc_obj: _FakeCompileProc):
        def _fake_popen(cmd, **kwargs):
            captured_list.extend(str(part) for part in cmd)
            captured_kwargs.update(kwargs)
            return proc_obj

        return _fake_popen

    for kind, fallback_name, fake_stderr, fake_rc in (
        # macOS 典型场景：gcc 只是 Apple Clang 的别名 → fallback_name=gcc 但探测结果为 clang
        ("clang", "gcc", "<stdin>:2:25: error: expected expression\n", 1),
        ("gcc", "gcc", "", 0),
    ):
        fake_compile_proc = _FakeCompileProc(stderr_text=fake_stderr, returncode=fake_rc)
        captured_cmd: list[str] = []
        captured_kwargs: dict[str, Any] = {}

        with patch.object(app_module, "_validate_code_for_compiler", return_value=(True, "")), patch.object(
            app_module, "_find_safe_compiler", return_value=(fallback_name, f"/fake/h17/{fallback_name}")
        ), patch.object(app_module, "_probe_compiler_kind", return_value=kind), patch.object(
            app_module.subprocess, "Popen", _make_h17_popen(captured_cmd, captured_kwargs, fake_compile_proc)
        ):
            h17_results[kind] = app_module._run_local_c_syntax_check_impl("int main(void) { return 0; }")
            h17_cmds[kind] = captured_cmd
            h17_kwargs[kind] = captured_kwargs
            h17_inputs[kind] = fake_compile_proc.seen_input
            h17_timeouts[kind] = fake_compile_proc.seen_timeout
    # 编译超时路径：communicate 抛 TimeoutExpired → 必须调用 _kill_process_tree 并返回未体检 (False, "", [], False)
    h17_timeout_proc = _FakeCompileProc(timeout_exc=True)
    h17_timeout_cmd: list[str] = []
    h17_timeout_kwargs: dict[str, Any] = {}
    with patch.object(app_module, "_validate_code_for_compiler", return_value=(True, "")), patch.object(
        app_module, "_find_safe_compiler", return_value=("gcc", "/fake/h17/gcc")
    ), patch.object(app_module, "_probe_compiler_kind", return_value="clang"), patch.object(
        app_module.subprocess, "Popen", _make_h17_popen(h17_timeout_cmd, h17_timeout_kwargs, h17_timeout_proc)
    ), patch.object(app_module, "_kill_process_tree") as h17_timeout_kill:
        h17_timeout_res = app_module._run_local_c_syntax_check_impl("int main(void) { return 0; }")
        h17_timeout_kills = h17_timeout_kill.call_count
        h17_timeout_killed_proc = h17_timeout_kill.call_args.args[0] if h17_timeout_kill.called else None
    h17_timeout_ok = (
        h17_timeout_res == (False, "", [], False)
        and h17_timeout_kills == 1
        and h17_timeout_killed_proc is h17_timeout_proc
        and isinstance(h17_timeout_proc.seen_timeout, (int, float))
        and 0 < h17_timeout_proc.seen_timeout <= 30
    )
    h17_clang_cmd = h17_cmds.get("clang", [])
    h17_gcc_cmd = h17_cmds.get("gcc", [])
    h17_clang_cmd_ok = (
        "-ferror-limit=5" in h17_clang_cmd
        and "-fno-caret-diagnostics" in h17_clang_cmd
        and "-Wno-error=implicit-function-declaration" in h17_clang_cmd
        and "-Wno-error=int-conversion" in h17_clang_cmd
        and "-fno-diagnostics-show-caret" not in h17_clang_cmd
        and "-finput-charset=UTF-8" not in h17_clang_cmd
        and "-fmax-errors=5" not in h17_clang_cmd
        and bool(h17_clang_cmd)
        and h17_clang_cmd[-1] == "-"
    )
    h17_gcc_cmd_ok = (
        "-fmax-errors=5" in h17_gcc_cmd
        and "-finput-charset=UTF-8" in h17_gcc_cmd
        and "-fno-diagnostics-show-caret" in h17_gcc_cmd
        and "-ferror-limit=5" not in h17_gcc_cmd
        and "-fno-caret-diagnostics" not in h17_gcc_cmd
        and bool(h17_gcc_cmd)
        and h17_gcc_cmd[-1] == "-"
    )
    h17_isolation_ok = True
    for _kind in ("clang", "gcc"):
        _kw = h17_kwargs.get(_kind, {})
        if not (
            _kw.get("text") is True
            and str(_kw.get("encoding") or "").lower().replace("_", "-") == "utf-8"
            and isinstance(_kw.get("env"), dict)
            and _kw["env"].get("LC_ALL") == "C"
            and isinstance(h17_timeouts.get(_kind), (int, float))
            and 0 < h17_timeouts[_kind] <= 30
        ):
            h17_isolation_ok = False
        if os.name == "nt":
            _cnw = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            if (_kw.get("creationflags", 0) & _cnw) != _cnw:
                h17_isolation_ok = False
        elif _kw.get("start_new_session") is not True:
            h17_isolation_ok = False
    h17_clang_res = h17_results.get("clang", ())
    h17_gcc_res = h17_results.get("gcc", ())
    h17_clang_res_ok = (
        len(h17_clang_res) == 4
        and h17_clang_res[0] is True
        and h17_clang_res[1] == "clang"
        and h17_clang_res[3] is True
        and any("error: expected expression" in d for d in h17_clang_res[2])
    )
    h17_gcc_res_ok = (
        len(h17_gcc_res) == 4
        and h17_gcc_res[0] is True
        and h17_gcc_res[1] == "gcc"
        and h17_gcc_res[3] is False
        and not h17_gcc_res[2]
    )
    h17_input_ok = "int main" in (h17_inputs.get("clang") or "")
    with patch.object(app_module.sys, "platform", "darwin"):
        h17_darwin_gcc = app_module._probe_fallback_kind("gcc")
        h17_darwin_other = app_module._probe_fallback_kind("fallback-from-hang")
    with patch.object(app_module.sys, "platform", "linux"):
        h17_linux_gcc = app_module._probe_fallback_kind("gcc")
    h17_fallback_ok = h17_darwin_gcc == "clang" and h17_darwin_other == "fallback-from-hang" and h17_linux_gcc == "gcc"
    h17_xcode_line = app_module._sanitize_compiler_diagnostic(
        "/Applications/Xcode.app/Contents/Developer/Platforms/MacOSX.platform/Developer/SDKs/MacOSX.sdk/usr/include/stdio.h:258:14: note: previous declaration is here"
    )
    h17_clt_line = app_module._sanitize_compiler_diagnostic(
        "/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk/usr/include/stdio.h:1:1: error: boom"
    )
    h17_diag_ok = (
        "Xcode.app" not in h17_xcode_line
        and h17_xcode_line.startswith("<path>:258:14: note:")
        and "CommandLineTools" not in h17_clt_line
        and h17_clt_line.startswith("<path>:1:1: error: boom")
    )
    runner.check(
        "H",
        "H17",
        "编译器分支回归：mac gcc→clang 场景按探测结果走 clang 参数且不发 GCC 专属参数；gcc 反之；进程组隔离/超时清理；darwin 回退 clang；Xcode/CLT 诊断路径脱敏",
        h17_clang_cmd_ok
        and h17_gcc_cmd_ok
        and h17_clang_res_ok
        and h17_gcc_res_ok
        and h17_input_ok
        and h17_isolation_ok
        and h17_timeout_ok
        and h17_fallback_ok
        and h17_diag_ok,
        f"clang_cmd={h17_clang_cmd_ok}, gcc_cmd={h17_gcc_cmd_ok}, clang_res={h17_clang_res_ok}, gcc_res={h17_gcc_res_ok}, "
        f"isolation={h17_isolation_ok}, timeout={h17_timeout_ok}, fallback={h17_fallback_ok}, sanitize={h17_diag_ok}",
    )

    # H18: 启动器 launcher.py 回归：
    #      POSIX 用 SO_REUSEADDR / Windows 用 SO_EXCLUSIVEADDRUSE；占用的端口被跳过且返回的监听 socket 真实占位；
    #      回环健康检查在 HTTP_PROXY 干扰下仍直连且能区分 service；首次运行模式判定；真实拉起 launcher 子进程可服务
    import socket as _socket
    import threading
    import urllib.request
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    import launcher as launcher_module

    h18_sock = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    try:
        launcher_module._apply_exclusive_bind_option(h18_sock)
        if os.name == "nt":
            if hasattr(_socket, "SO_EXCLUSIVEADDRUSE"):
                h18_sock_opt_ok = h18_sock.getsockopt(_socket.SOL_SOCKET, _socket.SO_EXCLUSIVEADDRUSE) != 0
            else:
                h18_sock_opt_ok = True
        else:
            h18_sock_opt_ok = h18_sock.getsockopt(_socket.SOL_SOCKET, _socket.SO_REUSEADDR) != 0
    finally:
        h18_sock.close()

    # 避开 65535：macOS/Windows 临时端口范围包含 65535，若占用端口恰为 65535 则 pick_port_socket 会因无可避让端口而抛 RuntimeError
    h18_busy = None
    h18_busy_port = 0
    for _h18_attempt in range(8):
        h18_candidate = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        h18_candidate.bind(("127.0.0.1", 0))
        h18_candidate.listen(1)
        h18_candidate_port = h18_candidate.getsockname()[1]
        if h18_candidate_port < 65535:
            h18_busy = h18_candidate
            h18_busy_port = h18_candidate_port
            break
        h18_candidate.close()
    if h18_busy is None:
        raise RuntimeError("H18 无法获取小于 65535 的本地临时端口")
    h18_picked_sock = None
    try:
        h18_busy_flag = launcher_module.is_port_free(h18_busy_port) is False
        h18_picked_port, h18_picked_sock = launcher_module.pick_port_socket(h18_busy_port)
        h18_picked_range = h18_busy_port < h18_picked_port <= min(h18_busy_port + 20, 65535)
        h18_taken_probe = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        try:
            h18_taken_probe.bind(("127.0.0.1", h18_picked_port))
            h18_picked_taken = False
        except OSError:
            h18_picked_taken = True
        finally:
            h18_taken_probe.close()
        h18_invalid_rejected = True
        for h18_bad_port in (0, 65536):
            try:
                launcher_module.pick_port_socket(h18_bad_port)
                h18_invalid_rejected = False
            except ValueError:
                pass
    finally:
        if h18_picked_sock is not None:
            h18_picked_sock.close()
        h18_busy.close()

    class _LauncherHealthHandler(BaseHTTPRequestHandler):
        service_name = "c-scaffold"

        def do_GET(self):  # noqa: N802
            payload = json.dumps({
                "service": self.service_name, "status": "ok",
                "version": app_module.APP_VERSION, "installation_id": app_module.INSTALLATION_ID,
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args: Any) -> None:
            return

    h18_httpd = ThreadingHTTPServer(("127.0.0.1", 0), _LauncherHealthHandler)
    h18_http_port = h18_httpd.server_address[1]
    h18_http_thread = threading.Thread(target=h18_httpd.serve_forever, daemon=True)
    h18_http_thread.start()
    try:
        with patch.dict(
            os.environ,
            {
                # 大小写代理变量同时注入并清空 no_proxy/NO_PROXY：确保默认 opener 会走死代理，只有显式 ProxyHandler({}) 直连才能通过
                "HTTP_PROXY": "http://127.0.0.1:1",
                "http_proxy": "http://127.0.0.1:1",
                "ALL_PROXY": "http://127.0.0.1:1",
                "all_proxy": "http://127.0.0.1:1",
                "NO_PROXY": "",
                "no_proxy": "",
            },
        ):
            h18_health_true = launcher_module.is_c_scaffold_running(h18_http_port) is True
        _LauncherHealthHandler.service_name = "other-service"
        h18_health_false = launcher_module.is_c_scaffold_running(h18_http_port) is False
    finally:
        _LauncherHealthHandler.service_name = "c-scaffold"
        h18_httpd.shutdown()
        h18_httpd.server_close()
    h18_health_closed = launcher_module.is_c_scaffold_running(h18_http_port) is False

    h18_env_backup = {_k: os.environ.get(_k) for _k in ("MOCK_MODE",)}
    try:
        os.environ["MOCK_MODE"] = "false"
        h18_friendly_explicit = launcher_module.ensure_friendly_first_run_mode() is False
        os.environ.pop("MOCK_MODE", None)
        with patch.object(launcher_module.app_module, "get_configured_providers", return_value=[]):
            h18_friendly_auto = launcher_module.ensure_friendly_first_run_mode() is True
            h18_friendly_auto_set = os.environ.get("MOCK_MODE") == "true"
        os.environ.pop("MOCK_MODE", None)
        with patch.object(launcher_module.app_module, "get_configured_providers", return_value=[object()]):
            h18_friendly_provider = launcher_module.ensure_friendly_first_run_mode() is False
            h18_friendly_provider_clean = "MOCK_MODE" not in os.environ
    finally:
        for _k, _v in h18_env_backup.items():
            if _v is None:
                os.environ.pop(_k, None)
            else:
                os.environ[_k] = _v
    h18_friendly_ok = (
        h18_friendly_explicit
        and h18_friendly_auto
        and h18_friendly_auto_set
        and h18_friendly_provider
        and h18_friendly_provider_clean
    )

    # 真实拉起 launcher.py 子进程（--port <free> --no-browser，MOCK_MODE=true），验证一键启动链路可用并能干净退出
    h18_probe = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    h18_probe.bind(("127.0.0.1", 0))
    h18_launch_port = h18_probe.getsockname()[1]
    h18_probe.close()
    h18_launch_env = dict(os.environ)
    h18_launch_env["MOCK_MODE"] = "true"
    h18_launch_env["PYTHONUTF8"] = "1"
    for _k in list(h18_launch_env):
        if _k.startswith(("PRIMARY_", "BACKUP_")):
            h18_launch_env.pop(_k, None)
    h18_launch_ok = False
    h18_launch_detail = ""
    h18_launch_output = ""
    h18_proc = None
    try:
        h18_proc = subprocess.Popen(
            [sys.executable, "-X", "utf8", str(ROOT_DIR / "launcher.py"), "--port", str(h18_launch_port), "--no-browser"],
            cwd=str(ROOT_DIR),
            env=h18_launch_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        h18_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        h18_deadline = time.time() + 30
        h18_health = None
        while time.time() < h18_deadline:
            if h18_proc.poll() is not None:
                break
            try:
                with h18_opener.open(f"http://127.0.0.1:{h18_launch_port}/api/health", timeout=1.5) as _resp:
                    h18_health = json.loads(_resp.read().decode("utf-8"))
                break
            except Exception:
                time.sleep(0.25)
        h18_launch_ok = (
            bool(h18_health)
            and h18_health.get("service") == "c-scaffold"
            and h18_health.get("mock_mode") is True
            and h18_health.get("skills_ready") is True
            and h18_health.get("version") == app_module.APP_VERSION
        )
        h18_launch_detail = f"health={'ok' if h18_health else 'none'}, rc={h18_proc.poll()}"
    except Exception as exc:  # noqa: BLE001
        h18_launch_detail = f"exception={type(exc).__name__}: {exc}"
    finally:
        if h18_proc is not None:
            try:
                if h18_proc.poll() is None:
                    h18_proc.terminate()
                try:
                    h18_proc.wait(timeout=8)
                except Exception:
                    h18_proc.kill()
                    h18_proc.wait(timeout=5)
            except Exception:
                pass
            try:
                h18_comm_out, _ = h18_proc.communicate(timeout=5)
                h18_launch_output = h18_comm_out or ""
            except Exception:
                pass
    if not h18_launch_ok and h18_launch_output:
        h18_launch_detail += f", out_tail={h18_launch_output[-400:]!r}"

    h18_port_ok = (
        h18_sock_opt_ok
        and h18_busy_flag
        and h18_picked_range
        and h18_picked_taken
        and h18_invalid_rejected
    )
    h18_health_ok = h18_health_true and h18_health_false and h18_health_closed
    runner.check(
        "H",
        "H18",
        "launcher 回归：端口选项/占用跳过/真实占位/非法端口拒绝、回环健康检查抗代理与 service 区分、首次运行模式、真实拉起可服务",
        h18_port_ok and h18_health_ok and h18_friendly_ok and h18_launch_ok,
        f"port={h18_port_ok}, health={h18_health_ok}, friendly={h18_friendly_ok}, launch={h18_launch_ok} ({h18_launch_detail})",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="C语起手式全链路确定性回归与故障注入门禁")
    parser.add_argument("--json-out", type=str, default="", help="可选：将断言结果导出为 JSON 文件")
    args = parser.parse_args()

    t0 = time.perf_counter()
    print("=== C语起手式（C-Scaffold）全链路确定性回归与故障注入门禁 ===")
    runner = SuiteRunner()
    run_suite_a(runner)
    run_suite_b(runner)
    run_suite_c(runner)
    run_suite_d(runner)
    run_suite_e(runner)
    run_suite_f(runner)
    run_suite_g(runner)
    run_suite_h(runner)
    elapsed = round(time.perf_counter() - t0, 3)

    print(
        f"\n=== 门禁汇总：总计 {runner.total} 项 | 通过 {runner.passed} | 失败 {runner.failed} | 耗时 {elapsed}s ==="
    )

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {
                    "total": runner.total,
                    "passed": runner.passed,
                    "failed": runner.failed,
                    "pass_rate": round(runner.passed / runner.total * 100, 2) if runner.total else 0.0,
                    "elapsed_seconds": elapsed,
                    "results": runner.results,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"[INFO] 门禁报告已导出至：{out_path}")

    return 0 if runner.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
