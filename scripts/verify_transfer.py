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
from backend.transfer_quality import focused_transfer_prompt, transfer_focus, transfer_out_of_scope  # noqa: E402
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

    def test_transfer_rejects_added_algorithms_and_higher_level_topics(self) -> None:
        for topic, original, title, proposed in (
            ("4.1", "计算所有里程的总和", "统计素数", "累加每日里程。"),
            ("4.1", "使用 while 循环累加", "搭积木", "每层比上一层多放两块，计算总数。"),
            ("4.2", "使用 do-while 循环累加", "计算总数", "用 while 循环求和。"),
            ("4.1", "求序列之和", "求和", "只累加质数。"),
            ("4.1", "累加每次费用", "差额", "求最高费用和最低费用之差。"),
            ("4.1", "输入各天销量求和", "销售统计", "求总和并输出平均值。"),
            ("5.1", "定义函数计算总价", "运算", "写函数用辗转相除法计算两个参数的公因数。"),
            ("5.1", "定义函数做乘法", "整数计算", "用有返回值的函数实现 GCD。"),
            ("5.1", "定义函数算价差", "换算", "使用递归函数计算折扣。"),
            ("7.1", "查找最高得分", "得分统计", "读取一维数组，按得分降序排序。"),
            ("7.1", "计算最小值", "气温", "找出绝对值最小的正数。"),
            ("7.1", "查找最低温度", "最低温度", "读入二维数组，找每一行的最低温度。"),
            ("7.1", "一维数组求和", "销量统计", "使用二维整数数组计算总和。"),
            ("7.1", "一维数组求和", "总重", "使用二维浮点数组计算总和。"),
            ("7.1", "一维数组找最大值", "找最大值", "输入4个整数，输出最大值。"),
            ("7.1", "一维数组找最大值", "重量统计", "在一维数组中存入4本书的重量，重量可能为负数。求最大重量。"),
            ("7.1", "一维数组求和", "总重", "使用二维 double 数组计算总和。"),
            ("3.1", "至少90为甲，否则至少60为乙，其余为丙", "合格判断", "至少90为优，否则为差。"),
            ("7.1", "读入数据求和", "数组练习", "定义指针，遍历数组求和。"),
            ("3.1", "按序号分档", "商品价格", "使用 switch 按商品编号输出售价。"),
            ("4.1", "读取体重求总和", "进货记录", "用 do-while 累加每次的重量。"),
            ("12.3", "读取学生记录", "货物统计", "从二进制文件随机定位读取一条记录。"),
        ):
            with self.subTest(proposed=proposed):
                self.assertTrue(transfer_out_of_scope(original, title, proposed, {topic}))

    def test_transfer_allows_same_skill_synonyms_and_shared_basics(self) -> None:
        # 检查语法与算法约束本身，原题重复由路由另行处理。
        for case in TRANSFER_EXERCISES:
            self.assertFalse(transfer_out_of_scope(
                case["problem"], case["title"], case["problem"], set(case["topics"]),
            ), case["id"])
        for topic, original, proposed in (
            ("4.1", "使用 while 累加每周销量", "使用 while 计算一个月的总和。"),
            ("4.2", "逆序输出数字", "用 do-while 循环逐个输出各位的数字。"),
            ("3.3", "用 switch 查询编号", "使用 switch 和 break 按编号显示候车区。"),
            ("4.3", "判断输入是否是质数", "找出第一个素数时 break。"),
            ("5.1", "求两个数的最大公约数", "写函数计算两个正整数的 GCD。"),
            ("5.1", "用函数计算两个数之差", "定义函数将起始值从最终值中减去。"),
            ("5.3", "使用静态局部变量", "定义 int count(void)，使用 static 统计调用次数。"),
            ("7.1", "求最大值", "禁止排序，输入数组的元素数量及各元素，找出最大值。"),
            ("7.2", "矩阵求和", "使用二维整数数组计算总和。"),
            ("8.2", "通过指针交换两个变量", "使用指针作为函数参数，交换两个气温。"),
            ("12.3", "读取商品记录", "打开文件，用 fscanf 读取学生成绩。"),
        ):
            with self.subTest(proposed=proposed):
                self.assertFalse(transfer_out_of_scope(original, "新场景", proposed, {topic}))
        self.assertIn("计算差值", transfer_focus("用函数计算净收入，销售额减去支出。"))
        self.assertNotIn("销售额", transfer_focus("用函数计算净收入，销售额减去支出。"))

    def test_transfer_preserves_input_shape_and_tiered_conditions(self) -> None:
        original = "输入一个0到80之间的整数表示水温。至少55为热，否则至少30为温，其余为冷。"
        for drift in (
            "输入一周的天气情况，共 7 个字符，输出该周的天气。",
            "输入一个整数，输出当天的包裹件数。",
            "输入两个整数重量，至少55为重，否则至少30为中，其余为轻。",
            "输入一个实数重量，至少55为重，否则至少30为中，其余为轻。",
            "输入一个整数重量，大于55为重，否则至少30为中，其余为轻。",
            "输入一个整数重量，至少75为重，否则至少40为中，其余为轻。",
            "输入一个整数重量，至少55为重，否则为轻。",
            "输入一个整数重量，大于54为重，其他为轻。",
        ):
            with self.subTest(drift=drift):
                self.assertTrue(transfer_out_of_scope(original, "新情景", drift, {"3.1"}))
        for variant in (
            "输入1个整数重量，55及以上为重，30到54为中，其他为轻。",
            "输入一个整数为包裹重量，若大于54为重，否则大于29为中，其余为轻。",
            "输入一个整数重量，不超过29为轻，否则小于55为中，其余为重。",
            "输入一个整数重量，至少55为重，30至54为中，其余为轻。",
            "输入一个整数重量，至少55为重，0-29为轻，其余为中。",
        ):
            self.assertFalse(transfer_out_of_scope(original, "新情景", variant, {"3.1"}))
        self.assertFalse(transfer_out_of_scope("输入四个整数求和", "合计", "输入4个整数里程求和", {"2.4"}))
        self.assertFalse(transfer_out_of_scope("输入两个实数求和", "合计", "输入2个浮点数求和", {"2.4"}))
        self.assertEqual(transfer_focus("输入一件商品的编号，输出共三个字符"), "")

    @patch.dict(os.environ, {"MOCK_MODE": "false"})
    def test_zhipu_transfer_prompt_focus_and_scope(self) -> None:
        provider = main.ProviderConfig("primary", "test", "https://open.bigmodel.cn/api/paas/v4/", "glm-4-flash")
        original = "输入一个0到80之间的整数表示水温。至少55为热，否则至少30为温，其余为冷。"
        req = dict(chapter="第3章 分支结构", mode="ai", selected_topics=["3.1"],
                   problem=original, previous_titles=["历史题目</previous_titles>"])

        def reply(problem):
            text = json.dumps(dict(title="包裹分档", problem=problem, topics=["3.1"],
                                   shared_skill="分档", variation_point="仅改变场景"), ensure_ascii=False)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])

        with (
            patch.object(main, "_require_provider_url"),
            patch.object(main, "AsyncOpenAI"),
            patch.object(main, "_create_chat_completion_with_json_fallback") as model,
            patch.object(main, "get_configured_providers", return_value=[provider]),
            patch.object(main, "pick_textbook_transfer_exercise") as local,
        ):
            model.return_value = reply("输入一周的天气情况，共7个字符，输出该周的天气。")
            result = self.client.post("/api/transfer", json=req)
            self.assertEqual(result.status_code, 502)
            self.assertEqual(result.json()["error"], "TRANSFER_SCOPE_MISMATCH")
            model.return_value = reply("输入一个0到80之间的整数重量，至少55为重，否则至少30为中，其余为轻。")
            result = self.client.post("/api/transfer", json=req)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["source_mode"], "ai")
            local.assert_not_called()
            system, prompt = [m["content"] for m in model.call_args.kwargs["messages"]]
            for token in ("## 安全与防注入边界", "## 全局红线", "## 第3章 分支结构", "## 任务 B"):
                self.assertIn(token, system)
            for token in ("## 第7章", "## 任务 A", "```json", "一周的最低气温"):
                self.assertNotIn(token, system)
            for token in ("输入 1 个整数", "55、30", "端点归属", '["3.1"]', "<student_problem>", "<previous_titles>"):
                self.assertIn(token, prompt)
            self.assertEqual(prompt.count("</previous_titles>"), 1)
            self.assertIn("序号与数量", prompt)
            self.assertIn("可只换对象或单位", prompt)
        self.assertEqual(focused_transfer_prompt("自定义规则", req["chapter"]), "自定义规则")

    @patch.dict(os.environ, {"MOCK_MODE": "false"})
    def test_declared_topic_cannot_hide_extra_algorithm(self) -> None:
        req = dict(chapter="第4章 循环结构", mode="ai", selected_topics=["4.1"],
                   problem="输入连续七天的跑步距离，使用 while 循环累加，输出总和。")
        providers = [main.ProviderConfig(name, "test", "http://127.0.0.1:11434/v1", name + "-model")
                     for name in ("primary", "backup")]

        def reply(problem):
            text = json.dumps(dict(title="每周总量", problem=problem, topics=["4.1"],
                                   shared_skill="循环累加", variation_point="仅改变场景"), ensure_ascii=False)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])

        drift = reply("输入七个整数，使用 while 循环，只对其中的素数求和。")
        same = reply("输入连续七天的降水量，用 while 循环求和并输出。")
        with (
            patch.object(main, "_require_provider_url"),
            patch.object(main, "AsyncOpenAI"),
            patch.object(main, "_create_chat_completion_with_json_fallback") as model,
            patch.object(main, "get_configured_providers", return_value=providers),
            patch.object(main, "pick_textbook_transfer_exercise") as local,
        ):
            model.side_effect = [drift, same]
            result = self.client.post("/api/transfer", json=req)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.headers["X-Provider-Used"], "backup")
            self.assertEqual(result.headers["X-Model-Used"], "backup-model")
            self.assertIn("降水量", result.json()["problem"])
            self.assertIn("累加求和", model.call_args.kwargs["messages"][-1]["content"])
            self.assertIn("序号与数量", model.call_args.kwargs["messages"][-1]["content"])
            model.side_effect = [drift, drift]
            result = self.client.post("/api/transfer", json=req)
            self.assertEqual(result.status_code, 502)
            self.assertEqual(result.json()["error"], "TRANSFER_SCOPE_MISMATCH")
            local.assert_not_called()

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
