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

</div>

---

## 界面预览

<div align="center">
  <img src="./docs/preview.png" alt="C语起手式工作台界面预览" width="100%" />
</div>

---

## 项目简介

**C语起手式（C-Scaffold）** 是面向高校大一理工科零基础 / 弱基础学生的 C99 编程思维脚手架工具。针对初学 C 语言时“有中文思路但写不出第一行代码”、而直接问通用大模型又容易“拿到整段答案丧失思考”的痛点，系统严格遵循**苏格拉底式启发**与**章节教学红线**：

用户输入 **已学章节**（`顺序与分支` / `循环` / `数组与字符串` / `函数` / `指针与结构体`）与 **C 语言基础题或中文解题思路（≤ 500 字）**，系统不输出完整源码，而是通过严格 7 字段 JSON 契约生成结构化**“思维四件套”**：

| 模块 | 作用说明 |
| :--- | :--- |
| **1. 核心变量规划** | 梳理必需的变量名、C99 类型与白话用途，先定“数据容器”再写逻辑 |
| **2. 启发式逻辑导图** | 基于 Mermaid 渲染紧凑卡片流程图，用 `[思考空X]` 提问代替直接翻译代码；支持 `50%–250%` 缩放、拖拽平移、全屏查看，渲染异常自动无缝降级为编号文字步骤 |
| **3. C99 挖空骨架** | 仅在核心逻辑处挖出 `3~5` 个空位（`/* [空X: 思考方向引导] */ ______`），支持高亮预览与一键复制至本地 IDE 自行补全调试 |
| **4. 逐空思考锦囊** | 默认全部折叠，卡住时按需展开单条方向提示，绝不剧透具体表达式或答案 |

---

## 核心工程特性

- **三重安全与防泄密护栏**
  - **0-Token 前置拦截**：前后端双重校验空输入、超过 500 字与非法章节，无效请求直接拦截不消耗 Token。
  - **严格章节红线 & 反套话拒答**：针对闲聊、非 C 语言（如 C++ / Python）、越级语法及“直接给我完整源码”等提示词注入自动拒答并清空输出字段。
  - **后端二次防泄密校验**：非拒答响应的 `skeleton_code` 必须包含至少 2 处 `[空` 标记；若模型偶发直接吐出完整源码，后端强制拦截并自动切换备通道或返回安全提示，确保**零源码透传**。
- **主 / 备双通道防断路容错**
  - 兼容任意 OpenAI 协议接口（如 DeepSeek、通义千问、智谱 GLM、本地 Ollama），单通道 `15s` 超时控制与无缝切换，全局兜底绝不 500 白屏。
- **规则与代码解耦（热更新）**
  - 提示词 SOP、大纲白名单与 Few-shot 样例均以纯文本存放于 [`skills/`](./skills/)，后端每次请求实时读取；调优提示词**无需修改代码或重启服务**。
- **高密度暗色工作台 UI**
  - 采用 Linear App Shell 暗色视觉规范与 `Inter` + `MiSans` + `JetBrains Mono` 字体排版，内置默认开启、可随时在设置面板一键切换的微毛玻璃动效开关。

---

## 目录结构

```text
C-graph-design/
├── backend/
│   └── main.py                 # FastAPI 单文件后端（静态托管、校验、主备切换、Mock、V2.0 占位）
├── frontend/
│   └── index.html              # 零构建单页前端工作台（Tailwind + Mermaid 卡片渲染与缩放）
├── skills/                     # 解耦的大脑规则层（支持实时热更新，无需重启服务）
│   ├── SKILL.md                # 主系统指令、挖空红线、启发式导图规则与 7 字段 JSON 契约
│   ├── syllabus_rules.md       # 大一 C99 五大章节累计语法白名单与禁用黑名单
│   └── examples.md             # 优质/劣质挖空对比样例与防越狱拒答 Few-shot 示例
├── assets/
│   ├── generate_icon.py        # 1024px 超采样应用图标生成脚本
│   ├── app_icon.png            # 512px PNG 应用图标
│   └── app_icon.ico            # Windows 多尺寸 ICO 图标（16~256px）
├── scripts/
│   ├── verify_v05.py           # 自动化测试脚本（离线 11 项全检 + --live 真实模型 6 用例）
│   └── build_exe.ps1           # Windows PyInstaller 一键打包脚本
├── docs/
│   └── preview.png             # 界面预览截图
├── .github/workflows/
│   └── ci.yml                  # GitHub Actions 离线契约与防泄密 CI
├── launcher.py                 # Windows 桌面一键启动器入口（防多开复用 + 自动避让端口）
├── .env.example                # 环境变量配置模板（主/备通道与 Mock 开关）
├── requirements.txt            # 核心运行依赖
├── requirements-dev.txt        # 测试与桌面打包可选依赖
├── LICENSE                     # Apache-2.0 开源协议
└── README.md
```

