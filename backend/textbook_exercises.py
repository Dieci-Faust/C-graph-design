"""《C语言程序设计（第4版）》（高等教育出版社 · 何钦铭、颜晖）课本习题迁移题库。"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from backend.topic_drills import build_topic_drills

TEXTBOOK_EXERCISES: tuple[dict[str, Any], ...] = (
    # ---------- 第2章 用C语言编写程序 ----------
    {
        "id": "tb-2-1",
        "source_ref": "习题 2-1",
        "title": "求整数均值",
        "chapter": "第2章 用C语言编写程序",
        "topics": ["2.1-2.2"],
        "problem": "输入 4 个整数，计算并输出它们的和与平均值，其中平均值精确到小数点后 1 位。",
        "shared_skill": "基础输入输出、变量类型规划与算术表达式顺序计算",
        "variation_point": "由单个公式计算迁移到多变量求和并避免整数除法丢小数",
        "keywords": ("整数", "平均", "求和", "小数", "输入", "输出"),
    },
    {
        "id": "tb-2-2",
        "source_ref": "习题 2-2",
        "title": "阶梯电价计算",
        "chapter": "第2章 用C语言编写程序",
        "topics": ["2.1-2.2", "2.3"],
        "problem": "居民阶梯电价：月用电量不超过 50 千瓦时按 0.53 元/千瓦时计费；超过 50 千瓦时的部分每千瓦时加收 0.05 元。输入用电量，输出应交电费（保留两位小数），若输入小于 0 则输出“输入无效”。",
        "shared_skill": "分段函数思想与 if-else 区间边界划分",
        "variation_point": "将抽象数学分段函数迁移到带超额累进和非法值拦截的实际计费场景",
        "keywords": ("分段", "函数", "电价", "计费", "分支", "区间"),
    },
    {
        "id": "tb-2-4",
        "source_ref": "习题 2-4",
        "title": "求交错序列前 N 项和",
        "chapter": "第2章 用C语言编写程序",
        "topics": ["2.1-2.2", "2.4"],
        "problem": "输入正整数 n，使用 for 循环计算交错序列 1 - 2/3 + 3/5 - 4/7 + 5/9 - ... 的前 n 项之和，输出保留三位小数。",
        "shared_skill": "指定次数 for 循环中的项数控制与浮点累加",
        "variation_point": "在固定次数循环中叠加正负号交替与分子分母同步递推",
        "keywords": ("循环", "乘方", "阶乘", "序列", "求和", "交错", "for"),
    },
    {
        "id": "tb-2-5",
        "source_ref": "习题 2-5",
        "title": "输出乘方表与阶乘表",
        "chapter": "第2章 用C语言编写程序",
        "topics": ["2.5"],
        "problem": "输入正整数 n（1 ≤ n ≤ 10），输出 1 到 n 的乘方表与阶乘表：第 i 行依次输出 i、2 的 i 次方、i 的阶乘三个值。2 的 i 次方可调用 <math.h> 的 pow 函数；阶乘要求用循环累乘逐个递推得到（阶乘变量只在循环前初始化一次，不要每行从头重算）。",
        "shared_skill": "for 循环内的滚动累乘（阶乘递推）与库函数 pow 的调用",
        "variation_point": "从单个数求阶乘迁移为在同一层循环里逐行打印乘方表与阶乘对照表，避免每行重复从头连乘",
        "keywords": ("乘方", "阶乘", "循环", "累乘", "pow", "乘方表", "阶乘表", "for"),
    },
    # ---------- 第3章 分支结构 ----------
    {
        "id": "tb-3-1",
        "source_ref": "习题 3-1",
        "title": "三个整数比较大小",
        "chapter": "第3章 分支结构",
        "topics": ["3.1"],
        "problem": "输入任意 3 个整数，将它们按从小到大的顺序用 -> 连接输出（例如 1->2->3）。",
        "shared_skill": "条件比较与分支逻辑组织",
        "variation_point": "从两值比较升级为三值有序排列与临时变量交换",
        "keywords": ("比较", "大小", "分支", "猜数", "判断", "排序"),
    },
    {
        "id": "tb-3-2",
        "source_ref": "习题 3-2",
        "title": "高速公路超速处罚",
        "chapter": "第3章 分支结构",
        "topics": ["3.1", "3.2"],
        "problem": "输入车辆实际车速和道路限速（均为正整数）。若超出限速不足 10% 输出 OK；达到或超过限速 10% 但不足 50% 罚款 200 元并输出超速百分比；达到或超过 50% 吊销驾驶证并输出超速百分比（四舍五入取整）。",
        "shared_skill": "多分支 else-if 阶梯设计与阈值边界（< 与 >=）把控",
        "variation_point": "结合浮点比例计算与区间闭开边界的精确判定",
        "keywords": ("分支", "判断", "区间", "闰年", "阶梯", "超速"),
    },
    {
        "id": "tb-3-4",
        "source_ref": "习题 3-4",
        "title": "百分制成绩转五分制等级",
        "chapter": "第3章 分支结构",
        "topics": ["3.3"],
        "problem": "输入一个 0 到 100 的整数成绩，使用 switch 结构将其转换为五分制等级输出：90 及以上为 A，80~89 为 B，70~79 为 C，60~69 为 D，60 以下为 E。",
        "shared_skill": "switch-case-break-default 离散多分支映射",
        "variation_point": "通过 score / 10 将连续区间压缩为离散 case 标签并注意 break 防穿透",
        "keywords": ("switch", "售货机", "价格", "等级", "成绩", "编号", "多分支"),
    },
    # ---------- 第4章 循环结构 ----------
    {
        "id": "tb-4-1",
        "source_ref": "习题 4-1",
        "title": "求一批正整数中的奇数和",
        "chapter": "第4章 循环结构",
        "topics": ["4.1"],
        "problem": "输入一批正整数（以 0 或负整数作为输入结束标志），计算并输出其中所有奇数的和。",
        "shared_skill": "循环筛选条件（取余判奇偶）与累加器更新",
        "variation_point": "将已知上限 n 的 for 循环迁移为由哨兵值终止的 while 循环",
        "keywords": ("奇数", "偶数", "求和", "累加", "while", "循环"),
    },
    {
        "id": "tb-4-2",
        "source_ref": "习题 4-2",
        "title": "求幂级数展开的部分和",
        "chapter": "第4章 循环结构",
        "topics": ["4.1"],
        "problem": "输入实数 x（0 <= x <= 5），利用级数 1 + x + x^2/2! + x^3/3! + ... 计算 e^x 的近似值，累加直到最后一项的绝对值小于 0.00001 为止，输出保留四位小数。",
        "shared_skill": "精度终止条件循环与逐项递推状态更新",
        "variation_point": "从格雷戈里交错级数迁移到指数级数，用前一项递推下一项避免阶乘溢出",
        "keywords": ("级数", "近似", "精度", "格雷戈里", "阶乘", "while", "fabs"),
    },
    {
        "id": "tb-4-4",
        "source_ref": "习题 4-4",
        "title": "用 do-while 统计整数位数",
        "chapter": "第4章 循环结构",
        "topics": ["4.2"],
        "problem": "输入一个非负整数 n（0 ≤ n ≤ 10^9），使用 do-while 循环反复执行“n = n / 10”来统计并输出它的位数（约定 0 也是 1 位数，循环体至少执行一次才能正确处理 n == 0 的情形）。",
        "shared_skill": "do-while 循环「先执行一次循环体、再判断条件」的结构特点",
        "variation_point": "从先判条件的 while 迁移到至少执行一次的 do-while，利用先除后判自然覆盖 n == 0 的边界",
        "keywords": ("do-while", "do", "while", "位数", "循环", "数字"),
    },
    {
        "id": "tb-4-6",
        "source_ref": "习题 4-6",
        "title": "统计区间内素数个数并求和",
        "chapter": "第4章 循环结构",
        "topics": ["4.3", "4.4-4.5"],
        "problem": "输入两个正整数 m 和 n（1 <= m <= n <= 500），统计并输出 m 到 n 之间所有素数的个数以及它们的和。",
        "shared_skill": "标志位判断素数与命中因数即 break 提前结束",
        "variation_point": "将单个数素数判定嵌套进外层区间遍历，并注意 1 不是素数的边界",
        "keywords": ("素数", "因数", "break", "嵌套", "统计", "区间"),
    },
    # ---------- 第5章 函数 ----------
    {
        "id": "tb-5-1",
        "source_ref": "习题 5-1",
        "title": "定义符号函数 sign(x)",
        "chapter": "第5章 函数",
        "topics": ["5.1"],
        "problem": "编写自定义函数 int sign(int x)，当 x > 0 返回 1，x == 0 返回 0，x < 0 返回 -1。在 main 函数中输入整数 x，调用 sign 函数并输出结果。",
        "shared_skill": "自定义函数的原型声明、值传递参数与返回值设计",
        "variation_point": "把分段判断逻辑封装成独立可复用函数，区分函数内 return 与 main 内输出",
        "keywords": ("函数", "圆柱", "体积", "返回值", "声明", "分段"),
    },
    {
        "id": "tb-5-3",
        "source_ref": "习题 5-3",
        "title": "使用函数计算两点间距离",
        "chapter": "第5章 函数",
        "topics": ["5.1"],
        "problem": "编写函数 double dist(double x1, double y1, double x2, double y2) 计算平面上两点 (x1, y1) 与 (x2, y2) 之间的距离。在 main 中输入四个实数，调用函数并保留两位小数输出结果。",
        "shared_skill": "多参数浮点计算函数的定义、调用与 <math.h> 协同",
        "variation_point": "从双参数几何公式迁移到四参数坐标公式，注意形参顺序与返回类型匹配",
        "keywords": ("函数", "距离", "公式", "圆柱", "体积", "double", "math"),
    },
    {
        "id": "tb-5-4",
        "source_ref": "习题 5-4",
        "title": "用静态局部变量实现调用计数器",
        "chapter": "第5章 函数",
        "topics": ["5.3"],
        "problem": "编写函数 int next_id(void)：在函数内部用 static 局部变量保存当前序号（只在首次调用时初始化一次），每次调用先加 1 再返回。在 main 中连续调用 5 次并按 1 2 3 4 5 的格式输出每次的返回值，体会它与普通局部变量（每次调用都会重新创建）的区别。",
        "shared_skill": "static 局部变量生存期贯穿整个程序、只初始化一次且跨调用保持取值",
        "variation_point": "从普通局部变量每次调用重新创建迁移到 static 局部变量跨调用保持并累计状态",
        "keywords": ("static", "静态", "局部变量", "作用域", "生存期", "计数器", "函数"),
    },
    {
        "id": "tb-5-6",
        "source_ref": "习题 5-6",
        "title": "使用 void 函数打印空心数字金字塔",
        "chapter": "第5章 函数",
        "topics": ["5.1", "5.2"],
        "problem": "定义无返回值函数 void hollowPyramid(int n)，在屏幕上打印 n 行空心数字金字塔（仅首行、末行以及每行首尾位置输出行号数字，其余位置输出空格）。在 main 中输入 1~9 的整数 n 并调用。",
        "shared_skill": "void 函数封装与内外层循环控制空格和数字输出",
        "variation_point": "从实心数字金字塔迁移到空心轮廓判定，增加首尾列与底边特殊条件",
        "keywords": ("金字塔", "void", "函数", "图形", "空格", "打印"),
    },
    # ---------- 第6章 回顾数据类型和表达式 ----------
    {
        "id": "tb-6-1",
        "source_ref": "习题 6-1",
        "title": "分类统计一行字符",
        "chapter": "第6章 回顾数据类型和表达式",
        "topics": ["6.1", "6.2", "6.3"],
        "problem": "输入一行字符（以换行符结束），逐字符读取并分别统计其中英文字母、空格、数字字符和其他字符的个数。",
        "shared_skill": "字符类型 char、getchar 循环读入与 ASCII 区间比较",
        "variation_point": "从单字符读取/大小写转换迁移到逐字符流式分类计数，区分空格与换行结束符",
        "keywords": ("字符", "输入", "空白", "字母", "大小写", "getchar", "统计"),
    },
    {
        "id": "tb-6-2",
        "source_ref": "习题 6-2",
        "title": "求特殊 a 串数列之和",
        "chapter": "第6章 回顾数据类型和表达式",
        "topics": ["6.1", "6.4"],
        "problem": "输入两个正整数 a（1 <= a <= 9）和 n（1 <= n <= 9），计算 a + aa + aaa + ... + aa...a（n 个 a）之和并输出，注意避免中途计算溢出。",
        "shared_skill": "整型范围评估、递推构造表达式与复合赋值运算",
        "variation_point": "由单一表达式求值迁移到十进制进位递推项构造与长整型防溢出意识",
        "keywords": ("整数", "表达式", "平均", "类型", "转换", "数列", "溢出"),
    },
    {
        "id": "tb-6-7",
        "source_ref": "习题 6-7",
        "title": "简单计算器（顺序从左到右）",
        "chapter": "第6章 回顾数据类型和表达式",
        "topics": ["6.2", "6.3", "6.4"],
        "problem": "输入一个仅包含整数和 +、-、*、/ 四则运算符、以 = 结尾的表达式（无优先级，严格从左到右计算），计算结果；若除数为 0 或出现非法运算符则输出 ERROR。",
        "shared_skill": "数字与运算符字符交替读取、状态更新与异常边界拦截",
        "variation_point": "将“数字后读字符”的单次交互迁移为连续交替读数与操作符的解析循环",
        "keywords": ("数字", "字符", "运算符", "除法", "输入", "计算器"),
    },
    # ---------- 第7章 数组 ----------
    {
        "id": "tb-7-1",
        "source_ref": "习题 7-1",
        "title": "选择法降序排序",
        "chapter": "第7章 数组",
        "topics": ["7.1"],
        "problem": "输入正整数 n（1 <= n <= 10）和 n 个整数存入一维数组，使用选择排序法将这 n 个整数从大到小排序后输出。",
        "shared_skill": "一维数组下标范围控制与在未排序区间寻找最大值下标",
        "variation_point": "将“单趟找数组最大值”迁移为“每趟找最大值下标并与当前位置交换”的选择排序",
        "keywords": ("数组", "最大值", "下标", "排序", "选择", "最高分"),
    },
    {
        "id": "tb-7-3",
        "source_ref": "习题 7-3",
        "title": "判断上三角矩阵",
        "chapter": "第7章 数组",
        "topics": ["7.2"],
        "problem": "输入方阵阶数 n（1 <= n <= 10）及 n×n 整数矩阵，判断该矩阵是否为上三角矩阵（主对角线以下的元素全部为 0），输出 YES 或 NO。",
        "shared_skill": "二维数组行列双层循环遍历与标志位提前判定",
        "variation_point": "从一维下标范围控制迁移到二维行号 i 与列号 j 的对角线位置关系（i > j）",
        "keywords": ("矩阵", "二维", "数组", "对角线", "下标"),
    },
    {
        "id": "tb-7-7",
        "source_ref": "习题 7-7",
        "title": "字符串中大写字母镜像替换",
        "chapter": "第7章 数组",
        "topics": ["7.3"],
        "problem": "输入一行不超过 80 个字符的字符串，将其中的大写英文字母按 A↔Z、B↔Y、C↔X……的规则对称替换，其他字符保持不变，输出替换后的字符串。",
        "shared_skill": "字符数组遍历至 '\\0' 结束符与 ASCII 编码对称变换",
        "variation_point": "将单个字符数组判断迁移为原地字符映射替换并注意 fgets 末尾换行处理",
        "keywords": ("字符串", "回文", "字符", "数组", "替换", "字母"),
    },
    # ---------- 第8章 指针 ----------
    {
        "id": "tb-8-1",
        "source_ref": "习题 8-1",
        "title": "用指针拆分实数的整数与小数部分",
        "chapter": "第8章 指针",
        "topics": ["8.1", "8.2"],
        "problem": "编写函数 void splitfloat(double x, int *intpart, double *fracpart)，将实数 x 拆分为整数部分和小数部分，并通过指针参数带回结果；在 main 中输入实数并调用输出。",
        "shared_skill": "一级指针作函数参数（地址传递）与解引用写回多结果",
        "variation_point": "突破 C 函数只能 return 单个值的限制，用两个指针形参同步回传整型与浮点结果",
        "keywords": ("指针", "参数", "交换", "地址", "拆分", "小数"),
    },
    {
        "id": "tb-8-2",
        "source_ref": "习题 8-2",
        "title": "在数组中用指针查找指定元素",
        "chapter": "第8章 指针",
        "topics": ["8.1", "8.3"],
        "problem": "编写函数 int search(int *list, int n, int x)，使用指针遍历数组查找元素 x，找到则返回首次出现的最小下标，未找到返回 -1。在 main 中测试并输出结果。",
        "shared_skill": "指针遍历一维数组、指针偏移与边界检查",
        "variation_point": "将下标访问 a[i] 迁移为指针算术 *(list + i) 或移动指针定位元素",
        "keywords": ("指针", "数组", "查找", "排序", "遍历"),
    },
    {
        "id": "tb-8-4",
        "source_ref": "习题 8-4",
        "title": "用 malloc 动态申请数组求平均值",
        "chapter": "第8章 指针",
        "topics": ["8.5"],
        "problem": "输入正整数 n（1 ≤ n ≤ 100），使用 malloc 动态申请可存放 n 个 int 的连续内存空间，读入 n 个整数并计算它们的平均值（保留两位小数）后输出；若 malloc 返回 NULL 则输出“内存分配失败”并结束，正常结束前必须用 free 释放该空间。",
        "shared_skill": "malloc 按运行期规模动态申请数组空间、分配失败判空与 free 成对释放",
        "variation_point": "从编译期确定长度的静态数组迁移到运行期按 n 动态申请，强调检查返回值并在使用完毕后释放",
        "keywords": ("malloc", "free", "动态内存", "动态", "内存", "指针", "NULL", "释放"),
    },
    {
        "id": "tb-8-6",
        "source_ref": "习题 8-6",
        "title": "用指针删除字符串中的指定字符",
        "chapter": "第8章 指针",
        "topics": ["8.4"],
        "problem": "编写函数 void delchar(char *str, char c)，原地删除字符串 str 中出现的所有字符 c，并确保结果字符串以 '\\0' 正确结尾。",
        "shared_skill": "字符指针扫描、双指针原地覆写与结束符封口",
        "variation_point": "引入读写双指针思想，避免删除字符后遗留脏尾字符",
        "keywords": ("字符串", "指针", "字符", "压缩", "删除"),
    },
    # ---------- 第9章 结构 ----------
    {
        "id": "tb-9-1",
        "source_ref": "习题 9-1",
        "title": "结构体实现时间加 n 秒换算",
        "chapter": "第9章 结构",
        "topics": ["9.1"],
        "problem": "定义包含时、分、秒成员的结构体 struct Time，读入 hh:mm:ss 格式的时间与正整数 n（< 60），计算并按补零两位格式输出再过 n 秒后的时间（满 24 小时归零）。",
        "shared_skill": "struct 定义、结构体成员点访问与多级进位边界",
        "variation_point": "将分散的整数变量打包为结构体，集中处理秒→分→时的级联进位与跨日归零",
        "keywords": ("结构", "struct", "时间", "进位", "换算"),
    },
    {
        "id": "tb-9-4",
        "source_ref": "习题 9-4",
        "title": "查找价格最高与最低的书籍",
        "chapter": "第9章 结构",
        "topics": ["9.1", "9.2"],
        "problem": "定义书籍结构体（包含书名和价格），读入 n（n <= 10）本书的信息存入结构体数组，找出并输出价格最高和最低的书籍价格（保留两位小数）及书名。",
        "shared_skill": "结构体数组遍历与按成员字段维护最值下标",
        "variation_point": "从纯数字最值迁移到记录结构体数组中的最值索引，注意读整数后处理残留换行再读带空格书名",
        "keywords": ("结构", "数组", "最高", "最低", "排序", "成绩", "书籍"),
    },
    {
        "id": "tb-9-6",
        "source_ref": "习题 9-6",
        "title": "按等级统计结构体学生成绩",
        "chapter": "第9章 结构",
        "topics": ["9.2", "9.3"],
        "problem": "定义学生结构体（学号、姓名、成绩、等级），编写函数 int set_grade(struct Student *p, int n) 通过结构体指针批量设置每个学生的等级（A/B/C/D）并返回不及格人数。",
        "shared_skill": "结构体指针传参、-> 访问成员与批量修改结构字段",
        "variation_point": "结合结构体数组传址修改成员与统计返回值双任务",
        "keywords": ("结构", "指针", "成绩", "修改", "学生", "等级"),
    },
    # ---------- 第10章 函数与程序结构 ----------
    {
        "id": "tb-10-1",
        "source_ref": "习题 10-1",
        "title": "模块化统计满足条件的三位数",
        "chapter": "第10章 函数与程序结构",
        "topics": ["10.1"],
        "problem": "编写函数 int search(int n)，统计 101 到 n（101 <= n <= 999）之间所有既是完全平方数、又有两位数字相同的整数个数，并拆分子逻辑清晰实现。",
        "shared_skill": "自顶向下函数模块化拆分与数位分离条件组合",
        "variation_point": "通过枚举平方根而非逐一开方简化搜索空间，并拆解出独立的数位校验逻辑",
        "keywords": ("模块", "函数", "有序表", "统计", "平方"),
    },
    {
        "id": "tb-10-4",
        "source_ref": "习题 10-4",
        "title": "递归实现求 x 的 n 次幂",
        "chapter": "第10章 函数与程序结构",
        "topics": ["10.2"],
        "problem": "编写递归函数 double calc_pow(double x, int n)，利用递推关系计算并返回 x 的 n 次方（n >= 0），在 main 中测试输出。",
        "shared_skill": "递归基线终止条件与问题规模逐步缩小的递推调用",
        "variation_point": "将循环累乘思想迁移为递归自调用，重点把控 n == 0 基准出口防止无限递归",
        "keywords": ("递归", "汉诺塔", "阶乘", "次方", "幂"),
    },
    {
        "id": "tb-10-5",
        "source_ref": "习题 10-5",
        "title": "用 extern 声明与 static 函数理解文件作用域",
        "chapter": "第10章 函数与程序结构",
        "topics": ["10.4"],
        "problem": "在一个单文件程序中，全局变量 int total = 0; 的定义写在 main 函数之后。请先在文件开头用 extern 声明引用 total，再定义一个 static 函数 void add(int x) 把 x 累加到 total（static 限定 add 只在本文件内可见）。main 中输入 n（1 ≤ n ≤ 100）和 n 个整数，逐个调用 add 后输出 total。",
        "shared_skill": "extern 外部变量声明与 static 文件作用域函数的链接属性控制",
        "variation_point": "从 main 内的局部变量迁移到文件作用域：用 extern 让声明先于定义可见，用 static 把辅助函数限制在本文件内",
        "keywords": ("extern", "static", "作用域", "全局变量", "文件作用域", "声明"),
    },
    {
        "id": "tb-10-6",
        "source_ref": "习题 10-6",
        "title": "递归求斐波那契数列第 n 项",
        "chapter": "第10章 函数与程序结构",
        "topics": ["10.2", "10.3"],
        "problem": "使用 #define 定义允许的最大项数上限，编写递归函数 int fib(int n) 计算斐波那契数列第 n 项（fib(0)=0, fib(1)=1），在 main 中读入合法 n 并输出结果。",
        "shared_skill": "双分支递归出口设计与 #define 符号常量边界检查",
        "variation_point": "从单分支线性递归迁移到双基线条件（n==0 与 n==1）的树形递归",
        "keywords": ("递归", "宏", "define", "斐波那契", "数列"),
    },
    # ---------- 第11章 指针进阶 ----------
    {
        "id": "tb-11-1",
        "source_ref": "习题 11-1",
        "title": "用指针数组返回月份英文名",
        "chapter": "第11章 指针进阶",
        "topics": ["11.1", "11.2"],
        "problem": "编写返回字符指针的函数 char *getmonth(int n)，利用指针数组存放 1~12 月份英文名称，输入合法月份返回对应字符串指针，非法返回 NULL。",
        "shared_skill": "字符指针数组组织字符串表与返回指针函数的空指针校验",
        "variation_point": "避免冗长 switch 重复输出，用指针数组查表并检查调用方对 NULL 返回值的防护",
        "keywords": ("指针数组", "二级指针", "月份", "索引", "返回指针"),
    },
    {
        "id": "tb-11-4",
        "source_ref": "习题 11-4",
        "title": "指针函数实现字符串定位查找",
        "chapter": "第11章 指针进阶",
        "topics": ["11.2"],
        "problem": "编写函数 char *match(char *s, char ch)，在字符串 s 中查找字符 ch 首次出现的位置并返回该位置指针；若未找到则返回 NULL，主函数从返回位置起输出子串。",
        "shared_skill": "指针遍历定位与返回有效地址/NULL 契约设计",
        "variation_point": "从返回整数下标迁移为直接返回指向原串内部元素的字符指针",
        "keywords": ("指针", "定位", "字符串", "函数", "查找"),
    },
    {
        "id": "tb-11-6",
        "source_ref": "习题 11-6",
        "title": "单向链表删除指定值的全部节点",
        "chapter": "第11章 指针进阶",
        "topics": ["11.3"],
        "problem": "已知单向链表节点结构体包含 int data 和 struct Node *next。编写函数删除链表中所有 data 等于 m 的节点并释放内存，返回新的头指针（注意处理头节点被删的情况）。",
        "shared_skill": "单向链表前驱/当前双指针遍历、断链重连与 free 释放",
        "variation_point": "将链表顺序遍历迁移到动态删节点，核心难点在于头节点删除及连续命中时的指针推进",
        "keywords": ("链表", "节点", "malloc", "free", "删除", "头指针"),
    },
    # ---------- 第12章 文件 ----------
    {
        "id": "tb-12-1",
        "source_ref": "习题 12-1",
        "title": "统计文本文件中的字符与行数",
        "chapter": "第12章 文件",
        "topics": ["12.1"],
        "problem": "以只读方式打开指定文本文件，逐字符读取直到 EOF，分别统计文件中的字母数、数字字符数与总行数；若文件打开失败则提示错误并安全退出，结束前关闭文件。",
        "shared_skill": "FILE* 打开判空、fgetc/EOF 循环读取与 fclose 资源回收",
        "variation_point": "将标准输入字符统计迁移到磁盘文本流，强调 int 接收 fgetc 返回值以正确识别 EOF",
        "keywords": ("文件", "文本", "fopen", "EOF", "统计", "字符"),
    },
    {
        "id": "tb-12-2",
        "source_ref": "习题 12-2",
        "title": "文本文件筛选偶数并写入新文件",
        "chapter": "第12章 文件",
        "topics": ["12.1"],
        "problem": "从输入文本文件 in.txt 读取若干整数，筛选出其中所有的偶数并写入输出文件 out.txt（每行一个），做好两个文件指针的打开失败检查与关闭。",
        "shared_skill": "双文件流协同（fscanf 读 + fprintf 写）与安全资源释放",
        "variation_point": "由单文件只读迁移到读写双文件流，注意第二个文件打开失败时也要关闭第一个文件",
        "keywords": ("文件", "偶数", "读写", "fscanf", "fprintf", "筛选"),
    },
    {
        "id": "tb-12-3",
        "source_ref": "习题 12-3",
        "title": "二进制文件读写学生结构体记录",
        "chapter": "第12章 文件",
        "topics": ["12.2", "12.3"],
        "problem": "定义学生结构体，使用 fwrite 将 n 条学生记录写入二进制文件 students.dat，再以只读二进制模式重新打开，使用 fread 逐条读出并打印最高分学生信息。",
        "shared_skill": "二进制块读写 fread/fwrite 与结构体持久化结合",
        "variation_point": "从格式化文本读写迁移到结构体内存块直接序列化与反序列化",
        "keywords": ("二进制", "fread", "fwrite", "fseek", "结构体", "记录", "文件"),
    },
)


# 基准评测仍以原 38 题为准，迁移另外包含明确标注出处的自编同步练习。
TRANSFER_EXERCISES = TEXTBOOK_EXERCISES + build_topic_drills()

_DEDUP_STRIP_RE = re.compile(r"[\s，。、；：！？]+")


def _normalize_problem_text(text: str) -> str:
    # 保留小数点、括号、阶乘和比较等算符，避免把 1.5 与 15、x!=0 与 x=0 合并。
    return _DEDUP_STRIP_RE.sub("", text).rstrip(".?,;:").lower()


_LOCAL_IDS = {_normalize_problem_text(ex["problem"]): ex["id"] for ex in TRANSFER_EXERCISES}


def online_exercise_id(problem: str) -> str:
    """跨模式换题时，相同题干使用同一个历史编号。"""
    key = _normalize_problem_text(problem)
    if key in _LOCAL_IDS:
        return _LOCAL_IDS[key]
    return "ai-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def _keyword_matches(kw: str, cur_low: str) -> bool:
    kw_low = kw.lower()
    if kw_low.isascii() and len(kw_low) >= 2:
        # 使用 re.ASCII 边界，既防止 "for" 误命中 "format"，也兼容中文与英文紧邻（如 "使用for循环"）
        return bool(re.search(rf"\b{re.escape(kw_low)}\b", cur_low, re.ASCII))
    return kw_low in cur_low


def _tokenize_chinese_and_words(text: str) -> set[str]:
    low = text.lower()
    tokens = set(re.findall(r"[a-z_][a-z0-9_]*", low))
    # 收集 2-gram 中文词片用于粗粒度相似度匹配
    clean = re.sub(r"\s+", "", low)
    zh_chunks = re.findall(r"[\u4e00-\u9fff]+", clean)
    for chunk in zh_chunks:
        for i in range(len(chunk) - 1):
            tokens.add(chunk[i : i + 2])
    return tokens


def pick_textbook_transfer_exercise(
    chapter: str,
    selected_topic_ids: set[str],
    current_problem: str = "",
    exclude_ids: list[str] | None = None,
) -> dict[str, Any]:
    """在本章已勾选细则内选题，相关性相同时优先课本原题。"""
    # 客户端按展示顺序维护最近记录，兼容旧版离线 AI 返回的带前缀 ID。
    last_seen = {eid.removeprefix("mock-ai-"): pos for pos, eid in enumerate(exclude_ids or [])}
    normalized_cur = _normalize_problem_text(current_problem)

    eligible = [
        ex for ex in TRANSFER_EXERCISES
        if ex["chapter"] == chapter
        and set(ex["topics"]).issubset(selected_topic_ids)
        and _normalize_problem_text(ex["problem"]) != normalized_cur
    ]
    if not eligible:
        raise ValueError("已勾选细则暂无其他练习，请手动调整细则或更换题目。")

    cur_low = current_problem.lower()
    cur_tokens = _tokenize_chinese_and_words(current_problem)

    def _rank_key(ex: dict[str, Any]) -> tuple[Any, ...]:
        kw_hits = sum(1 for kw in ex.get("keywords", ()) if _keyword_matches(kw, cur_low))
        ex_tokens = _tokenize_chinese_and_words(f"{ex['title']} {ex['problem']} {ex['shared_skill']}")
        overlap_count = kw_hits * 3 + len(cur_tokens & ex_tokens)
        # 未见过的题排在最前。轮完后优先最早展示的一题，避免固定返回同一题。
        return (last_seen.get(ex["id"], -1), -overlap_count, ex["id"].startswith("drill-"),
                len(ex["topics"]), ex["id"])

    best = min(eligible, key=_rank_key)
    is_drill = best["id"].startswith("drill-")
    return {
        "exercise_id": best["id"],
        "source_mode": "textbook",
        "source_label": f"课本同步 · {best['source_ref']}" if is_drill else f"课本习题 · {best['source_ref']}",
        "title": best["title"],
        "chapter": best["chapter"],
        "topics": list(best["topics"]),
        "problem": best["problem"],
        "shared_skill": best["shared_skill"],
        "variation_point": best["variation_point"],
        "model_advisory": (
            "当前细则除原题外只有这一道练习，可选题目已全部展示。"
            if len(eligible) == 1
            else "符合当前细则的其他练习已全部展示，正在按顺序复习。"
            if best["id"] in last_seen else ""
        ),
    }
