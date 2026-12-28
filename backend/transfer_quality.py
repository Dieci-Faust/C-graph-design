"""迁移题的保守难度检查。只根据原题与实际题意做判断，不把模型自评当作证明。"""
from __future__ import annotations

import re


def _pattern(expr: str) -> re.Pattern[str]:
    return re.compile(expr, re.ASCII | re.IGNORECASE)


# 把常用同义表达归入同一任务。只在操作清晰时提示保留原操作，避免把题面原文拼成指令。
_OPERATIONS = {
    "累加求和": _pattern(r"累加|求和|总和|之和|合计|求.{0,12}的和|整数和|奇数和|偶数和"),
    "计算差值": _pattern(r"相减|减去|作差|求差|差值|差额|之差|减法"),
    "比较并更新最值": _pattern(r"最值|最[高低]|最[大小](?!公)(?:值|数|元素|项|成绩|价格|的|者)"),
    "计算平均值": _pattern(r"平均|均值"),
    "累乘求积": _pattern(r"累乘|求积|乘积|之积"),
}

# 新增这些算法或数据结构，即使语法仍在同一章，也会增加独立的解题步骤。
_EXTRA_TASKS = tuple(map(_pattern, (
    r"(?<!元)素数|质数|素因子|质因[子数]|\bprime(?:s| number)?\b",
    r"公约数|公因数|辗转相除|欧几里得算法|\bgcd\b",
    r"公倍数|\blcm\b",
    r"排序|冒泡法|按.{0,8}(?:升序|降序)|从[大小]到[小大](?:排列|输出)|较[大小](?:值|数|的数).{0,8}(?:放在|排在|在前|在后)",
    r"折半查找|二分查找|二分搜索",
    r"回文", r"水仙花数", r"完美数|完全数",
    r"阶乘", r"斐波那契|斐波纳契|fibonacci",
    r"绝对值最[大小]|最[大小]绝对值",
    r"递归", r"双重循环|嵌套循环|两层循环|多重循环",
    r"链表", r"动态(?:分配|内存)|\b(?:malloc|calloc|realloc)\b",
)))

_ARRAY = r"维\s*(?:整型|整数|实数|浮点[型数]?|静态|int|float|double)?\s*数组"

# 第一列是最早可用的章号或细则。此前章节不能使用；若恰为本章则还需声明该细则。
_REQUIRES = (
    ("3.3", _pattern(r"\bswitch\b")),
    ("4.2", _pattern(r"\bdo[\s.…-]*while\b")),
    ("4.3", _pattern(r"\bcontinue\b")),
    ("4.4-4.5", _pattern(r"双重循环|嵌套循环|两层循环|多重循环")),
    ("5", _pattern(r"自定义函数|定义.{0,8}函数|编写.{0,8}函数")),
    ("5.2", _pattern(r"\bvoid\b\s*(?:函数|[a-z_]\w*\s*\()|无返回值函数|不返回.{0,4}的函数")),
    ("5.3", _pattern(r"静态局部变量|全局变量|\bstatic\b")),
    ("7", _pattern(r"数组|矩阵")),
    ("7.1", _pattern(rf"一{_ARRAY}")),
    ("7.2", _pattern(rf"二{_ARRAY}|矩阵")),
    ("7.3", _pattern(r"字符数组|字符串(?:处理|操作|比较|拼接|长度)|\bstr(?:len|cmp|cpy|cat)\b")),
    ("8", _pattern(r"指针|解引用")),
    ("8.5", _pattern(r"动态(?:分配|内存)|\b(?:malloc|calloc|realloc)\b")),
    ("9", _pattern(r"结构体|\bstruct\b")),
    ("10.2", _pattern(r"递归")),
    ("10.3", _pattern(r"宏定义|带参宏|条件编译|#define\b")),
    ("11.1", _pattern(r"二级指针|指针数组")),
    ("11.3", _pattern(r"链表")),
    ("12", _pattern(r"(?<!头)文件(?:读写|操作)|(?:打开|读入|写入|读取|写到).{0,6}文件|\bf(?:open|close|scanf|printf)\b")),
    ("12.2", _pattern(r"二进制文件|随机定位|\bf(?:seek|read|write|tell)\b")),
)


