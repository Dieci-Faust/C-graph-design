"""离线练习目录、逐空核查、范围和换题回归。无需模型，不执行学生程序。"""
from __future__ import annotations

import logging
import os
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with patch("dotenv.load_dotenv", return_value=False):
    from backend import main
    from backend.textbook_exercises import TRANSFER_EXERCISES, online_exercise_id


# 题库之外独立维护一组常规、等价和典型失误写法，顺序与每道题的空位对应。
SAMPLES = {
    "drill-seats": (("row <= n", "total + seats", "seats + 2"),
                    ("n >= row", "seats+total", "2+seats"),
                    ("row < n", "seats", "seats + 1")),
    "drill-range": (("weight <= 1", "weight <= 5"), ("1.0>=weight", "5>=weight"),
                    ("weight < 1", "weight < 5")),
    "drill-reverse": (("n % 10", "n / 10", "n > 0"),
                      ("n-n/10*10", "(n-n%10)/10", "n != 0"),
                      ("n / 10", "n % 10", "n >= 0")),
    "drill-peak": (("score > best", "best"), ("best<=score", "+best"), ("score < best", "score")),
    "drill-speed": (("seconds <= 0", "(double)meters / seconds"),
                    ("seconds < 1", "meters/(double)seconds"),
                    ("seconds > 0", "(double)(meters/seconds)")),
    "drill-rows": (("0", "c < 4", "a[r][c]"), ("0U", "3>=c", "a [ r ] [ c ]"),
                   ("1", "c <= 4", "a[c][r]")),
    "drill-alias": (("&stock", "*p += 5"), ("&(stock)", "*p=5+*p"), ("NULL", "*p=5")),
    "drill-books": (("0", "books[i].price < books[best].price", "books[best].id"),
                    ("0U", "books[best].price > books[i].price", "books[(best)].id"),
                    ("1", "books[i].price <= books[best].price", "best")),
    "drill-sumdigits": (("n < 10", "n % 10", "n / 10"),
                        ("n == 0", "n-n/10*10", "(n-n%10)/10"),
                        ("n <= 10", "n / 10", "n % 10")),
    "drill-swap": (("*a", "*b", "temp"), ("a[0]", "b[0]", "&temp[0]"), ("*b", "*a", "*a")),
    "drill-seek": (("(k-1)*sizeof(int)", "count != 1"), ("sizeof value * (k-1)", "!count"),
                   ("k*sizeof(int)", "count == 1")),
}


