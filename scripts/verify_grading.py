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
    from backend.check_quality import compare_items, reference_prompt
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

    def test_contexts_reused_only_for_same_skeleton(self) -> None:
        first = "if (__SCAFFOLD_BLANK_1__) {}"
        second = "for (; __SCAFFOLD_BLANK_1__; ) {}"
        cache = app._precompute_control_contexts(first)
        self.assertIs(cache, app._precompute_control_contexts(first))
        with self.assertRaises(TypeError):
            cache[1] = (False, False, False)
        self.assertEqual(app._find_blank_control_context(first, 1), (True, False, False))
        self.assertEqual(app._find_blank_control_context(second, 1), (False, True, True))
        self.assertEqual(app._precompute_control_contexts.cache_info().currsize, 1)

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

    def test_only_uncovered_transfer_requests_are_demo_only(self) -> None:
        local = {case["exercise_id"] for case in self.client.get("/api/offline-exercises").json()}
        for ex in TRANSFER_EXERCISES:
            with self.subTest(exercise=ex["id"]):
                task = dict(chapter=ex["chapter"], problem=ex["problem"])
                response = self.client.post("/api/scaffold", json=task)
                self.assertEqual(response.status_code, 200)
                if ex["id"] in local:
                    self.assertNotIn("X-Demo-Only", response.headers)
                    self.assertEqual(response.headers.get("X-Provider-Used"), "practice")
                    self.assertNotEqual(response.json()["skeleton_code"].strip(), app._EVEN_SUM_SKELETON)
                    continue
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
            patch.object(app, "_create_chat_completion_with_json_fallback", return_value=reply) as model,
        ):
            result = self.check(TEMPERATURE, {"1": "c * 9 / 5 + 32", "2": "0"})
        messages = model.call_args.kwargs["messages"]
        self.assertNotIn("独立比对规则", messages[0]["content"])
        self.assertIn("student_answers", messages[1]["content"])
        return result

    def test_partial_model_response(self) -> None:
        for second in (
            None, {"status": "pass", "feedback": "  "}, {"status": "retry"},
            {"status": "unknown", "feedback": "逻辑正确。"},
            {"status": "pass", "feedback": "无法核查此项。", "unassessed": True},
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

    def test_assisted_integer_boundaries(self) -> None:
        for answer, reference, requirement, status in (
            ("23 < age", "age >= 24", "年龄至少24岁", "pass"),
            ("age > 24", "24 <= age", "年龄不低于24岁", "retry"),
            ("age < 8", "7 >= age", "年龄不超过7岁", "pass"),
            ("7 > age", "age <= 7", "年龄不高于7岁", "retry"),
            ("age != 7", "age <= 7", "年龄不高于7岁", "warn"),
            ("age > 7", "age >= 7", "年龄不高于7岁", "warn"),
            ("age++ < 8", "age <= 7", "年龄不高于7岁", "warn"),
        ):
            with self.subTest(expression=answer):
                data = compare_items({1: reference}, {1: answer}, requirement, "int age;")[0]
                self.assertEqual(data["status"], status)
                if status == "retry":
                    self.assertTrue(data["counterexample"])
                if status == "warn":
                    self.assertTrue(data["unassessed"])
        for code in ("double age;", "unsigned int age;", "int age; int age;"):
            result = compare_items({1: "age >= 24"}, {1: "23 < age"}, "年龄至少24岁", code)[0]
            self.assertTrue(result["unassessed"])

    def test_assisted_nontrivial_equivalence_and_unknowns(self) -> None:
        loop = "int pos=1, stop, acc=0; while(__SCAFFOLD_BLANK_1__) { __SCAFFOLD_BLANK_2__; ++pos; }"
        task = "输入正整数 stop（1至30），累加各项。"
        refs = {1: "pos <= stop", 2: "acc += pos"}
        submitted = {1: "pos < stop + 1", 2: "acc = pos + acc"}
        good = compare_items(refs, submitted, task, loop)
        self.assertEqual([x["status"] for x in good], ["pass", "pass"])
        wrong = compare_items(refs, {**submitted, 2: "acc = pos"}, task, loop)
        self.assertEqual([x["status"] for x in wrong], ["pass", "retry"])
        rhs = loop.replace("__SCAFFOLD_BLANK_2__", "acc = __SCAFFOLD_BLANK_2__")
        for ref in ("acc + pos", "pos + acc"):
            self.assertEqual(compare_items({2: ref}, {2: "pos"}, task, rhs)[0]["status"], "retry")
            self.assertTrue(compare_items({2: ref}, {2: "pos"}, task, loop)[0]["unassessed"])
            self.assertTrue(compare_items({2: ref}, {2: "pos"}, task, rhs.replace("acc =", "other ="))[0]["unassessed"])
        self.assertTrue(compare_items(refs, submitted, "不限制最大输入", loop)[0]["unassessed"])
        array = {1: "values[0]", 2: "values[pos] > highest"}
        task = "输入一组温度，可能全为负数，输出最高温度。"
        source = "int values[6], highest; int pos;"
        good = compare_items(array, {1: "values [ 0 ]", 2: "highest < values[pos]"}, task, source)
        self.assertEqual([x["status"] for x in good], ["pass", "pass"])
        self.assertEqual(compare_items(array, {1: "0"}, task, source)[0]["status"], "retry")
        self.assertTrue(compare_items(array, {1: "0"}, "所有值非负，求最大值。", source)[0]["unassessed"])
        self.assertTrue(compare_items(array, {1: "0"}, "保证不会全为负数，求最高分。", source)[0]["unassessed"])
        refs = {1: "mass-loss", 2: "remain(x,y)"}
        submitted = {1: "mass + (-loss)", 2: "remain(y,x)"}
        source = "int remain(int mass,int loss){return __SCAFFOLD_BLANK_1__;} int x,y;"
        task = "整数绝对值不超过500，计算差值。"
        answer = compare_items(refs, submitted, task, source)
        self.assertEqual([x["status"] for x in answer], ["pass", "retry"])
        self.assertTrue(compare_items(refs, submitted, "任意整数相减", source)[0]["unassessed"])
        # 交换参数对可交换的函数不一定有影响，未知情况不据此判错。
        self.assertTrue(compare_items(refs, submitted, task, source.replace("remain", "other"))[1]["unassessed"])
        self.assertTrue(compare_items(refs, submitted, "计算二者的绝对差。", source)[1]["unassessed"])
        for unsupported in ("x + + y", "n > = 15", "45 < < a", "x = y; do_more()", "v[0] + 3.5"):
            self.assertTrue(compare_items({1: "x"}, {1: unsupported}, task, source)[0]["unassessed"])

    def test_assisted_pure_expressions(self) -> None:
        for ref, ans in (
            ("total+i", "i + total"), ("quantity * price", "quantity*price"),
            ("(double)meters / seconds", "( double ) meters/seconds"),
            ("1.8*c+32", "1.8 * c + 32"), ("4.3e-2*rate", "4.3e-2 * rate"),
            ("ch == 'Y'", "ch=='Y'"), ('" %c"', ' " %c" '), ("n % 3 == 1", "n%3==1"),
            ("values[r][c+1]", "values [ r ] [c + 1]"), ("*p", "* p"), ("&total", "& total"),
            ("books[i].price < books[j].price", "books [i].price<books[j].price"),
            ("p->value", "p -> value"), ("(k-1)*sizeof n", "(k - 1) * sizeof n"),
            ("(k-1) * sizeof(int)", "(k - 1)*sizeof ( int )"),
        ):
            with self.subTest(reference=ref):
                row = compare_items({1: ref}, {1: ans}, "", "int total, i;")[0]
                self.assertEqual(row["status"], "pass")
        for ref, ans in (
            ("total+i", "total += i"), ("quantity*price", "price*quantity"),
            ("v[1]", "v [ 2 ]"), ("sizeof n", "sizeofn"), ("1.23", "1 .23"),
            ("x&&y", "x & &y"), ("p->x", "p - > x"), ('" %c"', '"%c"'),
            ("x >= y", "x > = y"), ("x+++y", "x + + +y"), ("a!=b", "a ! =b"),
            ("v[", "v["), ("a /*note*/ + b", "a /*note*/ + b"), ("x++", "x++"),
            ("a + f()", "a + f()"), ("x; foo()", "x; foo()"), ("...", "..."),
        ):
            with self.subTest(reference=ref, answer=ans):
                row = compare_items({1: ref}, {1: ans}, "", "int total, i;")[0]
                self.assertTrue(row["unassessed"])
        for code in ("double total, i;", "int total; unsigned int i;", "int total, i; int i;"):
            self.assertTrue(compare_items({1: "total + i"}, {1: "i + total"}, "", code)[0]["unassessed"])

    def test_assisted_respects_operators_around_blanks(self) -> None:
        for fragment, ref, ans, passed in (
            ("2 * @", "(a-b)", "a-b", False),
            ("2 * @", "(a-b)", "(a - b)", True),
            ("2 * (@)", "(a-b)", "a-b", True),
            ("2 * @", "a+b", "b+a", False),
            ("@ * 2", "a+b", "b+a", False),
            ("1 == @", "(a+b)", "b+a", False),
            ("@", "(a+b)", "b+a", True),
        ):
            with self.subTest(context=fragment, answer=ans):
                skeleton = "int main(void){int a,b; int c=" + fragment.replace("@", "/* [空1: 算式] */ ______") + ";}"
                ok, _, rows = app._compare_check_candidates([dict(id=1, expression=ref)], [1], {1: ans}, "", skeleton)
                self.assertEqual(ok, passed)
                self.assertEqual(rows[0].unassessed, not passed)

    def test_assisted_arrays_only_and_strict_json(self) -> None:
        raw = '[{"id":1,"expression":"age >= 24"}]'
        for content in (raw, '{"items":' + raw + '}', '\x60\x60\x60json\n' + raw + '\n\x60\x60\x60'):
            self.assertEqual(app._check_candidate_items(content), json.loads(raw))
        with self.assertRaises(ValueError):
            app._extract_json_payload(raw)
        for invalid in (raw + "!", raw + ',"field":1', '[{"x":NaN}]', '[{"id":1,"id":2}]',
                        '[{"private":1,"private":2}]', '{"items":1}', '[{"x":Infinity}]',
                        "[" * (app.MAX_JSON_NESTING_DEPTH + 1) + "]" * (app.MAX_JSON_NESTING_DEPTH + 1)):
            with self.subTest(content=invalid), self.assertRaises(ValueError) as caught:
                app._check_candidate_items(invalid)
            self.assertNotIn("private", str(caught.exception))

    def test_zhipu_separates_student_and_model_inputs(self) -> None:
        full = app.load_check_transfer_prompt()
        for chapter in app.VALID_CHAPTERS:
            focused = reference_prompt(full, chapter)
            self.assertNotIn("## 任务 B", focused)
            self.assertIn("不可信数据", focused)
            self.assertIn("禁止 C++", focused)
            self.assertIn("## " + chapter, focused)
            self.assertEqual(focused.count("## 第"), 1)
        provider = app.ProviderConfig("primary", "test", "https://open.bigmodel.cn/api/paas/v4/", "glm-4-flash")
        for url, model_name in ((provider.base_url, "glm-4.7-flash"), ("http://127.0.0.1:11434/v1", provider.model)):
            self.assertFalse(app._assisted_check(app.ProviderConfig("primary", "test", url, model_name)))
        exercise = dict(chapter="第3章 分支结构", problem="输入年龄，至少24岁时输出1，否则输出0。",
                        skeleton_code='int main(void){int age; scanf("%d", &age); if (/* [空1: 条件] */ ______) return 1; return 0;}')
        reference = "age >= 24"
        for payload, expected in (
            ({"items": [{"id": 1, "expression": reference, "feedback": "不要输出此字段"}],
              "summary": "不要输出此字段"}, "pass"),
            ([{"id": 1, "expression": reference}], "pass"), ([], "warn"),
            ([{"id": 1, "expression": "UNRECOGNIZED(age)"}], "warn"),
        ):
            content = json.dumps(payload)
            reply = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
            with (
                patch.dict(os.environ, {"MOCK_MODE": "false"}),
                patch.object(app, "get_configured_providers", return_value=[provider]),
                patch.object(app, "_run_compiler_check_async", return_value=(True, "gcc", ["private diagnostics"], False)),
                patch.object(app, "_require_provider_url"),
                patch.object(app, "AsyncOpenAI"),
                patch.object(app, "_create_chat_completion_with_json_fallback", return_value=reply) as model,
            ):
                result = self.check(exercise, {"1": "23 < age"})
            model.assert_awaited_once()
            messages = str(model.call_args.kwargs["messages"])
            self.assertIn("student_skeleton", messages)
            self.assertNotIn("23 < age", messages)
            self.assertNotIn("private diagnostics", messages)
            self.assertNotIn(reference, str(result))
            self.assertNotIn("不要输出此字段", str(result))
            self.assertNotIn("UNRECOGNIZED", str(result))
            self.assertEqual(result["check_source"], "ai-assisted")
            self.assertIn("参考写法也可能有误", result["model_advisory"])
            self.assertEqual(result["items"][0]["status"], expected)
            if expected == "warn":
                self.assert_ungraded(result)
            else:
                self.assertTrue(result["all_passed"])

    def test_quoted_replacements_are_not_student_feedback(self) -> None:
        for text in ("正确的条件应该是 'count >= 4'。", "建议初始化为 INT_MIN。",
                     "请填写“best[0]”。", "应设置为 ‘n + 1’。", "正确答案是 （total += price）。"):
            self.assertTrue(app._check_gives_answer(text), text)
        for text in ("输入 3 2 应得到 1。", "当 i=3 时，最后一轮能进入吗？", "想想可以把哪个元素当作初值。"):
            self.assertFalse(app._check_gives_answer(text), text)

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
