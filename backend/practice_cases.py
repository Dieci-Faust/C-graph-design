"""手写的 C99 练习，与模型生成共用脚手架契约。"""

from itertools import permutations

def _opt_paren(expr: str) -> str:
    return rf"(?:{expr}|\(\s*{expr}\s*\))"


_RC_EQ_0 = _opt_paren(r"(?:read_count\s*==\s*0|0\s*==\s*read_count)")
_RC_EQ_1 = _opt_paren(r"(?:read_count\s*==\s*1|1\s*==\s*read_count)")
_RC_EQ_EOF = _opt_paren(r"(?:read_count\s*==\s*EOF|EOF\s*==\s*read_count)")
_RC_ALL_THREE_FAIL_PATTERNS = [
    pattern
    for a, b, c in permutations((_RC_EQ_0, _RC_EQ_1, _RC_EQ_EOF))
    for pattern in (
        rf"^\s*{a}\s*\|\|\s*{b}\s*\|\|\s*{c}\s*$",
        rf"^\s*\(\s*{a}\s*\|\|\s*{b}\s*\)\s*\|\|\s*{c}\s*$",
        rf"^\s*{a}\s*\|\|\s*\(\s*{b}\s*\|\|\s*{c}\s*\)\s*$",
    )
]

_SUM_PAIR = r"(?:first\s*\+\s*second|second\s*\+\s*first)"
_PAREN_SUM = (
    rf"\(\s*(?:"
    rf"{_SUM_PAIR}"
    rf"|\(\s*{_SUM_PAIR}\s*\)"
    rf"|\(\s*\(\s*{_SUM_PAIR}\s*\)\s*\)"
    rf")\s*\)"
)
_TWO_INT_OR_FLOAT = r"2(?:\.0*[fFlL]?)?"
_TWO_FLOAT = r"2\.0*[fFlL]?"
_CAST_DOUBLE = r"\(\s*double\s*\)"
_CAST_2 = rf"{_CAST_DOUBLE}\s*{_opt_paren(_TWO_INT_OR_FLOAT)}"
_DENOM_2_FLOAT = rf"(?:{_opt_paren(_TWO_FLOAT)}|{_opt_paren(_CAST_2)})"
_DENOM_2_ANY = rf"(?:{_opt_paren(_TWO_INT_OR_FLOAT)}|{_opt_paren(_CAST_2)})"
_ONE_FLOAT = r"1\.0*[fFlL]?"
_ONE_FACTOR = _opt_paren(_ONE_FLOAT)
_ONE_INT_FACTOR = _opt_paren(r"1")
_ONE_ANY_FACTOR = _opt_paren(r"1(?:\.0*[fFlL]?)?")
_DIV_SUM_FLOAT = rf"{_PAREN_SUM}\s*/\s*{_DENOM_2_FLOAT}"
_HALF_LITERAL = r"0?\.50*[fFlL]?"
_HALF_RATIO = rf"(?:{_ONE_FACTOR}\s*/\s*{_DENOM_2_ANY}|{_ONE_INT_FACTOR}\s*/\s*{_DENOM_2_FLOAT})"
_HALF_EXPR = rf"(?:{_opt_paren(_HALF_LITERAL)}|{_opt_paren(_HALF_RATIO)})"
_CASTED_PAREN_SUM = _opt_paren(rf"{_CAST_DOUBLE}\s*{_PAREN_SUM}")
_SUM_MUL_ONE_FLOAT = _opt_paren(rf"(?:{_ONE_FACTOR}\s*\*\s*{_PAREN_SUM}|{_PAREN_SUM}\s*\*\s*{_ONE_FACTOR})")
_SUM_MUL_ONE_INT = _opt_paren(rf"(?:{_ONE_INT_FACTOR}\s*\*\s*{_PAREN_SUM}|{_PAREN_SUM}\s*\*\s*{_ONE_INT_FACTOR})")


def _float_var(var: str) -> str:
    v = _opt_paren(var)
    casted = rf"{_CAST_DOUBLE}\s*{v}"
    mul_one = rf"(?:{v}\s*\*\s*{_ONE_FACTOR}|{_ONE_FACTOR}\s*\*\s*{v})"
    return _opt_paren(rf"(?:{casted}|{mul_one})")