class OfflineExercises(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(os.environ, {"MOCK_MODE": "true"}))
        stack.enter_context(patch.object(main, "get_configured_providers", return_value=[]))
        stack.enter_context(patch.object(main, "_find_safe_compiler", return_value=("", "")))
        self.client = stack.enter_context(TestClient(main.app, base_url="http://127.0.0.1"))
        response = self.client.get("/api/offline-exercises")
        self.assertEqual(response.status_code, 200)
        self.catalog = {case["exercise_id"]: case for case in response.json()}
        self.assertEqual(len(response.json()), len(self.catalog))
        self.assertSetEqual(set(self.catalog), set(SAMPLES))

    def task(self, key: str) -> dict:
        case = self.catalog[key]
        task = dict(chapter=case["chapter"], selected_topics=case["required_topics"], problem=case["problem"])
        generated = self.client.post("/api/scaffold", json=task)
        self.assertEqual(generated.status_code, 200, key)
        self.assertEqual(generated.headers["X-Provider-Used"], "practice")
        self.assertNotIn("X-Demo-Only", generated.headers)
        return dict(task, skeleton_code=generated.json()["skeleton_code"])

    def check(self, task: dict, values: tuple[str, ...] | list[str]) -> dict:
        answers = {str(i): value for i, value in enumerate(values, 1)}
        response = self.client.post("/api/check", json=dict(task, answers=answers))
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_catalog_matches_transfer_pool(self) -> None:
        self.assertSetEqual({x["chapter"] for x in self.catalog.values()}, set(main.VALID_CHAPTERS))
        pool = {ex["id"]: ex for ex in TRANSFER_EXERCISES}
        for key, case in self.catalog.items():
            self.assertSetEqual(set(case), {"exercise_id", "chapter", "label", "required_topics", "problem", "source_label"})
            self.assertEqual(case["problem"], pool[key]["problem"])
            self.assertEqual(case["chapter"], pool[key]["chapter"])
            self.assertEqual(case["required_topics"], pool[key]["topics"])
            self.assertIn("自编", case["source_label"])

    def test_all_scaffolds_meet_quality_contract(self) -> None:
        seen = set()
        for key, case in self.catalog.items():
            with self.subTest(case=key):
                task = dict(chapter=case["chapter"], selected_topics=case["required_topics"], problem=case["problem"])
                response = self.client.post("/api/scaffold", json=task)
                data = main.parse_and_validate_response(response.text, chapter=case["chapter"])
                self.assertFalse(data.rejected)
                self.assertNotIn(data.skeleton_code, seen)
                seen.add(data.skeleton_code)
                self.assertEqual(len(data.blanks), len(SAMPLES[key][0]))
                self.assertTrue(data.variables)
                for text in (data.mermaid, "\n".join(data.fallback_steps)):
                    for i in range(1, len(data.blanks) + 1):
                        self.assertEqual(text.count(f"[思考空{i}]"), 1)

    def test_equivalents_and_after_switching_provider(self) -> None:
        for key, (correct, equivalent, _) in SAMPLES.items():
            task = self.task(key)
            for mock, values in (("true", correct), ("true", equivalent),
                                 ("false", tuple(f"(({v}))" for v in equivalent))):
                with self.subTest(case=key, mode=mock, answers=values), patch.dict(os.environ, {"MOCK_MODE": mock}):
                    result = self.check(task, values)
                    self.assertEqual(result["check_source"], "practice-rule")
                    self.assertTrue(result["all_passed"], result["items"])
                    self.assertTrue(result["recordable"])
                    self.assertNotIn("______", result["filled_code"])

    def test_one_error_at_a_time_explains_boundary(self) -> None:
        for key, (correct, _, errors) in SAMPLES.items():
            task = self.task(key)
            self.assertEqual(len(correct), len(errors))
            for i, mistake in enumerate(errors):
                with self.subTest(case=key, slot=i + 1):
                    values = list(correct)
                    values[i] = mistake
                    result = self.check(task, values)
                    self.assertFalse(result["all_passed"])
                    self.assertTrue(result["recordable"])
                    self.assertEqual(result["items"][i]["status"], "retry")
                    self.assertTrue(result["items"][i]["counterexample"])
                    self.assertEqual(sum(item["status"] == "pass" for item in result["items"]), len(values) - 1)

    def test_unknown_not_counted_as_wrong(self) -> None:
        seek = self.task("drill-seek")
        for invalid in ("(k-1)*sizeofvalue", "sizeofvalue*(k-1)"):
            result = self.check(seek, (invalid, "count != 1"))
            self.assertTrue(result["incomplete"])
            self.assertFalse(result["all_passed"])
            self.assertFalse(result["recordable"])
        for key, (correct, _, _) in SAMPLES.items():
            task = self.task(key)
            for i in range(len(correct)):
                with self.subTest(case=key, slot=i + 1):
                    values = list(correct)
                    values[i] = "student_choice"
                    result = self.check(task, values)
                    self.assertFalse(result["all_passed"])
                    self.assertFalse(result["recordable"])
                    self.assertTrue(result["incomplete"])
                    self.assertTrue(result["items"][i]["unassessed"])

    def test_unselected_topics_and_mismatch_never_receive_rule_pass(self) -> None:
        for key in self.catalog:
            with self.subTest(case=key):
                task = self.task(key)
                chapter = next(c for c in main.CHAPTER_DEFINITIONS if c["name"] == task["chapter"])
                others = [t["id"] for t in chapter["topics"] if t["id"] not in task["selected_topics"]]
                response = self.client.post("/api/scaffold", json=dict(
                    chapter=task["chapter"], selected_topics=others, problem=task["problem"],
                ))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"], "PRACTICE_TOPICS_REQUIRED")
                for change in (dict(problem="别的题目"), dict(selected_topics=others),
                               dict(skeleton_code=task["skeleton_code"] + "\n/* changed */")):
                    result = self.check({**task, **change}, SAMPLES[key][0])
                    self.assertNotEqual(result["check_source"], "practice-rule")
                    self.assertFalse(result["all_passed"])

    def test_online_generation_still_uses_provider(self) -> None:
        case = self.catalog["drill-rows"]
        task = dict(chapter=case["chapter"], selected_topics=case["required_topics"], problem=case["problem"])
        provider = main.ProviderConfig("primary", "test", "http://127.0.0.1:11434/v1", "model")
        with (patch.dict(os.environ, {"MOCK_MODE": "false"}),
              patch.object(main, "get_configured_providers", return_value=[provider]),
              patch.object(main, "call_single_provider", return_value=main.ScaffoldResponse(rejected=True)) as model):
            response = self.client.post("/api/scaffold", json=task)
            self.assertEqual(response.headers["X-Provider-Used"], "primary")
            model.assert_awaited_once()

    def test_transfer_flags_on_all_exercises_and_both_modes(self) -> None:
        original = "已完成的练习"
        for chapter in main.VALID_CHAPTERS:
            pool = {ex["id"] for ex in TRANSFER_EXERCISES if ex["chapter"] == chapter}
            seen = []
            for i in range(len(pool)):
                response = self.client.post("/api/transfer", json=dict(
                    chapter=chapter, problem=original, mode="textbook" if i % 2 else "ai", exclude_ids=seen,
                ))
                self.assertEqual(response.status_code, 200)
                data = response.json()
                key = data["exercise_id"]
                self.assertEqual(data["original_exercise_id"], online_exercise_id(original))
                self.assertIs(data["offline_gradable"], key in self.catalog)
                seen.append(key)
            self.assertSetEqual(set(seen), pool)

    def test_online_transfer_supplies_original_exercise_id(self) -> None:
        case = self.catalog["drill-rows"]
        provider = main.ProviderConfig("primary", "test", "http://127.0.0.1:11434/v1", "model")
        new_problem = "三个车间各记录四天的产量，读入一个 3 行 4 列的整数矩阵，分别输出各行之和。每个元素的绝对值不超过 100。"
        reply = main.TransferResponse(exercise_id=online_exercise_id(new_problem), source_mode="ai",
                                      chapter=case["chapter"], title="各车间四天的总量",
                                      topics=["7.2"], problem=new_problem)
        with (patch.dict(os.environ, {"MOCK_MODE": "false"}),
              patch.object(main, "get_configured_providers", return_value=[provider]),
              patch.object(main, "call_provider_for_transfer", return_value=reply)):
            response = self.client.post("/api/transfer", json=dict(
                chapter=case["chapter"], problem=case["problem"], mode="ai",
            ))
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual(data["original_exercise_id"], case["exercise_id"])
            self.assertFalse(data["offline_gradable"])
            self.assertEqual(data["exercise_id"], online_exercise_id(new_problem))
            self.assertEqual(data["source_mode"], "ai")

    def test_online_transfer_must_not_add_sorting(self) -> None:
        case = self.catalog["drill-rows"]
        target = next(ex for ex in TRANSFER_EXERCISES if ex["id"] == "tb-7-1")
        provider = main.ProviderConfig("primary", "test", "http://127.0.0.1:11434/v1", "model")
        reply = main.TransferResponse(exercise_id=target["id"], source_mode="ai", **target)
        with (patch.dict(os.environ, {"MOCK_MODE": "false"}),
              patch.object(main, "get_configured_providers", return_value=[provider]),
              patch.object(main, "call_provider_for_transfer", return_value=reply)):
            response = self.client.post("/api/transfer", json=dict(
                chapter=case["chapter"], problem=case["problem"], mode="ai",
            ))
            self.assertEqual(response.status_code, 502)
            self.assertEqual(response.json()["error"], "TRANSFER_SCOPE_MISMATCH")


if __name__ == "__main__":
    logging.disable(logging.INFO)
    unittest.main(verbosity=2)
