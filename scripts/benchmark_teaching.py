"""用合成样本分别检验生成、逐空核查与迁移。只有显式 --live 才访问智谱。"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import logging
import math
import os
import sys
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
with patch("dotenv.load_dotenv", return_value=False):
    from backend import main as app
from backend.syllabus import CHAPTER_DEFINITIONS

URL = "https://open.bigmodel.cn/api/paas/v4/"
MODEL = "glm-4-flash"


@dataclass(frozen=True)
class Case:
    topic: str
    problem: str
    skeleton: str
    equivalent: tuple[str, str]
    wrong: tuple[str, str]
    wrong_id: int
    witness: str

    def requests(self):
        chapter = next(ch["name"] for ch in CHAPTER_DEFINITIONS
                       if any(t["id"] == self.topic for t in ch["topics"]))
        task = dict(chapter=chapter, selected_topics=[self.topic], problem=self.problem)
        # 同一骨架只改变一空。判题用固定样本，避免随机生成质量干扰批改评估。
        for kind, pair in (("valid", self.equivalent), ("wrong", self.wrong)):
            yield kind, "check", dict(task, skeleton_code=self.skeleton, answers=dict(zip(("1", "2"), pair)))
        yield "transfer", "transfer", dict(task, mode="ai")
        yield "scaffold", "scaffold", task


CASES = (
    Case("3.1", "输入一个0到100之间的整数成绩。大于等于90输出A，否则大于等于60输出B，其他输出C。",
         '#include <stdio.h>\nint main(void){int x; if(scanf("%d",&x)!=1) return 1;\n'
         'if(/* [空1: 优秀条件] */ ______) puts("A");\n'
         'else if(/* [空2: 及格条件] */ ______) puts("B"); else puts("C"); return 0;}',
         ("89 < x", "60 <= x"), ("90 < x", "60 <= x"), 1, "90 应输出 A"),
    Case("4.1", "输入范围为1到100的正整数n，用while循环从1开始累加到n，输出总和。",
         '#include <stdio.h>\nint main(void){int n,i=1,s=0; if(scanf("%d",&n)!=1) return 1;\n'
         'while(/* [空1: 循环条件] */ ______){/* [空2: 更新总和] */ ______; ++i;}\n'
         'printf("%d",s);return 0;}',
         ("i < n + 1", "s = i + s"), ("i < n + 1", "s = i"), 2, "3 应输出 6"),
    Case("5.1", "输入两个绝对值不超过100的整数，定义一个有返回值的函数，用它计算第一个数减去第二个数，输出差。",
         '#include <stdio.h>\nint diff(int a,int b){return /* [空1: 差] */ ______;}\n'
         'int main(void){int x,y; if(scanf("%d%d",&x,&y)!=2) return 1;\n'
         'printf("%d",/* [空2: 函数调用] */ ______);return 0;}',
         ("a + (-b)", "diff(x,y)"), ("a + (-b)", "diff(y,x)"), 2, "3 1 应输出 2"),
    Case("7.1", "输入4个整数存入一维数组，可能全为负数，输出其中最大值。",
         '#include <stdio.h>\nint main(void){int a[4]; for(int i=0;i<4;++i) if(scanf("%d",&a[i])!=1) return 1;\n'
         'int m=/* [空1: 初始最大值] */ ______;\n'
         'for(int i=1;i<4;++i) if(/* [空2: 更新条件] */ ______) m=a[i]; printf("%d",m);return 0;}',
         ("a[0]", "m < a[i]"), ("0", "m < a[i]"), 1, "-7 -4 -6 -9 应输出 -4"),
)


def evaluate(case: Case, kind: str, response, model: str = MODEL) -> dict:
    body = response.json()
    item = {"topic": case.topic, "kind": kind, "http": response.status_code}
    if kind == "scaffold":
        item["attempts"] = int(response.headers.get("X-Total-Attempts", "0"))
    if response.status_code != 200:
        return dict(item, outcome="error", error=body.get("error", "HTTP_ERROR"))
    if kind == "scaffold" and response.headers.get("X-Provider-Used") == "safety-guard":
        return dict(item, outcome="intercepted")
    if response.headers.get("X-Model-Used") != model:
        return dict(item, outcome="not_model")
    if kind in ("valid", "wrong"):
        source = body.get("check_source")
        if source not in ("ai", "ai-assisted") or response.headers.get("X-Check-Source") != "primary":
            return dict(item, outcome="not_model")
        item["check_source"] = source
        feedback = body["items"]
        if (body.get("incomplete") or not body.get("recordable") or
                {i["id"] for i in feedback} != {1, 2} or any(i.get("unassessed") for i in feedback)):
            return dict(item, outcome="incomplete")
        retries = [i["id"] for i in feedback if i["status"] == "retry"]
        if kind == "valid":
            outcome = "correct" if body["all_passed"] else "false_reject"
        elif body["all_passed"]:
            outcome = "false_accept"
        else:
            outcome = "correct" if retries == [case.wrong_id] else "mislocalized"
        if source == "ai-assisted":
            outcome = "assisted_" + outcome
        return dict(item, outcome=outcome, retries=retries, review=feedback)
    if response.headers.get("X-Provider-Used") != "primary":
        return dict(item, outcome="not_model")
    if kind == "transfer":
        scoped = (response.headers.get("X-Transfer-Mode") == "ai" and body["source_mode"] == "ai"
                  and body["topics"] == [case.topic] and body["problem"] != case.problem)
        return dict(item, outcome="declared_scope" if scoped else "invalid_scope",
                    review={field: body[field] for field in ("title", "problem", "topics", "shared_skill", "variation_point")})
    if body["rejected"]:
        return dict(item, outcome="rejected")
    return dict(item, outcome="contract",
                review={field: body[field] for field in ("skeleton_code", "blanks", "mermaid", "fallback_steps")})


def summarize(rows: list[dict]) -> dict:
    totals = {}
    for kind in ("valid", "wrong", "transfer", "scaffold"):
        group = [r for r in rows if r["kind"] == kind]
        if not group:
            continue
        times = sorted(r["ms"] for r in group)
        totals[kind] = dict(requests=len(group), outcomes=dict(Counter(r["outcome"] for r in group)),
                            mean_ms=round(sum(times) / len(times)), p95_ms=times[math.ceil(len(times) * .95) - 1])
    return totals


def run(cases, runs: int, key: str, out: Path, model: str = MODEL) -> int:
    provider = app.ProviderConfig("primary", key, URL, model)
    rows = []
    planned = len(cases) * runs * 4
    report = dict(version=app.APP_VERSION, utc=datetime.now(timezone.utc).isoformat(), model=model,
                  backend_sha256=hashlib.sha256(Path(app.__file__).read_bytes()).hexdigest(),
                  modules={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in sorted((ROOT / "backend").glob("*.py"))},
                  planned=planned, samples=[dict(topic=c.topic, problem=c.problem, witness=c.witness,
                  wrong_id=c.wrong_id) for c in cases], rows=rows,
                  prompts={name: hashlib.sha256((ROOT / "skills" / name).read_bytes()).hexdigest()
                           for name in set(app.SKILL_FILES + app.CHECK_TRANSFER_SKILL_FILES)})
    out.parent.mkdir(exist_ok=True, parents=True)
    failed = False
    # 仅在进程内替换通道。客户端、质量校验、重试及三条业务路由均走实际实现。
    with (patch.object(app, "get_configured_providers", return_value=[provider]),
          patch.dict(os.environ, {"MOCK_MODE": "false", "LLM_TIMEOUT_SECONDS": "60"}),
          TestClient(app.app, base_url="http://127.0.0.1", raise_server_exceptions=False) as client):
        for n in range(1, runs + 1):
            for case in cases:
                for kind, endpoint, data in case.requests():
                    start = time.monotonic()
                    response = client.post("/api/" + endpoint, json=data)
                    elapsed = round((time.monotonic() - start) * 1000)
                    try:
                        row = evaluate(case, kind, response, model)
                    except (ValueError, KeyError, TypeError):
                        row = dict(topic=case.topic, kind=kind, http=response.status_code, outcome="invalid_response")
                    row.update(ms=elapsed, run=n)
                    rows.append(row)
                    report["summary"] = summarize(rows)
                    # 固定合成样本，仅保留复核所需字段，绝不记录请求头、通道配置或原始错误信息。
                    raw = json.dumps(report, ensure_ascii=False, indent=2)
                    out.write_text(raw.replace(key, "[REDACTED]") + "\n", encoding="utf-8")
                    print(f'{len(rows)}/{planned} {case.topic} {kind} {row["outcome"]} {elapsed} ms', flush=True)
                    failed |= row["outcome"] not in {"correct", "assisted_correct", "contract", "declared_scope"}
                    if row.get("error") in {"AUTH_FAILED", "ALL_PROVIDERS_FAILED", "RATE_LIMITED"}:
                        print("通道暂不可用，停止后续请求。")
                        return 2
                    if len(rows) < planned:
                        time.sleep(.6)
    return int(failed)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="使用智谱官方服务，交互输入临时密钥")
    parser.add_argument("--model", choices=(MODEL, "glm-4.7-flash"), default=MODEL)
    parser.add_argument("--runs", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--topic", choices=[c.topic for c in CASES])
    args = parser.parse_args()
    cases = [c for c in CASES if not args.topic or c.topic == args.topic]
    print(f"计划 {4*args.runs*len(cases)} 次应用请求，生成可能自动重试。仅发送内置样本与教学规则。")
    if not args.live:
        print("未指定 --live，不访问模型。")
        return 0
    if not sys.stdin.isatty():
        parser.error("请在交互终端中运行，密钥不接受命令行参数或管道。")
    logging.disable(logging.CRITICAL)
    key = getpass.getpass("BigModel API key: ").strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        parser.error("请输入有效密钥。")
    out = ROOT / "reports" / f"teaching_{datetime.now():%Y%m%d_%H%M%S_%f}.json"
    print(f"本地复核报告 {out}", flush=True)
    return run(cases, args.runs, key, out, args.model)


if __name__ == "__main__":
    sys.exit(main())
