"""离线核对每个细则、每个原题和连续多轮换题。"""
from __future__ import annotations

import json
import logging
import os
import sys
import unittest
from collections import Counter
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with patch("dotenv.load_dotenv", return_value=False):
    from backend import main
from backend.syllabus import CHAPTER_DEFINITIONS  # noqa: E402
from backend.textbook_exercises import (  # noqa: E402
    TEXTBOOK_EXERCISES, TRANSFER_EXERCISES, _normalize_problem_text, online_exercise_id, pick_textbook_transfer_exercise,
)


class TransferTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(main.app, base_url="http://127.0.0.1")
        self.addCleanup(self.client.close)

    def test_unique_drills_and_scope(self) -> None:
        topics = {t["id"]: ch["name"] for ch in CHAPTER_DEFINITIONS for t in ch["topics"]}
        single = Counter()
        self.assertEqual(len(TEXTBOOK_EXERCISES), 38)
        self.assertEqual(len({x["id"] for x in TRANSFER_EXERCISES}), len(TRANSFER_EXERCISES))
        self.assertEqual(len({_normalize_problem_text(x["problem"]) for x in TRANSFER_EXERCISES}),
                         len(TRANSFER_EXERCISES))
        for ex in TRANSFER_EXERCISES:
            self.assertTrue(10 <= len(ex["problem"]) <= main.MAX_PROBLEM_LENGTH)
            self.assertTrue(ex["topics"])
            self.assertTrue(all(topics[t] == ex["chapter"] for t in ex["topics"]))
            if ex not in TEXTBOOK_EXERCISES:
                self.assertIn("自编", ex["source_ref"])
            if len(ex["topics"]) == 1:
                single.update(ex["topics"])
        self.assertEqual(single.keys(), topics.keys())
        self.assertTrue(all(count >= 2 for count in single.values()), single)

    def test_every_nonempty_selection(self) -> None:
        checked = 0
        for ch in CHAPTER_DEFINITIONS:
            ids = [t["id"] for t in ch["topics"]]
            for size in range(1, len(ids) + 1):
                for selection in combinations(ids, size):
                    chosen = set(selection)
                    first = pick_textbook_transfer_exercise(ch["name"], chosen)
                    other = pick_textbook_transfer_exercise(ch["name"], chosen, first["problem"])
                    self.assertNotEqual(first["exercise_id"], other["exercise_id"])
                    for entry in (first, other):
                        self.assertTrue(set(entry["topics"]) <= chosen, (chosen, entry))
                    checked += 1
        self.assertEqual(checked, 133)

    def test_required_shared_basics_stay_within_selected_topic(self) -> None:
        chapter = "第12章 文件"
        chosen, excluded = main.resolve_selected_topics(chapter, ["12.3"])
        exercise = pick_textbook_transfer_exercise(chapter, {"12.3"})
        self.assertEqual(exercise["topics"], ["12.3"])
        prompt = main._scaffold_user_message(chapter, exercise["problem"], chosen, excluded)
        self.assertIn("共用基础", prompt)
        self.assertIn("12.1 文本文件读写", prompt)
        self.assertEqual([t["id"] for t in chosen], ["12.3"])
        for instructions in (main.load_system_prompt(), main.load_check_transfer_prompt()):
            self.assertIn("12.3 可用基本文本读写", instructions)
            self.assertIn("未选 12.2 时禁止二进制块读写与随机定位", instructions)

    def test_cross_mode_history_preserves_arithmetic(self) -> None:
        self.assertNotEqual(online_exercise_id("输出 x 的 1.5 倍。"), online_exercise_id("输出 x 的 15 倍。"))
        self.assertNotEqual(online_exercise_id("计算 (a+b)*c"), online_exercise_id("计算 a+b*c"))
        self.assertNotEqual(online_exercise_id("计算 1!+2!+...+n!"), online_exercise_id("计算 1+2+...+n"))
        self.assertNotEqual(online_exercise_id("判断 x!=0"), online_exercise_id("判断 x=0"))
        for exercise in TRANSFER_EXERCISES:
            self.assertEqual(online_exercise_id("  " + exercise["problem"] + "。"), exercise["id"])

    def test_every_source_has_a_different_exercise_in_scope(self) -> None:
        for ex in TRANSFER_EXERCISES:
            scope = set(ex["topics"])
            result = pick_textbook_transfer_exercise(ex["chapter"], scope, " " + ex["problem"] + "。")
            self.assertTrue(set(result["topics"]) <= scope, ex["id"])
            self.assertNotEqual(result["exercise_id"], ex["id"])

    def test_relevance_with_whole_chapter_selected(self) -> None:
        for chapter, problem, expected in (
            ("第6章", "判断设备状态码的第三个二进制位", "drill-flag"),
            ("第3章", "用 getchar 读取一个小写字母，判断是否元音", "drill-vowel"),
        ):
            ch = next(c for c in CHAPTER_DEFINITIONS if c["code"] == chapter)
            result = pick_textbook_transfer_exercise(ch["name"], {t["id"] for t in ch["topics"]}, problem)
            self.assertEqual(result["exercise_id"], expected)

    @patch.dict(os.environ, {"MOCK_MODE": "true"})
    def test_multiround_rotation(self) -> None:
        for ch in CHAPTER_DEFINITIONS:
            pool = {e["id"] for e in TRANSFER_EXERCISES if e["chapter"] == ch["name"]}
            seen: list[str] = []
            sequence: list[str] = []
            for n in range(len(pool) * 2 + 1):
                # 交替切换两种模式，同一题不能换个前缀或标题后重新出现。
                mode = "ai" if n % 2 else "textbook"
                response = self.client.post("/api/transfer", json={
                    "mode": mode, "problem": "测试换题", "chapter": ch["name"], "exclude_ids": seen,
                })
                self.assertEqual(response.status_code, 200)
                data = response.json()
                self.assertEqual(data["source_mode"], mode)
                eid = data["exercise_id"]
                self.assertIn(eid, pool)
                if eid in seen:
                    seen.remove(eid)
                seen.append(eid)
                sequence.append(eid)
            self.assertEqual(set(sequence[:len(pool)]), pool)
            self.assertEqual(sequence[len(pool):], sequence[:len(pool) + 1])

    @patch.dict(os.environ, {"MOCK_MODE": "true"})
    def test_legacy_history_and_single_remaining_choice(self) -> None:
        p = {"mode": "ai", "problem": "求偶数和", "chapter": "第4章 循环结构", "selected_topics": ["4.1"]}
        first = self.client.post("/api/transfer", json=p).json()
        p["exclude_ids"] = ["mock-ai-" + first["exercise_id"]]
        second = self.client.post("/api/transfer", json=p).json()
        self.assertNotEqual(first["exercise_id"], second["exercise_id"])
        p["problem"] = second["problem"]
        last = self.client.post("/api/transfer", json=p).json()
        self.assertEqual(last["exercise_id"], first["exercise_id"])
        self.assertIn("全部展示", last["model_advisory"])
        self.assertIn("只有这一道", last["model_advisory"])

    @patch.dict(os.environ, {"MOCK_MODE": "false"})
    def test_online_declared_scope_and_previous_problem(self) -> None:
        provider = main.ProviderConfig("primary", "test", "http://127.0.0.1:11434/v1", "model")
        req = dict(chapter="第7章 数组", problem="求数组最大值", mode="ai", selected_topics=["7.1", "7.2"])
        exercise = dict(title="第一次出现的最小值", problem="找出数组的最小值及其首次出现的下标。")

        def reply(**fields):
            text = json.dumps({**exercise, **fields}, ensure_ascii=False)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])

        with (
            patch.object(main, "get_configured_providers", return_value=[provider]),
            patch.object(main, "_require_provider_url"),
            patch.object(main, "AsyncOpenAI"),
            patch.object(main, "_create_chat_completion_with_json_fallback") as model,
        ):
            for invalid in ({}, {"topics": []}, {"topics": "7.1"}, {"topics": [7.1]},
                            {"topics": ["7.3"]}, {"topics": ["7.1"], "chapter": "第8章 指针"}):
                model.return_value = reply(**invalid)
                res = self.client.post("/api/transfer", json=req)
                self.assertEqual(res.status_code, 502)
                self.assertEqual(res.json()["error"], "TRANSFER_SCOPE_MISMATCH")
            model.return_value = reply(topics=["7.1"])
            first = self.client.post("/api/transfer", json=req).json()
            self.assertEqual(first["topics"], ["7.1"])
            self.assertIn("topics", model.call_args.kwargs["messages"][-1]["content"])
            model.return_value = reply(title="换了标题", problem=exercise["problem"].rstrip("。"), topics=["7.1"])
            res = self.client.post("/api/transfer", json={**req, "exclude_ids": [first["exercise_id"]]})
            self.assertEqual(res.json()["error"], "REPEATED_EXERCISE")
            local = self.client.post("/api/transfer", json={**req, "mode": "textbook"}).json()
            model.return_value = reply(title="新标题", problem=local["problem"], topics=local["topics"])
            res = self.client.post("/api/transfer", json={**req, "exclude_ids": [local["exercise_id"]]})
            self.assertEqual(res.json()["error"], "REPEATED_EXERCISE")

    @patch.dict(os.environ, {"MOCK_MODE": "false"})
    def test_online_duplicates_try_backup_then_report_exhaustion(self) -> None:
        req = dict(chapter="第4章 循环结构", problem="求偶数和", mode="ai", previous_titles=["奇数累加"])
        providers = [main.ProviderConfig(name, "test", "http://127.0.0.1:11434/v1", "model")
                     for name in ("primary", "backup")]

        def result(title: str, problem: str) -> main.TransferResponse:
            return main.TransferResponse(exercise_id="ai-test", source_mode="ai", source_label="AI",
                                         title=title, problem=problem, chapter=req["chapter"])

        repeat = result("其他标题", "求 偶数和。")
        old_title = result("奇数累加！", "统计正奇数")
        fresh = result("偶数个数", "统计区间内的偶数个数")
        with patch.object(main, "get_configured_providers", return_value=providers):
            with patch.object(main, "call_provider_for_transfer", side_effect=[repeat, old_title]):
                r = self.client.post("/api/transfer", json=req)
                self.assertEqual(r.json()["error"], "REPEATED_EXERCISE")
            with patch.object(main, "call_provider_for_transfer", side_effect=[old_title, fresh]):
                r = self.client.post("/api/transfer", json=req)
                self.assertEqual(r.headers["X-Provider-Used"], "backup")
                self.assertEqual(r.json()["title"], fresh.title)

    @patch.dict(os.environ, {"MOCK_MODE": "true"})
    def test_empty_pool_does_not_expand_topic_selection(self) -> None:
        with patch("backend.textbook_exercises.TRANSFER_EXERCISES", ()):
            for mode in ("textbook", "ai"):
                r = self.client.post("/api/transfer", json={
                    "chapter": "第10章 函数与程序结构", "selected_topics": ["10.3"], "mode": mode,
                })
                self.assertEqual(r.status_code, 404)
                self.assertEqual(r.json()["error"], "NO_MATCHING_EXERCISE")


if __name__ == "__main__":
    logging.disable(logging.INFO)
    unittest.main(verbosity=2)
