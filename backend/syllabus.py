"""《C语言程序设计（第4版）》（高等教育出版社 · 何钦铭、颜晖）章节与细则定义。"""

from __future__ import annotations

from typing import Any

TEXTBOOK_TITLE = "《C语言程序设计（第4版）》（高等教育出版社 · 何钦铭、颜晖）"

CHAPTER_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "code": "第2章",
        "name": "第2章 用C语言编写程序",
        "short_name": "用C语言编写程序",
        "allow": "变量、scanf/printf、算术与关系运算、简单 if-else、<math.h> 数学函数、简单 for 循环与递推、简单辅助函数调用初探（2.5）",
        "forbid": "switch、while/do-while、数组、指针、结构体、文件、C++",
        "topics": [
            {
                "id": "2.1-2.2",
                "label": "2.1-2.2 顺序输入输出与变量",
                "summary": "基本程序框架、int/double 变量定义、scanf/printf 与算术表达式",
            },
            {
                "id": "2.3",
                "label": "2.3 分段函数与数学函数",
                "summary": "简单 if-else、关系运算、调用 <math.h> 的 sqrt/pow/fabs",
            },
            {
                "id": "2.4",
                "label": "2.4 指定次数 for 循环",
                "summary": "简单 for 循环、计数控制与制表输出",
            },
            {
                "id": "2.5",
                "label": "2.5 乘方表、阶乘表与函数初探",
                "summary": "循环累乘递推，初步认识调用教材示例风格的简单辅助函数或库函数",
            },
        ],
    },
    {
        "code": "第3章",
        "name": "第3章 分支结构",
        "short_name": "分支结构",
        "allow": "第2章基础 + 多分支 if-else if、嵌套 if、char 字符与 getchar/putchar、逻辑运算、switch-case",
        "forbid": "while/do-while 与复杂嵌套循环、数组、独立自定义函数封装（聚焦单函数 main 与标准库函数调用，第5章前不要拆分自定义函数）、指针、结构体、文件",
        "topics": [
            {
                "id": "3.1",
                "label": "3.1 二分支与多分支 if-else if",
                "summary": "if-else、else if 阶梯与嵌套分支判断",
            },
            {
                "id": "3.2",
                "label": "3.2 字符型数据与逻辑运算",
                "summary": "char 类型、getchar/putchar、逻辑运算符 && / || / !",
            },
            {
                "id": "3.3",
                "label": "3.3 switch 多分支结构",
                "summary": "switch-case-break-default 固定离散值分流",
            },
        ],
    },
    {
        "code": "第4章",
        "name": "第4章 循环结构",
        "short_name": "循环结构",
        "allow": "第2-3章 + while、do-while、break/continue、标志位、嵌套循环与综合迭代",
        "forbid": "数组与字符串、独立自定义函数封装（聚焦单函数 main 与标准库函数调用，第5章前不要拆分自定义函数）、指针、结构体、文件",
        "topics": [
            {
                "id": "4.1",
                "label": "4.1 while 循环与精度控制",
                "summary": "while 条件循环、累加器、绝对值精度终止条件",
            },
            {
                "id": "4.2",
                "label": "4.2 do-while 循环",
                "summary": "先执行一次循环体再判断条件的 do-while 结构",
            },
            {
                "id": "4.3",
                "label": "4.3 break 与 continue 控制",
                "summary": "标志位变量、命中即 break 提前退出与 continue 跳过本轮",
            },
            {
                "id": "4.4-4.5",
                "label": "4.4-4.5 嵌套循环与综合迭代",
                "summary": "双重/多重循环、枚举试探、最值与递推序列",
            },
        ],
    },
    {
        "code": "第5章",
        "name": "第5章 函数",
        "short_name": "函数",
        "allow": "第2-4章 + 函数原型与定义、形参/实参值传递、return、void 函数、局部变量/全局变量/static",
        "forbid": "数组与字符串（第7章）、指针、结构体、递归（第10章）、文件",
        "topics": [
            {
                "id": "5.1",
                "label": "5.1 函数定义、声明与值传递",
                "summary": "带返回值自定义函数的原型声明、定义、形参实参值传递与调用",
            },
            {
                "id": "5.2",
                "label": "5.2 不返回结果的函数（void）",
                "summary": "用 void 函数封装打印或过程逻辑（如数字金字塔）",
            },
            {
                "id": "5.3",
                "label": "5.3 变量作用域与静态局部变量",
                "summary": "局部变量、全局变量与 static 静态局部变量的生存期",
            },
        ],
    },
    {
        "code": "第6章",
        "name": "第6章 回顾数据类型和表达式",
        "short_name": "数据类型和表达式",
        "allow": "第2-5章 + short/long/unsigned/float/double/char、格式控制、强制类型转换、++ / -- / ?: / 逗号表达式、位运算基础",
        "forbid": "数组与字符串（第7章）、指针、结构体、文件",
        "topics": [
            {
                "id": "6.1",
                "label": "6.1 数据存储与基本数据类型",
                "summary": "整型/浮点型/字符型范围、unsigned/long 与 sizeof",
            },
            {
                "id": "6.2",
                "label": "6.2 数据的格式化输入输出",
                "summary": "scanf 返回值与格式串空白控制、printf 宽度与精度、getchar/putchar",
            },
            {
                "id": "6.3",
                "label": "6.3 自动与强制类型转换",
                "summary": "整数除法转浮点、(double) 显式强转、ASCII 字符编码偏移转换",
            },
            {
                "id": "6.4",
                "label": "6.4 复合表达式与运算符",
                "summary": "自增自减 ++/--、复合赋值、三目条件运算符 ?:、逗号表达式与位运算基础",
            },
        ],
    },
    {
        "code": "第7章",
        "name": "第7章 数组",
        "short_name": "数组",
        "allow": "第2-6章 + 一维/二维静态数组、数组作函数参数、char 字符串与基础 string.h / ctype.h",
        "forbid": "指针变量与指针运算、malloc/free、结构体、文件",
        "topics": [
            {
                "id": "7.1",
                "label": "7.1 一维数组",
                "summary": "一维静态数组定义、首尾下标遍历、查找、排序与数组传参",
            },
            {
                "id": "7.2",
                "label": "7.2 二维数组",
                "summary": "二维数组定义、行列双层循环与矩阵运算",
            },
            {
                "id": "7.3",
                "label": "7.3 字符串与字符数组",
                "summary": "以 '\\0' 结尾的 char 数组、fgets/scanf(\"%s\")、strlen/strcmp/strcpy 与 ctype.h",
            },
        ],
    },
    {
        "code": "第8章",
        "name": "第8章 指针",
        "short_name": "指针",
        "allow": "第2-7章 + 一级指针、& 与 *、指针作函数参数、指针操作数组与字符串、malloc/calloc/free",
        "forbid": "结构体、二级指针与链表、文件操作",
        "topics": [
            {
                "id": "8.1",
                "label": "8.1 指针概念与基本运算",
                "summary": "一级指针定义、取址 &、解引用 * 与空指针 NULL",
            },
            {
                "id": "8.2",
                "label": "8.2 指针作为函数参数",
                "summary": "通过地址传递修改主调函数实参或返回多项结果",
            },
            {
                "id": "8.3",
                "label": "8.3 指针与数组",
                "summary": "用指针遍历数组、数组名与指针关系、指针实现排序",
            },
            {
                "id": "8.4",
                "label": "8.4 指针与字符串",
                "summary": "字符指针遍历与字符串处理函数",
            },
            {
                "id": "8.5",
                "label": "8.5 动态内存分配",
                "summary": "<stdlib.h> 中 malloc/calloc/free 与分配失败检查",
            },
        ],
    },
    {
        "code": "第9章",
        "name": "第9章 结构",
        "short_name": "结构",
        "allow": "第2-8章 + struct 定义与 typedef、结构体变量与嵌套、结构体数组、结构体指针与 ->",
        "forbid": "递归与宏预处理（第10章）、二级指针与链表（第11章）、文件操作（第12章）",
        "topics": [
            {
                "id": "9.1",
                "label": "9.1 结构类型定义与变量",
                "summary": "struct 定义、typedef 别名、成员运算符 . 与嵌套结构",
            },
            {
                "id": "9.2",
                "label": "9.2 结构数组",
                "summary": "结构体数组存储记录、条件查找与按字段排序",
            },
            {
                "id": "9.3",
                "label": "9.3 结构指针与函数传参",
                "summary": "结构体指针定义、-> 访问成员与按址修改结构成员",
            },
        ],
    },
    {
        "code": "第10章",
        "name": "第10章 函数与程序结构",
        "short_name": "函数与程序结构",
        "allow": "第2-9章 + 模块化函数拆分、递归函数、#define 宏定义与编译预处理、多文件作用域概念",
        "forbid": "指针数组、二级指针与单向链表（第11章）、文件读写（第12章）",
        "topics": [
            {
                "id": "10.1",
                "label": "10.1 模块化函数与有序表操作",
                "summary": "自顶向下函数分解、有序表插入/删除/查找",
            },
            {
                "id": "10.2",
                "label": "10.2 递归程序设计",
                "summary": "递归出口（基线条件）与递归调用关系",
            },
            {
                "id": "10.3",
                "label": "10.3 宏定义与编译预处理",
                "summary": "#define 符号常量、带参宏与条件编译基础",
            },
            {
                "id": "10.4",
                "label": "10.4 大程序结构与作用域",
                "summary": "头文件接口声明、extern 外部变量与 static 文件作用域",
            },
        ],
    },
    {
        "code": "第11章",
        "name": "第11章 指针进阶",
        "short_name": "指针进阶",
        "allow": "第2-10章 + 指针数组、二级指针、返回指针的函数、命令行参数、单向链表动态增删查",
        "forbid": "文件读写（第12章）、一切 C++ 特性",
        "topics": [
            {
                "id": "11.1",
                "label": "11.1 指针数组与二级指针",
                "summary": "char *arr[] 指针数组、二级指针 **p 与字符串索引排序",
            },
            {
                "id": "11.2",
                "label": "11.2 指针函数与命令行参数",
                "summary": "返回指针的函数、main(int argc, char *argv[]) 与基础函数指针",
            },
            {
                "id": "11.3",
                "label": "11.3 单向链表",
                "summary": "自引用结构节点、头/尾插法建表、链表遍历、插入、删除与释放",
            },
        ],
    },
    {
        "code": "第12章",
        "name": "第12章 文件",
        "short_name": "文件",
        "allow": "第2-11章 + FILE*、fopen/fclose、文本读写 fscanf/fprintf/fgets、二进制读写 fread/fwrite/fseek",
        "forbid": "一切 C++ 特性（fstream/cin/cout 等）、非标准平台 API",
        "topics": [
            {
                "id": "12.1",
                "label": "12.1 文本文件读写",
                "summary": "FILE *、fopen 判空、fscanf/fprintf/fgets/fgetc、EOF 与 fclose",
            },
            {
                "id": "12.2",
                "label": "12.2 二进制文件与随机定位",
                "summary": "fread/fwrite 数据块读写、fseek/ftell/rewind 文件定位",
            },
            {
                "id": "12.3",
                "label": "12.3 文件综合应用",
                "summary": "结合结构体记录实现读写更新与异常处理",
            },
        ],
    },
)

