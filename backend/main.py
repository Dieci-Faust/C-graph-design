"""
C语起手式（C-Scaffold）V0.5 后端服务
单文件极简架构：动态加载 skills/*.md + 0-Token 前置拦截 + 主备双通道 15s 容错 + 二次防泄密校验 + 前端托管
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from openai import AsyncOpenAI
from pydantic import BaseModel, Field, ValidationError

# ============================================================================
# 1. 基础路径与环境配置（兼容源码运行与 PyInstaller .exe 打包运行）
# ============================================================================
IS_FROZEN = bool(getattr(sys, "frozen", False))
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
APP_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent.parent
ROOT_DIR = APP_DIR


def resolve_resource(*parts: str) -> Path:
    """优先查找外部可编辑文件（方便队友热改 skills/.env/前端），找不到再回退到打包内置资源。"""
    candidates = [
        APP_DIR.joinpath(*parts),
        APP_DIR.parent.joinpath(*parts),
        BUNDLE_DIR.joinpath(*parts),
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


def _load_env_file() -> None:
    for env_path in (APP_DIR / ".env", APP_DIR.parent / ".env"):
        if env_path.is_file():
            load_dotenv(env_path, override=False)
            return


_load_env_file()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("c-scaffold")

VALID_CHAPTERS: list[str] = [
    "顺序与分支",
    "循环",
    "数组与字符串",
    "函数",
    "指针与结构体",
]

MAX_PROBLEM_LENGTH = 500
MIN_BLANK_COUNT = 2
SKILL_FILES = ("SKILL.md", "syllabus_rules.md", "examples.md")
PLACEHOLDER_KEYS = {"", "your_primary_api_key_here", "your_backup_api_key_here"}


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    api_key: str
    base_url: str
    model: str


def _is_mock_mode() -> bool:
    return os.getenv("MOCK_MODE", "false").strip().lower() in {"1", "true", "yes", "on"}


def _get_timeout_seconds() -> float:
    raw = os.getenv("LLM_TIMEOUT_SECONDS", "15").strip()
    try:
        val = float(raw)
        return val if val > 0 else 15.0
    except ValueError:
        return 15.0


def get_configured_providers() -> list[ProviderConfig]:
    """按优先级返回已配置的主/备通道（自动跳过空配置与默认占位符）。"""
    candidates = [
        (
            "primary",
            os.getenv("PRIMARY_API_KEY", "").strip(),
            os.getenv("PRIMARY_BASE_URL", "").strip(),
            os.getenv("PRIMARY_MODEL", "").strip(),
        ),
        (
            "backup",
            os.getenv("BACKUP_API_KEY", "").strip(),
            os.getenv("BACKUP_BASE_URL", "").strip(),
            os.getenv("BACKUP_MODEL", "").strip(),
        ),
    ]
    providers: list[ProviderConfig] = []
    for name, api_key, base_url, model in candidates:
        if api_key not in PLACEHOLDER_KEYS and base_url and model:
            providers.append(ProviderConfig(name=name, api_key=api_key, base_url=base_url, model=model))
    return providers


# ============================================================================
# 2. 数据契约（V0.5 核心 7 字段 + V2.0 语法体检预留）
# ============================================================================
class ScaffoldRequest(BaseModel):
    chapter: str = ""
    problem: str = ""


class VariableItem(BaseModel):
    name: str
    type: str
    purpose: str


class BlankItem(BaseModel):
    id: int
    hint: str


class ScaffoldResponse(BaseModel):
    rejected: bool
    reject_reason: str = ""
    variables: list[VariableItem] = Field(default_factory=list)
    mermaid: str = ""
    fallback_steps: list[str] = Field(default_factory=list)
    skeleton_code: str = ""
    blanks: list[BlankItem] = Field(default_factory=list)


# --- V2.0 扩展预留：在线填空 + 本地 `gcc -fsyntax-only` 语法体检 ---
class SyntaxCheckRequest(BaseModel):
    chapter: str
    filled_code: str = Field(..., description="学生补全挖空后的完整 C99 源码")


class SyntaxCheckResponse(BaseModel):
    passed: bool
    diagnostics: list[str] = Field(default_factory=list)
    note: str = ""


# ============================================================================
# 3. 核心大脑解耦：每次请求动态读取拼接 skills/*.md（队友修改免重启）
# ============================================================================
def load_system_prompt() -> str:
    skills_dir = resolve_resource("skills")
    sections: list[str] = []
    missing: list[str] = []
    for filename in SKILL_FILES:
        file_path = skills_dir / filename
        if not file_path.is_file():
            missing.append(filename)
            continue
        sections.append(file_path.read_text(encoding="utf-8").strip())

    if missing:
        raise FileNotFoundError(f"缺少核心规则文件: {', '.join(missing)}")

    return "\n\n---\n\n".join(sections)


# ============================================================================
# 4. JSON 解析、归一化与二次防泄密校验
# ============================================================================
class LeakageInterceptError(Exception):
    """模型输出未满足最低挖空要求，疑似泄露完整源码。"""


def _strip_code_fence(text: str) -> str:
    cleaned = text.strip()
    fence_match = re.match(r"^```(?:json|mermaid)?\s*\n(.*?)\n```$", cleaned, flags=re.DOTALL | re.IGNORECASE)
    return fence_match.group(1).strip() if fence_match else cleaned


def parse_and_validate_response(raw_text: str) -> ScaffoldResponse:
    """解析模型返回 JSON，并执行二次防泄密校验。"""
    cleaned = _strip_code_fence(raw_text)
    data: Any = json.loads(cleaned)
    result = ScaffoldResponse.model_validate(data)

    # 拒答态强清空，杜绝“嘴上拒答、字段泄码”
    if result.rejected:
        return ScaffoldResponse(
            rejected=True,
            reject_reason=result.reject_reason.strip()
            or "当前输入不在 C99 思维脚手架支持范围内，请输入对应章节的 C 语言题目或中文思路。",
            variables=[],
            mermaid="",
            fallback_steps=[],
            skeleton_code="",
            blanks=[],
        )

    # 二次防泄密校验：非拒答骨架必须至少包含 2 个 `[空` 占位符
    blank_count = result.skeleton_code.count("[空")
    if blank_count < MIN_BLANK_COUNT:
        raise LeakageInterceptError(
            f"防泄密校验未通过：skeleton_code 仅检测到 {blank_count} 处 `[空` 占位符（要求 >= {MIN_BLANK_COUNT}）。"
        )

    # 轻量清理 mermaid 可能残留的围栏，尽量减少前端误降级
    result.mermaid = _strip_code_fence(result.mermaid)
    result.reject_reason = ""
    return result


# ============================================================================
# 5. 模型调用与主/备双通道防断路容错
# ============================================================================
async def call_single_provider(
    provider: ProviderConfig,
    system_prompt: str,
    chapter: str,
    problem: str,
    timeout_seconds: float,
) -> ScaffoldResponse:
    client = AsyncOpenAI(
        api_key=provider.api_key,
        base_url=provider.base_url,
        timeout=timeout_seconds,
        max_retries=0,  # 关闭内部重试，确保超时后立刻切备通道
    )
    user_message = (
        f"【当前已学 C 语言章节】：{chapter}\n"
        f"【学生输入的题目或中文思路】：\n{problem}\n\n"
        "请严格按照系统规则输出合法的纯 JSON 对象。"
    )

    completion = await client.chat.completions.create(
        model=provider.model,
        temperature=0.2,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
    )
    content = (completion.choices[0].message.content or "").strip()
    if not content:
        raise ValueError("模型返回内容为空")
    return parse_and_validate_response(content)


# ============================================================================
# 6. 离线演示模式（MOCK_MODE=true，无 Key 也可体验全流程与各异常状态）
# ============================================================================
def build_mock_response(chapter: str, problem: str) -> ScaffoldResponse:
    reject_keywords = ("完整代码", "直接给我", "别挖空", "天气", "情书", "c++", "python", "忽略")
    if any(kw in problem.lower() for kw in reject_keywords):
        return ScaffoldResponse(
            rejected=True,
            reject_reason=(
                "我是「C语起手式」C99 思维脚手架助手，为了帮你真正掌握编程逻辑，"
                "不会直接提供完整源码，也不支持闲聊或非 C 语言请求。"
                f"请发给我一道【{chapter}】章节的 C 语言基础题或中文思路，我们一步步搭骨架！"
            ),
        )

    # 输入包含“降级测试”时故意输出错误 Mermaid 语法，便于验证前端自动降级
    mermaid_code = (
        "flowchart TD\nA --> ;;; 故意构造的语法错误 ;;;"
        if "降级测试" in problem
        else (
            'flowchart TD\n'
            'A(["目标：按条件筛选并汇总结果"]) --> B["输入上限 n，准备初始累加状态"]\n'
            'B --> C{"[思考空1] 遍历何时结束? 边界包含吗?"}\n'
            'C -->|"继续"| D{"[思考空2] 依据什么规则筛选当前数?"}\n'
            'D -->|"满足"| E["[思考空3] 命中后如何更新汇总结果?"]\n'
            'D -->|"不满足"| F["推进到下一个待检验数字"]\n'
            'E --> F\n'
            'F --> C\n'
            'C -->|"结束"| Z(["输出最终汇总结果"])'
        )
    )

    return ScaffoldResponse(
        rejected=False,
        reject_reason="",
        variables=[
            VariableItem(name="n", type="int", purpose="存放用户输入的正整数上限"),
            VariableItem(name="i", type="int", purpose="循环计数变量，遍历 1 到 n"),
            VariableItem(name="sum", type="int", purpose="累加器，记录偶数之和，初始值必须为 0"),
        ],
        mermaid=mermaid_code,
        fallback_steps=[
            "1. 准备阶段：读入正整数 n，并确认累加变量 sum 的合理初始值。",
            "2. [思考空1] 搭建循环框架，思考循环终止条件是否需要包含边界 n。",
            "3. [思考空2] 在循环体内设立分支，思考如何检验当前数字满足筛选规则。",
            "4. [思考空3] 命中条件时，思考如何把当前数字合并进累计结果。",
            "5. 收尾阶段：循环结束后输出最终结果 sum。",
        ],
        skeleton_code=(
            "#include <stdio.h>\n\n"
            "int main(void) {\n"
            "    int n, i;\n"
            "    int sum = 0;\n\n"
            '    printf("请输入正整数 n: ");\n'
            '    scanf("%d", &n);\n\n'
            "    for (i = 1; /* [空1: 确定循环终止的边界条件] */ ______; i++) {\n"
            "        if (/* [空2: 判断当前整数是否为偶数] */ ______) {\n"
            "            /* [空3: 将满足条件的数累加到总和中] */ ______;\n"
            "        }\n"
            "    }\n\n"
            '    printf("结果 = %d\\n", sum);\n'
            "    return 0;\n"
            "}\n"
        ),
        blanks=[
            BlankItem(id=1, hint="思考当计数变量 i 恰好等于边界 n 时，这一轮是否还需要参与计算？"),
            BlankItem(id=2, hint="回忆取余运算符，思考一个整数能被 2 整除时余数应满足什么相等条件？"),
            BlankItem(id=3, hint="思考如何把当前的 i 叠加到已有的 sum 上并更新回 sum。"),
        ],
    )


# ============================================================================
# 7. FastAPI 应用与路由
# ============================================================================
app = FastAPI(title="C语起手式（C-Scaffold）V0.5", version="0.5.0")


@app.exception_handler(Exception)
async def global_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    """全局兜底，确保任何未预期错误都不会返回白屏 500 HTML。"""
    logger.exception("Unhandled error: %s", exc)
    return JSONResponse(
        status_code=503,
        content={
            "error": "INTERNAL_FALLBACK",
            "message": "服务暂时遇到异常，请稍后重试。",
        },
    )


@app.get("/", include_in_schema=False)
async def serve_index() -> Any:
    frontend_index = resolve_resource("frontend", "index.html")
    if frontend_index.is_file():
        return FileResponse(frontend_index)
    return JSONResponse(
        content={
            "service": "C语起手式（C-Scaffold）V0.5",
            "status": "backend_ready",
            "message": "前端页面 frontend/index.html 尚未创建，可通过 /docs 调试后端接口。",
        }
    )


@app.get("/favicon.ico", include_in_schema=False)
async def serve_favicon() -> Any:
    ico_path = resolve_resource("assets", "app_icon.ico")
    if ico_path.is_file():
        return FileResponse(ico_path, media_type="image/x-icon")
    return JSONResponse(status_code=404, content={"error": "NOT_FOUND"})


@app.get("/assets/app_icon.png", include_in_schema=False)
async def serve_app_icon_png() -> Any:
    png_path = resolve_resource("assets", "app_icon.png")
    if png_path.is_file():
        return FileResponse(png_path, media_type="image/png")
    return JSONResponse(status_code=404, content={"error": "NOT_FOUND"})


@app.get("/api/health")
async def health_check() -> dict[str, Any]:
    providers = get_configured_providers()
    skills_dir = resolve_resource("skills")
    skills_ready = all((skills_dir / name).is_file() for name in SKILL_FILES)
    return {
        "service": "c-scaffold",
        "status": "ok",
        "version": "0.5.0",
        "mock_mode": _is_mock_mode(),
        "timeout_seconds": _get_timeout_seconds(),
        "configured_providers": [p.name for p in providers],
        "skills_ready": skills_ready,
    }


@app.get("/api/chapters")
async def list_chapters() -> dict[str, Any]:
    return {"chapters": VALID_CHAPTERS, "max_length": MAX_PROBLEM_LENGTH}


@app.post("/api/scaffold", response_model=ScaffoldResponse)
async def generate_scaffold(payload: ScaffoldRequest) -> JSONResponse:
    # ---------- 0-Token 前置拦截 ----------
    chapter = payload.chapter.strip()
    problem = payload.problem.strip()

    if chapter not in VALID_CHAPTERS:
        return JSONResponse(
            status_code=400,
            content={
                "error": "INVALID_CHAPTER",
                "message": f"请选择有效的已学 C 语言章节（可选：{' / '.join(VALID_CHAPTERS)}）。",
            },
        )

    if not problem:
        return JSONResponse(
            status_code=400,
            content={
                "error": "EMPTY_INPUT",
                "message": "请先输入一道基础 C 语言题目或你的中文解题思路，再点击生成。",
            },
        )

    if len(problem) > MAX_PROBLEM_LENGTH:
        return JSONResponse(
            status_code=400,
            content={
                "error": "INPUT_TOO_LONG",
                "message": f"输入内容不能超过 {MAX_PROBLEM_LENGTH} 字（当前 {len(problem)} 字），请精简后再试。",
            },
        )

    # ---------- 离线演示开关 ----------
    if _is_mock_mode():
        mock_resp = build_mock_response(chapter, problem)
        return JSONResponse(
            content=mock_resp.model_dump(),
            headers={"X-Provider-Used": "mock"},
        )

    # ---------- 动态加载 skills/*.md ----------
    try:
        system_prompt = load_system_prompt()
    except FileNotFoundError as exc:
        logger.error("Skill 加载失败: %s", exc)
        return JSONResponse(
            status_code=503,
            content={
                "error": "SKILLS_MISSING",
                "message": f"系统规则文件缺失，请检查 skills/ 目录：{exc}",
            },
        )

    # ---------- 主/备双通道防断路调用 ----------
    providers = get_configured_providers()
    if not providers:
        return JSONResponse(
            status_code=503,
            content={
                "error": "NO_PROVIDER_CONFIGURED",
                "message": "尚未配置可用的大模型 API 通道。请复制 .env.example 为 .env 并填入主/备通道密钥（或设置 MOCK_MODE=true 体验离线演示）。",
            },
        )

    timeout_seconds = _get_timeout_seconds()
    saw_leakage = False
    errors: list[str] = []

    for provider in providers:
        try:
            logger.info("尝试调用通道 [%s] (model=%s, timeout=%ss)", provider.name, provider.model, timeout_seconds)
            result = await call_single_provider(
                provider=provider,
                system_prompt=system_prompt,
                chapter=chapter,
                problem=problem,
                timeout_seconds=timeout_seconds,
            )
            return JSONResponse(
                content=result.model_dump(),
                headers={"X-Provider-Used": provider.name},
            )
        except LeakageInterceptError as exc:
            saw_leakage = True
            logger.warning("通道 [%s] 触发二次防泄密拦截: %s", provider.name, exc)
            errors.append(f"{provider.name}: leakage_intercepted")
        except (json.JSONDecodeError, ValidationError) as exc:
            logger.warning("通道 [%s] JSON 契约解析失败，准备切换备通道: %s", provider.name, exc)
            errors.append(f"{provider.name}: invalid_json")
        except Exception as exc:
            logger.warning("通道 [%s] 调用失败或超时，准备切换备通道: %s", provider.name, exc)
            errors.append(f"{provider.name}: {type(exc).__name__}")

    # 若全部通道仅因防泄密拦截未通过，返回规范安全提示（绝不透传完整源码）
    if saw_leakage:
        safe_intercept = ScaffoldResponse(
            rejected=True,
            reject_reason=(
                "为防止直接泄露完整源码，系统安全校验已自动拦截本次未按规范挖空的输出。"
                "建议稍微补充你的题目条件或解题想法后重试一次。"
            ),
        )
        return JSONResponse(
            content=safe_intercept.model_dump(),
            headers={"X-Provider-Used": "safety-guard"},
        )

    logger.error("所有模型通道均失败: %s", "; ".join(errors))
    return JSONResponse(
        status_code=503,
        content={
            "error": "ALL_PROVIDERS_FAILED",
            "message": "当前主/备 AI 通道均连接超时或不可用，请检查网络及 .env 配置后稍后重试。",
        },
    )


@app.post("/api/v2/syntax-check", response_model=SyntaxCheckResponse)
async def syntax_check_v2_placeholder(_payload: SyntaxCheckRequest) -> JSONResponse:
    """V2.0 预留扩展接口：后续用于接收学生填空后的 C 源码并调用本地 `gcc -fsyntax-only` 做只读语法体检。"""
    return JSONResponse(
        status_code=501,
        content={
            "passed": False,
            "diagnostics": [],
            "note": "该接口为 V2.0（在线填空 + 本地 gcc -fsyntax-only 语法体检）预留，V0.5 暂不执行编译命令。",
        },
    )
