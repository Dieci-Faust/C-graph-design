<div align="center">

<img src="./assets/app_icon.png" alt="C语起手式 App Icon" width="84" height="84" />

# C语起手式（C-Scaffold）

**面向大一 C99 初学者的「白话思路 → 思维脚手架」AI 辅助学习工作台**

*只搭骨架、启迪思路，绝不直接泄露完整作业源码*

[![Release](https://img.shields.io/github/v/release/Dieci-Faust/C-graph-design?label=Release&color=5E6AD2)](https://github.com/Dieci-Faust/C-graph-design/releases/latest)
[![CI](https://github.com/Dieci-Faust/C-graph-design/actions/workflows/ci.yml/badge.svg)](https://github.com/Dieci-Faust/C-graph-design/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)
![Standard](https://img.shields.io/badge/C-C99-5E6AD2)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](./LICENSE)

<br />

**[下载 Windows 免配置桌面版（Releases）→](https://github.com/Dieci-Faust/C-graph-design/releases/latest)** · [查看全部历史版本](https://github.com/Dieci-Faust/C-graph-design/releases)

> 已发布的 v0.7.0 仅提供 **Windows x64** 预编译桌面包（`.exe` / 便携 `.zip`）；macOS / Linux 请按「方式二：源码运行」启动，或用 `scripts/build_unix.sh` 在本机构建单文件可执行程序（下一次 `v*` tag 起，Release 流水线会在 Ubuntu / macOS runner 上分别构建 `linux-x64` / `macos-arm64` 原生包）。

</div>

---

## 更新说明（main 分支 · 含 v0.7.0 之后尚未发版的改动）

> 已发布的 `v0.7.0`（tag `80d3c5c`）仍是前期版本（33 道课本习题、131 项门禁、CSP 仍带 `'unsafe-inline'`）；以下描述对应 `main` 分支当前状态，**尚未打新 tag 发版**。

- **5 步学习闭环工作台**：`1 选定已学章节 → 2 输入题目思路 → 3 生成脚手架 → 4 在线填空核查 → 5 同构迁移练习`，顶部步骤条实时反馈进度。
- **第 4 版教材细则裁剪**：完整覆盖《C语言程序设计（第4版）》第 2–12 章（11 大章）与章内细则多选（默认全选，可取消未学项），越界细则在 0-Token 层直接提示禁止。
- **在线填空四级核查**：L1 本地格式预检 → L1.5 零 Token C99 高频陷阱扫描（条件误写 `=`、`scanf` 漏 `&`、整除截断、多余分号等）→ L2 可选本机 `gcc`/`clang -std=c99 -fsyntax-only` 只读语法体检（沙盒化头文件白名单、超时进程树强杀）→ L3 内置卡点规则 / AI 苏格拉底逐空反例核查。
- **同构迁移双模式**：`课本习题 | AI 出题` 可控切换，内置 **38 道**覆盖 11 章全部 39 项细则的课本习题（topics 并集全覆盖），支持「换一道」去重；免费公共通道默认优先推荐课本习题。
- **错题本与复盘导出**：核查踩坑自动沉淀到本地错题本（筛选 / 删除 / 同构迁移 / 原题重练），一键导出 Markdown 学习复盘笔记。
- **100% 离线零 CDN**：Tailwind CSS、Highlight.js 与 Mermaid 全部本地托管；Mermaid v11 渲染失败时自动降级为编号顺序指引。
- **安全与稳定性加固**：回环 `Host`/`Origin` 一致校验、首页每次响应随机 nonce 的严格 CSP（`script-src`/`style-src` 不再使用 `'unsafe-inline'`；仅 `/docs` 调试页保留宽松策略）、SSRF 防线、`skills/` 提示词热更新、`.env` 原子写入与脱敏回显、主备通道防断路；`package_release.ps1` 打包前会运行 `verify_v05.py`（43 项）与 `verify_stability.py`（136 项）门禁，`build_unix.sh` 自带隔离可执行文件与便携包双态冒烟，CI（Ubuntu + macOS）另行运行 `benchmark_stability.py --mock` 压测冒烟。

<details>
<summary>v0.6.0 更新（工作台与离线导图）</summary>

- **练习工作台**。顶栏加宽，章节和题目各占一整行。区块标题用楷体，代码使用等宽字体和语法高亮。
- **彩色导图与和谐冷色调**。紫色实线指引主路径，灰色实线表示其他分支，青绿虚线表示返回前步；思考空采用与蓝紫主色邻近和谐的冰青蓝高亮。
- **逐空联动**。点「思考空」即可定位并高亮代码行和对应锦囊，提示按需展开。
- **内置 Mermaid**。完整导图可切换为编号顺序指引。渲染失败时自动切换，空位定位仍可用。

</details>

<details>
<summary>点击查看 v0.7.0 界面预览（离线演示模式截图）</summary>

![C语起手式工作台（离线演示模式）](./docs/preview.png)

</details>

---

## 项目简介

**C语起手式（C-Scaffold）** 是面向高校大一理工科零基础 / 弱基础学生的 C99 编程思维脚手架工具。针对初学 C 语言时“有中文思路但写不出第一行代码”、而直接问通用大模型又容易“拿到整段答案丧失思考”的痛点，系统严格遵循**苏格拉底式启发**与**章节教学红线**：

用户输入 **已学章节与细则**（按高等教育出版社《C语言程序设计（第4版）》何钦铭、颜晖第 2–12 章划分，每章内可多选具体细则，默认全选）与 **C 语言基础题或中文解题思路（≤ 500 字）**，系统不输出完整源码，而是通过严格 7 字段 JSON 契约生成结构化**“思维四件套”**：

| 模块 | 作用说明 |
| :--- | :--- |
| **1. 核心变量规划** | 梳理必需的变量名、C99 类型与白话用途，先定“数据容器”再写逻辑 |
| **2. 启发式逻辑导图** | 用 `[思考空X]` 提示关键问题，支持 `50%–250%` 缩放、拖拽和全屏；点击节点联动聚焦对应空位 |
| **3. C99 挖空骨架** | 仅在核心逻辑处挖出 `2~5` 个空位（推荐 `3~5` 个，`/* [空X: 思考方向引导] */ ______`），在行内直接填写，支持高亮预览与一键复制已填代码 / 骨架至本地 IDE 自行调试 |
| **4. 逐空思考锦囊** | 默认全部折叠，卡住时按需展开单条方向提示，绝不剧透具体表达式或答案 |

---

## 核心工程特性

- **三重安全与防泄密护栏**
  - **0-Token 前置拦截**：前后端双重校验空输入、超过 500 字与非法章节 / 非法细则，无效请求直接拦截不消耗 Token。
  - **严格章节红线 & 反套话拒答**：针对闲聊、非 C 语言（如 C++ / Python）、越级语法及“直接给我完整源码”等提示词注入自动拒答并清空输出字段。
  - **后端二次防泄密校验**：非拒答响应的 `skeleton_code` 必须包含有效代码位置的 `[空` 标记（拒绝注释 / 字符串 / 宏 / 死分支 / 预处理假分支伪造）；若模型偶发直接吐出完整源码，后端强制拦截并自动切换备通道或返回安全提示，确保**零源码透传**。
- **L1.5 零 Token C99 陷阱体检 + L2 可选本机编译器体检**
  - 不依赖编译器即可对逐空答案做 C99 高频易错静态扫描（`=` 误写、`scanf` 漏 `&`、整除截断、`%` 格式串、括号与作用域等）。
  - 本机装有 `gcc` / `clang` 时自动追加只读 `-std=c99 -fsyntax-only` 语法体检（头文件白名单、禁止 `_Pragma`/宏炸弹、`LC_ALL=C`、超时强杀进程树）；未安装时无缝跳过。
- **主 / 备双通道防断路容错**
  - 兼容 OpenAI 协议接口，单通道默认超时为 20 秒（`LLM_TIMEOUT_SECONDS` 可调 1–120 秒）。主通道不可用时尝试已配置的备用通道。
- **规则与代码解耦（热更新）**
  - 提示词 SOP、大纲白名单与 Few-shot 样例均以纯文本存放于 [`skills/`](./skills/)，后端每次请求实时读取；调优提示词**无需修改代码或重启服务**。
- **本地优先的安全加固**
  - 仅监听回环地址，校验 `Host`/`Origin` 拦截跨站 `/api/*` 请求；首页响应附带每次请求随机 nonce 的严格 CSP（`script-src`/`style-src` 不使用 `'unsafe-inline'`，静态内联脚本/样式与动态注入的样式元素均逐一绑定 nonce；仅行内 style 属性由 `style-src-attr` 单独放行）、`X-Content-Type-Options: nosniff` 与 `Referrer-Policy: no-referrer`；API 配置写入本机 `.env`（已 `.gitignore` 忽略），接口响应绝不下发明文密钥。
- **暗色外观**
  - 可在设置面板切换顶部高光和毛玻璃效果。

---

## 目录结构

```text
C-graph-design/
├── backend/
│   ├── main.py                 # FastAPI 后端（静态托管、校验、硬质量护栏、L1.5/L2 体检、主备切换、Mock、安全中间件）
│   ├── syllabus.py             # 《C语言程序设计（第4版）》第 2–12 章与可多选细则定义
│   ├── practice_cases.py       # 内置常见卡点 C99 练习题库（含确定性核查规则）
│   └── textbook_exercises.py   # 38 道课本同构迁移习题（11 章、39 项细则全覆盖）
├── frontend/
│   └── index.html              # 零构建单页前端工作台（5 步步骤条 + 细则多选 + 行内填空核查 + 迁移 + 错题本，零 CDN）
├── skills/                     # 解耦的大脑规则层（支持实时热更新，无需重启服务）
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
│   ├── verify_l2_gcc.py        # 可选：POSIX 本机 gcc 的真实 L2 语法体检与超时进程组清理验证（19 项；Windows 自动跳过）
│   ├── verify_browser_e2e.py   # 可选：Playwright 无头 Chromium 全流程 E2E 冒烟（38 项；需先安装 playwright）
│   ├── benchmark_stability.py  # 多轮采样稳定性压测与 Prompt 防漂移对比（quick / textbook12 / full38；full33 为兼容别名）
│   ├── build_exe.ps1           # Windows 单文件 .exe 构建（PyInstaller）
│   ├── package_release.ps1     # Windows Release 打包、独立 .exe 与便携 ZIP 冒烟校验、SHA-256
│   └── build_unix.sh           # Linux / macOS 原生单文件可执行程序构建、tar.gz 便携包与冒烟校验（PyInstaller）
├── docs/
│   └── preview.png             # 界面预览截图
├── .github/workflows/
│   ├── ci.yml                  # GitHub Actions 离线契约、稳定性门禁与 Mock 压测 CI（Ubuntu + macOS）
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

### 方式一：直接下载桌面版（推荐 · 仅 Windows · 免安装 Python）

无需配置开发环境，直接前往 **[GitHub Releases 最新版本页面](https://github.com/Dieci-Faust/C-graph-design/releases/latest)** 下载 Windows x64 发行包：

- **便携完整包（推荐）**：下载 `C-Scaffold-*-windows-x64.zip`，解压后双击 `C语起手式.exe` 即可启动（自带 `.env.example` 与可热编辑的 `skills/` 目录）。
- **单文件体验版**：下载 `C-Scaffold-*-windows-x64.exe`，双击直接运行（内置免费公共 AI 通道，亦可在界面右上角 **「API 接入」** 一键切换智谱 / 硅基流动 / DeepSeek / Ollama）。

> 也可以前往 [全部版本列表（Releases）](https://github.com/Dieci-Faust/C-graph-design/releases) 查看更新日志与 SHA-256 校验值。

---

### 方式二：源码运行（开发调试 / macOS & Linux）

> macOS 与 Linux 与 Windows 共用同一份源码，目前不提供预编译桌面包；固定监听 `127.0.0.1` 回环地址。

#### 1. 克隆项目并安装依赖

```bash
git clone https://github.com/Dieci-Faust/C-graph-design.git
cd C-graph-design
python -m venv .venv
```

- **Windows (PowerShell)**：
  ```powershell
  .\.venv\Scripts\python.exe -m pip install -r requirements.txt
  ```
- **macOS / Linux**：
  ```bash
  source .venv/bin/activate
  pip install -r requirements.txt
  ```

#### 2. 模型 API 配置（默认免 Key 免费开箱即用）

- **默认免 Key 免费通道**：无需任何配置或 API Key，启动后默认使用 **Pollinations 公共免费通道**（`openai-fast`，公共 IP 约每 45 秒限频 1 次）。
- **界面可视化一键切换（推荐）**：启动后点击网页右上角 **「API 接入」**，即可一键切换至 **智谱 BigModel `glm-4-flash`（官方永久免费）**、**硅基流动 `Qwen/Qwen3-8B`（免费）**、**DeepSeek**、**本地 Ollama** 或任意 OpenAI 兼容接口，支持实时测速与切换离线演示模式，保存即刻生效并自动写入本地 `.env`（已被 `.gitignore` 忽略，绝不入库）。
- **手动配置 `.env`（可选）**：也可复制 [`.env.example`](./.env.example) 为 `.env` 手动编辑。

#### 3. 启动本地服务

- **Windows (PowerShell)**：
  ```powershell
  # 直接启动（默认使用免 Key 免费通道或你已保存的 .env 配置）
  .\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

  # 启动离线演示模式（Mock，零 Token）
  $env:MOCK_MODE="true"; .\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
  ```
- **macOS / Linux (bash / zsh)**：
  ```bash
  # 直接启动
  python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

  # 启动离线演示模式（Mock，零 Token）
  MOCK_MODE=true python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
  ```

启动后在浏览器访问：**http://127.0.0.1:8000**

#### 4. 可选：本地自行打包单文件发行包（Windows / Linux / macOS）

若需本地重新生成桌面 / 单文件发行包（支持防多开自动复用、8000–8020 端口自动避让与外部 `skills/` 热读取）：

**Windows（PowerShell）**：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\scripts\build_exe.ps1
# 或一键生成 Release 包（独立 .exe + 便携 ZIP + SHA256SUMS + 冒烟校验）
.\scripts\package_release.ps1 -Version "v0.7.0"
```

**Linux / macOS（bash / zsh）**：使用同一份 `requirements-dev.txt` 依赖，一条命令完成 PyInstaller 单文件构建、隔离冒烟与 `tar.gz` 便携包：

```bash
pip install -r requirements-dev.txt
bash scripts/build_unix.sh --version "v0.7.0"
# 产物：dist/C-Scaffold 与 dist/release-v0.7.0/C-Scaffold-v0.7.0-<linux-x64|macos-arm64>.tar.gz
#      同目录另生成 SHA256SUMS-<platform>.txt / RELEASE_NOTES-<platform>.md
# 可选参数：--skip-smoke（跳过冒烟）  --no-package（只构建单文件可执行程序）
```

> Linux 产物以 glibc 2.35 为基线（Release 流水线在 `ubuntu-22.04` 上构建，可在 Ubuntu 22.04+ / Debian 12+ 运行）；macOS 产物未做 Apple 开发者签名与公证，首次运行可能被 Gatekeeper 拦截（对可执行文件执行 `xattr -dr com.apple.quarantine <可执行文件名>`，例如 `C-Scaffold-v0.7.0-macos-arm64` 或解压后的 `C-Scaffold`，或在 Finder 中右键 → 打开）。

> 打包产物（`C语起手式.exe` / `dist/`）默认被 `.gitignore` 忽略，统一通过 [GitHub Releases](https://github.com/Dieci-Faust/C-graph-design/releases) 分发。推送到 `main` 分支会触发 CI（`verify` @ ubuntu-latest + `verify-macos` @ macos-latest），推送 `v*` tag 会触发 Release 流水线（`windows-latest` / `ubuntu-22.04` / `macos-latest`，各平台构建各自的原生包）。

---

## 自动化测试

项目内置多套离线验证与压测脚本，**无需 API Key 即可全绿**：

```powershell
# 1. 基础契约与 UI 自检（43 项，无需 API Key；CI 每次推送自动执行）
.\.venv\Scripts\python.exe -X utf8 scripts\verify_v05.py

# 2. 全链路稳定性、故障注入与安全回归门禁（136 项，Suites A–H）
.\.venv\Scripts\python.exe -X utf8 scripts\verify_stability.py

# 3. 离线演练压测（零 Token，验证压测与报表链路）
.\.venv\Scripts\python.exe -X utf8 scripts\benchmark_stability.py --suite quick --runs 3 --mock

# 4. 真实模型压测（需先配置 .env 且 MOCK_MODE=false；--compare 做 Prompt 防漂移对比）
.\.venv\Scripts\python.exe -X utf8 scripts\benchmark_stability.py --suite textbook12 --runs 3 --cooldown 0.5 --tag zhipu_base
.\.venv\Scripts\python.exe -X utf8 scripts\benchmark_stability.py --suite textbook12 --runs 3 --cooldown 0.5 --compare reports\<base>.json --fail-on-regression

# 5. 真实大模型标准用例回归（需先配置 .env 且 MOCK_MODE=false）
.\.venv\Scripts\python.exe -X utf8 scripts\verify_v05.py --live
.\.venv\Scripts\python.exe -X utf8 scripts\verify_v05.py --textbook
```

**macOS / Linux (bash / zsh)** 对应命令：

```bash
source .venv/bin/activate
python -X utf8 scripts/verify_v05.py
python -X utf8 scripts/verify_stability.py
python -X utf8 scripts/benchmark_stability.py --suite quick --runs 1 --mock

# 启动服务（Mock 演示）
MOCK_MODE=true python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

**可选专项验证（不进入 CI 默认门禁）**：

```bash
# 1. 真实 gcc L2 语法体检 + 超时进程组清理（仅 POSIX；需本机 gcc / pgrep / pkill；Windows 自动 SKIP）
python -X utf8 scripts/verify_l2_gcc.py

# 2. 无头 Chromium 全流程 E2E（mock 模式；需先 pip install playwright && python -m playwright install chromium；安装 gcc/clang 时自动校验 L2 编译器徽标，未安装时优雅跳过该徽标断言）
python -X utf8 scripts/verify_browser_e2e.py
python -X utf8 scripts/verify_browser_e2e.py --update-preview   # 顺带用本次全页截图更新 docs/preview.png
```

> 说明：`verify_v05.py` 与 `verify_stability.py` 是离线契约 / 稳定性门禁；真实模型的 Pass@1 / Pass@2 / 延迟数据请以 `benchmark_stability.py` 在 `reports/` 下生成的采样报告为准（`reports/` 已被 `.gitignore` 忽略）。

---

## 核心 API 一览

| 方法与路径 | 说明 |
| :--- | :--- |
| `GET /` | 托管前端工作台 [`frontend/index.html`](./frontend/index.html)（附带 CSP 等安全响应头） |
| `GET /api/health` | 健康检查（返回服务版本、Mock 状态、当前通道标签、已配置通道列表及 `skills` 就绪态） |
| `GET /api/config` | 返回脱敏后的模型 API 配置与内置免费服务商预设（绝不下发明文密钥） |
| `POST /api/config` | 界面保存 / 切换模型 API 配置或一键恢复免费默认通道（热生效并写入本机 `.env`） |
| `POST /api/config/test` | 轻量测试目标 OpenAI 兼容通道连通性与延迟 |
| `GET /api/chapters` | 获取大一 C99 合法章节列表（11 大章 + 每章细则）与最大输入字数限制 |
| `GET /api/practice-cases` | 获取内置常见卡点练习题库（确定性核查） |
| `POST /api/scaffold` | 核心思维脚手架生成接口，返回严格 7 字段 JSON，并通过响应头 `X-Provider-Used` 透出实际命中通道 |
| `POST /api/check` | 在线填空提交核查接口（L1 静态预检 + L1.5 C99 陷阱扫描 + L2 可选本机 `gcc`/`clang -fsyntax-only` + L3 内置规则/AI 苏格拉底反例诊断） |
| `POST /api/transfer` | 延申学习法同构迁移出题接口，支持 `课本习题` / `AI 出题` 双模式可控切换（免费公共通道默认课本习题，其他模型默认 AI 出题） |
| `POST /api/v2/syntax-check` | V2.0 预留扩展占位接口（当前返回 `501`，不执行编译命令） |

---

## 团队协作与迭代路线

- **非代码成员调优提示词**：直接修改 [`skills/SKILL.md`](./skills/SKILL.md)、[`skills/syllabus_rules.md`](./skills/syllabus_rules.md)、[`skills/examples.md`](./skills/examples.md)、[`skills/check_and_transfer.md`](./skills/check_and_transfer.md)，保存后**下一次请求立即生效**，无需重启后端或重新打包 `.exe`。
- **迭代计划**
  - [x] **V0.5 可行性原型**：全链路 7 字段契约、0-Token 拦截、主备双通道防断路、二次防泄密与离线 Mock 演示
  - [x] **M1 交互与启发式升级**：接入真实 DeepSeek、启发式 `[思考空X]` 导图卡片引擎、Linear 暗色工作台与中文字体排版精修
  - [x] **V0.6 工作台与离线导图**（`b8fd5c2`）：练习工作台、彩色导图与内置 Mermaid、逐空联动
  - [x] **V0.7 闭环核查与安全加固（v0.7.0）**：零 CDN 离线资源、细则裁剪、5 步学习闭环、L1.5 C99 陷阱扫描、在线填空核查、双模式同构迁移（33 道课本习题）、错题本、安全加固 + 131 项稳定性门禁
  - [x] **V0.7+ 未发版增量（main，v0.7.0 之后）**：课本习题 33→38 道（39 项细则 topics 并集全覆盖）、严格 nonce CSP（`script-src`/`style-src` 去 `'unsafe-inline'`）、clang 分支修复 + CI `verify-macos`、`build_unix.sh` + Release `build-unix`、H17/H18 回归（136 项门禁）
  - [ ] **M1+ 题库回归**：扩充 15–20 道大一高频 C99 真题与越狱对抗测试集，迭代规则准确率

---

## 开源协议

本项目基于 [Apache License 2.0](./LICENSE) 开源。内置 Mermaid、Tailwind CSS、Highlight.js 采用各自随附的许可文件（见 [`assets/`](./assets/)）。