def _requirements(text: str) -> str:
    # “不允许排序，直接遍历”中的排序不是新增任务。句子换行或遇标点后继续检查。
    return re.sub(r"(?:不得|禁止|不允许|不使用|不用|无需|不要|不需要|不必|不能使用|避免)[^，,。；;！!\n]*",
                  "", text.replace("非递归", ""))


def _operations(text: str) -> set[str]:
    return {label for label, pattern in _OPERATIONS.items() if pattern.search(text)}


def _structures(text: str) -> set[str]:
    return {m.lower() for m in re.findall(r"\b(?:do-while|while|switch|for)\b", text, re.I | re.ASCII)}


def focused_transfer_prompt(prompt: str, chapter: str) -> str:
    """轻量模型只看任务 B、安全要求及本章规则，防止照搬示例题。自定义结构保持原样。"""
    tasks, heading, syllabus = prompt.partition("# 大一 C99 分章节语法白名单")
    safety, task_a, rest = tasks.partition("## 任务 A")
    _, task_b, transfer = rest.partition("## 任务 B")
    if not (task_a and task_b and syllabus):
        return prompt
    sections = re.split(r"(?m)(?=^## 第\d+章 )", heading + syllabus)
    current = next((s for s in sections[1:] if s.startswith(f"## {chapter}\n")), None)
    if not current:
        return prompt
    transfer = re.sub(r"(?ms)^```json\s.*?^```\s*$", "", transfer)
    return "\n".join((safety, sections[0], current, task_b + transfer))


# 仅识别题面中明确写出的定量输入。不从循环次数、分数区间或输出字符猜测输入类型。
_COUNTED_INPUT = _pattern(
    r"(?:输入|读取|读入|键入|共)\s*([0-9]{1,4}|[一二两三四五六七八九十])\s*个"
    r"[^个，,。；;：:\n]{0,16}?(整数|字符|实数|小数|浮点数)(?!串|数组)"
)
_CARDINAL = {word: n for n, word in enumerate("零一二三四五六七八九十")}
_CARDINAL["两"] = 2
_LIMITS = _pattern(
    r"(?<![不未!])([<>]=?|[≥≤]|[大小高低]于(?:或?等于)?|至多|至少|超过|不满|不[大小高低少多]于|不超过)"
    r"\s*(-?\d+(?:\.\d+)?)(?![.eE\d])"
)


def _input_shape(text: str) -> tuple[int, str] | None:
    mentions = _COUNTED_INPUT.findall(text.partition("输出")[0])
    if len(mentions) != 1:
        return None
    count, kind = mentions[0]
    return (int(count) if count.isascii() else _CARDINAL[count],
            "实数" if kind in {"浮点数", "小数"} else kind)


def _tier_limits(text: str) -> list[str]:
    if not re.search(r"否则|其余|其他|分档|等级|分级|区间|分段", text):
        return []
    limits = list(dict.fromkeys(m.group(2) for m in _LIMITS.finditer(text)))
    return limits if len(limits) >= 2 else []


def _integer_cuts(text: str) -> set[int]:
    # 单个整数分档时，>54、>=55、<=54、<55 的分界均在 54 与 55 之间。
    # 只比明确的两处分界。输入域、浮点数和复合条件混在其中时不推测。
    pairs = _LIMITS.findall(text)
    if len(pairs) != 2 or any("." in n for _, n in pairs):
        return set()
    shift = {">", "<=", "≤", "大于", "高于", "超过", "小于等于", "小于或等于",
             "低于等于", "低于或等于", "至多", "不大于", "不高于", "不多于", "不超过"}
    return {int(n) + (op in shift) for op, n in pairs}


def _missing_tier(source: str, problem: str) -> bool:
    # 原题有两处分界，新题只剩一次比较和兜底时，检查另一处分界是否写成区间。
    # 同时接受整数边界本身和前一整数，例如“至少 30”和“29 以下”。
    if len(_LIMITS.findall(problem)) != 1 or not re.search(r"否则|其余|其他", problem):
        return False
    cuts = _integer_cuts(source)
    if len(cuts) != 2:
        return False
    numbers = {int(n) for n in re.findall(r"(?<![0-9])-?[0-9]+", problem)}
    return any(cut not in numbers and cut - 1 not in numbers for cut in cuts)


