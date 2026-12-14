"""
C语起手式（C-Scaffold）全链路确定性回归与故障注入门禁（离线零 Token）

覆盖设计方案说明书 4.3 节「测试稳定性工程体系」核心要求：
  Suite A — 第 4 版全 11 大章细则裁剪矩阵与输入边界（0-Token 拦截）
  Suite B — 故障注入测试桩（/api/scaffold、/api/check、/api/transfer 的 429/504/502/422/503/主备切换/兜底护航）
  Suite C — 硬质量校验与防泄密对抗矩阵（引号内挖空、C++ 混入、return 0、纯提示 printf、缺函数体、编号错位、拒答强清空）
  Suite D — 3 道高频卡点内置练习的「等价写法放行 + 典型陷阱反例拦截」核查矩阵
  Suite E — skills/*.md 规则文件与 33 道第 4 版课本习题库静态健康门禁

用法：
  .venv\\Scripts\\python.exe -X utf8 scripts/verify_stability.py
  .venv\\Scripts\\python.exe -X utf8 scripts/verify_stability.py --json-out reports/ci_stability.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from backend import main as app_module  # noqa: E402
from backend.syllabus import CHAPTER_DEFINITIONS, VALID_CHAPTERS  # noqa: E402
from backend.textbook_exercises import TEXTBOOK_EXERCISES  # noqa: E402

client = TestClient(app_module.app)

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

    # B24: 全 11 章课本习题连续 3 次「换一道」去重覆盖率 100%
    all_chapters_dedup_ok = True
    dedup_detail = ""
    for ch_title in VALID_CHAPTERS:
        seen_ids: list[str] = []
        for _ in range(3):
            r_tb = client.post(
                "/api/transfer",
                json={"chapter": ch_title, "problem": "测试迁移", "mode": "textbook", "exclude_ids": seen_ids},
            )
            if r_tb.status_code != 200:
                all_chapters_dedup_ok = False
                dedup_detail = f"{ch_title} HTTP {r_tb.status_code}"
                break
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
        "Transfer 课本习题全 11 章连续 3 次「换一道」零重复、零报错",
        all_chapters_dedup_ok,
        dedup_detail or "11 章 × 3 题 = 33 题全部去重覆盖",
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
# Suite E: skills/*.md 规则文件与 33 道课本习题库静态健康门禁
# ============================================================================
def run_suite_e(runner: SuiteRunner) -> None:
    print("\n--- Suite E: 规则文件与 33 道第 4 版课本习题库静态健康门禁 ---")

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
        "课本习题库规模：恰好收录 33 道第 4 版课后习题（每章 3 题）",
        len(TEXTBOOK_EXERCISES) == 33,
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
        "课本习题库均衡性：11 大章每章均包含 3 道习题且无重复 ID",
        all(cnt == 3 for cnt in chapter_counts.values()) and not dup_ids,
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

    def _post_check(answers: dict[str, str]) -> dict[str, Any]:
        with patch.dict(os.environ, {"MOCK_MODE": "true"}):
            resp = client.post(
                "/api/check",
                json={
                    "chapter": "第6章 回顾数据类型和表达式",
                    "problem": "输入整数判断并计算浮点比例",
                    "skeleton_code": skel_cond,
                    "answers": answers,
                },
            )
            return resp.json()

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

    def _post_custom_check(chapter: str, skeleton: str, answers: dict[str, str]) -> dict[str, Any]:
        with patch.dict(os.environ, {"MOCK_MODE": "true"}):
            return client.post(
                "/api/check",
                json={
                    "chapter": chapter,
                    "problem": "自定义 scanf 静态体检回归测试",
                    "skeleton_code": skeleton,
                    "answers": answers,
                },
            ).json()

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
    r_f03f = _post_custom_check("第8章 指针", skel_ptr_scanf, {"1": "p", "2": "a + 1"})
    runner.check(
        "F",
        "F03f",
        "L1.5 防误杀：已声明指针 int *p 与指针偏移 a + 1 放行不误报",
        r_f03f.get("check_source") != "precheck",
        f"check_source={r_f03f.get('check_source')}",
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
    b_ok = _post_check({"1": 'scanf("%d", &x)', "2": "x == 1", "3": "1.0 / 5 * x"})
    runner.check(
        "F",
        "F05",
        "L1.5 防误杀：合法 &x / x == 1 / 1.0 / 5 正常放行至 L3",
        b_ok.get("check_source") != "precheck",
        f"check_source={b_ok.get('check_source')}",
    )

    b_idiom = _post_check({"1": 'scanf("%s", str)', "2": "(x = getchar()) != EOF", "3": "4 / 2 * 1.0"})
    runner.check(
        "F",
        "F06",
        "L1.5 防误杀：放行 scanf %s 字符串、((x = getchar()) != EOF) 惯用法与整除 4/2",
        b_idiom.get("check_source") != "precheck",
        f"check_source={b_idiom.get('check_source')}",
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
