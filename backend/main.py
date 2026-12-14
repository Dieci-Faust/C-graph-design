"""
C语起手式（C-Scaffold）后端服务
单文件极简架构：动态加载 skills/*.md + 0-Token 前置拦截 + 主备双通道 15s 容错 + 二次防泄密校验 + 前端托管
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from openai import AsyncOpenAI
from pydantic import BaseModel, Field, ValidationError

from backend.practice_cases import PRACTICE_CASES
from backend.syllabus import (
    CHAPTER_DEFINITIONS,
    FUNCTION_CHAPTERS,
    TEXTBOOK_TITLE,
    VALID_CHAPTERS,
    resolve_selected_topics,
)
from backend.textbook_exercises import pick_textbook_transfer_exercise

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

MAX_PROBLEM_LENGTH = 500
APP_VERSION = "0.6.0"
MIN_BLANK_COUNT = 2
SKILL_FILES = ("SKILL.md", "syllabus_rules.md", "examples.md")
PLACEHOLDER_KEYS = {"", "your_primary_api_key_here", "your_backup_api_key_here"}

DEFAULT_FREE_BASE_URL = "https://text.pollinations.ai/openai/v1"
DEFAULT_FREE_MODEL = "openai-fast"
DEFAULT_FREE_API_KEY = "pollinations-free"
DEFAULT_TIMEOUT_SECONDS = 20.0

PROVIDER_PRESETS: list[dict[str, Any]] = [
    {
        "id": "pollinations",
        "label": "Pollinations 公共免费",
        "badge": "免 Key 默认",
        "base_url": DEFAULT_FREE_BASE_URL,
        "model": DEFAULT_FREE_MODEL,
        "requires_key": False,
        "key_url": "",
        "note": "无需注册开箱即用；公共 IP 限频约每 45 秒 1 次，高频建议换下方免费个人 Key",
    },
    {
        "id": "zhipu",
        "label": "智谱 BigModel",
        "badge": "国内永久免费",
        "base_url": "https://open.bigmodel.cn/api/paas/v4/",
        "model": "glm-4-flash",
        "requires_key": True,
        "key_url": "https://open.bigmodel.cn/usercenter/apikeys",
        "note": "glm-4-flash 官方长期免费、国内直连响应快且无 45s 限频",
    },
    {
        "id": "siliconflow",
        "label": "硅基流动 SiliconFlow",
        "badge": "国内免费",
        "base_url": "https://api.siliconflow.cn/v1",
        "model": "Qwen/Qwen3-8B",
        "requires_key": True,
        "key_url": "https://cloud.siliconflow.cn/account/ak",
        "note": "提供 Qwen3-8B 等多款 0 元开源模型，国内直连",
    },
    {
        "id": "deepseek",
        "label": "DeepSeek",
        "badge": "高准确度",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
        "requires_key": True,
        "key_url": "https://platform.deepseek.com/api_keys",
        "note": "代码骨架与 C99 边界把控准确度高，需填个人 API Key",
    },
    {
        "id": "ollama",
        "label": "本地 Ollama",
        "badge": "本地零成本",
        "base_url": "http://localhost:11434/v1",
        "model": "qwen2.5:7b",
        "requires_key": False,
        "key_url": "",
        "note": "完全离线免费，需本机已启动 Ollama 并拉取对应模型",
    },
    {
        "id": "custom",
        "label": "自定义 OpenAI 兼容",
        "badge": "自定义",
        "base_url": "",
        "model": "",
        "requires_key": True,
        "key_url": "",
        "note": "支持任意兼容 /chat/completions 协议的模型中转或云平台",
    },
]


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    api_key: str
    base_url: str
    model: str


def _is_mock_mode() -> bool:
    return os.getenv("MOCK_MODE", "false").strip().lower() in {"1", "true", "yes", "on"}


def _get_timeout_seconds() -> float:
    raw = os.getenv("LLM_TIMEOUT_SECONDS", str(int(DEFAULT_TIMEOUT_SECONDS))).strip()
    try:
        val = float(raw)
        return val if val > 0 else DEFAULT_TIMEOUT_SECONDS
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS


def _is_keyless_url(base_url: str) -> bool:
    host = (urlparse(base_url.strip()).hostname or "").lower()
    return host in {"text.pollinations.ai", "localhost", "127.0.0.1", "::1"}


def _infer_preset(base_url: str) -> str:
    host = (urlparse(base_url.strip()).hostname or "").lower()
    if "pollinations.ai" in host:
        return "pollinations"
    if "bigmodel.cn" in host:
        return "zhipu"
    if "siliconflow" in host:
        return "siliconflow"
    if "deepseek.com" in host:
        return "deepseek"
    if host in {"localhost", "127.0.0.1", "::1"}:
        return "ollama"
    return "custom"


def _provider_display_label(base_url: str, model: str) -> str:
    preset = _infer_preset(base_url)
    short_names = {
        "pollinations": "Pollinations 免费",
        "zhipu": "智谱",
        "siliconflow": "硅基流动",
        "deepseek": "DeepSeek",
        "ollama": "Ollama",
    }
    prefix = short_names.get(preset) or (urlparse(base_url).hostname or "自定义")
    return f"{prefix} · {model}" if model else prefix


def _mask_api_key(api_key: str, base_url: str) -> str:
    key = api_key.strip()
    if _is_keyless_url(base_url) and key in PLACEHOLDER_KEYS | {DEFAULT_FREE_API_KEY, "ollama"}:
        host = (urlparse(base_url).hostname or "").lower()
        return "免 Key（本地服务）" if host in {"localhost", "127.0.0.1", "::1"} else "免 Key（内置公共免费通道）"
    if key in PLACEHOLDER_KEYS:
        return ""
    if len(key) <= 8:
        return f"••••{key[-2:]}"
    return f"{key[:3]}••••{key[-4:]}"


def _get_effective_primary() -> tuple[str, str, str]:
    """读取主通道配置；未配置 .env 时自动回退到内置 Pollinations 免 Key 免费通道。"""
    api_key = os.getenv("PRIMARY_API_KEY", "").strip()
    base_url = os.getenv("PRIMARY_BASE_URL", "").strip()
    model = os.getenv("PRIMARY_MODEL", "").strip()

    if not base_url and not model:
        return (DEFAULT_FREE_API_KEY, DEFAULT_FREE_BASE_URL, DEFAULT_FREE_MODEL)

    if _is_keyless_url(base_url) and api_key in PLACEHOLDER_KEYS:
        host = (urlparse(base_url).hostname or "").lower()
        api_key = "ollama" if host in {"localhost", "127.0.0.1", "::1"} else DEFAULT_FREE_API_KEY

    return (api_key, base_url, model)


def get_configured_providers() -> list[ProviderConfig]:
    """按优先级返回已配置的主/备通道（主通道默认开箱启用 Pollinations 免费公共接口）。"""
    p_key, p_url, p_model = _get_effective_primary()
    b_key = os.getenv("BACKUP_API_KEY", "").strip()
    b_url = os.getenv("BACKUP_BASE_URL", "").strip()
    b_model = os.getenv("BACKUP_MODEL", "").strip()
    if b_url and _is_keyless_url(b_url) and b_key in PLACEHOLDER_KEYS:
        b_key = "ollama" if "localhost" in b_url or "127.0.0.1" in b_url else DEFAULT_FREE_API_KEY

    candidates = [
        ("primary", p_key, p_url, p_model),
        ("backup", b_key, b_url, b_model),
    ]
    providers: list[ProviderConfig] = []
    for name, api_key, base_url, model in candidates:
        if api_key not in PLACEHOLDER_KEYS and base_url and model:
            providers.append(ProviderConfig(name=name, api_key=api_key, base_url=base_url, model=model))
    return providers


def _sanitize_env_value(value: str) -> str:
    return value.replace("\r", "").replace("\n", "").strip()


def _persist_env_updates(updates: dict[str, str]) -> Path:
    """将白名单配置即时写入运行时环境并持久化至同级 .env 文件。"""
    allowed_keys = {
        "PRIMARY_API_KEY",
        "PRIMARY_BASE_URL",
        "PRIMARY_MODEL",
        "MOCK_MODE",
        "LLM_TIMEOUT_SECONDS",
    }
    clean_updates = {k: _sanitize_env_value(v) for k, v in updates.items() if k in allowed_keys}
    for k, v in clean_updates.items():
        os.environ[k] = v

    env_path = APP_DIR / ".env"
    if not env_path.is_file() and (APP_DIR.parent / ".env").is_file():
        env_path = APP_DIR.parent / ".env"

    existing_lines: list[str] = []
    if env_path.is_file():
        existing_lines = env_path.read_text(encoding="utf-8").splitlines()
    else:
        existing_lines = [
            "# ============================================================",
            "# C语起手式（C-Scaffold）本地运行配置（由界面设置自动维护）",
            "# ============================================================",
        ]

    remaining = dict(clean_updates)
    new_lines: list[str] = []
    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                new_lines.append(f"{key}={remaining.pop(key)}")
                continue
        new_lines.append(line)

    for key, val in remaining.items():
        new_lines.append(f"{key}={val}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return env_path


def _is_free_public_channel() -> bool:
    """判断当前是否为免 Key 免费公共通道（Pollinations）。"""
    _k, p_url, _m = _get_effective_primary()
    return _infer_preset(p_url) == "pollinations"


def _get_default_transfer_mode() -> str:
    """免费公共通道或离线演示优先推荐课本习题；其他已配置模型优先默认 AI 出题。"""
    if _is_mock_mode() or _is_free_public_channel():
        return "textbook"
    return "ai"


def _build_sanitized_config() -> dict[str, Any]:
    api_key, base_url, model = _get_effective_primary()
    preset = _infer_preset(base_url)
    requires_key = not _is_keyless_url(base_url)
    has_api_key = api_key not in PLACEHOLDER_KEYS
    providers = get_configured_providers()
    backup_configured = any(p.name == "backup" for p in providers)
    return {
        "preset": preset,
        "base_url": base_url,
        "model": model,
        "requires_key": requires_key,
        "has_api_key": has_api_key,
        "api_key_masked": _mask_api_key(api_key, base_url),
        "provider_label": _provider_display_label(base_url, model),
        "mock_mode": _is_mock_mode(),
        "is_free_public_channel": preset == "pollinations",
        "default_transfer_mode": _get_default_transfer_mode(),
        "timeout_seconds": _get_timeout_seconds(),
        "backup_configured": backup_configured,
        "presets": PROVIDER_PRESETS,
    }


# ============================================================================
# 2. 数据契约（V0.5 核心 7 字段 + V2.0 语法体检预留）
# ============================================================================
class ScaffoldRequest(BaseModel):
    chapter: str = ""
    selected_topics: list[str] | None = None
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


class ConfigUpdateRequest(BaseModel):
    base_url: str = ""
    model: str = ""
    api_key: str | None = None
    clear_api_key: bool = False
    mock_mode: bool = False
    reset_default: bool = False


class ConfigTestRequest(BaseModel):
    base_url: str = ""
    model: str = ""
    api_key: str | None = None


class CheckRequest(BaseModel):
    chapter: str = ""
    selected_topics: list[str] | None = None
    problem: str = ""
    skeleton_code: str = ""
    answers: dict[str, str] = Field(default_factory=dict)


class CheckBlankFeedback(BaseModel):
    id: int
    status: str = "retry"  # "pass" | "warn" | "retry"
    feedback: str = ""
    counterexample: str = ""


class CheckResponse(BaseModel):
    all_passed: bool
    summary: str = ""
    items: list[CheckBlankFeedback] = Field(default_factory=list)
    filled_code: str = ""
    check_source: str = "local"
    compiler_checked: bool = False
    compiler_name: str = ""
    compiler_diagnostics: list[str] = Field(default_factory=list)
    model_advisory: str = ""


class TransferRequest(BaseModel):
    chapter: str = ""
    selected_topics: list[str] | None = None
    problem: str = ""
    mode: str = "auto"  # "auto" | "textbook" | "ai"
    exclude_ids: list[str] = Field(default_factory=list)
    previous_titles: list[str] = Field(default_factory=list)


class TransferResponse(BaseModel):
    exercise_id: str = ""
    source_mode: str  # "textbook" | "ai"
    source_label: str = ""
    title: str
    chapter: str
    topics: list[str] = Field(default_factory=list)
    problem: str
    shared_skill: str = ""
    variation_point: str = ""
    model_advisory: str = ""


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


class ScaffoldQualityError(Exception):
    """模型输出的脚手架未通过硬质量校验（如字符串内挖空、挖掉 return 0、缺函数体、锦囊不对齐）。"""


def _strip_code_fence(text: str) -> str:
    cleaned = text.strip()
    fence_match = re.match(r"^```(?:json|mermaid)?\s*\n(.*?)\n```$", cleaned, flags=re.DOTALL | re.IGNORECASE)
    return fence_match.group(1).strip() if fence_match else cleaned


def _extract_json_payload(raw_text: str) -> Any:
    """稳健提取模型返回的 JSON 对象，兼容前后附带说明文字或 Markdown 围栏的情况。"""
    cleaned = _strip_code_fence(raw_text)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # 若模型在 ```json ... ``` 前后夹带了说明文字，提取围栏内部再试
    fenced = re.search(r"```(?:json)?\s*\n(\{[\s\S]*?\})\s*\n```", raw_text, flags=re.IGNORECASE)
    if fenced:
        try:
            return json.loads(fenced.group(1).strip())
        except json.JSONDecodeError:
            pass

    # 回退：按 JSON 字符串感知规则提取最外层 {...}
    start = raw_text.find("{")
    if start != -1:
        depth = 0
        in_str = False
        escaped = False
        for idx in range(start, len(raw_text)):
            ch = raw_text[idx]
            if in_str:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        return json.loads(raw_text[start : idx + 1])

    # 仍失败时重新抛出标准 JSONDecodeError
    return json.loads(cleaned)


def _has_blank_inside_string_literal(code: str) -> bool:
    """词法扫描 C 代码，检测 `[空` 或 `______` 是否被错误写进了双引号字符串字面量内部。"""
    i = 0
    n = len(code)
    in_block_comment = False
    in_line_comment = False
    in_char = False
    in_string = False
    escaped = False
    str_buf: list[str] = []

    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue

        if in_char:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == "'":
                in_char = False
            i += 1
            continue

        if in_string:
            if escaped:
                str_buf.append(ch)
                escaped = False
            elif ch == "\\":
                str_buf.append(ch)
                escaped = True
            elif ch == '"':
                literal = "".join(str_buf)
                if "[空" in literal or "____" in literal:
                    return True
                str_buf.clear()
                in_string = False
            else:
                str_buf.append(ch)
            i += 1
            continue

        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "'":
            in_char = True
            i += 1
            continue
        if ch == '"':
            in_string = True
            str_buf.clear()
            i += 1
            continue
        i += 1

    return False


def _strip_c_comments_and_strings(code: str) -> str:
    """剥离 C 注释和字符串/字符字面量内容，便于做可靠的语法结构与黑名单检查。"""
    out: list[str] = []
    i = 0
    n = len(code)
    in_block = False
    in_line = False
    in_str = False
    in_char = False
    escaped = False

    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        if in_block:
            if ch == "*" and nxt == "/":
                in_block = False
                out.append("  ")
                i += 2
                continue
            out.append("\n" if ch == "\n" else " ")
            i += 1
            continue

        if in_line:
            if ch == "\n":
                in_line = False
                out.append("\n")
            else:
                out.append(" ")
            i += 1
            continue

        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
                out.append('"')
            i += 1
            continue

        if in_char:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == "'":
                in_char = False
                out.append("'")
            i += 1
            continue

        if ch == "/" and nxt == "*":
            in_block = True
            out.append("  ")
            i += 2
            continue
        if ch == "/" and nxt == "/":
            in_line = True
            out.append("  ")
            i += 2
            continue
        if ch == '"':
            in_str = True
            out.append('"')
            i += 1
            continue
        if ch == "'":
            in_char = True
            out.append("'")
            i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _has_top_level_standalone_blank(code: str) -> bool:
    """检测文件顶层（花括号深度 0）是否存在把整行函数定义或声明压成一个空位的情况。"""
    depth = 0
    standalone_re = re.compile(r"^\s*/\*\s*\[空\s*\d+[^\]]*\]\s*\*/\s*_{4,}\s*;?\s*$")
    for raw_line in code.splitlines():
        if depth == 0 and standalone_re.match(raw_line):
            return True
        stripped = _strip_c_comments_and_strings(raw_line)
        depth += stripped.count("{") - stripped.count("}")
        if depth < 0:
            depth = 0
    return False


def _count_custom_function_definitions(stripped_code: str) -> int:
    """统计除 main 之外的自定义函数定义（带 `{` 函数体）数量。"""
    control_keywords = {"if", "for", "while", "switch", "else", "do"}
    pattern = re.compile(
        r"(?:^|\n)\s*(?:static\s+|inline\s+|const\s+|unsigned\s+|signed\s+|long\s+|short\s+|struct\s+\w+\s+)*"
        r"[A-Za-z_]\w*(?:\s*\*+)?\s+([A-Za-z_]\w*)\s*\([^;{}]*\)\s*\{"
    )
    custom_funcs: set[str] = set()
    for match in pattern.finditer(stripped_code):
        fname = match.group(1)
        if fname != "main" and fname not in control_keywords:
            custom_funcs.add(fname)
    return len(custom_funcs)


def _validate_scaffold_quality(result: ScaffoldResponse, chapter: str = "") -> None:
    """对非拒答脚手架执行硬质量校验，拦截实测高频失手场景。"""
    code = result.skeleton_code

    # 1. 严禁空位落入字符串字面量内部（如 printf("...: /* [空3] */ ______\n", x)）
    if _has_blank_inside_string_literal(code):
        raise ScaffoldQualityError(
            "空位被写进了双引号字符串字面量内部（C 语言引号中的 /* */ 会被当成普通字符输出），请保留完整格式串并将空位挖在核心逻辑处。"
        )

    stripped = _strip_c_comments_and_strings(code)

    # 2. 严禁混入 C++ 语法
    if re.search(r"#\s*include\s*<\s*iostream\s*>", code, re.I) or re.search(
        r"\b(?:std\s*::|using\s+namespace|cout|cin)\b", stripped
    ):
        raise ScaffoldQualityError("骨架代码混入了 C++ 语法，必须严格遵循 C99 标准。")

    # 3. 检查每处空位是否踩中机械样板红线（return 0 / 纯提示语 printf）
    found_blanks = re.findall(r"/\*\s*\[空\s*(\d+)\s*[:：]?\s*([^\]]*)\]\s*\*/", code)
    if not found_blanks:
        found_blanks = re.findall(r"\[空\s*(\d+)\s*[:：]?\s*([^\]]*)\]", code)

    standalone_blank_re = re.compile(r"^\s*/\*\s*\[空\s*(\d+)\s*[:：]?\s*([^\]]*)\]\s*\*/\s*_{4,}\s*;?\s*$")
    for raw_id, desc in found_blanks:
        clean_desc = desc.strip()
        if re.search(r"return\s*0|标准返回|主函数返回|程序.*返回语句|结束.*返回语句", clean_desc, re.I):
            raise ScaffoldQualityError(
                f"空 {raw_id} 挖掉了 main 函数的标准 return 0; 收尾样板，请保留 return 0; 并将空位留给核心逻辑。"
            )

    for raw_line in code.splitlines():
        m_standalone = standalone_blank_re.match(raw_line)
        if m_standalone:
            raw_id, desc = m_standalone.group(1), m_standalone.group(2).strip()
            if re.search(r"^(?:输出|打印).*(?:提示|消息|文案)", desc) and not re.search(
                r"变量|结果|计算|公式|格式|值|表达式|数组|总和|平均|体积|素数|阶乘|乘方", desc
            ):
                raise ScaffoldQualityError(
                    f"空 {raw_id} 挖掉了整条纯提示语输出语句，请保留 printf 提示文案并将空位留给判断或计算逻辑。"
                )

    # main 函数存在但缺失任何 return 语句且末尾放了空位
    if re.search(r"\bint\s+main\s*\(", stripped) and not re.search(r"\breturn\b", stripped):
        non_empty_lines = [ln.strip() for ln in code.splitlines() if ln.strip()]
        tail_window = "\n".join(non_empty_lines[-3:])
        if "[空" in tail_window:
            raise ScaffoldQualityError("main 函数缺失 return 0; 收尾语句且末尾出现了空位，请保留 return 0;。")

    # 4. 文件顶层整行函数压成一个空 / 函数章节缺失自定义函数体
    if _has_top_level_standalone_blank(code):
        raise ScaffoldQualityError(
            "不能把文件顶层的整个函数定义或声明压成一个空位，请写出完整的函数框架（函数头与大括号函数体），只挖内部核心逻辑。"
        )
    if chapter in FUNCTION_CHAPTERS and re.search(r"\bint\s+main\s*\(", stripped):
        if _count_custom_function_definitions(stripped) == 0:
            raise ScaffoldQualityError(
                f"「{chapter}」的骨架必须保留至少一个自定义函数的完整框架（函数头与函数体），不可只留声明或把函数体整个挖空。"
            )

    # 5. 严格校验空位编号连续性与锦囊 1:1 对齐（不再默默用万能套话掩盖缺漏或错位）
    code_ids = [int(raw_id) for raw_id, _ in found_blanks]
    expected_ids = list(range(1, len(code_ids) + 1))
    if code_ids != expected_ids:
        raise ScaffoldQualityError(
            f"代码中的空位编号必须从 1 开始连续递增（当前检测到 {code_ids}，应为 {expected_ids}）。"
        )

    blank_map: dict[int, str] = {}
    for item in result.blanks:
        if item.id in blank_map:
            raise ScaffoldQualityError(f"锦囊数组中出现重复编号 id={item.id}，每个空位应只对应 1 条锦囊。")
        blank_map[item.id] = item.hint.strip()

    if set(blank_map.keys()) != set(expected_ids):
        raise ScaffoldQualityError(
            f"锦囊编号与代码空位未对齐：代码含空位 {expected_ids}，锦囊仅含 {sorted(blank_map.keys())}，请逐一补齐并核对顺序。"
        )

    for bid in expected_ids:
        hint = blank_map[bid]
        if len(hint) < 6:
            raise ScaffoldQualityError(f"空 {bid} 的锦囊内容过短或为空，请提供针对本题该空位的具体思考引导。")

    result.blanks = [BlankItem(id=bid, hint=blank_map[bid]) for bid in expected_ids]


def parse_and_validate_response(raw_text: str, *, chapter: str = "") -> ScaffoldResponse:
    """解析模型返回 JSON，并执行二次防泄密校验与硬质量校验。"""
    data: Any = _extract_json_payload(raw_text)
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

    # 硬质量校验：拦截引号内挖空、挖 return 0、挖纯提示 printf、缺函数体、锦囊缺失或编号不对齐
    _validate_scaffold_quality(result, chapter=chapter)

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
    selected_topics: list[dict[str, str]] | None = None,
    excluded_topics: list[dict[str, str]] | None = None,
    repair_feedback: str = "",
) -> ScaffoldResponse:
    client = AsyncOpenAI(
        api_key=provider.api_key,
        base_url=provider.base_url,
        timeout=timeout_seconds,
        max_retries=0,  # 关闭内部重试，确保超时后立刻切备通道
    )
    topic_lines: list[str] = []
    if selected_topics:
        selected_text = "、".join(t["label"] for t in selected_topics)
        topic_lines.append(f"【本章已勾选细则（允许使用）】：{selected_text}")
    if excluded_topics:
        excluded_text = "、".join(t["label"] for t in excluded_topics)
        topic_lines.append(f"【本章未勾选细则（当前暂未学习，严禁使用）】：{excluded_text}")
    topic_block = ("\n".join(topic_lines) + "\n") if topic_lines else ""

    user_message = (
        f"【当前已学 C 语言章节（何钦铭·颜晖 第4版）】：{chapter}\n"
        f"{topic_block}"
        f"【学生输入的题目或中文思路】：\n{problem}\n\n"
        "请严格按照系统规则输出合法的纯 JSON 对象。"
    )
    if repair_feedback:
        user_message += (
            f"\n\n【上一次输出未通过系统硬校验，原因】：{repair_feedback}\n"
            "请修正上述问题后重新输出完整、合法的纯 JSON 对象（不要输出任何解释文字或 Markdown 围栏）。"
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
    return parse_and_validate_response(content, chapter=chapter)


def load_check_transfer_prompt() -> str:
    skills_dir = resolve_resource("skills")
    parts: list[str] = []
    for filename in ("check_and_transfer.md", "syllabus_rules.md"):
        file_path = skills_dir / filename
        if not file_path.is_file():
            raise FileNotFoundError(f"缺少核心规则文件: {filename}")
        parts.append(file_path.read_text(encoding="utf-8").strip())
    return "\n\n---\n\n".join(parts)


_BLANK_PLACEHOLDER_RE = re.compile(r"/\*\s*\[空\s*(\d+)\s*[:：]?\s*[^\]]*\]\s*\*/\s*_{4,}")


def _extract_blank_ids_from_skeleton(skeleton_code: str) -> list[int]:
    ids: list[int] = []
    for m in _BLANK_PLACEHOLDER_RE.finditer(skeleton_code):
        bid = int(m.group(1))
        if bid not in ids:
            ids.append(bid)
    if not ids:
        for raw_id in re.findall(r"\[空\s*(\d+)\b", skeleton_code):
            bid = int(raw_id)
            if bid not in ids:
                ids.append(bid)
    return sorted(ids)


def _fill_skeleton_code(skeleton_code: str, answers: dict[int, str]) -> str:
    def _repl(match: re.Match[str]) -> str:
        bid = int(match.group(1))
        val = answers.get(bid, "").strip()
        return val if val else match.group(0)

    return _BLANK_PLACEHOLDER_RE.sub(_repl, skeleton_code)


def _has_balanced_delimiters(expr: str) -> bool:
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    in_str = False
    in_char = False
    escaped = False
    for ch in expr:
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            continue
        if in_char:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == "'":
                in_char = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "'":
            in_char = True
        elif ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if not stack or stack[-1] != pairs[ch]:
                return False
            stack.pop()
    return not in_str and not in_char and not stack


def _collect_pointer_identifiers(code: str) -> tuple[set[str], set[str]]:
    """从骨架代码中识别已声明为指针的变量与指针数组，避免对合法 scanf(\"%d\", p) 误报。"""
    stripped = _strip_c_comments_and_strings(code)
    pointer_ids: set[str] = set()
    pointer_array_ids: set[str] = set()
    decl_re = re.compile(
        r"\b(?:static\s+|const\s+|unsigned\s+|signed\s+|long\s+|short\s+|struct\s+\w+\s+)*"
        r"(?:int|double|float|char|long|short|void|size_t|FILE|\w+_t)\s*\*+\s*([A-Za-z_]\w*)(\s*\[)?"
    )
    for m in decl_re.finditer(stripped):
        name, is_arr = m.group(1), bool(m.group(2))
        if is_arr:
            pointer_array_ids.add(name)
        else:
            pointer_ids.add(name)
    for m in re.finditer(r",\s*\*+\s*([A-Za-z_]\w*)(\s*\[)?", stripped):
        name, is_arr = m.group(1), bool(m.group(2))
        if is_arr:
            pointer_array_ids.add(name)
        else:
            pointer_ids.add(name)
    return pointer_ids, pointer_array_ids


def _extract_balanced_call_args(text: str, open_paren_idx: int) -> list[str] | None:
    """从函数调用左括号位置起，按 C 词法提取顶层逗号分隔参数列表（支持嵌套括号/下标/字符串）。"""
    if open_paren_idx >= len(text) or text[open_paren_idx] != "(":
        return None
    args: list[str] = []
    cur: list[str] = []
    depth_paren = 0
    depth_bracket = 0
    in_str = False
    in_char = False
    escaped = False

    for i in range(open_paren_idx + 1, len(text)):
        ch = text[i]
        if in_str:
            cur.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            continue
        if in_char:
            cur.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == "'":
                in_char = False
            continue

        if ch == '"':
            in_str = True
            cur.append(ch)
        elif ch == "'":
            in_char = True
            cur.append(ch)
        elif ch == "(":
            depth_paren += 1
            cur.append(ch)
        elif ch == ")":
            if depth_paren == 0:
                tail = "".join(cur).strip()
                if tail or args:
                    args.append(tail)
                return args
            depth_paren -= 1
            cur.append(ch)
        elif ch == "[":
            depth_bracket += 1
            cur.append(ch)
        elif ch == "]":
            depth_bracket = max(0, depth_bracket - 1)
            cur.append(ch)
        elif ch == "," and depth_paren == 0 and depth_bracket == 0:
            args.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    return None


def _parse_scanf_specs(fmt_str: str) -> list[str]:
    """解析 scanf 家族格式串中实际消耗参数的转换说明符（跳过 %% 与 %* 抑制项）。"""
    cleaned = fmt_str.replace("%%", "")
    spec_re = re.compile(r"%(\*)?(?:[0-9]+)?(?:hh|h|ll|l|L|j|z|t)?(\[[^\]]*\]|[diuoxXfFeEgGaAcspn])")
    specs: list[str] = []
    for m in spec_re.finditer(cleaned):
        if m.group(1) == "*":
            continue
        specs.append(m.group(2))
    return specs


def _find_scanf_missing_ampersand(
    filled_text: str,
    *,
    blank_ans: str,
    is_single_blank_line: bool,
    pointer_ids: set[str],
    pointer_array_ids: set[str],
) -> tuple[str, str] | None:
    """检测 scanf/fscanf/sscanf 读入非指针标量、数组元素或结构体成员时漏写 & 的问题。"""
    call_re = re.compile(r"\b(scanf|scanf_s|fscanf|fscanf_s|sscanf|sscanf_s)\s*\(")
    lvalue_re = re.compile(
        r"^[A-Za-z_]\w*(?:\s*(?:\[[^\]]+\]|\.\s*[A-Za-z_]\w*|->\s*[A-Za-z_]\w*))*$"
    )
    ans_code_compact = re.sub(r"\s+", "", _strip_c_comments_and_strings(blank_ans))
    has_scanf_in_ans = bool(re.search(r"\b(?:scanf|scanf_s|fscanf|fscanf_s|sscanf|sscanf_s)\b", blank_ans))

    for m in call_re.finditer(filled_text):
        fn_name = m.group(1)
        args = _extract_balanced_call_args(filled_text, m.end() - 1)
        if not args:
            continue
        fmt_idx = 0 if fn_name in {"scanf", "scanf_s"} else 1
        if len(args) <= fmt_idx + 1:
            continue
        fmt_arg = args[fmt_idx].strip()
        m_fmt = re.fullmatch(r'"((?:\\.|[^"\\])*)"', fmt_arg)
        if not m_fmt:
            continue
        specs = _parse_scanf_specs(m_fmt.group(1))
        value_args = args[fmt_idx + 1 :]
        for spec, raw_arg in zip(specs, value_args):
            if spec == "s" or spec.startswith("["):
                continue
            arg = raw_arg.strip()
            while arg.startswith("(") and arg.endswith(")") and _has_balanced_delimiters(arg[1:-1]):
                arg = arg[1:-1].strip()
            if not arg or arg.startswith("&") or arg in {"NULL", "0"}:
                continue
            if not lvalue_re.fullmatch(arg):
                continue
            if re.fullmatch(r"[A-Za-z_]\w*", arg) and arg in pointer_ids:
                continue
            m_arr = re.match(r"^([A-Za-z_]\w*)\s*\[", arg)
            if m_arr and m_arr.group(1) in pointer_array_ids:
                continue

            arg_compact = re.sub(r"\s+", "", arg)
            token_match = bool(
                re.search(rf"(?<![A-Za-z0-9_]){re.escape(arg_compact)}(?![A-Za-z0-9_])", ans_code_compact)
            )
            owned_by_blank = is_single_blank_line or has_scanf_in_ans or token_match
            if owned_by_blank:
                return (
                    f"调用 {fn_name} 读取 %{spec} 到 {arg} 时漏掉了取地址符 &，运行时会导致读入异常或崩溃！",
                    f"对于普通变量、数组元素或结构体成员，传给 {fn_name} 时需在前面加取地址符：&{arg}。",
                )
    return None


def _detect_c99_static_pitfall(
    skeleton_code: str,
    blank_id: int,
    ans: str,
    all_answers: dict[int, str] | None = None,
) -> tuple[str, str] | None:
    """基于大一 C99 高频痛点数据集的 0-Token 静态陷阱检测（仅对确定性低级错误触发，杜绝误杀）。"""
    line_pattern = re.compile(rf"/\*\s*\[空\s*{blank_id}\b[^\]]*\]\s*\*/\s*_{{4,}}")
    all_lines = skeleton_code.splitlines()
    target_line = ""
    target_idx = -1
    for idx, ln in enumerate(all_lines):
        if line_pattern.search(ln):
            target_line = ln
            target_idx = idx
            break

    answers_map = all_answers if all_answers is not None else {blank_id: ans}
    if target_idx >= 0:
        win_start = max(0, target_idx - 1)
        win_end = min(len(all_lines), target_idx + 2)
        window_raw = "\n".join(all_lines[win_start:win_end])
        filled_window = _fill_skeleton_code(window_raw, answers_map)
    else:
        filled_window = ans
    blanks_on_line = _extract_blank_ids_from_skeleton(target_line) if target_line else [blank_id]
    is_single_blank_line = len(blanks_on_line) <= 1

    stripped_ans = _strip_c_comments_and_strings(ans).strip()
    in_if_or_while = bool(
        target_line
        and re.search(rf"\b(?:if|while)\s*\([^;]*\[空\s*{blank_id}\b", target_line)
    )
    in_for_cond = bool(
        target_line
        and re.search(rf"\bfor\s*\([^)]*\[空\s*{blank_id}\b[^)]*\)", target_line)
    )

    # 1. 条件表达式末尾误加多余分号（例如 if (a > 0;) 或 for 中条件后重复分号）
    if (in_if_or_while or in_for_cond) and stripped_ans.endswith(";"):
        return (
            "条件表达式末尾多写了分号 ;，在括号内的条件空位中加分号会破坏语句结构或导致语法报错！",
            "把这一空末尾多余的分号 ; 去掉，只保留纯条件表达式后再核查。",
        )

    # 2. if / while 条件判断中误写单等号赋值 =（放行 ((ch = getchar()) != EOF) 惯用法）
    if in_if_or_while and re.search(r"(?<![=!<>+\-*/%&|^])=(?!=)", stripped_ans):
        has_parenthesized_assign_cmp = bool(
            re.search(r"\(.*=(?!=).*\)\s*(?:==|!=|<|>|<=|>=)", stripped_ans)
        )
        if not has_parenthesized_assign_cmp:
            return (
                "条件判断中疑似误用了单个等号 =（赋值），会把左侧变量强行改写而不是判断相等！",
                "C 语言中比较相等请用双等号 ==；试着分别代入满足和不满足条件的输入走查一次。",
            )

    # 3. scanf/fscanf/sscanf 读入普通数值、数组元素或结构体成员漏写取地址符 &（同时检查整行回填上下文与空位内容）
    pointer_ids, pointer_array_ids = _collect_pointer_identifiers(skeleton_code)
    scanf_hit = _find_scanf_missing_ampersand(
        filled_window,
        blank_ans=ans,
        is_single_blank_line=is_single_blank_line,
        pointer_ids=pointer_ids,
        pointer_array_ids=pointer_array_ids,
    )
    if scanf_hit:
        return scanf_hit

    # 4. 浮点赋值行中出现纯整数常量相除且无法整除（如 1 / 5、5 / 9、1 / 2）
    is_float_line = bool(target_line and re.search(r"\b(?:double|float)\b", target_line))
    if is_float_line:
        for m_div in re.finditer(r"(?<![.\w])(\d+)\s*/\s*(\d+)(?![.\w])", stripped_ans):
            num, den = int(m_div.group(1)), int(m_div.group(2))
            if den > 1 and num % den != 0:
                return (
                    f"检测到整数常量相除 {num}/{den}：C 语言中两个整数相除会直接截断小数部分（{num}/{den} 结果为 {num // den}）！",
                    f"将分子或分母写成浮点常量（如 {num}.0/{den} 或 {num}/{den}.0），再手算对比小数结果。",
                )

    return None


def _run_local_c_syntax_check(filled_code: str) -> tuple[bool, str, list[str]]:
    """可选本地只读 C99 语法体检：自动探测 gcc/clang，仅执行 -fsyntax-only，不生成也不执行任何二进制。"""
    compiler_name = ""
    compiler_path = ""
    for candidate in ("gcc", "clang"):
        found = shutil.which(candidate)
        if found:
            compiler_name = candidate
            compiler_path = found
            break
    if not compiler_path:
        return False, "", []

    try:
        proc = subprocess.run(
            [compiler_path, "-x", "c", "-std=c99", "-Wall", "-Wextra", "-fsyntax-only", "-"],
            input=filled_code,
            text=True,
            capture_output=True,
            timeout=5.0,
            check=False,
        )
        raw_lines = [ln.strip() for ln in (proc.stderr or "").splitlines() if ln.strip()]
        diagnostics = raw_lines[:8]
        return True, compiler_name, diagnostics
    except Exception as exc:
        logger.warning("本地编译器语法体检跳过: %s", exc)
        return False, "", []


def _evaluate_rule_based_check(
    check_rules: dict[int, dict[str, Any]],
    blank_ids: list[int],
    answers: dict[int, str],
) -> tuple[bool, str, list[CheckBlankFeedback]]:
    items: list[CheckBlankFeedback] = []
    retry_ids: list[int] = []
    warn_ids: list[int] = []
    for bid in blank_ids:
        ans = answers.get(bid, "").strip()
        rule = check_rules.get(bid)
        if not rule:
            items.append(CheckBlankFeedback(id=bid, status="pass", feedback="已填写，语法格式完整。"))
            continue
        if any(re.search(pat, ans) for pat in rule.get("pass_patterns", [])):
            items.append(CheckBlankFeedback(id=bid, status="pass", feedback="逻辑与边界把控准确！"))
            continue
        warned = False
        for pat, msg in rule.get("warn_patterns", []):
            if re.search(pat, ans):
                warn_ids.append(bid)
                items.append(
                    CheckBlankFeedback(
                        id=bid,
                        status="retry",
                        feedback=msg,
                        counterexample=rule.get("counterexample", ""),
                    )
                )
                retry_ids.append(bid)
                warned = True
                break
        if not warned:
            retry_ids.append(bid)
            items.append(
                CheckBlankFeedback(
                    id=bid,
                    status="retry",
                    feedback=rule.get("retry_feedback", "再核对一下这一空涉及的变量和边界条件。"),
                    counterexample=rule.get("counterexample", ""),
                )
            )

    all_passed = len(retry_ids) == 0
    if all_passed:
        summary = f"全部 {len(blank_ids)} 处核心空位核查通过！可以进入下方「迁移变式挑战」巩固思路。"
    else:
        bad_str = "、".join(f"空 {i}" for i in retry_ids)
        summary = f"检测到 {bad_str} 仍有改进空间，先按下方反例提示修改后再提交核查。"
    return all_passed, summary, items


def _evaluate_mock_check(blank_ids: list[int], answers: dict[int, str]) -> tuple[bool, str, list[CheckBlankFeedback]]:
    mock_rules = {
        1: {
            "pass_patterns": [r"^i\s*<=\s*n$", r"^n\s*>=\s*i$", r"^i\s*<\s*n\s*\+\s*1$"],
            "warn_patterns": [(r"^i\s*<\s*n$", "题目要求计算 1 到 n 之间（含 n），当 n 为偶数时 i < n 会漏掉边界 n。")],
            "retry_feedback": "检查循环边界条件，思考 i 恰好等于 n 时是否仍需进入循环。",
            "counterexample": "试试输入 n = 4：偶数 2 和 4 都应计入，总和应为 6。",
        },
        2: {
            "pass_patterns": [r"^i\s*%\s*2\s*==\s*0$", r"^0\s*==\s*i\s*%\s*2$", r"^!\s*\(\s*i\s*%\s*2\s*\)$"],
            "warn_patterns": [(r"i\s*%\s*2\s*=\s*0", "条件判断请使用双等号 ==，单等号 = 是赋值运算符。")],
            "retry_feedback": "利用取余运算符 % 判断整数 i 能否被 2 整除。",
            "counterexample": "代入 i = 3 与 i = 4 检验条件结果是否分别为假与真。",
        },
        3: {
            "pass_patterns": [r"^sum\s*\+=\s*i$", r"^sum\s*=\s*sum\s*\+\s*i$", r"^sum\s*=\s*i\s*\+\s*sum$"],
            "warn_patterns": [(r"^sum\s*=\s*i$", "直接赋值 sum = i 会覆盖之前的累加结果，而不是把 i 累加进去。")],
            "retry_feedback": "思考如何把当前偶数 i 叠加到已有总和 sum 上并存回 sum。",
            "counterexample": "输入 n = 4：i=2 后 sum=2，i=4 后 sum 应更新为 6 而不是 4。",
        },
    }
    return _evaluate_rule_based_check(mock_rules, blank_ids, answers)


async def call_provider_for_check(
    provider: ProviderConfig,
    system_prompt: str,
    chapter: str,
    selected_topics: list[dict[str, str]],
    excluded_topics: list[dict[str, str]],
    problem: str,
    skeleton_code: str,
    blank_ids: list[int],
    answers: dict[int, str],
    filled_code: str,
    compiler_diagnostics: list[str],
    timeout_seconds: float,
) -> tuple[bool, str, list[CheckBlankFeedback]]:
    client = AsyncOpenAI(
        api_key=provider.api_key,
        base_url=provider.base_url,
        timeout=timeout_seconds,
        max_retries=0,
    )
    ans_lines = "\n".join(f"- 空 {bid}: `{answers.get(bid, '').strip()}`" for bid in blank_ids)
    diag_block = (
        "\n【本地 C99 编译器只读诊断】：\n" + "\n".join(compiler_diagnostics)
        if compiler_diagnostics
        else ""
    )
    excluded_line = (
        f"【本章未勾选细则（严禁使用）】：{'、'.join(t['label'] for t in excluded_topics)}\n"
        if excluded_topics
        else ""
    )
    user_message = (
        "请执行【任务 A：苏格拉底式逐空核查（CHECK）】。\n"
        f"【当前章节】：{chapter}\n"
        f"【本章已勾选细则】：{'、'.join(t['label'] for t in selected_topics)}\n"
        f"{excluded_line}"
        f"【原题】：{problem}\n"
        f"【原始挖空骨架】：\n{skeleton_code}\n"
        f"【学生填写的各空答案】：\n{ans_lines}\n"
        f"【回填后的完整代码】：\n{filled_code}\n"
        f"{diag_block}\n"
        f"请严格返回包含 all_passed、summary、items（覆盖空位 {blank_ids}）的纯 JSON 对象，绝不泄露标准答案代码。"
    )
    completion = await client.chat.completions.create(
        model=provider.model,
        temperature=0.1,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
    )
    content = (completion.choices[0].message.content or "").strip()
    if not content:
        raise ValueError("核查模型返回为空")
    data = _extract_json_payload(content)
    raw_items = data.get("items") or []
    by_id: dict[int, CheckBlankFeedback] = {}
    for entry in raw_items:
        item = CheckBlankFeedback.model_validate(entry)
        if item.status not in {"pass", "warn", "retry"}:
            item.status = "retry"
        by_id[item.id] = item

    normalized: list[CheckBlankFeedback] = []
    for bid in blank_ids:
        if bid in by_id:
            normalized.append(by_id[bid])
        else:
            normalized.append(CheckBlankFeedback(id=bid, status="warn", feedback="模型未单独点评该空，建议结合导图再手算核对一次。"))

    all_passed = all(it.status != "retry" for it in normalized)
    summary = str(data.get("summary") or "").strip() or (
        "全部空位逻辑核查通过！可以尝试下方的同构迁移题巩固思路。"
        if all_passed
        else "部分空位还有待完善，请结合下方反例线索修改后再试。"
    )
    return all_passed, summary, normalized


async def call_provider_for_transfer(
    provider: ProviderConfig,
    system_prompt: str,
    chapter: str,
    selected_topics: list[dict[str, str]],
    excluded_topics: list[dict[str, str]],
    problem: str,
    previous_titles: list[str],
    timeout_seconds: float,
) -> TransferResponse:
    client = AsyncOpenAI(
        api_key=provider.api_key,
        base_url=provider.base_url,
        timeout=timeout_seconds,
        max_retries=0,
    )
    excluded_line = (
        f"【本章未勾选细则（严禁依赖）】：{'、'.join(t['label'] for t in excluded_topics)}\n"
        if excluded_topics
        else ""
    )
    avoid_line = (
        f"【请避开以下已出过的迁移题主题】：{'、'.join(previous_titles[-6:])}\n"
        if previous_titles
        else ""
    )
    user_message = (
        "请执行【任务 B：延申学习法同构迁移出题（TRANSFER）】。\n"
        f"【当前章节】：{chapter}\n"
        f"【本章已勾选细则】：{'、'.join(t['label'] for t in selected_topics)}\n"
        f"{excluded_line}"
        f"【学生刚练完的原题】：{problem}\n"
        f"{avoid_line}"
        "请生成一道保持核心思维同构、但场景或边界略有变化的新 C99 练习题，严格返回纯 JSON 对象。"
    )
    completion = await client.chat.completions.create(
        model=provider.model,
        temperature=0.5,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
    )
    content = (completion.choices[0].message.content or "").strip()
    if not content:
        raise ValueError("迁移出题模型返回为空")
    data = _extract_json_payload(content)
    title = str(data.get("title") or "").strip()
    new_problem = str(data.get("problem") or "").strip()
    if not title or not new_problem or len(new_problem) > MAX_PROBLEM_LENGTH:
        raise ValueError("迁移题字段不完整或超出字数限制")
    return TransferResponse(
        exercise_id=f"ai-{int(time.time() * 1000)}",
        source_mode="ai",
        source_label=f"AI 迁移出题 · {provider.model}",
        title=title,
        chapter=chapter,
        topics=[t["id"] for t in selected_topics],
        problem=new_problem,
        shared_skill=str(data.get("shared_skill") or "延续当前章节核心解题思维").strip(),
        variation_point=str(data.get("variation_point") or "更换题目场景并调整关键边界条件").strip(),
    )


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
app = FastAPI(title="C语起手式（C-Scaffold）", version=APP_VERSION)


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
            "service": "C语起手式（C-Scaffold）",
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


@app.get("/assets/mermaid.min.js", include_in_schema=False)
async def serve_mermaid() -> Any:
    library = resolve_resource("assets", "mermaid.min.js")
    if library.is_file():
        return FileResponse(library, media_type="text/javascript")
    return JSONResponse(status_code=404, content={"error": "NOT_FOUND"})


@app.get("/assets/tailwind.min.js", include_in_schema=False)
async def serve_tailwind() -> Any:
    library = resolve_resource("assets", "tailwind.min.js")
    if library.is_file():
        return FileResponse(library, media_type="text/javascript")
    return JSONResponse(status_code=404, content={"error": "NOT_FOUND"})


@app.get("/assets/highlight.min.js", include_in_schema=False)
async def serve_highlight() -> Any:
    library = resolve_resource("assets", "highlight.min.js")
    if library.is_file():
        return FileResponse(library, media_type="text/javascript")
    return JSONResponse(status_code=404, content={"error": "NOT_FOUND"})


@app.get("/api/health")
async def health_check() -> dict[str, Any]:
    providers = get_configured_providers()
    skills_dir = resolve_resource("skills")
    skills_ready = all((skills_dir / name).is_file() for name in SKILL_FILES)
    _p_key, p_url, p_model = _get_effective_primary()
    return {
        "service": "c-scaffold",
        "status": "ok",
        "version": APP_VERSION,
        "mock_mode": _is_mock_mode(),
        "timeout_seconds": _get_timeout_seconds(),
        "configured_providers": [p.name for p in providers],
        "primary_preset": _infer_preset(p_url),
        "primary_model": p_model,
        "primary_label": _provider_display_label(p_url, p_model),
        "primary_requires_key": not _is_keyless_url(p_url),
        "is_free_public_channel": _infer_preset(p_url) == "pollinations",
        "default_transfer_mode": _get_default_transfer_mode(),
        "skills_ready": skills_ready,
    }


@app.get("/api/config")
async def get_api_config() -> dict[str, Any]:
    """返回脱敏后的当前模型 API 配置与内置免费预设列表（绝不下发明文密钥）。"""
    return _build_sanitized_config()


@app.post("/api/config")
async def update_api_config(payload: ConfigUpdateRequest) -> JSONResponse:
    """更新并持久化主通道 API 配置或一键恢复免费默认通道（即时热生效，无需重启）。"""
    if payload.reset_default:
        _persist_env_updates(
            {
                "PRIMARY_API_KEY": DEFAULT_FREE_API_KEY,
                "PRIMARY_BASE_URL": DEFAULT_FREE_BASE_URL,
                "PRIMARY_MODEL": DEFAULT_FREE_MODEL,
                "MOCK_MODE": "false",
            }
        )
        logger.info("已恢复默认免费通道: %s (%s)", DEFAULT_FREE_BASE_URL, DEFAULT_FREE_MODEL)
        return JSONResponse(content={"saved": True, "config": _build_sanitized_config()})

    base_url = _sanitize_env_value(payload.base_url)
    model = _sanitize_env_value(payload.model)

    if not payload.mock_mode:
        if not base_url or not (base_url.startswith("http://") or base_url.startswith("https://")):
            return JSONResponse(
                status_code=400,
                content={
                    "error": "INVALID_BASE_URL",
                    "message": "Base URL 必须以 http:// 或 https:// 开头。",
                },
            )
        if not model:
            return JSONResponse(
                status_code=400,
                content={
                    "error": "INVALID_MODEL",
                    "message": "请填写模型名称（例如 openai-fast、glm-4-flash、Qwen/Qwen3-8B）。",
                },
            )

    prev_key, prev_url, _prev_model = _get_effective_primary()
    keyless = _is_keyless_url(base_url)

    if payload.clear_api_key:
        next_key = (
            ("ollama" if "localhost" in base_url or "127.0.0.1" in base_url else DEFAULT_FREE_API_KEY)
            if keyless
            else ""
        )
    elif payload.api_key is not None and payload.api_key.strip():
        next_key = _sanitize_env_value(payload.api_key)
    elif keyless:
        next_key = "ollama" if "localhost" in base_url or "127.0.0.1" in base_url else DEFAULT_FREE_API_KEY
    else:
        # 仅在同主机下保留既有真实 Key，切换到了不同收费/免费平台时不把旧平台的 Key 串过去
        same_host = (urlparse(base_url).hostname or "").lower() == (urlparse(prev_url).hostname or "").lower()
        next_key = prev_key if (same_host and prev_key not in PLACEHOLDER_KEYS | {DEFAULT_FREE_API_KEY, "ollama"}) else ""

    if not payload.mock_mode and not keyless and next_key in PLACEHOLDER_KEYS:
        return JSONResponse(
            status_code=400,
            content={
                "error": "MISSING_API_KEY",
                "message": "该通道需要填写 API Key（若暂不填 Key，可选择 Pollinations 免 Key 免费通道或开启离线演示模式）。",
            },
        )

    updates: dict[str, str] = {
        "MOCK_MODE": "true" if payload.mock_mode else "false",
    }
    if base_url:
        updates["PRIMARY_BASE_URL"] = base_url
    if model:
        updates["PRIMARY_MODEL"] = model
    updates["PRIMARY_API_KEY"] = next_key

    _persist_env_updates(updates)
    logger.info("已更新 API 配置: base_url=%s, model=%s, mock=%s", base_url, model, payload.mock_mode)
    return JSONResponse(content={"saved": True, "config": _build_sanitized_config()})


@app.post("/api/config/test")
async def test_api_config(payload: ConfigTestRequest) -> JSONResponse:
    """轻量测试目标 OpenAI 兼容通道连通性，返回延迟与清晰中文诊断。"""
    saved_key, saved_url, saved_model = _get_effective_primary()
    base_url = _sanitize_env_value(payload.base_url) or saved_url
    model = _sanitize_env_value(payload.model) or saved_model

    if not base_url or not (base_url.startswith("http://") or base_url.startswith("https://")):
        return JSONResponse(status_code=400, content={"ok": False, "message": "Base URL 格式无效，请以 http:// 或 https:// 开头。"})
    if not model:
        return JSONResponse(status_code=400, content={"ok": False, "message": "请先填写模型名称。"})

    keyless = _is_keyless_url(base_url)
    if payload.api_key is not None and payload.api_key.strip():
        api_key = _sanitize_env_value(payload.api_key)
    elif keyless:
        api_key = "ollama" if "localhost" in base_url or "127.0.0.1" in base_url else DEFAULT_FREE_API_KEY
    else:
        same_host = (urlparse(base_url).hostname or "").lower() == (urlparse(saved_url).hostname or "").lower()
        api_key = saved_key if (same_host and saved_key not in PLACEHOLDER_KEYS | {DEFAULT_FREE_API_KEY, "ollama"}) else ""

    if not keyless and api_key in PLACEHOLDER_KEYS:
        return JSONResponse(status_code=400, content={"ok": False, "message": "请先输入该平台的 API Key 再测试连接。"})

    t0 = time.perf_counter()
    try:
        client = AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=12.0, max_retries=0)
        completion = await client.chat.completions.create(
            model=model,
            max_tokens=16,
            temperature=0,
            messages=[{"role": "user", "content": "Reply with OK"}],
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)
        reply = (completion.choices[0].message.content or "").strip()
        return JSONResponse(
            content={
                "ok": True,
                "latency_ms": latency_ms,
                "message": f"连接成功（{latency_ms} ms，模型 {model} 响应正常）" + (f"：{reply[:24]}" if reply else ""),
            }
        )
    except Exception as exc:
        latency_ms = int((time.perf_counter() - t0) * 1000)
        err_text = str(exc)
        low = err_text.lower()
        if "401" in err_text or "authentication" in low or "invalid api key" in low or "incorrect api key" in low:
            msg = "认证失败 (401)：API Key 无效或已过期，请检查密钥是否完整复制。"
        elif "402" in err_text or "429" in err_text or "free_limit" in low or "rate limit" in low:
            msg = "触发限频 (402/429)：公共免费通道约每 45 秒限 1 次，稍候重试或切换智谱 glm-4-flash 等免费个人 Key。"
        elif "404" in err_text or "model_not_found" in low or "not found" in low:
            msg = f"接口或模型不存在 (404)：请核对 Base URL 与模型名「{model}」是否匹配。"
        elif "timeout" in low or "timed out" in low:
            msg = "连接超时（>12s）：请检查网络连接或代理设置。"
        elif "connect" in low or "connection" in low:
            msg = "无法建立连接：请检查 Base URL 地址；如使用本地 Ollama，请确认 Ollama 服务已启动。"
        else:
            msg = f"连接失败（{type(exc).__name__}）：{err_text[:140]}"
        return JSONResponse(content={"ok": False, "latency_ms": latency_ms, "message": msg})


