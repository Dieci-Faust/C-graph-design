"""从现有迁移题中选取各章练习。核查只匹配明确的等价写法和已知错误。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from backend.textbook_exercises import TRANSFER_EXERCISES


@dataclass(frozen=True)
class _Blank:
    focus: str
    hint: str
    correct: tuple[str, ...]
    mistakes: tuple[str, ...]
    feedback: str
    example: str


# 仅对下方手写的短表达式生成模式。允许记号之间有空白，不拆开 <=、+=、标识符和常量。
_TOKEN = re.compile(r"[A-Za-z_]\w*|\d+(?:\.\d*)?[uUlL]*|==|!=|<=|>=|\+=|/=|&&|\S", re.ASCII)
_DRILLS = {ex["id"]: ex for ex in TRANSFER_EXERCISES}


def _pattern(expr: str) -> str:
    # sizeof value 两个单词间至少需要一个空白，不能误把 sizeofvalue 当作同一表达式。
    tokens = _TOKEN.findall(expr)
    parts = [r"\A", re.escape(tokens[0])]
    for left, right in zip(tokens, tokens[1:]):
        separate = (left[-1].isalnum() or left[-1] == "_") and (right[0].isalnum() or right[0] == "_")
        parts.extend((r"[ \t\r\n]+" if separate else r"[ \t\r\n]*", re.escape(right)))
    return "".join(parts) + r"\Z"


def _exercise(
    key: str,
    variables: list[tuple[str, str, str]],
    code: str,
    diagram: str,
    start: str,
    finish: str,
    *blanks: _Blank,
) -> dict[str, Any]:
    """题名、题干、细则和来源由迁移题库统一维护。@编号 同步生成代码、导图与降级步骤。"""
    ex = _DRILLS["drill-" + key]
    steps = [start]
    rules = {}
    for i, blank in enumerate(blanks, 1):
        tag = f"@{i}"
        label = f"[思考空{i}] {blank.focus}"
        code = code.replace(tag, f"/* [空{i}: {blank.focus}] */ ______")
        diagram = diagram.replace(tag, label)
        steps.append(label)
        rules[i] = {
            "pass_patterns": [_pattern(s) for s in blank.correct],
            "warn_patterns": [(_pattern(s), blank.feedback) for s in blank.mistakes],
            "counterexample": blank.example,
            "retry_feedback": blank.hint,
        }
    steps.append(finish)
    return {
        "exercise_id": ex["id"],
        "label": ex["title"],
        "chapter": ex["chapter"],
        "required_topics": ex["topics"],
        "problem": ex["problem"],
        "source_label": ex["source_ref"],
        "variables": [{"name": n, "type": t, "purpose": p} for n, t, p in variables],
        "skeleton_code": "#include <stdio.h>\n\n" + code,
        "mermaid": "flowchart TD\n" + diagram,
        "fallback_steps": [f"{i}. {s}" for i, s in enumerate(steps, 1)],
        "hints": [b.hint for b in blanks],
        "check_rules": rules,
    }


OFFLINE_EXERCISES = (
    _exercise(
        "seats",
        [("n", "int", "座位排数"), ("row", "int", "从一开始的排号"),
         ("seats", "int", "本排座位数"), ("total", "int", "已经统计的座位总数")],
        r'''int main(void) {
    int n = 0, row, seats = 10, total = 0;
    scanf("%d", &n);
    for (row = 1; @1; row = row + 1) {
        total = @2;
        seats = @3;
    }
    printf("%d\n", total);
    return 0;
}
''',
        '''A(["读排数并准备第一排"]) --> B{"@1"}
B -->|"还有"| C["@2"] --> D["@3"] --> E["排号前进"] --> B
B -->|"结束"| F(["输出总数"])''',
        "读入排数，从第一排开始统计。", "排号前进，直到全部统计完，再输出总座位数。",
        _Blank("判断是否还有一排要统计", "只有一排时，第一次判断应该让循环体执行几次？",
               ("row <= n", "n >= row", "row < n + 1", "row != n + 1"),
               ("row < n", "n > row"), "最后一排还没有被统计。",
               "只有一排时，应当得到 10 个座位。"),
        _Blank("把本排座位并入总数", "第二排算完后，第一排的贡献还在吗？",
               ("total + seats", "seats + total"), ("seats", "total + row"),
               "每次要保留旧总数，再加上这一排的座位数。",
               "两排分别有 10、12 个座位，合计 22 个。"),
        _Blank("准备下一排的座位数", "相邻两排的差值固定，第一排已经准备好了。",
               ("seats + 2", "2 + seats", "10 + 2 * row", "10 + row * 2"),
               ("seats + 1", "seats", "seats * 2"), "检查每前进一排应增加多少个座位。",
               "第三排应有 14 个座位，三排共 36 个。"),
    ),
    _exercise(
        "range",
        [("weight", "double", "包裹重量，单位为千克")],
        r'''int main(void) {
    double weight;
    if (scanf("%lf", &weight) != 1) return 1;
    if (@1) {
        printf("小件\n");
    } else if (@2) {
        printf("中件\n");
    } else {
        printf("大件\n");
    }
    return 0;
}
''',
        '''A(["读取重量"]) --> B{"@1"}
B -->|"是"| C(["小件"])
B -->|"否"| D{"@2"}
D -->|"是"| E(["中件"])
D -->|"否"| F(["大件"])''',
        "读取非负重量。", "两个条件都不满足时归入大件。",
        _Blank("是否属于小件", "不超过的范围是否包含恰好达到上限的重量？",
               ("weight <= 1", "weight <= 1.0", "1 >= weight", "1.0 >= weight"),
               ("weight < 1", "weight < 1.0", "1 > weight"), "检查小件与中件交界的那一点。",
               "重量正好为 1 千克时，应归入小件。"),
        _Blank("剩下的重量是否属于中件", "前一个条件不满足时，已经排除了哪部分重量？",
               ("weight <= 5", "weight <= 5.0", "5 >= weight", "5.0 >= weight",
                "weight > 1 && weight <= 5", "1 < weight && weight <= 5",
                "weight > 1.0 && weight <= 5.0", "1.0 < weight && weight <= 5.0"),
               ("weight < 5", "weight < 5.0", "5 > weight"), "核对中件上限的归属。",
               "5 千克是中件，比它稍重才是大件。"),
    ),
    _exercise(
        "reverse",
        [("n", "int", "仍待处理的十进制数字组成的整数")],
        r'''int main(void) {
    int n;
    if (scanf("%d", &n) != 1) return 1;
    do {
        printf("%d", @1);
        n = @2;
    } while (@3);
    printf("\n");
    return 0;
}
''',
        '''A(["读取非负整数"]) --> B["@1"] --> C["@2"] --> D{"@3"}
D -->|"有"| B
D -->|"没有"| E(["换行结束"])''',
        "先处理一位，即使输入为零。", "重复到没有剩余数字，最后换行。",
        _Blank("取出当前个位", "整数除法的商与余数，哪个能代表最后一位？",
               ("n % 10", "n - n / 10 * 10", "n - (n / 10) * 10"),
               ("n / 10", "n"), "每次只输出最右侧的一位。",
               "输入 120 时，第一个输出的字符应是 0。"),
        _Blank("移走已输出的个位", "新的末位应当是原来的十位。",
               ("n / 10", "(n - n % 10) / 10"), ("n % 10", "n", "n - 1"),
               "下一轮需要保留个位以外的部分。", "处理完 123 的个位后，仍应处理 12。"),
        _Blank("是否还有剩余数字", "循环至少执行一次，判断发生在去掉个位之后。",
               ("n > 0", "0 < n", "n != 0", "0 != n", "n", "n >= 1"),
               ("n >= 0", "n > 1", "n == 0"), "剩余数字为零时应结束，为一时仍有一位。",
               "输入 0 只输出一次 0，输入 10 应输出 01。"),
    ),
    _exercise(
        "peak",
        [("score", "int", "本轮读到的分数"), ("best", "int", "多次调用之间保留的最高分"),
         ("i", "int", "读入次数")],
        r'''int peak(int score) {
    static int best = 0;
    if (@1) {
        best = score;
    }
    return @2;
}

int main(void) {
    int score;
    for (int i = 0; i < 5; i = i + 1) {
        if (scanf("%d", &score) != 1) return 1;
        printf("%d\n", peak(score));
    }
    return 0;
}
''',
        '''A(["读一项并调用函数"]) --> B{"@1"}
B -->|"是"| C["更新记录"] --> D["@2"]
B -->|"否"| D
D --> E{"输出后已满五次吗"}
E -->|"否"| A
E -->|"是"| F(["结束"])''',
        "每次调用只收到一个分数，静态变量保留历史记录。", "输出本次结果，读满五次后结束。",
        _Blank("是否需要刷新记录", "静态局部变量在下一次调用时是否又会从零开始？",
               ("score > best", "best < score", "score >= best", "best <= score"),
               ("score < best", "best > score", "score <= best"), "新成绩应当刷新最高分，而非最低分。",
               "第一项是 80 时，初始记录应更新为 80。"),
        _Blank("返回截至本次的最高分", "本次得分比上次低，调用者要看到哪一项？",
               ("best", "+best"), ("score", "0"), "本次实参与累计最高分可能不同。",
               "依次输入 80、60、90、85、70，应依次得到 80、80、90、90、90。"),
    ),
    _exercise(
        "speed",
        [("meters", "int", "路程，单位为米"), ("seconds", "int", "用时，单位为秒"),
         ("speed", "double", "每秒平均行进的米数")],
        r'''int main(void) {
    int meters, seconds;
    if (scanf("%d%d", &meters, &seconds) != 2) return 1;
    if (@1) return 1;
    double speed = @2;
    printf("%.2f\n", speed);
    return 0;
}
''',
        '''A(["读入路程和用时"]) --> B{"@1"}
B -->|"是"| C(["停止计算"])
B -->|"否"| D["@2"] --> E(["保留两位小数输出"])''',
        "读入整数路程与用时。", "用两位小数显示速度。",
        _Blank("用时是否不符合正数要求", "先检查分母，哪一类输入应该直接停止计算？",
               ("seconds <= 0", "0 >= seconds", "seconds < 1", "1 > seconds"),
               ("seconds > 0", "seconds >= 0", "seconds <= 1", "seconds < 0"),
               "用时必须为正，既要接受一秒，也应挡住零和负数。",
               "用时 1 秒时要继续计算，0 秒或负数时应直接结束。"),
        _Blank("保留路程与用时相除的小数", "赋值给浮点变量前，参与除法的两个量分别是什么类型？",
               ("(double) meters / seconds", "meters / (double) seconds", "1.0 * meters / seconds",
                "meters * 1.0 / seconds", "meters / (1.0 * seconds)", "meters / (seconds * 1.0)",
                "(double) meters / (double) seconds", "(double)(meters) / seconds",
                "(double)meters/(seconds)", "((double)meters)/seconds", "meters/((double)seconds)"),
               ("meters / seconds", "(double)(meters / seconds)", "meters / seconds * 1.0",
                "1.0 * (meters / seconds)"), "小数部分在整数相除时已经丢失，之后再转换无法补回。",
               "1 米用 4 秒，速度应为 0.25 米每秒。"),
    ),
    _exercise(
        "rows",
        [("a", "int[3][4]", "三行四列的矩阵"), ("r", "int", "行下标"),
         ("c", "int", "列下标"), ("sum", "int", "本行已经累加的和")],
        r'''int main(void) {
    int a[3][4];
    for (int r = 0; r < 3; ++r) {
        for (int c = 0; c < 4; ++c) {
            if (scanf("%d", &a[r][c]) != 1) return 1;
        }
    }
    for (int r = 0; r < 3; ++r) {
        int sum = @1;
        for (int c = 0; @2; ++c) {
            sum += @3;
        }
        printf("%d\n", sum);
    }
    return 0;
}
''',
        '''A(["按行读入整个矩阵"]) --> B["@1"] --> C{"@2"}
C -->|"是"| D["@3"] --> E["移到下一列"] --> C
C -->|"否"| F["输出本行总和"] --> G{"还有下一行吗"}
G -->|"有"| B
G -->|"没有"| H(["结束"])''',
        "按行读完输入，再逐行计算。", "每行都要输出一次，再从头处理下一行。",
        _Blank("设置每行的累加起点", "之后会从第零列开始累加，哪些元素已经加入了？",
               ("0", "0L", "0U"), ("1", "a[r][0]", "a[0][0]"), "从第一列开始遍历时，不要预先多加一项。",
               "一行的数字都是 1 时，这一行应输出 4。"),
        _Blank("检查本行是否仍有列要处理", "列号从零开始，最后一个合法下标是多少？",
               ("c < 4", "4 > c", "c <= 3", "3 >= c", "c != 4", "c <= 4 - 1"),
               ("c <= 4", "c < 3", "c != 3"), "逐列数一遍，检查是否遗漏最后一列或超出本行。",
               "本行数据为 0、0、0、7 时应输出 7，且不能访问第五列。"),
        _Blank("选出当前行、当前列的元素", "外层固定的是行还是列？内层推进哪一个下标？",
               ("a[r][c]", "a[(r)][c]", "a[r][(c)]"), ("a[c][r]", "a[r][0]", "a[0][c]"),
               "外层每次定位一行，内层要读这一行的不同列。",
               "第一行全为 1、第二行为 2、3、4、5 时，第二行应输出 14。"),
    ),
    _exercise(
        "alias",
        [("stock", "int", "原库存量"), ("p", "int *", "用于更新原变量的指针")],
        r'''int main(void) {
    int stock;
    if (scanf("%d", &stock) != 1) return 1;
    int *p = @1;
    @2;
    printf("%d\n", stock);
    return 0;
}
''',
        '''A(["读取库存"]) --> B["@1"] --> C["@2"] --> D(["输出原变量"])''',
        "读入原库存。", "检查原变量本身是否发生了变化。",
        _Blank("让指针指向库存变量", "理解变量存放的数和变量所在位置的区别。",
               ("&stock", "&(stock)"), ("stock", "NULL", "0", "*stock"),
               "指针需要存放这个变量的地址，才能通过它访问原库存。",
               "库存为 0 时，这个整数变量仍有可访问的存放位置。"),
        _Blank("通过指针把库存增加五件", "要改变的是指针本身，还是它指向的整数？",
               ("*p += 5", "(*p) += 5", "*p = *p + 5", "*p = 5 + *p", "(*p) = (*p) + 5",
                "(*p) = *p + 5", "*p = (*p) + 5", "*p = stock + 5", "*p = 5 + stock"),
               ("p += 5", "p = p + 5", "*p + 5", "*p = 5"),
               "先定位原库存变量，把增加后的数量写回这个位置。",
               "原库存为 12 时，更新后输出原变量应得到 17。"),
    ),
    _exercise(
        "books",
        [("books", "struct Book[5]", "每本书的编号和价格"), ("i", "int", "当前书的下标"),
         ("best", "int", "当前最低价书第一次出现的下标")],
        r'''struct Book {
    int id, price;
};

int main(void) {
    struct Book books[5];
    for (int i = 0; i < 5; ++i) {
        if (scanf("%d%d", &books[i].id, &books[i].price) != 2) return 1;
    }
    int best = @1;
    for (int i = 1; i < 5; ++i) {
        if (@2) {
            best = i;
        }
    }
    printf("%d\n", @3);
    return 0;
}
''',
        '''A(["读入五条图书记录"]) --> B["@1"] --> C{"@2"}
C -->|"是"| D["记住当前下标"] --> E{"还有未比较的书吗"}
C -->|"否"| E
E -->|"有"| F["移到下一本书"] --> C
E -->|"没有"| G(["@3"])''',
        "读入图书记录，保持输入顺序。", "对照同价样例，检查是否保留了最先输入的那本书。",
        _Blank("选择第一本书的下标", "扫描从第二本书开始，哪本书还没参与比较？",
               ("0", "0U"), ("1", "books[0].price", "books[0].id"),
               "要记录数组下标，最开始就要让第一本书参与比较。",
               "第一本价格为 2 元，其他都为 5 元时，应当选中第一本。"),
        _Blank("新书是否更便宜", "题目要求同价时保留最早者，相等时应该换书吗？",
               ("books[i].price < books[best].price", "books[best].price > books[i].price"),
               ("books[i].price <= books[best].price", "books[best].price >= books[i].price",
                "books[i].price > books[best].price", "books[i].id < books[best].id"),
               "只比较价格，并且只在出现更低价时换掉原来那本。",
               "编号 18 和 7 的书都是最低价且先后输入，应保留编号 18。"),
        _Blank("输出选中记录的编号", "下标、价格和编号代表三件不同的事，题目要哪一个？",
               ("books[best].id", "books[(best)].id"), ("best", "best + 1", "books[best].price"),
               "根据下标找到整条记录，再取出所需成员。",
               "第五本书编号是 61，价格是 9 元，若它最便宜，应输出 61。"),
    ),
    _exercise(
        "sumdigits",
        [("n", "int", "当前还要处理的非负整数")],
        r'''int sum_digits(int n) {
    if (@1) return n;
    return @2 + sum_digits(@3);
}

int main(void) {
    int n;
    if (scanf("%d", &n) != 1) return 1;
    printf("%d\n", sum_digits(n));
    return 0;
}
''',
        '''A(["接收待处理的整数"]) --> B{"@1"}
B -->|"是"| C(["直接返回当前数"])
B -->|"否"| D["@2"] --> E["@3"] --> F["求剩余部分的数位和"]
F --> G(["合并两部分并返回"])''',
        "调用递归函数处理非负整数。", "把本轮贡献和下一层的结果合并，逐层返回。",
        _Blank("当前值能否直接作为数位和", "零和一位数的数位和有什么共同点？",
               ("n < 10", "10 > n", "n <= 9", "9 >= n", "n == 0", "0 == n", "!n", "n <= 0", "n < 1"),
               ("n <= 10", "n < 0", "n == 1", "n > 0"),
               "出口必须能处理零，不能把两位数直接当作数位和。",
               "输入 0 应立即返回 0，输入 10 的结果应为 1。"),
        _Blank("分出本轮的个位", "移走其他位之后，当前整数的最后一位是什么？",
               ("n % 10", "n - n / 10 * 10", "n - (n / 10) * 10"), ("n / 10", "n"),
               "本轮只贡献个位，其余各位留给递归调用。",
               "输入 123 时，本轮贡献为 3。"),
        _Blank("让下一层处理更短的数", "每次递归都要变小，同时保留尚未计算的所有数位。",
               ("n / 10", "(n - n % 10) / 10"), ("n", "n % 10", "n - 1"),
               "下一层应去掉本轮已处理的个位。",
               "输入 204 时，下一层处理 20，最终得到 6。"),
    ),
    _exercise(
        "swap",
        [("a", "char **", "第一个字符串指针的地址"), ("b", "char **", "第二个字符串指针的地址"),
         ("temp", "char *", "暂存原先第一个单词的首地址")],
        r'''void swap_words(char **a, char **b) {
    char *temp = @1;
    *a = @2;
    *b = @3;
}

int main(void) {
    char red[] = "red", blue[] = "blue";
    char *first = red, *second = blue;
    swap_words(&first, &second);
    printf("%s %s\n", first, second);
    return 0;
}
''',
        '''A(["传入两个指针的地址"]) --> B["@1"] --> C["@2"] --> D["@3"] --> E(["输出交换后的两个单词"])''',
        "识别两层指针各自指向的对象。", "返回主函数后验证两个指针的指向已经互换。",
        _Blank("暂存第一个单词的首地址", "从二级指针出发，访问几层才能拿到字符串指针？",
               ("*a", "*(a)", "a[0]"), ("a", "**a", "*b", "b"),
               "要保存的是第一个单词的首地址，以免下一步覆盖后丢失。",
               "先保存 red 的首地址，最后才能让第二个指针指向 red。"),
        _Blank("替换第一个字符串指针", "第二个指针当前保存着哪个单词的首地址？",
               ("*b", "*(b)", "b[0]"), ("b", "**b", "temp", "*a"),
               "第一个指针要指向原来的第二个单词。",
               "主函数中的 first 原先指向 red，此步之后应指向 blue。"),
        _Blank("恢复先前暂存的首地址", "第一个指针已被改写，原来的首地址还存放在哪里？",
               ("temp", "&temp[0]"), ("*a", "*b", "a", "b", "*temp"),
               "用暂存值完成交换，不能再从已经改写的指针取原地址。",
               "正确输出应为 blue red，若两个都指向 blue 就丢失了原来的地址。"),
    ),
    _exercise(
        "seek",
        [("k", "int", "从一开始的记录序号"), ("fp", "FILE *", "以二进制方式打开的输入文件"),
         ("offset", "long", "从文件开头定位的字节数"), ("value", "int", "读到的一条整数记录"),
         ("count", "size_t", "成功读入的完整记录数")],
        r'''int main(void) {
    int k, value;
    if (scanf("%d", &k) != 1 || k < 1 || k > 100) return 1;
    FILE *fp = fopen("records.bin", "rb");
    if (fp == NULL) {
        printf("打开失败\n");
        return 1;
    }
    long offset = @1;
    if (fseek(fp, offset, SEEK_SET) != 0) {
        fclose(fp);
        printf("定位失败\n");
        return 1;
    }
    size_t count = fread(&value, sizeof value, 1, fp);
    fclose(fp);
    if (@2) {
        printf("读取失败\n");
        return 1;
    }
    printf("%d\n", value);
    return 0;
}
''',
        '''A(["读取序号并打开文件"]) --> B{"打开成功吗"}
B -->|"否"| C(["报告打开失败"])
B -->|"是"| D["@1"] --> E{"定位成功吗"}
E -->|"否"| F(["关闭文件并报告定位失败"])
E -->|"是"| G["读取一条记录并关闭文件"] --> H{"@2"}
H -->|"是"| I(["报告读取失败"])
H -->|"否"| J(["输出记录"])''',
        "先在本机准备由 int 记录组成的二进制文件 records.bin，检查打开是否成功。",
        "打开成功后每条退出路径都要关闭文件，仅输出完整读到的记录。",
        _Blank("计算定位所需的字节偏移", "目标记录前有几条完整记录？每一条在本机占多少字节？",
               ("(k - 1) * sizeof(int)", "sizeof(int) * (k - 1)", "(k - 1) * sizeof value",
                "(k - 1) * sizeof(value)", "sizeof value * (k - 1)", "sizeof(value) * (k - 1)",
                "(long)(k - 1) * sizeof(int)", "(k - 1) * (long) sizeof(int)"),
               ("k * sizeof(int)", "sizeof(int) * k", "k * sizeof value", "k - 1", "k"),
               "序号从一开始，文件的第一个字节偏移为零，后续每次要跨过一整条记录。",
               "若本机 int 占 4 字节，第一条和第二条的偏移应分别为 0、4。"),
        _Blank("是否未读到完整记录", "读入函数报告的是完整读到的元素个数。只请求一项时，可能有哪两种结果？",
               ("count != 1", "1 != count", "count == 0", "0 == count", "!count", "count < 1", "1 > count"),
               ("count == 1", "count", "count > 0", "count < 0"),
               "定位成功并不保证存在完整的一条记录，读到一项才可以输出。",
               "文件内只有两条记录时，请求第三条不能输出未初始化的整数。"),
    ),
)
