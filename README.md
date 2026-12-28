<div align="center">

<img src="./assets/app_icon.png" alt="C语起手式 App Icon" width="84" height="84" />

# C语起手式（C-Scaffold）

**面向大一 C99 初学者的「白话思路 → 思维脚手架」AI 辅助学习工作台**

*从变量、导图和代码骨架入手，自己填完关键逻辑。*

[![Release](https://img.shields.io/github/v/release/Dieci-Faust/C-graph-design?label=Release&color=5E6AD2)](https://github.com/Dieci-Faust/C-graph-design/releases/latest)
[![CI](https://github.com/Dieci-Faust/C-graph-design/actions/workflows/ci.yml/badge.svg)](https://github.com/Dieci-Faust/C-graph-design/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)
![Standard](https://img.shields.io/badge/C-C99-5E6AD2)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](./LICENSE)

<br />

**[下载 Windows、Linux、macOS 发行包](https://github.com/Dieci-Faust/C-graph-design/releases/latest)** · [查看全部历史版本](https://github.com/Dieci-Faust/C-graph-design/releases)

[v0.7.3 下载与校验](https://github.com/Dieci-Faust/C-graph-design/releases/tag/v0.7.3) · Windows x64 / Linux x64 / macOS arm64

</div>

---

## v0.7.3 使用指南

本版新增每章离线练习、自动续练、分轮错题复习，并改进智谱轻量模型的留空与核查。使用旧版便携包的同学请先退出旧程序，保留个人配置，解压新版到独立目录。

### 第一次练习

1. 打开「API 接入」，选择离线演示。也可在启动源码前设置 `MOCK_MODE=true`。不需要密钥。
2. 选一章，点「本章离线练习」。例如第二章可以练座位计算。按提示勾选所需细则，生成骨架并填写关键逻辑。
3. 提交核查。遇到困难时可以逐空展开锦囊，根据反例订正。规则不认识的写法会提示核查未完成。
4. 从迁移卡片查看下一题能否离线核查。连续带入同章、同细则的题目时，优先推荐没见过的题。若只有两道符合范围的题，轮完两道后会回到原题。

### 用智谱练习自定义题

在「API 接入」选择智谱 BigModel，填写个人密钥并确认使用 `glm-4-flash`，保存后关闭离线演示。用自己的话写清输入类型、范围、要求的算法与输出。例如「输入 1 到 50 之间的整数 n，用 while 循环计算前 n 项的和并输出」。

- 生成时，模型标出要思考的表达式，工作台把标记转换成填空、锦囊和思考顺序图。没有有效空位的完整代码仍会被拦截。
- 看到「AI 参考 · 本地比对」时，模型只根据题目和带空骨架推断候选写法，工作台在本地与填写内容比对。此路径不向智谱传送本次填写的答案或编译诊断。其他模型或备用通道可能收到这些信息。
- 比对覆盖部分整数边界、简单算式、数组访问和函数调用。遇到「核查未完成」时保留答案，用具体输入手算或在自己的 IDE 中复核。本次不计错。模型也可能推断出错误参考，不能作为独立评分依据。
- AI 迁移会检查部分新增算法、数据结构、输入规模和分档变化。若题意不清或超出所学范围，可改选「课本习题」。

### 关掉再来

- 看到「进度已存于本机」后可关闭页面。用同一浏览器配置、主机和端口重开，最近一次练习自动恢复。点「继续上次练习」可定位未填的空。已填内容、已展开的锦囊、有效点评、导图与当前换题记录一并恢复，不会为恢复而调用模型或重复记错。
- 输入区的新草稿单独保存。成功生成另一题会替换原练习，若要长期保留多道题，请先导出 Markdown 复盘。改答案或重置后，旧点评失效。
- 多个标签页同时打开时，旧页面检测到另一页已更新或清除进度会暂停自动保存，请刷新后继续。若浏览器禁用存储、空间不足或使用无痕窗口，关掉页面后可能无法恢复。
- 使用公共电脑时，离开前请分别清除练习、草稿和错题本。设置中的「清除练习」只清除最近一次练习。清理浏览器站点数据会一并移除本地记录。

### 订正和复习

错题按章节、题干和勾选的细则归档。第一次订正通过后进入「待巩固」，重置填空或重新生成再通过才进入「已掌握」。连续重复提交同一份答案不增加掌握次数，再次答错会重新回到「待攻克」。旧版已有的掌握标记保留。

错题本优先保留未掌握题，最多 200 条。每题保留最近 3 次错因和反例。概览展示关联细则、反复出错的题数，以及最近 7 天和此前 7 天的错题核查次数。统计只覆盖当前保留的记录，不推断旧版没有记录的历史，也不代表整章正确率。

[查看开发路线](./docs/roadmap.md) · [真实模型评测和已知局限](./docs/teaching-evaluation.md)

## 上一版更新（0.7.2）

- **核查与记录**。修正部分浮点算式和等价写法的误判。改答案或重置后，旧核查结果失效。模型漏评或规则无法判断时显示“核查未完成”，错题本保持不变。
- **草稿与重试**。核查、迁移、导出和失败重试沿用原提交的题目及细则。编辑新草稿时，页面会提示两者的差异。
- **迁移练习**。课本模式提供 38 道课本原题和 55 道标明来源的自编同步练习。只在本章已勾选细则内换题，优先展示未见题，轮完后从最早展示的题开始复习。在线 AI 需要在 `topics` 中声明所用细则，漏标或超范围会切换备用通道或提示重试。模型标注与题干是否一致仍需人工核对。
- **桌面与窄屏**。启动器记住上次端口，窄屏顶栏和导图随窗口调整。手动缩放导图后，调整窗口仍保留缩放比例。

<details>
<summary>v0.7.1 更新（跨平台发行与首页安全策略）</summary>

相比 `v0.7.0`，课本题从 33 道增加到 38 道，合计覆盖 39 项细则。首页启用严格 nonce CSP，修复 clang / Apple Clang 编译参数、JSON 嵌套深度限制和 375px 窄屏顶栏重叠问题，新增 macOS 验证及 Linux、macOS 打包流程。

</details>

<details>
<summary>v0.6.0 更新（工作台与离线导图）</summary>

- **练习工作台**。顶栏加宽，章节和题目各占一整行。区块标题用楷体，代码使用等宽字体和语法高亮。
- **彩色导图与和谐冷色调**。紫色实线指引主路径，灰色实线表示其他分支，青绿虚线表示返回前步；思考空采用与蓝紫主色邻近和谐的冰青蓝高亮。
- **逐空联动**。点「思考空」即可定位并高亮代码行和对应锦囊，提示按需展开。
- **内置 Mermaid**。完整导图可切换为编号顺序指引。渲染失败时自动切换，空位定位仍可用。

</details>

<details>
<summary>点击查看界面预览（离线演示模式截图）</summary>

![C语起手式工作台（离线演示模式）](./docs/preview.png)

</details>

---

## 项目简介

工作台按高等教育出版社《C语言程序设计（第4版）》（何钦铭、颜晖）第 2–12 章划分 39 项细则。选择已学范围，输入 500 字以内的题目或中文思路，即可生成四部分练习。填写后可提交核查、从错题本重练、换一道同类题，或导出 Markdown 复盘。

| 模块 | 用法 |
| :--- | :--- |
| 核心变量 | 对照变量名、C99 类型和用途，先理清数据 |
| 逻辑导图 | 缩放、拖拽或全屏查看，点击“思考空”定位代码行。渲染失败时可看编号步骤 |
| C99 骨架 | 在行内填写关键逻辑，可复制到自己的 IDE 调试 |
| 逐空锦囊 | 卡住时展开单个方向提示 |

## 离线与在线范围

- **本地工作台**随包提供 Tailwind、Highlight.js 和 Mermaid，首页无需访问 CDN。API 调试页 `/docs`、`/redoc` 可能加载外部资源。
- **离线演示**可核查 15 道题，包括 11 章各 1 道、3 道常见卡点和偶数求和。11 道按章练习来自已有 55 道自编同步题。93 道迁移题中有 11 道具备专用离线骨架，另外 82 道需要模型生成对应骨架。其他题目如显示通用“偶数求和”骨架，**只演示填空，不计分，也不改原题的错题记录**。离线“AI 出题”与课本模式共用本地题库。
- **真实模型**用于自定义题目生成、语义核查和 AI 迁移。默认使用 Pollinations 公共通道。可在“API 接入”切换到其他 OpenAI 兼容服务、本地 Ollama 或离线演示。模型地址为 `127.0.0.1`、`localhost` 或 `[::1]` 时直接连接本机。远程服务会收到相应的题目、答案或诊断信息，可能限频、收费或返回不完整结果。连通测试只验证一次简短请求，无法保证逐题正确率。
- **核查边界**。本地先检查格式和常见 C99 错误。若有可用的 GCC 或 Clang，再用 `-std=c99 -fsyntax-only` 检查语法，不执行学生程序。规则和模型都可能遗漏边界情况，请在自己的编译环境中用测试数据验证。Windows 对版本探测和语法检查分别设置 3 秒、5 秒超时，并回收本次启动的子进程。

---

## 目录结构

```text
C-graph-design/
├── backend/
│   ├── main.py                 # FastAPI 后端（静态托管、校验、硬质量护栏、L1.5/L2 体检、主备切换、Mock、安全中间件）
│   ├── syllabus.py             # 《C语言程序设计（第4版）》第 2–12 章与可多选细则定义
│   ├── practice_cases.py       # 内置常见卡点 C99 练习题库（含确定性核查规则）
│   ├── offline_exercises.py    # 11 章专属离线骨架、锦囊、核查规则和反例
│   ├── zhipu_scaffold.py       # 智谱轻量模型空位、提示和导图转换
│   ├── check_quality.py         # 模型参考与本地有限表达式比对
│   ├── transfer_quality.py      # 迁移范围和明显难度变化检查
│   ├── compiler_windows.py     # Windows 编译任务隔离与超时回收
│   ├── textbook_exercises.py   # 38 道课本原题与按范围轮换的选题逻辑
│   └── topic_drills.py         # 55 道自编同步练习
├── frontend/
│   └── index.html              # 零构建单页前端工作台（5 步步骤条 + 细则多选 + 行内填空核查 + 迁移 + 错题本，零 CDN）
├── skills/                     # 生成、核查与迁移的提示词（支持热更新）
│   ├── SKILL.md                # 主系统指令、挖空红线、启发式导图规则与 7 字段 JSON 契约
│   ├── syllabus_rules.md       # 何钦铭/颜晖第 4 版第 2–12 章累计语法白名单与细则规则
│   ├── examples.md             # 优质/劣质挖空对比样例与防越狱拒答 Few-shot 示例
│   └── check_and_transfer.md   # 在线填空核查（CHECK）与同构迁移（TRANSFER）提示词
├── assets/
│   ├── generate_icon.py        # 1024px 超采样应用图标生成脚本
│   ├── app_icon.png            # 512px PNG 应用图标
│   ├── app_icon.ico            # Windows 多尺寸 ICO 图标（16~256px）
│   ├── mermaid.min.js          # 本地导图组件（含 .LICENSE.txt）
│   ├── tailwind.min.js         # 本地样式运行时（含 .LICENSE.txt）
│   └── highlight.min.js        # 本地代码高亮（含 .LICENSE.txt）
├── scripts/
│   ├── verify_v05.py           # 离线全链路契约与硬质量自检（43 项），--live / --textbook 提供真实模型回归
│   ├── verify_stability.py     # 全链路稳定性、故障注入与安全回归门禁（136 项，Suites A–H）
│   ├── verify_grading.py       # 等价表达式、误判、漏评和演示隔离
│   ├── verify_offline.py        # 逐章离线核查与题库衔接
│   ├── verify_teaching.py       # 教学评测离线自检
│   ├── benchmark_teaching.py    # 智谱真实评测，默认仅显示计划
│   ├── verify_windows_timeout.py # Windows 真实进程树超时回归
│   ├── verify_runtime.py       # 端口复用、故障提示与压测统计
│   ├── verify_transfer.py      # 细则范围与多轮换题
│   ├── verify_l2_gcc.py        # POSIX 真实 GCC 语法体检与超时进程组清理
│   ├── verify_browser_e2e.py   # Playwright 多浏览器端到端测试
│   ├── benchmark_stability.py  # 多轮采样稳定性压测与 Prompt 防漂移对比（quick / textbook12 / full38；full33 为兼容别名）
│   ├── build_exe.ps1           # Windows 单文件 .exe 构建（PyInstaller）
│   ├── package_release.ps1     # Windows Release 打包、独立 .exe 与便携 ZIP 冒烟校验、SHA-256
│   └── build_unix.sh           # Linux / macOS 原生单文件可执行程序构建、tar.gz 便携包与冒烟校验（PyInstaller）
├── docs/
│   ├── roadmap.md              # 迭代目标与验收方法
│   ├── teaching-evaluation.md  # 真实模型样本与局限
│   └── preview.png             # 界面预览截图
├── .github/workflows/
│   ├── ci.yml                  # Windows / Ubuntu / macOS 离线验证与浏览器测试
│   └── release.yml             # 打 v* tag 触发 Windows / Linux / macOS 原生发行包构建与 GitHub Release 发布
├── launcher.py                 # 桌面一键启动器入口（Windows / Linux / macOS 单文件包均以 launcher.py 为入口；防多开复用 + 自动避让端口）
├── .env.example                # 环境变量配置模板（主/备通道、超时与 Mock 开关）
├── requirements.txt            # 核心运行依赖
├── requirements-dev.txt        # 测试与桌面打包可选依赖
├── LICENSE                     # Apache-2.0 开源协议
└── README.md
```

---

## 快速开始

### 使用已发布的桌面版

从 [GitHub Releases](https://github.com/Dieci-Faust/C-graph-design/releases) 下载同一版本、同一平台的便携包和校验文件，无需安装 Python。下表以 [v0.7.3](https://github.com/Dieci-Faust/C-graph-design/releases/tag/v0.7.3) 为例。

| 平台和限制 | 便携包与校验文件 | 运行方式 |
| :--- | :--- | :--- |
| Windows x64 | `C-Scaffold-v0.7.3-windows-x64.zip` 和 `SHA256SUMS.txt` | 解压后双击 `C语起手式.exe` |
| Linux x64，glibc ≥ 2.35 | `C-Scaffold-v0.7.3-linux-x64.tar.gz` 和 `SHA256SUMS-linux-x64.txt` | 解压后进入 `C-Scaffold-v0.7.3`，执行 `./C-Scaffold` |
| macOS arm64，Apple 芯片 | `C-Scaffold-v0.7.3-macos-arm64.tar.gz` 和 `SHA256SUMS-macos-arm64.txt` | 解压后进入 `C-Scaffold-v0.7.3`，执行 `./C-Scaffold` |

先在下载目录计算 SHA-256，与校验文件中**同名文件**的一行核对。校验值不符时请停止运行。单文件版也有独立的校验值，Linux 和 macOS 的单文件下载后可能需要用 `chmod +x 文件名` 加上执行权限。

```powershell
Get-FileHash -Algorithm SHA256 .\C-Scaffold-v0.7.3-windows-x64.zip
```

```bash
# Linux
sha256sum C-Scaffold-v0.7.3-linux-x64.tar.gz
# macOS
shasum -a 256 C-Scaffold-v0.7.3-macos-arm64.tar.gz
```

macOS 版未经 Apple 开发者签名和公证，首次启动可能被 Gatekeeper 拦截。确认来源与校验值后，可在“系统设置 → 隐私与安全性”查看系统提示。Intel Mac、Linux ARM 或其他未列架构可使用源码运行。

**从旧版升级**。先退出旧程序。保留个人配置和自定义规则的备份，使用新版目录中的教学规则。若自行维护 `skills/check_and_transfer.md`，请同步任务 B 中的 `topics` 格式。用同一浏览器配置和原端口打开，才能继续查看原先的错题和草稿。

### 运行当前源码

开发环境需要 Python 3.10 或更高版本。已有源码可直接进入项目根目录。下载仓库后，请在 [backend/main.py](./backend/main.py) 中查看 `APP_VERSION`，确认当前版本。

```bash
git clone https://github.com/Dieci-Faust/C-graph-design.git
cd C-graph-design
```

启动器默认使用已配置的模型服务。如需离线演示，请在启动前设置 `MOCK_MODE=true`。

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# 离线演示时先执行 $env:MOCK_MODE = "true"
.\.venv\Scripts\python.exe -X utf8 launcher.py
```

**Linux / macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
# 离线演示时先执行 export MOCK_MODE=true
python -X utf8 launcher.py
```

启动后保持终端开启，按控制台显示的 `http://127.0.0.1:端口` 访问。可追加 `--no-browser` 关闭自动打开浏览器，或用 `--port 8100` 指定首选端口。API 配置保存在程序所在目录的 `.env`，源码运行时位于仓库根目录。也可参考 [配置模板](./.env.example) 手动配置主备通道。请勿分享或提交包含密钥的文件。

**端口与学习记录**。v0.7.3 启动器默认在 8000–8020 中选择端口，按安装目录和首选端口沿用上次地址。只有同目录、同版本且健康检查正常的实例才会复用。

草稿和错题保存在浏览器 `localStorage` 中，按浏览器配置、协议、主机与端口隔离。`localhost` 与 `127.0.0.1` 的记录也不互通。若换端口后看不到记录，先退出程序，再用 `--port 原端口号 --reset-port` 恢复地址。例如原地址使用 8000，在 Windows 的程序目录中运行 `.\C语起手式.exe --port 8000 --reset-port`。若端口被其他程序占用，启动器会停止，保留原端口记录。恢复后请在原浏览器配置中访问，两个地址下的数据不会自动合并。

### 本地打包 v0.7.3

在目标系统上安装开发依赖并构建。版本参数必须与 [后端版本](./backend/main.py) 一致。产物保存在 `dist/release-v0.7.3/`。

```powershell
# Windows
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\scripts\package_release.ps1 -Version "v0.7.3"
```

```bash
# Linux / macOS，已激活虚拟环境
python -m pip install -r requirements-dev.txt
bash scripts/build_unix.sh --version v0.7.3
```

Windows 打包脚本先运行下列七组离线回归和 Windows 进程回收专项。Windows 和 Unix 打包脚本默认分别启动隔离的单文件程序和解压后的便携包进行检查，并生成 SHA-256 校验文件。[发布流程](./.github/workflows/release.yml) 按平台构建原生包。

---

## 自动化测试

在激活的虚拟环境中运行。Windows PowerShell 也可将 `python` 替换为 `.\.venv\Scripts\python.exe`。

```bash
# 七组离线回归
python -X utf8 scripts/verify_v05.py          # 基础契约 43 项
python -X utf8 scripts/verify_stability.py    # 稳定性 136 项
python -X utf8 scripts/verify_grading.py
python -X utf8 scripts/verify_runtime.py
python -X utf8 scripts/verify_transfer.py
python -X utf8 scripts/verify_offline.py
python -X utf8 scripts/verify_teaching.py

# Windows 实际进程回收专项，无需安装 GCC
python -X utf8 scripts/verify_windows_timeout.py --require-windows

# 演示模式下验证请求与报告流程
python -X utf8 scripts/benchmark_stability.py --suite quick --runs 1 --mock

# Linux 真 GCC 检查，需要 gcc、pgrep、pkill 和 sleep
python -X utf8 scripts/verify_l2_gcc.py --require-gcc

# 本地浏览器回归，可将 chromium 换成 firefox 或 webkit
python -m pip install playwright
python -m playwright install chromium
python -X utf8 scripts/verify_browser_e2e.py --browser chromium --require-browser
```

`--browser` 也支持已安装的 `chrome` 和 `msedge`。缺少相应环境时，`--require-browser` 和 `--require-gcc` 会让测试失败。省略这些选项时须留意 `SKIP`，跳过的项目不计为通过。

[CI 配置](./.github/workflows/ci.yml) 在 Windows（Python 3.10）、Ubuntu 和 macOS（Python 3.12）上运行七组回归及快速离线压测。Windows 另跑实际进程超时专项。Ubuntu 另跑真实 GCC 检查，并在独立任务中验证 Chromium、Firefox 和 WebKit。

**分开评估生成、批改与迁移**。`python -X utf8 scripts/benchmark_teaching.py` 显示 16 次请求的计划。添加 `--live` 后才会提示输入智谱个人密钥，使用固定的教学样本，不读取或写入本机模型配置。请先确认服务商定价和额度。详见[实测结果](./docs/teaching-evaluation.md)，尤其注意模型误判和迁移题难度。

**原有生成接口的真实模型验证**需配置可用服务并关闭演示模式，可能消耗额度。可运行 `python -X utf8 scripts/verify_v05.py --live` 或 `python -X utf8 scripts/benchmark_stability.py --suite textbook12 --runs 3`。`full38` 只覆盖原有 38 道课本题及护栏用例。离线 `--mock` 结果仅反映演示流程，不能据此推算真实模型的正确率和响应时间。

---

## 核心 API 一览

| 方法与路径 | 说明 |
| :--- | :--- |
| `GET /` | 托管前端工作台 [`frontend/index.html`](./frontend/index.html)（附带 CSP 等安全响应头） |
| `GET /api/health` | 健康检查（返回服务版本、Mock 状态、当前通道标签、已配置通道列表及 `skills` 就绪态） |
| `GET /api/config` | 返回脱敏后的模型 API 配置与服务商预设 |
| `POST /api/config` | 界面保存 / 切换模型 API 配置或一键恢复免费默认通道（热生效并写入本机 `.env`） |
| `POST /api/config/test` | 轻量测试目标 OpenAI 兼容通道连通性与延迟 |
| `GET /api/chapters` | 获取大一 C99 合法章节列表（11 大章 + 每章细则）与最大输入字数限制 |
| `GET /api/practice-cases` | 获取内置常见卡点练习题库（确定性核查） |
| `GET /api/offline-exercises` | 读取 11 道分章练习的题干、所需细则和来源，无核查答案 |
| `POST /api/scaffold` | 生成脚手架。响应头 `X-Provider-Used` 标明来源，`X-Demo-Only: 1` 表示只供演示 |
| `POST /api/check` | 提交填空并获取逐空核查结果。`incomplete` 表示未完成，`recordable` 决定是否可更新错题记录 |
| `POST /api/transfer` | 生成同类练习。`offline_gradable` 标记离线核查支持，`original_exercise_id` 用于原题去重。演示或公共通道默认使用课本模式，其他模型默认使用 AI 模式 |
| `POST /api/v2/syntax-check` | V2.0 预留扩展占位接口（当前返回 `501`，不执行编译命令） |

---

## 团队协作与迭代路线

- **非代码成员调优提示词**：直接修改 [`skills/SKILL.md`](./skills/SKILL.md)、[`skills/syllabus_rules.md`](./skills/syllabus_rules.md)、[`skills/examples.md`](./skills/examples.md)、[`skills/check_and_transfer.md`](./skills/check_and_transfer.md)，下次请求会重新读取。智谱轻量模式按任务选读章节、拒答或独立比对规则，格式转换由后端完成。自定义规则请保留相应标题。
- **版本说明**。v0.7.3 包含按章离线核查、练习续存、连续换题、错题复习、智谱适配和 Windows 超时回收。
- **后续计划**。优先改善模型生成和批改的可靠性，再扩充高频练习并组织学生试用。详见[迭代路线与验收方法](./docs/roadmap.md)。

---

## 开源协议

本项目基于 [Apache License 2.0](./LICENSE) 开源。内置 Mermaid、Tailwind CSS、Highlight.js 采用各自随附的许可文件（见 [`assets/`](./assets/)）。