@app.get("/api/chapters")
async def list_chapters() -> dict[str, Any]:
    return {
        "textbook": TEXTBOOK_TITLE,
        "chapters": VALID_CHAPTERS,
        "chapter_details": list(CHAPTER_DEFINITIONS),
        "max_length": MAX_PROBLEM_LENGTH,
    }


@app.get("/api/practice-cases")
async def list_practice_cases() -> list[dict[str, Any]]:
    return [
        {
            "label": case["label"],
            "chapter": case["chapter"],
            "problem": case["problem"],
            "required_topics": list(case.get("required_topics", [])),
        }
        for case in PRACTICE_CASES
    ]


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
                "message": f"请选择有效的《C语言程序设计（第4版）》章节（可选：{' / '.join(VALID_CHAPTERS)}）。",
            },
        )

    try:
        selected_topics, excluded_topics = resolve_selected_topics(chapter, payload.selected_topics)
    except ValueError as exc:
        err_key = str(exc)
        if err_key == "EMPTY_TOPICS":
            return JSONResponse(
                status_code=400,
                content={
                    "error": "EMPTY_TOPICS",
                    "message": "请至少勾选当前章节的 1 项已学细则，再点击生成。",
                },
            )
        return JSONResponse(
            status_code=400,
            content={
                "error": "INVALID_TOPICS",
                "message": "所选细则不属于当前章节，请刷新页面或重新勾选。",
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

    # 内置练习在联网和离线模式下共用同一份脚手架（需满足所需细则均已勾选）。
    selected_topic_ids = {t["id"] for t in selected_topics}
    for case in PRACTICE_CASES:
        required_topics = set(case.get("required_topics", []))
        if chapter == case["chapter"] and problem == case["problem"] and required_topics.issubset(selected_topic_ids):
            result = ScaffoldResponse(
                rejected=False,
                variables=case["variables"],
                mermaid=case["mermaid"],
                fallback_steps=case["fallback_steps"],
                skeleton_code=case["skeleton_code"],
                blanks=[BlankItem(id=i, hint=hint) for i, hint in enumerate(case["hints"], 1)],
            )
            return JSONResponse(
                content=result.model_dump(),
                headers={"X-Provider-Used": "practice", "X-Attempts": "1"},
            )

    # ---------- 离线演示开关 ----------
    if _is_mock_mode():
        mock_resp = build_mock_response(chapter, problem)
        return JSONResponse(
            content=mock_resp.model_dump(),
            headers={"X-Provider-Used": "mock", "X-Attempts": "1"},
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
    saw_rate_limit = False
    saw_auth_error = False
    saw_timeout = False
    saw_invalid_output = False
    quality_error_detail = ""
    errors: list[str] = []

    for provider in providers:
        # 公共免费 Pollinations 通道存在 45s 频控，不做同通道二次重试以免撞 429；其他通道遇到格式/质量问题自动做 1 次定向纠错重试
        max_attempts = 1 if _infer_preset(provider.base_url) == "pollinations" else 2
        repair_feedback = ""

        for attempt in range(1, max_attempts + 1):
            try:
                logger.info(
                    "尝试调用通道 [%s] (model=%s, timeout=%ss, attempt=%d/%d)",
                    provider.name,
                    provider.model,
                    timeout_seconds,
                    attempt,
                    max_attempts,
                )
                call_kwargs: dict[str, Any] = {
                    "provider": provider,
                    "system_prompt": system_prompt,
                    "chapter": chapter,
                    "problem": problem,
                    "timeout_seconds": timeout_seconds,
                    "selected_topics": selected_topics,
                    "excluded_topics": excluded_topics,
                }
                if repair_feedback:
                    call_kwargs["repair_feedback"] = repair_feedback
                result = await call_single_provider(**call_kwargs)
                return JSONResponse(
                    content=result.model_dump(),
                    headers={
                        "X-Provider-Used": provider.name,
                        "X-Model-Used": provider.model,
                        "X-Attempts": str(attempt),
                    },
                )
            except LeakageInterceptError as exc:
                saw_leakage = True
                logger.warning("通道 [%s] 触发二次防泄密拦截: %s", provider.name, exc)
                errors.append(f"{provider.name}: leakage_intercepted")
                break
            except ScaffoldQualityError as exc:
                quality_error_detail = str(exc)
                logger.warning(
                    "通道 [%s] 第 %d 次输出未通过硬质量校验: %s",
                    provider.name,
                    attempt,
                    exc,
                )
                errors.append(f"{provider.name}: quality_guard")
                if attempt < max_attempts:
                    repair_feedback = quality_error_detail
                    continue
                break
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                saw_invalid_output = True
                logger.warning(
                    "通道 [%s] 第 %d 次 JSON 契约解析失败: %s",
                    provider.name,
                    attempt,
                    exc,
                )
                errors.append(f"{provider.name}: invalid_json")
                if attempt < max_attempts:
                    repair_feedback = "上一次返回不是合法的 7 字段纯 JSON 对象，请仅输出严格合法的 JSON，避免多余说明或未转义符号。"
                    continue
                break
            except Exception as exc:
                err_str = str(exc)
                low = err_str.lower()
                if "402" in err_str or "429" in err_str or "free_limit" in low or "rate limit" in low:
                    saw_rate_limit = True
                elif "401" in err_str or "authentication" in low or "invalid api key" in low:
                    saw_auth_error = True
                elif isinstance(exc, TimeoutError) or "timeout" in low or "timed out" in low:
                    saw_timeout = True
                logger.warning("通道 [%s] 调用失败或超时，准备切换备通道: %s", provider.name, exc)
                errors.append(f"{provider.name}: {type(exc).__name__}")
                break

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

    if saw_rate_limit:
        logger.warning("模型通道触发频率限制: %s", "; ".join(errors))
        return JSONResponse(
            status_code=429,
            content={
                "error": "RATE_LIMITED",
                "message": "公共免费通道触发了频率限制（约每 45 秒 1 次）。请稍候再试，或点击右上角「API 接入」一键切换智谱 glm-4-flash / 硅基流动等免费个人 Key。",
            },
        )

    if saw_auth_error:
        logger.warning("模型通道认证失败: %s", "; ".join(errors))
        return JSONResponse(
            status_code=503,
            content={
                "error": "AUTH_FAILED",
                "message": "当前 API 密钥无效或无权访问该模型。请点击右上角「API 接入」核对密钥，或恢复免 Key 免费默认通道。",
            },
        )

    if quality_error_detail:
        logger.warning("模型输出未通过硬质量校验: %s (%s)", quality_error_detail, "; ".join(errors))
        return JSONResponse(
            status_code=422,
            content={
                "error": "QUALITY_GUARD_INTERCEPTED",
                "message": (
                    f"本次模型生成结果未通过教学质量校验（非网络故障）：{quality_error_detail}\n"
                    "建议直接点击「重新生成」再试一次；若使用公共免费轻量模型仍不稳定，可在右上角「API 接入」切换智谱 glm-4-flash 或 DeepSeek。"
                ),
            },
        )

    if saw_invalid_output:
        logger.warning("模型输出格式不合格: %s", "; ".join(errors))
        return JSONResponse(
            status_code=502,
            content={
                "error": "INVALID_MODEL_OUTPUT",
                "message": (
                    "本次模型未按 7 字段规范格式返回内容（并非断网或通道故障）。\n"
                    "建议点击「重新生成」，或将题干中的特殊符号（如 π）改写为 3.14159、简化长括号补充说明后再试。"
                ),
            },
        )

    if saw_timeout:
        logger.warning("模型通道响应超时: %s", "; ".join(errors))
        return JSONResponse(
            status_code=504,
            content={
                "error": "TIMEOUT",
                "message": (
                    f"模型响应超时（超过 {int(timeout_seconds)} 秒未返回完整内容）。\n"
                    "建议点击「重新生成」重试，或在右上角「API 接入」切换响应更快的国内通道（如智谱 glm-4-flash）。"
                ),
            },
        )

    logger.error("所有模型通道均失败: %s", "; ".join(errors))
    return JSONResponse(
        status_code=503,
        content={
            "error": "ALL_PROVIDERS_FAILED",
            "message": "无法连接到当前 AI 通道，请检查网络或代理设置，也可以点击右上角「API 接入」切换通道或开启离线演示模式。",
        },
    )


@app.post("/api/check", response_model=CheckResponse)
async def check_filled_blanks(payload: CheckRequest) -> JSONResponse:
    """Web 端在线填空提交核查：L1 本地静态预检 + L2 可选本机 gcc 体检 + L3 内置规则/AI 苏格拉底核查。"""
    chapter = payload.chapter.strip()
    problem = payload.problem.strip()
    skeleton_code = payload.skeleton_code

    if chapter not in VALID_CHAPTERS:
        return JSONResponse(status_code=400, content={"error": "INVALID_CHAPTER", "message": "请选择有效的已学章节。"})
    try:
        selected_topics, excluded_topics = resolve_selected_topics(chapter, payload.selected_topics)
    except ValueError:
        return JSONResponse(status_code=400, content={"error": "INVALID_TOPICS", "message": "请至少勾选当前章节的 1 项有效细则。"})

    blank_ids = _extract_blank_ids_from_skeleton(skeleton_code)
    if not blank_ids:
        return JSONResponse(status_code=400, content={"error": "NO_BLANKS", "message": "未检测到可核查的骨架空位，请先生成思维脚手架。"})

    answers: dict[int, str] = {}
    for bid in blank_ids:
        raw_val = payload.answers.get(str(bid), "")
        answers[bid] = raw_val.strip() if isinstance(raw_val, str) else ""

    # L1 本地 0-Token 预检：空填、C++ 混入、明显括号/引号未闭合
    precheck_items: list[CheckBlankFeedback] = []
    precheck_failed = False
    for bid in blank_ids:
        ans = answers[bid]
        if not ans:
            precheck_failed = True
            precheck_items.append(
                CheckBlankFeedback(id=bid, status="retry", feedback="这一空还没有填写内容，先写下你的想法再核查。")
            )
        elif re.search(r"\b(?:std\s*::|cout|cin|using\s+namespace)\b", ans):
            precheck_failed = True
            precheck_items.append(
                CheckBlankFeedback(id=bid, status="retry", feedback="检测到 C++ 语法，本题需严格使用 C99 写法。")
            )
        elif not _has_balanced_delimiters(ans):
            precheck_failed = True
            precheck_items.append(
                CheckBlankFeedback(id=bid, status="retry", feedback="括号或引号没有成对闭合，先检查一下符号配对。")
            )
        else:
            precheck_items.append(CheckBlankFeedback(id=bid, status="pass", feedback="格式完整，待进一步语义核查。"))

    filled_code = _fill_skeleton_code(skeleton_code, answers)
    if precheck_failed:
        empty_count = sum(1 for it in precheck_items if it.status == "retry")
        resp = CheckResponse(
            all_passed=False,
            summary=f"有 {empty_count} 处空位未通过基础格式预检，请补全或修正后再提交核查。",
            items=precheck_items,
            filled_code=filled_code,
            check_source="precheck",
        )
        return JSONResponse(content=resp.model_dump(), headers={"X-Check-Source": "precheck"})

    # L2 可选本地 gcc/clang 只读语法体检（无编译器则无缝跳过）
    compiler_checked, compiler_name, compiler_diags = _run_local_c_syntax_check(filled_code)

    # L3-1 内置常见卡点练习：走确定性规则核查（零 Token、零限频、精准反例）
    for case in PRACTICE_CASES:
        if chapter == case["chapter"] and problem == case["problem"] and case.get("check_rules"):
            all_passed, summary, items = _evaluate_rule_based_check(case["check_rules"], blank_ids, answers)
            resp = CheckResponse(
                all_passed=all_passed,
                summary=summary,
                items=items,
                filled_code=filled_code,
                check_source="practice-rule",
                compiler_checked=compiler_checked,
                compiler_name=compiler_name,
                compiler_diagnostics=compiler_diags,
            )
            return JSONResponse(content=resp.model_dump(), headers={"X-Check-Source": "practice-rule"})

    # L1.5 C99 常见低级陷阱 0-Token 静态扫描（对自定义/AI 题无需 gcc 即可即时拦截典型语法逻辑坑）
    pitfall_items: list[CheckBlankFeedback] = []
    pitfall_hit = False
    for bid in blank_ids:
        hit = _detect_c99_static_pitfall(skeleton_code, bid, answers[bid], all_answers=answers)
        if hit:
            pitfall_hit = True
            fb_msg, ce_msg = hit
            pitfall_items.append(
                CheckBlankFeedback(id=bid, status="retry", feedback=fb_msg, counterexample=ce_msg)
            )
        else:
            pitfall_items.append(
                CheckBlankFeedback(id=bid, status="pass", feedback="静态体检未发现常见语法陷阱。")
            )
    if pitfall_hit:
        bad_ids = [it.id for it in pitfall_items if it.status == "retry"]
        bad_str = "、".join(f"空 {i}" for i in bad_ids)
        resp = CheckResponse(
            all_passed=False,
            summary=f"L1 静态体检在 {bad_str} 检测到 C99 高频易错陷阱，先按下方提示修正后再提交核查（0 Token）。",
            items=pitfall_items,
            filled_code=filled_code,
            check_source="precheck",
            compiler_checked=compiler_checked,
            compiler_name=compiler_name,
            compiler_diagnostics=compiler_diags,
        )
        return JSONResponse(content=resp.model_dump(), headers={"X-Check-Source": "precheck"})

    # L3-2 离线演示模式
    if _is_mock_mode():
        all_passed, summary, items = _evaluate_mock_check(blank_ids, answers)
        resp = CheckResponse(
            all_passed=all_passed,
            summary=summary,
            items=items,
            filled_code=filled_code,
            check_source="mock",
            compiler_checked=compiler_checked,
            compiler_name=compiler_name,
            compiler_diagnostics=compiler_diags,
        )
        return JSONResponse(content=resp.model_dump(), headers={"X-Check-Source": "mock"})

    # L3-3 真实大模型苏格拉底核查
    try:
        system_prompt = load_check_transfer_prompt()
    except FileNotFoundError as exc:
        return JSONResponse(status_code=503, content={"error": "SKILLS_MISSING", "message": str(exc)})

    providers = get_configured_providers()
    if not providers:
        return JSONResponse(status_code=503, content={"error": "NO_PROVIDER_CONFIGURED", "message": "尚未配置可用的大模型 API 通道。"})

    timeout_seconds = _get_timeout_seconds()
    saw_rate_limit = False
    saw_timeout = False
    saw_invalid = False
    for provider in providers:
        try:
            all_passed, summary, items = await call_provider_for_check(
                provider=provider,
                system_prompt=system_prompt,
                chapter=chapter,
                selected_topics=selected_topics,
                excluded_topics=excluded_topics,
                problem=problem,
                skeleton_code=skeleton_code,
                blank_ids=blank_ids,
                answers=answers,
                filled_code=filled_code,
                compiler_diagnostics=compiler_diags,
                timeout_seconds=timeout_seconds,
            )
            advisory = (
                "当前使用公共免费轻量通道，复杂语义批改偶有波动；推荐在右上角「API 接入」切换智谱 glm-4-flash 或 DeepSeek 获得更稳定核查。"
                if _infer_preset(provider.base_url) == "pollinations"
                else ""
            )
            resp = CheckResponse(
                all_passed=all_passed,
                summary=summary,
                items=items,
                filled_code=filled_code,
                check_source="ai",
                compiler_checked=compiler_checked,
                compiler_name=compiler_name,
                compiler_diagnostics=compiler_diags,
                model_advisory=advisory,
            )
            return JSONResponse(
                content=resp.model_dump(),
                headers={"X-Check-Source": provider.name, "X-Model-Used": provider.model},
            )
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            saw_invalid = True
            logger.warning("核查通道 [%s] 输出格式解析失败: %s", provider.name, exc)
        except Exception as exc:
            err_str = str(exc)
            low = err_str.lower()
            if "402" in err_str or "429" in err_str or "free_limit" in low or "rate limit" in low:
                saw_rate_limit = True
            elif isinstance(exc, TimeoutError) or "timeout" in low or "timed out" in low:
                saw_timeout = True
            logger.warning("核查通道 [%s] 调用失败: %s", provider.name, exc)

    if saw_rate_limit:
        return JSONResponse(
            status_code=429,
            content={"error": "RATE_LIMITED", "message": "公共免费通道触发限频（约 45 秒 1 次），稍候重试或切换智谱 glm-4-flash / DeepSeek。"},
        )
    if saw_timeout:
        return JSONResponse(
            status_code=504,
            content={"error": "TIMEOUT", "message": f"核查响应超时（>{int(timeout_seconds)}s），请重试或切换响应更快的通道。"},
        )
    if saw_invalid:
        return JSONResponse(
            status_code=502,
            content={"error": "INVALID_MODEL_OUTPUT", "message": "模型本次未按核查 JSON 规范返回，请再点一次「提交核查」重试。"},
        )
    return JSONResponse(
        status_code=503,
        content={"error": "ALL_PROVIDERS_FAILED", "message": "无法连接当前 AI 通道完成语义核查，请检查网络或切换通道。"},
    )


@app.post("/api/transfer", response_model=TransferResponse)
async def generate_transfer_problem(payload: TransferRequest) -> JSONResponse:
    """延申学习法同构迁移出题：支持可控双模式（课本习题 / AI 出题），免费公共通道默认课本习题，其他模型默认 AI 出题。"""
    chapter = payload.chapter.strip()
    problem = payload.problem.strip()
    req_mode = (payload.mode or "auto").strip().lower()

    if chapter not in VALID_CHAPTERS:
        return JSONResponse(status_code=400, content={"error": "INVALID_CHAPTER", "message": "请选择有效的已学章节。"})
    if req_mode not in {"auto", "textbook", "ai"}:
        return JSONResponse(status_code=400, content={"error": "INVALID_MODE", "message": "迁移题来源仅支持 auto / textbook / ai。"})
    try:
        selected_topics, excluded_topics = resolve_selected_topics(chapter, payload.selected_topics)
    except ValueError:
        return JSONResponse(status_code=400, content={"error": "INVALID_TOPICS", "message": "请至少勾选当前章节的 1 项有效细则。"})

    effective_mode = _get_default_transfer_mode() if req_mode == "auto" else req_mode
    selected_ids = {t["id"] for t in selected_topics}

    # 模式 1：课本习题（《C语言程序设计（第4版）》何钦铭/颜晖真实习题库，零 Token 瞬时响应）
    if effective_mode == "textbook":
        picked = pick_textbook_transfer_exercise(
            chapter=chapter,
            selected_topic_ids=selected_ids,
            current_problem=problem,
            exclude_ids=payload.exclude_ids,
        )
        advisory = (
            "当前为免费公共通道/演示模式，已默认优先推荐《C语言程序设计（第4版）》课本习题；你也可以随时切换为「AI 出题」。"
            if (_is_free_public_channel() or _is_mock_mode()) and req_mode == "auto"
            else ""
        )
        resp = TransferResponse(**picked, model_advisory=advisory)
        return JSONResponse(content=resp.model_dump(), headers={"X-Transfer-Mode": "textbook"})

    # 模式 2：AI 出题（离线 Mock 兜底）
    if _is_mock_mode():
        picked = pick_textbook_transfer_exercise(
            chapter=chapter,
            selected_topic_ids=selected_ids,
            current_problem=problem,
            exclude_ids=payload.exclude_ids,
        )
        resp = TransferResponse(
            exercise_id=f"mock-ai-{picked['exercise_id']}",
            source_mode="ai",
            source_label="AI 迁移出题（离线演示）",
            title=f"{picked['title']}（变式）",
            chapter=chapter,
            topics=picked["topics"],
            problem=picked["problem"],
            shared_skill=picked["shared_skill"],
            variation_point=picked["variation_point"],
            model_advisory="当前处于离线演示模式，已展示同构变式示例；接入真实模型后将按当前题干实时生成新题。",
        )
        return JSONResponse(content=resp.model_dump(), headers={"X-Transfer-Mode": "ai-mock"})

    # 模式 2：真实大模型延申迁移出题
    try:
        system_prompt = load_check_transfer_prompt()
    except FileNotFoundError as exc:
        return JSONResponse(status_code=503, content={"error": "SKILLS_MISSING", "message": str(exc)})

    providers = get_configured_providers()
    if not providers:
        return JSONResponse(status_code=503, content={"error": "NO_PROVIDER_CONFIGURED", "message": "尚未配置可用的大模型 API 通道。"})

    timeout_seconds = _get_timeout_seconds()
    saw_rate_limit = False
    saw_timeout = False
    for provider in providers:
        try:
            transfer_resp = await call_provider_for_transfer(
                provider=provider,
                system_prompt=system_prompt,
                chapter=chapter,
                selected_topics=selected_topics,
                excluded_topics=excluded_topics,
                problem=problem or f"请围绕{chapter}的核心知识点出一道练习题。",
                previous_titles=payload.previous_titles,
                timeout_seconds=timeout_seconds,
            )
            if _infer_preset(provider.base_url) == "pollinations":
                transfer_resp.model_advisory = "公共免费通道存在限频且出题稳定性有限，也可以一键切换至「课本习题」零延迟练习。"
            return JSONResponse(
                content=transfer_resp.model_dump(),
                headers={"X-Transfer-Mode": "ai", "X-Provider-Used": provider.name, "X-Model-Used": provider.model},
            )
        except Exception as exc:
            err_str = str(exc)
            low = err_str.lower()
            if "402" in err_str or "429" in err_str or "free_limit" in low or "rate limit" in low:
                saw_rate_limit = True
            elif isinstance(exc, TimeoutError) or "timeout" in low or "timed out" in low:
                saw_timeout = True
            logger.warning("迁移出题通道 [%s] 失败: %s", provider.name, exc)

    if saw_rate_limit:
        return JSONResponse(
            status_code=429,
            content={"error": "RATE_LIMITED", "message": "公共免费通道触发限频，建议先切至「课本习题」或配置智谱/DeepSeek 个人 Key。"},
        )
    if saw_timeout:
        return JSONResponse(
            status_code=504,
            content={"error": "TIMEOUT", "message": "AI 迁移出题超时，可重试或一键切换至「课本习题」模式。"},
        )
    return JSONResponse(
        status_code=502,
        content={"error": "TRANSFER_FAILED", "message": "AI 迁移出题暂时未成功，可点重试或切换至「课本习题」模式。"},
    )


@app.post("/api/v2/syntax-check", response_model=SyntaxCheckResponse)
async def syntax_check_v2_placeholder(_payload: SyntaxCheckRequest) -> JSONResponse:
    """V2.0 预留扩展接口：后续用于接收学生填空后的 C 源码并调用本地 `gcc -fsyntax-only` 做只读语法体检。"""
    return JSONResponse(
        status_code=501,
        content={
            "passed": False,
            "diagnostics": [],
            "note": "该接口为 V2.0（在线填空 + 本地 gcc -fsyntax-only 语法体检）预留，当前版本暂不执行编译命令。",
        },
    )