def _float_sum(a: str, b: str) -> str:
    fa = _float_var(a)
    fb = _float_var(b)
    return rf"(?:{fa}\s*\+\s*(?:{fb}|{b})|{a}\s*\+\s*{fb})"


_PAREN_FLOAT_SUM_FS = _opt_paren(rf"\(\s*{_float_sum('first', 'second')}\s*\)")
_PAREN_FLOAT_SUM_SF = _opt_paren(rf"\(\s*{_float_sum('second', 'first')}\s*\)")


def _half_term_simple(var: str) -> str:
    return _opt_paren(
        rf"(?:(?:{_opt_paren(var)}|{var}\s*\*\s*{_ONE_INT_FACTOR}|{_ONE_INT_FACTOR}\s*\*\s*{var})\s*/\s*{_DENOM_2_FLOAT}"
        rf"|{_float_var(var)}\s*/\s*{_DENOM_2_ANY}"
        rf"|{_opt_paren(_HALF_LITERAL)}\s*\*\s*{var}"
        rf"|{var}\s*\*\s*{_opt_paren(_HALF_LITERAL)})"
    )


def _half_term_ratio(var: str) -> str:
    return _opt_paren(
        rf"(?:{_opt_paren(_HALF_RATIO)}\s*\*\s*{var}|{var}\s*\*\s*{_opt_paren(_HALF_RATIO)})"
    )


_FIRST_HALF_SIMPLE = _half_term_simple("first")
_SECOND_HALF_SIMPLE = _half_term_simple("second")
_FIRST_HALF_RATIO = _half_term_ratio("first")
_SECOND_HALF_RATIO = _half_term_ratio("second")