VALID_CHAPTERS: list[str] = [item["name"] for item in CHAPTER_DEFINITIONS]
CHAPTER_BY_NAME: dict[str, dict[str, Any]] = {item["name"]: item for item in CHAPTER_DEFINITIONS}
# 仅对两个“函数专章”强制要求自定义函数体，避免在第 7/8/9/11/12 章误拒可在 main() 内完成的基础题
FUNCTION_CHAPTERS: set[str] = {"第5章 函数", "第10章 函数与程序结构"}


def get_chapter_topics(chapter: str) -> list[dict[str, str]]:
    item = CHAPTER_BY_NAME.get(chapter)
    return list(item["topics"]) if item else []


def resolve_selected_topics(chapter: str, requested_topics: list[str] | None) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """
    校验并解析当前章节已勾选细则与未勾选细则。
    - requested_topics 为 None 时默认全选该章全部细则；
    - 接受细则 id（如 "3.1"）或完整 label（如 "3.1 二分支与多分支 if-else if"）；
    - 非法或空选择抛出 ValueError（由路由返回 400 0-Token 拦截）。
    """
    all_topics = get_chapter_topics(chapter)
    if not all_topics:
        raise ValueError("INVALID_CHAPTER")

    if requested_topics is None:
        return all_topics, []

    cleaned = [t.strip() for t in requested_topics if isinstance(t, str) and t.strip()]
    if not cleaned:
        raise ValueError("EMPTY_TOPICS")

    by_id = {t["id"]: t for t in all_topics}
    by_label = {t["label"]: t for t in all_topics}

    selected_ids: set[str] = set()
    for token in cleaned:
        if token in by_id:
            selected_ids.add(token)
        elif token in by_label:
            selected_ids.add(by_label[token]["id"])
        else:
            raise ValueError(f"INVALID_TOPICS:{token}")

    selected = [t for t in all_topics if t["id"] in selected_ids]
    excluded = [t for t in all_topics if t["id"] not in selected_ids]
    return selected, excluded