---

## 快速开始

### 方式一：直接下载桌面版（推荐 · 免安装 Python）

无需配置开发环境，直接前往 **[GitHub Releases 最新版本页面](https://github.com/Dieci-Faust/C-graph-design/releases/latest)** 下载 Windows 发行包：

- **便携完整包（推荐）**：下载 `C-Scaffold-*-windows-x64.zip`，解压后双击 `C语起手式.exe` 即可启动（自带 `.env.example` 与可热编辑的 `skills/` 目录）。
- **单文件体验版**：下载 `C-Scaffold-*-windows-x64.exe`，双击直接运行（内置免费公共 AI 通道，亦可在界面右上角 **「API 接入」** 一键切换智谱 / 硅基流动 / DeepSeek / Ollama）。

> 也可以前往 [全部版本列表（Releases）](https://github.com/Dieci-Faust/C-graph-design/releases) 查看更新日志与 SHA-256 校验值。

---

### 方式二：源码运行（开发调试 / macOS & Linux）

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

```powershell
# 直接启动（默认使用免 Key 免费通道或你已保存的 .env 配置）
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

# 如需零网络离线演示模式
$env:MOCK_MODE="true"; .\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

启动后在浏览器访问：**http://127.0.0.1:8000**

#### 4. 可选：本地自行打包 Windows `.exe`

若需本地重新生成双击即用的桌面安装包（支持防多开自动复用、8000–8020 端口自动避让与外部 `skills/` 热读取）：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\scripts\build_exe.ps1
```

> 打包产物 `C语起手式.exe` 默认被 `.gitignore` 忽略，统一通过 [GitHub Releases](https://github.com/Dieci-Faust/C-graph-design/releases) 分发。

---

## 自动化测试

项目内置 [`scripts/verify_v05.py`](./scripts/verify_v05.py)，提供两种验证模式：

```powershell
# 1. 离线全链路契约与安全自检（无需 API Key；CI 每次推送自动执行）
#    覆盖：静态托管、0-Token 拦截、7 字段 JSON 契约、拒答清空、主备切换、二次防泄密兜底、V2.0 占位
.\.venv\Scripts\python.exe scripts\verify_v05.py

# 2. 真实大模型 6 条标准用例实测（3 正常 + 3 异常，需先配置 .env 且 MOCK_MODE=false）
.\.venv\Scripts\python.exe scripts\verify_v05.py --live
```

---

## 核心 API 一览

| 方法与路径 | 说明 |
| :--- | :--- |
| `GET /` | 托管前端工作台 [`frontend/index.html`](./frontend/index.html) |
| `GET /api/health` | 健康检查（返回服务版本、Mock 状态、当前通道标签、已配置通道列表及 `skills` 就绪态） |
| `GET /api/config` | 返回脱敏后的模型 API 配置与内置免费服务商预设（绝不下发明文密钥） |
| `POST /api/config` | 界面保存 / 切换模型 API 配置或一键恢复免费默认通道（热生效并写入本机 `.env`） |
| `POST /api/config/test` | 轻量测试目标 OpenAI 兼容通道连通性与延迟 |
| `GET /api/chapters` | 获取大一 C99 合法章节列表与最大输入字数限制 |
| `POST /api/scaffold` | 核心思维脚手架生成接口，返回严格 7 字段 JSON，并通过响应头 `X-Provider-Used` 透出实际命中通道 |
| `POST /api/v2/syntax-check` | V2.0 预留扩展占位接口（当前返回 `501`，不执行编译命令） |

---

## 团队协作与迭代路线

- **非代码成员调优提示词**：直接修改 [`skills/SKILL.md`](./skills/SKILL.md)、[`skills/syllabus_rules.md`](./skills/syllabus_rules.md)、[`skills/examples.md`](./skills/examples.md)，保存后**下一次请求立即生效**，无需重启后端或重新打包 `.exe`。
- **迭代计划**
  - [x] **V0.5 可行性原型**：全链路 7 字段契约、0-Token 拦截、主备双通道防断路、二次防泄密与离线 Mock 演示
  - [x] **M1 交互与启发式升级**：接入真实 DeepSeek、启发式 `[思考空X]` 导图卡片引擎、Linear 暗色工作台与中文字体排版精修
  - [ ] **M1+ 题库回归**：扩充 15–20 道大一高频 C99 真题与越狱对抗测试集，迭代规则准确率
  - [ ] **M2（V2.0 规划）**：基于 `POST /api/v2/syntax-check` 扩展在线填空与本地 `gcc -fsyntax-only` 只读语法体检

---

## 开源协议

本项目基于 [Apache License 2.0](./LICENSE) 开源。
