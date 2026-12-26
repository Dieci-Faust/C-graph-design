"""离线核查回归。运行 python -X utf8 scripts/verify_grading.py。"""
from __future__ import annotations

import json
import logging
import os
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
with patch("dotenv.load_dotenv", return_value=False):
    from backend import main as app
    from backend.textbook_exercises import TRANSFER_EXERCISES


EVEN = {"1": "i <= n", "2": "i % 2 == 0", "3": "sum += i"}
PRACTICE = (
    {"1": "read_count != 1", "2": '" %c"', "3": "confirm == 'Y'"},
    {"1": "read_count != 2", "2": "(first + second) / 2.0", "3": "average >= 60"},
    {"1": "i < size", "2": "values[0]", "3": "values[i] > largest"},
)
TEMPERATURE = {
    "chapter": "第2章 用C语言编写程序",
    "problem": "摄氏温度换算成华氏温度",
    "skeleton_code": (
        "int main(void) { double c = 10.0; double y = /* [空1: 温度换算] */ ______;"
        " return /* [空2: 退出] */ ______; }"
    ),
}


class GradingTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(os.environ, {"MOCK_MODE": "true"}))
        stack.enter_context(patch.object(app, "_find_safe_compiler", return_value=("", "")))
        stack.enter_context(patch.object(app, "get_configured_providers", return_value=[]))
        self.client = stack.enter_context(TestClient(app.app, base_url="http://127.0.0.1"))

    def check(self, exercise: dict, answers: dict) -> dict:
        payload = {k: exercise[k] for k in ("problem", "chapter", "skeleton_code")}
        response = self.client.post("/api/check", json=dict(payload, answers=answers))
        self.assertEqual(response.status_code, 200, response.text[:300])
        return response.json()

    def practice(self, index: int, **changes: str) -> dict:
        return self.check(app.PRACTICE_CASES[index], {**PRACTICE[index], **changes})

    def assert_ungraded(self, data: dict) -> None:
        self.assertFalse(data["all_passed"])
        self.assertTrue(data["incomplete"])
        self.assertFalse(data["recordable"])

    def test_multiplicative_chain(self) -> None:
        for expr in ("c * 9 / 5 + 32", "9 * c / 5 + 32", "c * (9) / 5", "(double)9 / 5", "5 * 9 / 5",
                     "c * (int)(9) / 5", "c * (int)9 / 5", "(double)(int)9 / 5"):
            with self.subTest(expr=expr):
                data = self.check(TEMPERATURE, {"1": expr, "2": "0"})
                self.assertEqual(data["check_source"], "mock")
                self.assert_ungraded(data)

    def test_real_integer_truncation(self) -> None:
        for expr in ("9 / 5 * c + 32", "c * (9 / 5)", "c * 2 + 9 / 5", "010 / 5",
                     "c + (9) / 5", "1e-3 + 9 / 5", "sqrt (9 / 5)", "(int)(9) / 5", "(int)9 / 5"):
            with self.subTest(expr=expr):
                data = self.check(TEMPERATURE, {"1": expr, "2": "0"})
                self.assertEqual(data["check_source"], "precheck")
                self.assertIn("整数常量相除", data["items"][0]["feedback"])

    def test_exponents_and_function_calls(self) -> None:
        for expr in ("1e-3 / 2", "1.0e+3 / 2", ".5E-3 / 2", "0x1.fp+3 / 2",
                     "sqrt(9) / 5", "sqrt (9) / 5", "sqrt /* x */ (9) / 5"):
            with self.subTest(expr=expr):
                result = self.check(TEMPERATURE, {"1": expr, "2": "0"})
                self.assertEqual(result["check_source"], "mock")
                self.assert_ungraded(result)

    def test_chain_across_placeholder_boundary(self) -> None:
        exercise = dict(TEMPERATURE, skeleton_code=TEMPERATURE["skeleton_code"].replace(
            "y = ", "y = c * "
        ))
        self.assertEqual(self.check(exercise, {"1": "9 / 5", "2": "0"})["check_source"], "mock")
        self.assertEqual(self.check(exercise, {"1": "(9 / 5)", "2": "0"})["check_source"], "precheck")

    def test_equivalent_answers(self) -> None:
        for index, slot, expr in (
            (0, "1", "(read_count == 0) || (read_count == EOF)"),
            (0, "1", "(EOF == read_count) || (0 == read_count)"),
            (1, "2", "(float)(first + second) / 2"),
            (1, "2", "(first + second) / (float)2"),
            (2, "1", "i <= (size - 1)"),
            (2, "1", "(size - 1) >= i"),
        ):
            with self.subTest(expr=expr):
                result = self.practice(index, **{slot: expr})
                self.assertTrue(result["all_passed"])
                self.assertTrue(result["recordable"])
                self.assertFalse(result["incomplete"])

    def test_known_mistakes_still_count(self) -> None:
        for index, slot, expr in (
            (0, "1", "read_count == 0"), (1, "2", "(first + second) / 2"), (2, "1", "i <= size")
        ):
            with self.subTest(expr=expr):
                result = self.practice(index, **{slot: expr})
                self.assertFalse(result["all_passed"])
                self.assertTrue(result["recordable"])
                item = result["items"][int(slot) - 1]
                self.assertEqual(item["status"], "retry")
                self.assertTrue(item["counterexample"])

    def test_unknown_and_advisory_are_distinct(self) -> None:
        result = self.practice(2, **{"1": "i + 1 <= size"})
        self.assert_ungraded(result)
        self.assertTrue(result["items"][0]["unassessed"])
        self.assertFalse(result["items"][0]["counterexample"])
        advisory = self.practice(2, **{"3": "values[i] >= largest"})
        self.assertTrue(advisory["all_passed"])
        self.assertEqual(advisory["items"][2]["status"], "warn")
        self.assertFalse(advisory["items"][2]["unassessed"])

    def test_scored_even_sum(self) -> None:
        self.assertIn(app._EVEN_SUM_SAMPLE, (ROOT / "frontend/index.html").read_text(encoding="utf-8"))
        for problem in (app._EVEN_SUM_SAMPLE, "求 1 到 n 的偶数之和", "求偶数和"):
            with self.subTest(problem=problem):
                task = dict(chapter="第4章 循环结构", problem=problem)
                response = self.client.post("/api/scaffold", json=task)
                self.assertNotIn("X-Demo-Only", response.headers)
                task["skeleton_code"] = response.json()["skeleton_code"]
                self.assertTrue(self.check(task, EVEN)["all_passed"])
                wrong = self.check(task, dict(EVEN, **{"3": "sum = i"}))
                self.assertFalse(wrong["all_passed"])
                self.assertTrue(wrong["recordable"])

    def test_missing_practice_topics_avoid_unrelated_fallback(self) -> None:
        case = app.PRACTICE_CASES[0]
        req = dict(chapter=case["chapter"], problem=case["problem"], selected_topics=["6.1"])
        for mode in ("true", "false"):
            with patch.dict(os.environ, {"MOCK_MODE": mode}), patch.object(app, "call_single_provider") as model:
                result = self.client.post("/api/scaffold", json=req)
                self.assertEqual(result.status_code, 400)
                self.assertEqual(result.json()["error"], "PRACTICE_TOPICS_REQUIRED")
                self.assertIn("6.2", result.json()["message"])
                model.assert_not_called()

    def test_transfer_requests_are_demo_only(self) -> None:
        for ex in TRANSFER_EXERCISES:
            with self.subTest(exercise=ex["id"]):
                task = dict(chapter=ex["chapter"], problem=ex["problem"])
                response = self.client.post("/api/scaffold", json=task)
                self.assertEqual(response.headers.get("X-Demo-Only"), "1")
                self.assertEqual(response.json()["skeleton_code"].strip(), app._EVEN_SUM_SKELETON)

    def test_demo_isolation_even_after_mode_switch(self) -> None:
        task = dict(chapter="第3章 分支结构", problem="判断年份是否为闰年")
        task["skeleton_code"] = self.client.post("/api/scaffold", json=task).json()["skeleton_code"]
        for mode in ("true", "false"):
            with patch.dict(os.environ, {"MOCK_MODE": mode}):
                for answers in (EVEN, {}, dict(EVEN, **{"2": "i % 2 = 0"})):
                    with self.subTest(mode=mode, answers=answers):
                        self.assert_ungraded(self.check(task, answers))

    def model_reply(self, payload: dict) -> dict:
        reply = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])
        provider = app.ProviderConfig("primary", "test", "http://127.0.0.1:11434/v1", "example")
        with (
            patch.dict(os.environ, {"MOCK_MODE": "false"}),
            patch.object(app, "get_configured_providers", return_value=[provider]),
            patch.object(app, "_validate_outbound_url_runtime", return_value=(True, 200, "")),
            patch.object(app, "AsyncOpenAI"),
            patch.object(app, "_create_chat_completion_with_json_fallback", return_value=reply),
        ):
            return self.check(TEMPERATURE, {"1": "c * 9 / 5 + 32", "2": "0"})

    def test_partial_model_response(self) -> None:
        for second in (
            None, {"status": "pass", "feedback": "  "}, {"status": "retry"},
            {"status": "unknown", "feedback": "逻辑正确。"},
        ):
            with self.subTest(second=second):
                items = [{"id": 1, "status": "pass", "feedback": "逻辑正确。"}]
                if second is not None:
                    items.append(dict(second, id=2))
                result = self.model_reply({
                    "summary": "全部核查通过，可以继续练习。", "all_passed": True, "items": items,
                })
                self.assert_ungraded(result)
                self.assertEqual(result["items"][1]["status"], "retry")
                self.assertTrue(result["items"][1]["unassessed"])
                self.assertIn("空 2", result["summary"])
                self.assertNotIn("通过", result["summary"])

    def test_model_summary_matches_items(self) -> None:
        for status, reported in (("retry", True), ("pass", False)):
            with self.subTest(status=status):
                result = self.model_reply({
                    "summary": "这份摘要与逐项结果矛盾。",
                    "all_passed": reported,
                    "items": [{"id": n, "status": status, "feedback": "已点评。"} for n in (1, 2)],
                })
                self.assertEqual(result["all_passed"], not reported)
                self.assertTrue(result["recordable"])
                self.assertNotIn("矛盾", result["summary"])
                self.assertIn("待完善" if reported else "通过", result["summary"])

    def test_missing_apple_tools(self) -> None:
        proc = MagicMock(returncode=1)
        proc.communicate.return_value = ("", "xcode-select: error: No developer tools were found.")
        with (
            patch.object(app, "_find_safe_compiler", return_value=("gcc", "/fake/grading/gcc")),
            patch.object(app.subprocess, "Popen", return_value=proc) as spawn,
        ):
            result = self.practice(2)
        self.assertEqual(spawn.call_count, 1)
        self.assertFalse(result["compiler_checked"])
        self.assertTrue(result["all_passed"])
        self.assertIn("跳过语法体检", result["model_advisory"])

    def test_missing_standard_header_vs_real_error(self) -> None:
        missing = "<stdin>:1:10: fatal error: 'stdio.h' file not found"
        error = "<stdin>:4:2: error: expected expression"
        for diagnostic, source_error in ((missing, False), (error, True), (missing + "\n" + error, True)):
            proc = MagicMock(returncode=1)
            proc.communicate.return_value = ("", diagnostic)
            with (
                self.subTest(diagnostic=diagnostic),
                patch.object(app, "_find_safe_compiler", return_value=("gcc", "/fake/grading/gcc")),
                patch.object(app, "_probe_compiler_kind", return_value="clang"),
                patch.object(app.subprocess, "Popen", return_value=proc),
            ):
                result = self.practice(2)
                self.assertEqual(result["compiler_checked"], source_error)
                self.assertEqual(result["all_passed"], not source_error)


if __name__ == "__main__":
    logging.disable(logging.INFO)
    unittest.main(verbosity=2)