PRACTICE_CASES = (
    {
        "label": "输入 · 数字后读字符",
        "chapter": "第6章 回顾数据类型和表达式",
        "required_topics": ["6.2"],
        "problem": (
            "先读取一个工位编号，再读取一个确认字符。在编号和字符之间允许有空格或换行。"
            "字符为大写 Y 时输出工位编号，其他字符输出“取消”。任何一项读取失败时输出“输入无效”。"
        ),
        "variables": [
            {"name": "station", "type": "int", "purpose": "记录读到的工位编号"},
            {"name": "confirm", "type": "char", "purpose": "记录跳过分隔空白后读到的字符"},
            {"name": "read_count", "type": "int", "purpose": "记录最近一次成功读到的项目数"},
        ],
        "mermaid": """flowchart TD
A(["读取工位编号"]) --> B{"[思考空1] 编号读入成功了吗?"}
B -->|"成功"| C["[思考空2] 如何跳过分隔空白?"]
B -->|"失败"| E["报告输入无效"]
C --> D{"字符读入成功了吗?"}
D -->|"成功"| F{"[思考空3] 何时确认工位?"}
D -->|"失败"| E
F -->|"确认"| G["输出工位编号"]
F -->|"取消"| H["输出取消"]""",
        "fallback_steps": [
            "1. 读取一个工位编号。",
            "2. [思考空1] 用输入函数的结果判断编号是否读取成功。",
            "3. [思考空2] 读下一个字符时区分分隔空白与实际确认字符。",
            "4. [思考空3] 字符读取成功后，决定输出编号还是取消。",
        ],
        "skeleton_code": r'''#include <stdio.h>

int main(void) {
    int station;
    char confirm;
    int read_count = scanf("%d", &station);

    if (/* [空1: 检查编号读入是否失败] */ ______) {
        printf("输入无效\n");
        return 0;
    }

    read_count = scanf(/* [空2: 跳过分隔空白再读字符] */ ______, &confirm);
    if (read_count != 1) {
        printf("输入无效\n");
        return 0;
    }

    if (/* [空3: 判断是否确认工位] */ ______) {
        printf("%d\n", station);
    } else {
        printf("取消\n");
    }
    return 0;
}
''',
        "hints": [
            "只请求读入一项。遇到字母或文件结束时，成功读入的项数会怎样变化？",
            "分别用空格和换行分隔编号与字母。字符转换前的格式空白会怎样处理这两种输入？",
            "想清楚这里是检查字符，还是要改写字符。用题目给出的确认字符试走一次。",
        ],
        "check_rules": {
            1: {
                "pass_patterns": [
                    r"^\s*read_count\s*!=\s*1\s*$",
                    r"^\s*1\s*!=\s*read_count\s*$",
                    r"^\s*read_count\s*<\s*1\s*$",
                    r"^\s*1\s*>\s*read_count\s*$",
                    r"^\s*read_count\s*<=\s*0\s*$",
                    r"^\s*0\s*>=\s*read_count\s*$",
                    r"^\s*!\s*\(\s*read_count\s*==\s*1\s*\)\s*$",
                    r"^\s*!\s*\(\s*1\s*==\s*read_count\s*\)\s*$",
                    r"^\s*(?:read_count\s*==\s*0|0\s*==\s*read_count)\s*\|\|\s*(?:read_count\s*==\s*EOF|EOF\s*==\s*read_count)\s*$",
                    r"^\s*(?:read_count\s*==\s*EOF|EOF\s*==\s*read_count)\s*\|\|\s*(?:read_count\s*==\s*0|0\s*==\s*read_count)\s*$",
                ],
                "warn_patterns": [(r"^\s*(?:read_count\s*==\s*0|0\s*==\s*read_count)\s*$", "仅判断等于 0 会漏掉文件结束（EOF，通常为 -1）的情况，试试改为判断是否不等于预期读入项数。")],
                "retry_feedback": "这里要判断编号是否读取失败。对照第 6 行只请求了 1 个 %d，成功时 read_count 应为多少？",
                "counterexample": "输入字母 abc 或直接按 EOF（Ctrl+Z），此时 read_count 不是 1。",
            },
            2: {
                "pass_patterns": [r'^\s*"(?:[ \t]|\\[nt])+%1?c"\s*$'],
                "warn_patterns": [(r'^\s*"%1?c"\s*$', "裸 %c 会直接把编号后面的空格或换行读进 confirm，导致跳过真正的确认字母！")],
                "retry_feedback": "这里需要传给 scanf 一个格式字符串，既要跳过前面残留的空白/换行，又要读入一个字符。",
                "counterexample": "输入「12」回车再输入「Y」，若格式串里 %c 前没有空白，confirm 会读到 '\\n'。",
            },
            3: {
                "pass_patterns": [r"^\s*confirm\s*==\s*'Y'\s*$", r"^\s*'Y'\s*==\s*confirm\s*$"],
                "warn_patterns": [(r"^\s*confirm\s*=\s*'Y'\s*$", "这里用了单个等号 =（赋值），会把 confirm 强行改成 'Y' 导致条件恒真！")],
                "retry_feedback": "检查变量 confirm 是否等于题目指定的大写确认字符，注意字符常量用单引号、相等比较用双等号。",
                "counterexample": "分别输入确认字符 'Y' 和 'N'，确认只有大写 'Y' 才会输出工位编号。",
            },
        },
    },
    {
        "label": "表达式 · 平均分保留小数",
        "chapter": "第6章 回顾数据类型和表达式",
        "required_topics": ["6.2", "6.3"],
        "problem": (
            "读入两次整数成绩（各在 0～100），计算平均分并保留一位小数。"
            "平均分至少为 60 时输出“达标”，否则输出“未达标”。若没有成功读入两项，输出“输入无效”。"
        ),
        "variables": [
            {"name": "first", "type": "int", "purpose": "记录第一次成绩"},
            {"name": "second", "type": "int", "purpose": "记录第二次成绩"},
            {"name": "read_count", "type": "int", "purpose": "记录成功读入的成绩数"},
            {"name": "average", "type": "double", "purpose": "记录可带小数的平均分"},
        ],
        "mermaid": """flowchart TD
A(["读取两次整数成绩"]) --> B{"[思考空1] 成绩读全了吗?"}
B -->|"读全"| C["[思考空2] 怎样保留小数?"]
B -->|"缺项"| D["报告输入无效"]
C --> E["输出一位小数"]
E --> F{"[思考空3] 边界分数达标吗?"}
F -->|"达标"| G["输出达标"]
F -->|"未达标"| H["输出未达标"]""",
        "fallback_steps": [
            "1. 读取两次整数成绩。",
            "2. [思考空1] 判断读入结果是否足以继续计算。",
            "3. [思考空2] 选择能够保留小数的求平均方式，再显示一位小数。",
            "4. [思考空3] 检查刚好达到阈值时应进入哪个分支。",
        ],
        "skeleton_code": r'''#include <stdio.h>

int main(void) {
    int first, second;
    int read_count = scanf("%d%d", &first, &second);

    if (/* [空1: 确认两项是否都读到了] */ ______) {
        printf("输入无效\n");
        return 0;
    }

    double average = /* [空2: 保留平均值的小数部分] */ ______;
    printf("%.1f\n", average);

    if (/* [空3: 判断平均分是否达标] */ ______) {
        printf("达标\n");
    } else {
        printf("未达标\n");
    }
    return 0;
}
''',
        "hints": [
            "两次成绩都要参与计算。对比只读到第一项和顺利读到两项时，输入函数会报告什么。",
            "用 59 和 60 手算一次。精度由除法发生时的操作数决定，要在计算前想好类型。",
            "分别试平均分为 59.5 和 60.0 的情况，核对题目的“至少”包含哪一侧。",
        ],
        "check_rules": {
            1: {
                "pass_patterns": [
                    r"^\s*read_count\s*!=\s*2\s*$",
                    r"^\s*2\s*!=\s*read_count\s*$",
                    r"^\s*read_count\s*<\s*2\s*$",
                    r"^\s*2\s*>\s*read_count\s*$",
                    r"^\s*read_count\s*<=\s*1\s*$",
                    r"^\s*1\s*>=\s*read_count\s*$",
                    r"^\s*!\s*\(\s*read_count\s*==\s*2\s*\)\s*$",
                    r"^\s*!\s*\(\s*2\s*==\s*read_count\s*\)\s*$",
                    *_RC_ALL_THREE_FAIL_PATTERNS,
                ],
                "warn_patterns": [(r"^\s*(?:read_count\s*==\s*0|0\s*==\s*read_count)\s*$", "如果用户只输入了一个整数后就结束，read_count 是 1，仍属于读取缺项。")],
                "retry_feedback": "第 5 行一共请求读取两项成绩，怎样判断两项没有全部成功读到？",
                "counterexample": "只输入「80 abc」时 read_count 为 1，应当进入输入无效分支。",
            },
            2: {
                "pass_patterns": [
                    rf"^\s*(?=\S){_PAREN_SUM}\s*/\s*{_DENOM_2_FLOAT}\s*$",
                    rf"^\s*(?=\S){_SUM_MUL_ONE_FLOAT}\s*/\s*{_DENOM_2_ANY}\s*$",
                    rf"^\s*(?=\S){_SUM_MUL_ONE_INT}\s*/\s*{_DENOM_2_FLOAT}\s*$",
                    rf"^\s*(?=\S){_opt_paren(_DIV_SUM_FLOAT)}\s*\*\s*{_ONE_ANY_FACTOR}\s*$",
                    rf"^\s*(?=\S){_CASTED_PAREN_SUM}\s*/\s*{_DENOM_2_ANY}\s*$",
                    rf"^\s*(?=\S){_PAREN_FLOAT_SUM_FS}\s*/\s*{_DENOM_2_ANY}\s*$",
                    rf"^\s*(?=\S){_PAREN_FLOAT_SUM_SF}\s*/\s*{_DENOM_2_ANY}\s*$",
                    rf"^\s*(?=\S){_FIRST_HALF_SIMPLE}\s*\+\s*{_SECOND_HALF_SIMPLE}\s*$",
                    rf"^\s*(?=\S){_SECOND_HALF_SIMPLE}\s*\+\s*{_FIRST_HALF_SIMPLE}\s*$",
                    rf"^\s*(?=\S){_FIRST_HALF_RATIO}\s*\+\s*{_SECOND_HALF_RATIO}\s*$",
                    rf"^\s*(?=\S){_SECOND_HALF_RATIO}\s*\+\s*{_FIRST_HALF_RATIO}\s*$",
                    rf"^\s*(?=\S){_FIRST_HALF_SIMPLE}\s*\+\s*{_SECOND_HALF_RATIO}\s*$",
                    rf"^\s*(?=\S){_SECOND_HALF_SIMPLE}\s*\+\s*{_FIRST_HALF_RATIO}\s*$",
                    rf"^\s*(?=\S){_FIRST_HALF_RATIO}\s*\+\s*{_SECOND_HALF_SIMPLE}\s*$",
                    rf"^\s*(?=\S){_SECOND_HALF_RATIO}\s*\+\s*{_FIRST_HALF_SIMPLE}\s*$",
                    rf"^\s*(?=\S)(?:{_HALF_EXPR}\s*\*\s*{_PAREN_SUM}|{_PAREN_SUM}\s*\*\s*{_HALF_EXPR})\s*$",
                ],
                "warn_patterns": [
                    (r"^\s*\(\s*(?:first\s*\+\s*second|second\s*\+\s*first)\s*\)\s*/\s*2\s*$", "两个 int 相加再除以整数 2 会触发整数除法，小数部分在赋值前就已经被截断了！"),
                    (r"^\s*(?:first\s*\+\s*second|second\s*\+\s*first)\s*/\s*2(?:\.0*[fFlL]?)?\s*$", "注意运算符优先级：除法优先级高于加法，缺少括号会只把除号前的那一项除以 2！"),
                ],
                "retry_feedback": "要让两个整数相加后的除法保留小数，需要同时注意括号优先级和浮点操作数。",
                "counterexample": "代入 first = 59, second = 60：期望平均分 59.5，整数除法却会算出 59.0。",
            },
            3: {
                "pass_patterns": [
                    r"^\s*average\s*>=\s*60(?:\.0*[fFlL]?)?\s*$",
                    r"^\s*60(?:\.0*[fFlL]?)?\s*<=\s*average\s*$",
                    r"^\s*!\s*\(\s*average\s*<\s*60(?:\.0*[fFlL]?)?\s*\)\s*$",
                    r"^\s*!\s*\(\s*60(?:\.0*[fFlL]?)?\s*>\s*average\s*\)\s*$",
                    r"^\s*(?:first\s*\+\s*second|second\s*\+\s*first)\s*>=\s*120(?:\.0*[fFlL]?)?\s*$",
                    r"^\s*\(\s*(?:first\s*\+\s*second|second\s*\+\s*first)\s*\)\s*>=\s*120(?:\.0*[fFlL]?)?\s*$",
                    r"^\s*120(?:\.0*[fFlL]?)?\s*<=\s*(?:first\s*\+\s*second|second\s*\+\s*first)\s*$",
                    r"^\s*120(?:\.0*[fFlL]?)?\s*<=\s*\(\s*(?:first\s*\+\s*second|second\s*\+\s*first)\s*\)\s*$",
                ],
                "warn_patterns": [(r"^\s*(?:average\s*>\s*60(?:\.0*[fFlL]?)?|60(?:\.0*[fFlL]?)?\s*<\s*average)\s*$", "题目说的是“至少为 60”，想想刚好等于 60.0 时该不该算达标？")],
                "retry_feedback": "核对 average 与 60 的大小关系，特别是“至少”是否包含等号边界。",
                "counterexample": "输入 60 和 60（average = 60.0），应当输出“达标”。",
            },
        },
    },
    {
        "label": "数组 · 首尾下标",
        "chapter": "第7章 数组",
        "required_topics": ["7.1"],
        "problem": (
            "读取恰好 10 个整数存入数组，找出最大值并输出。整数可以为负，"
            "最大值可能在第一项或最后一项。如果任意一项读取失败，输出“输入无效”。"
        ),
        "variables": [
            {"name": "values", "type": "int[10]", "purpose": "保存待比较的十项输入"},
            {"name": "size", "type": "const int", "purpose": "表示本题要求处理的项数"},
            {"name": "i", "type": "int", "purpose": "记录当前数组下标"},
            {"name": "largest", "type": "int", "purpose": "保存已经读过的项中的最大值"},
        ],
        "mermaid": """flowchart TD
A(["准备数组"]) --> B["[思考空1] 按哪些下标读取?"]
B --> C{"十项都读到了吗?"}
C -->|"失败"| D["报告输入无效"]
C -->|"读完"| E["[思考空2] 用哪项作为初值?"]
E --> F{"还有值要比较吗?"}
F -->|"有"| G["[思考空3] 何时更新最大值?"]
G --> F
F -->|"没有"| H["输出最大值"]""",
        "fallback_steps": [
            "1. 为十个整数准备数组。",
            "2. [思考空1] 对照首尾下标读入十项，遇到读取失败时结束。",
            "3. [思考空2] 从有效输入里选出比较起点。",
            "4. [思考空3] 扫描剩下的值，判断何时更新最大值。",
            "5. 扫描完毕后输出最大值。",
        ],
        "skeleton_code": r'''#include <stdio.h>

int main(void) {
    const int size = 10;
    int values[10];
    int i;

    for (i = 0; /* [空1: 确定十项的下标范围] */ ______; ++i) {
        if (scanf("%d", &values[i]) != 1) {
            printf("输入无效\n");
            return 0;
        }
    }

    int largest = /* [空2: 选一个实际输入作为比较起点] */ ______;
    for (i = 1; i < size; ++i) {
        if (/* [空3: 判断当前项是否值得替换已有结果] */ ______) {
            largest = values[i];
        }
    }
    printf("%d\n", largest);
    return 0;
}
''',
        "hints": [
            "写下从零开始的十个下标。检查最后一次读取和下一次循环分别会落在哪个位置。",
            "如果所有输入都小于零，随手设成零会怎样？再看后面的扫描跳过了哪一项。",
            "把最大值放到最后一个位置测试。每检查一项，和已经保存的结果比较后再决定是否替换。",
        ],
        "check_rules": {
            1: {
                "pass_patterns": [
                    r"^\s*i\s*<\s*size\s*$",
                    r"^\s*size\s*>\s*i\s*$",
                    r"^\s*i\s*<\s*10\s*$",
                    r"^\s*10\s*>\s*i\s*$",
                    r"^\s*i\s*!=\s*size\s*$",
                    r"^\s*size\s*!=\s*i\s*$",
                    r"^\s*i\s*!=\s*10\s*$",
                    r"^\s*10\s*!=\s*i\s*$",
                    r"^\s*i\s*<=\s*size\s*-\s*1\s*$",
                    r"^\s*size\s*-\s*1\s*>=\s*i\s*$",
                    r"^\s*i\s*<=\s*9\s*$",
                    r"^\s*9\s*>=\s*i\s*$",
                ],
                "warn_patterns": [(r"^\s*(?:i\s*<=\s*(?:size|10)|(?:size|10)\s*>=\s*i)\s*$", "下标从 0 开始，允许 i 等于 10 会越界访问 values[10]（共读 11 项）！")],
                "retry_feedback": "数组长度为 size（10），合法下标是 0 到 9，检查循环条件是否恰好覆盖这 10 项且不越界。",
                "counterexample": "数一数 i = 0, 1, ..., 9 刚好 10 次；若写成 <= 10，第 11 次会越界。",
            },
            2: {
                "pass_patterns": [r"^\s*values\s*\[\s*0\s*\]\s*$"],
                "warn_patterns": [(r"^\s*0\s*$", "如果输入的 10 个整数全是负数（如 -5 到 -14），初值设为 0 会错误输出 0！")],
                "retry_feedback": "观察下一行循环从 i = 1 开始扫描，这里应该用数组中哪一项作为最大值的起点？",
                "counterexample": "输入 10 个负数 -9, -3, -7, ...，真实最大值是 -3 而不是 0。",
            },
            3: {
                "pass_patterns": [r"^\s*values\s*\[\s*i\s*\]\s*>\s*largest\s*$", r"^\s*largest\s*<\s*values\s*\[\s*i\s*\]\s*$"],
                "warn_patterns": [(r"^\s*(?:values\s*\[\s*i\s*\]\s*>=\s*largest|largest\s*<=\s*values\s*\[\s*i\s*\])\s*$", "写成 >= 结果虽正确，但相等时无需重复赋值，严格大于 > 更清晰。", "warn")],
                "retry_feedback": "比较当前元素 values[i] 和已记录的 largest，何时需要用当前元素替换最大值？",
                "counterexample": "把最大值放在第 10 项（下标 9），检查条件能否触发第 18 行更新 largest。",
            },
        },
    },
)

