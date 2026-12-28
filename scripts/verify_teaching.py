"""教学评测的离线自检。只使用本地样本与固定响应。"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import benchmark_teaching as bench
from backend.zhipu_scaffold import check_structure, compact_prompt, expand_draft

app = bench.app


class TeachingTests(unittest.TestCase):
    def reply(self, kind="valid", status="pass", **changes):
        items = [dict(id=n, status=status if n == 1 else "pass", feedback="理由。") for n in (1, 2)]
        data = dict(items=items, check_source="ai", all_passed=status == "pass", recordable=True)
        data.update(changes)
        return bench.evaluate(bench.CASES[0], kind, httpx.Response(200, json=data, headers={
            "X-Model-Used": bench.MODEL, "X-Check-Source": "primary",
        }))["outcome"]

    def test_classifies_judgments(self):
        self.assertEqual(self.reply(), "correct")
        self.assertEqual(self.reply("valid", "retry"), "false_reject")
        self.assertEqual(self.reply("wrong"), "false_accept")
        self.assertEqual(self.reply("wrong", "retry"), "correct")
        self.assertEqual(self.reply("wrong", "retry", all_passed=False, items=[
            dict(id=1, status="pass"), dict(id=2, status="retry")]), "mislocalized")
        self.assertEqual(self.reply("wrong", "retry", incomplete=True), "incomplete")
        self.assertEqual(self.reply(recordable=False), "incomplete")
        self.assertEqual(self.reply(check_source="precheck"), "not_model")
        self.assertEqual(self.reply(check_source="ai-assisted"), "assisted_correct")
        self.assertEqual(self.reply("wrong", check_source="ai-assisted"), "assisted_false_accept")

    def test_compact_prompts_keep_chapter_and_refusal_boundaries(self):
        system = app.load_system_prompt()
        for chapter in app.CHAPTER_DEFINITIONS:
            prompt = compact_prompt(system, chapter["name"])
            self.assertIn(chapter["name"], prompt)
            self.assertIn("HOLE2", prompt)
            self.assertIn("不可信", prompt)
            self.assertNotIn("# 正反示范例库", prompt)
            self.assertLess(len(prompt), len(system))
        self.assertFalse(compact_prompt("教师自定义规则", "第3章 分支结构"))

    @staticmethod
    def draft(code):
        return dict(rejected=False, goal="计算连续各项的总量", skeleton_code=code,
                    variables=[dict(name="i", type="int", purpose="当前序号")],
                    blanks=[dict(id=1, focus="考虑边界", hint="最后一次应该处理谁？"),
                            dict(id=2, focus="更新累计结果", hint="上一次的总量还需要吗？")])

    def test_generated_expression_slot_can_be_checked(self):
        code = ('#include <stdio.h>\nint main(void){int n, i=1, total=0;\n'
                'if(scanf("%d",&n)!=1) return 1;\nwhile(HOLE1){total=HOLE2;i=i+1;}\n'
                'printf("%d",total);return 0;}')
        def response(body):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(body)))])
        provider = app.ProviderConfig("primary", "example", bench.URL, bench.MODEL)
        task = list(bench.CASES[1].requests())[-1][2]
        reference = [dict(id=1, expression="i<=n"), dict(id=2, expression="total+i")]
        with (patch.dict(os.environ, {"MOCK_MODE": "false"}),
              patch.object(app, "get_configured_providers", return_value=[provider]),
              patch.object(app, "_require_provider_url"),
              patch.object(app, "_create_chat_completion_with_json_fallback",
                           side_effect=[response(self.draft(code)), response(reference)]),
              TestClient(app.app, base_url="http://127.0.0.1") as client):
            result = client.post("/api/scaffold", json=task)
            self.assertEqual(result.status_code, 200)
            scaffold = result.json()
            self.assertNotIn("HOLE", scaffold["skeleton_code"])
            self.assertEqual(app._extract_blank_ids_from_skeleton(scaffold["skeleton_code"]), [1, 2])
            for i in (1, 2):
                self.assertIn(f"[思考空{i}]", scaffold["mermaid"])
                self.assertIn(f"[思考空{i}]", " ".join(scaffold["fallback_steps"]))
            graded = client.post("/api/check", json=dict(task, skeleton_code=scaffold["skeleton_code"],
                                 answers={"1": "i < n + 1", "2": "i + total"}))
            self.assertEqual(graded.json()["check_source"], "ai-assisted")
            self.assertTrue(graded.json()["all_passed"], graded.text)
            self.assertNotIn("total+i", graded.text)

    def test_compact_rejects_missing_or_inactive_holes(self):
        for code in ("int main(void){return 0;}", "int main(void){int x=HOLE1;return 0;}",
                     "int main(void){int x=HOLE1; // HOLE2\nreturn 0;}",
                     'int main(void){int x=HOLE1;puts("HOLE2");return 0;}',
                     "int main(void){if(0){int x=HOLE1;}int y=HOLE2;return 0;}",
                     "int main(void){int x=HOLE1, y=HOLE1;return 0;}"):
            with self.subTest(code=code), self.assertRaises((ValueError, app.ScaffoldQualityError, app.LeakageInterceptError)):
                app.parse_and_validate_response(json.dumps(expand_draft(self.draft(code))))

    def test_compact_structure_traps(self):
        for body, task in (("while(______){s+=______;}", "用while求1到n的和"),
                           ("while(______){s=______;}", "累加总和"),
                           ("while(______){s=______;i=i+1;}", "用do-while求和"),
                           ("int a,b;", "存储在一维数组中"),
                           ("int a[4];", "用while循环遍历数组")):
            with self.subTest(task=task), self.assertRaises(ValueError):
                check_structure(f"int main(void){{{body}return 0;}}", task)
        check_structure("int main(void){int a,b;return 0;}", "不要使用数组，比较两个数")

    def test_partial_branch_conditions_do_not_reveal_thresholds(self):
        draft = self.draft("int main(void){int k=1;if(k>=HOLE1) k++;else if(k>HOLE2) k--;return 0;}")
        for item in draft["blanks"]:
            item.update(focus="是否大于等于50", hint="数字是否大于等于50？")
        parsed = app.parse_and_validate_response(json.dumps(expand_draft(draft)))
        self.assertNotIn("50", parsed.model_dump_json())
        self.assertNotIn("k>", parsed.skeleton_code)
        self.assertNotEqual(parsed.blanks[0].hint, parsed.blanks[1].hint)

    def test_ordinal_sum_is_not_the_number_of_people(self):
        from backend.transfer_quality import transfer_out_of_scope
        self.assertTrue(transfer_out_of_scope(
            "用 while 从1累加到上限并输出总和。", "按人数累加",
            "输入人数 n，使用 while 从1开始累加到n，输出总人数。", {"4.1"}))
        self.assertFalse(transfer_out_of_scope(
            "用 while 从1累加到上限并输出总和。", "积木总数",
            "输入层数 n，每层的块数等于层号，使用 while 从1开始累加到n，输出总块数。", {"4.1"}))

    def test_cases_exercise_real_routes(self):
        with (patch.dict(os.environ, {"MOCK_MODE": "false"}),
              patch.object(app, "get_configured_providers", return_value=[]),
              TestClient(app.app, base_url="http://127.0.0.1") as client):
            for case in bench.CASES:
                self.assertEqual(app._extract_blank_ids_from_skeleton(case.skeleton), [1, 2])
                self.assertEqual([n for n, (a, b) in enumerate(zip(case.equivalent, case.wrong), 1)
                                  if a != b], [case.wrong_id])
                for kind, endpoint, data in case.requests():
                    with self.subTest(topic=case.topic, kind=kind):
                        # 无通道时应抵达模型分支，不能被离线题、预检、演示降级提前截走。
                        response = client.post("/api/" + endpoint, json=data)
                        self.assertEqual(response.json().get("error"), "NO_PROVIDER_CONFIGURED")

    def test_declared_scope_and_rejection(self):
        case = bench.CASES[0]
        h = {"X-Provider-Used": "primary", "X-Model-Used": bench.MODEL, "X-Transfer-Mode": "ai"}
        for topic, target in ((case.topic, "declared_scope"), ("7.1", "invalid_scope")):
            data = dict(title="新题", topics=[topic], source_mode="ai", problem="题干", shared_skill="", variation_point="")
            self.assertEqual(bench.evaluate(case, "transfer", httpx.Response(200, json=data, headers=h))["outcome"], target)
        blocked = httpx.Response(200, json={"rejected": True}, headers={"X-Provider-Used": "safety-guard"})
        self.assertEqual(bench.evaluate(case, "scaffold", blocked)["outcome"], "intercepted")

    def test_summary_includes_failed_requests(self):
        results = bench.summarize([dict(kind="wrong", outcome=k, ms=ms)
                                   for k, ms in (("correct", 101), ("error", 203), ("incomplete", 305))])
        self.assertEqual(results["wrong"], dict(requests=3, outcomes=dict(correct=1, error=1, incomplete=1),
                                               mean_ms=203, p95_ms=305))

    def test_failed_run_stops_without_printing_private_detail(self):
        marker = "temporary-test-value"
        response = httpx.Response(503, json={"error": "AUTH_FAILED", "message": marker})
        with (tempfile.TemporaryDirectory() as base, patch.object(TestClient, "post", return_value=response) as post):
            dest = Path(base, "report.json")
            self.assertEqual(bench.run(bench.CASES, 1, marker, dest), 2)
            self.assertEqual(post.call_count, 1)
            raw = dest.read_text(encoding="utf-8")
            self.assertNotIn(marker, raw)
            self.assertIn("AUTH_FAILED", raw)

    def test_teacher_feedback(self):
        for text in ("即条件应为 x >= 90。", "因此应使用 i <= n。", "正确的调用方式是 diff(x, y)。", "应该调用 diff(x, y) 来计算。",
                     "这里建议使用 INT_MIN。", "应写成 \x60s += i\x60"):
            self.assertTrue(app._check_gives_answer(text), text)
        for text in ("当 n=1 时会进入循环吗？", "输入 1 2 时应为 3。", "建议使用边界输入来检验。"):
            self.assertFalse(app._check_gives_answer(text), text)

    def test_thinking_setting_is_limited_to_official_flash(self):
        self.assertEqual(app._chat_options(bench.URL, "glm-4.7-flash")["extra_body"]["thinking"]["type"], "disabled")
        self.assertEqual(app._chat_options(bench.URL, "glm-4-flash"), {})
        self.assertEqual(app._chat_options("http://127.0.0.1:11434/v1/", "glm-4.7-flash"), {})

    def test_answer_suggestions_never_reach_mistake_book(self):
        items = [dict(id=n, status="retry", feedback="这里应使用 i <= n。") for n in (1, 2)]
        content = json.dumps(dict(items=items, summary="再想想。", all_passed=False))
        reply = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
        provider = app.ProviderConfig("primary", "example", "http://127.0.0.1:11434/v1", "test")
        with (patch.dict(os.environ, {"MOCK_MODE": "false"}),
              patch.object(app, "get_configured_providers", return_value=[provider]),
              patch.object(app, "_require_provider_url"),
              patch.object(app, "_create_chat_completion_with_json_fallback", return_value=reply),
              TestClient(app.app, base_url="http://127.0.0.1") as client):
            response = client.post("/api/check", json=next(bench.CASES[1].requests())[2])
            self.assertEqual(response.status_code, 502)
            self.assertNotIn("i <= n", response.text)


if __name__ == "__main__":
    logging.disable(logging.INFO)
    unittest.main(verbosity=2)