def transfer_focus(problem: str) -> str:
    """按原题的操作和控制方式给模型明确、简短的边界。"""
    source = _requirements(problem)
    keep = sorted(_operations(source))
    if shape := _input_shape(source):
        keep.append(f"输入 {shape[0]} 个{shape[1]}")
    if limits := _tier_limits(source):
        keep.append("按原阈值 " + "、".join(limits[:10]) + " 分档，保持档数和各临界值的归属")
    for term in sorted(_structures(source)):
        keep.append(f"题干明确要求用 {term} 结构")
    if "函数" in source:
        keep.append("函数的参数、返回值和计算方式")
    if "数组" in source:
        keep.append("在题干中明确写出数组维数及遍历方式")
    focus = "新题必须保留：" + "、".join(keep) + "。\n" if keep else ""
    if "累加求和" in keep and re.search(r"从\s*1\s*(?:开始)?(?:累加|加)?到", source):
        focus += "新题请明确写出第 i 次贡献 i 个单位，用原来的循环从 1 逐项累加到 n。不要改成其他等差数列。\n"
    if re.search(r"全[部是为均]*负|负数|负整数", source):
        focus += "要能表示负数，请选用气温、海拔或收支等有正负值的量，在题干保留负值条件。\n"
    return focus


def transfer_out_of_scope(original: str, title: str, problem: str, declared: set[str]) -> bool:
    """只拦截有明确证据的难度漂移。开放式题意与隐含算法仍需人工复核。"""
    source = _requirements(original)
    target = _requirements(f"{title}\n{problem}")
    old_shape, new_shape = _input_shape(source), _input_shape(problem)
    if old_shape and new_shape and old_shape != new_shape:
        return True
    if not _structures(source).issubset(_structures(target)):
        return True
    if "数组" in source and not re.search(r"数组|矩阵|\[[^\]]*\]", target):
        return True
    if (re.search(r"全[部是为均]*负|负数|负整数", target)
            and re.search(r"重量|体重|身高|总人数|总件数", target)
            and not re.search(r"变化|变动|差|增量|偏移|误差", target)):
        return True
    # 丢失分档条件，或明确的整数分档发生偏移。区间等其他等价写法不直接判错。
    limits = _tier_limits(source)
    if limits and not _LIMITS.search(problem) and not any(n in problem for n in limits):
        return True
    if limits and _missing_tier(source, problem):
        return True
    if limits and old_shape == new_shape == (1, "整数") and _tier_limits(problem):
        before_cuts, after_cuts = _integer_cuts(source), _integer_cuts(problem)
        if len(before_cuts) == len(after_cuts) == 2 and before_cuts != after_cuts:
            return True
    if any(rule.search(target) and not rule.search(source) for rule in _EXTRA_TASKS):
        return True
    before, after = _operations(source), _operations(target)
    if ("累加求和" in before and re.search(r"从\s*1\s*(?:开始)?(?:累加|加)?到", target)
            and re.search(r"输入[^，。；\n]{0,30}人数", target)
            and re.search(r"输出[^，。；\n]{0,12}总人数", target)):
        return True
    if before and after and (before.isdisjoint(after) or before < after):
        return True
    if not declared:
        return False  # 细则缺失由响应格式校验处理
    chapter = int(next(iter(declared)).split(".")[0])
    for part, rule in _REQUIRES:
        first = int(part.split(".")[0])
        if first > chapter or (first == chapter and "." in part and part not in declared):
            if rule.search(target):
                return True
    if _pattern(r"\bbreak\b").search(target) and not _pattern(r"\bswitch\b").search(target):
        if chapter < 4 or (chapter == 4 and "4.3" not in declared):
            return True
    simple_while = _pattern(r"\bwhile\b").search(_pattern(r"\bdo[\s.…-]*while\b").sub("", target))
    return bool(simple_while and (chapter < 4 or (chapter == 4 and "4.1" not in declared)))
