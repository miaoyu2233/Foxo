<div align="center">

<img src=".github/assets/hero-zh.svg" alt="Foxo — 零注入、更安全的实时游戏 UI 原地覆盖翻译工具" width="100%">

<br/>

**简体中文** &nbsp;·&nbsp; [English](README_EN.md) &nbsp;&nbsp;|&nbsp;&nbsp; [界面预览](#界面预览) &nbsp;·&nbsp; [核心能力](#核心能力) &nbsp;·&nbsp; [使用方式](#使用方式) &nbsp;·&nbsp; [本地部署](#本地部署lm-studio--ollama) &nbsp;·&nbsp; [工作原理](#工作原理与安全边界) &nbsp;·&nbsp; [全局热键](#全局热键) &nbsp;·&nbsp; [AI 与词库包](#ai-翻译源与游戏词库包) &nbsp;·&nbsp; [开发与打包](#项目结构与开发打包)

<br/>

<img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011%20%C2%B7%20Android%2010%2B-FF9500?style=flat-square&labelColor=1D1D1F" alt="Windows 10 / 11 · Android 10+">
<img src="https://img.shields.io/badge/Python-3.9%2B-57534E?style=flat-square&labelColor=1D1D1F" alt="Python 3.9+">
<img src="https://img.shields.io/badge/UI-PySide6%20%C2%B7%2060fps%20Flat%20UI-FF9500?style=flat-square&labelColor=1D1D1F" alt="PySide6 60fps Flat UI">
<img src="https://img.shields.io/badge/OCR-DirectML%20FP16%20%2F%20WinRT-57534E?style=flat-square&labelColor=1D1D1F" alt="DirectML FP16 and WinRT OCR">
<img src="https://img.shields.io/badge/Version-v0.7.0-C46A00?style=flat-square&labelColor=1D1D1F" alt="Version v0.7.0">
<a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-21833B?style=flat-square&labelColor=1D1D1F" alt="AGPL-3.0 License"></a>

</div>

> **零注入、免 Root、更安全的 Windows PC 与 Android 10+ 游戏实时原地覆盖翻译工具（双端纯简体中文界面）**
>
> 以**日语游戏（默认 日语 -> 简体中文）**为核心打造，同时支持**韩语**与**英语**扩展，双端共用同一代码库与词库生态：支持 **网络翻译 / 本地离线** 一键切换、**在线 AI / 本地 LM Studio / 本地 Ollama** 自动探测、多游戏专属词库包 0ms 直替、GPU 加速 OCR、点击穿透原位融合覆盖层，以及 PC 端 **F10 剪贴板口语聊天翻译**。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 界面预览

<div align="center">
  <img src=".github/assets/ui-showcase.png" alt="Foxo 主控窗口与设置面板预览" width="100%">
</div>

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 核心能力

<div align="center">
  <img src=".github/assets/features-zh.svg" alt="Foxo 核心能力概览" width="100%">
</div>

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 使用方式

- **Windows 安装程序**：[**下载 Foxo-Setup.exe（最新版）**](https://github.com/miaoyu2233/Foxo/releases/latest/download/Foxo-Setup.exe)（约 `118 MB` LZMS 固实安装器，免 Python，内置 DirectML 与 OCR 模型；支持卸载保留配置及应用内静默更新）
- **Android 安装包**：[**下载 Foxo-android-arm64.apk（最新版）**](https://github.com/miaoyu2233/Foxo/releases/latest/download/Foxo-android-arm64.apk)（Android 10+ / `arm64-v8a`，免 Root，内置移动端 OCR 模型与更新检查）
- **全部版本与教程**：[**GitHub Releases**](https://github.com/miaoyu2233/Foxo/releases/latest) · [**在线图文使用教程（GitHub Pages）**](https://miaoyu2233.github.io/Foxo/)

### 快速上手

1. **选择词库与翻译模式**：在顶栏选择或创建专属游戏词库包。只看常用界面与装备说明可直接切换 **本地翻译**（零网络、零费用）；如需翻译剧情对话，保持 **网络翻译**，在 **设置 -> 翻译源** 中使用云端 AI（默认填入 **DeepSeek Flash**，点 **跳转到官方 API 页面** 获取 Key 后粘贴即可）或切换 **本地部署（LM Studio / Ollama）**。
2. **确认识别语言与模式**：默认 **日语 -> 简体中文**，可在顶栏下拉或主页一键切换 **韩语 / 英语**（切换源语言不改动当前词库包、不清除缓存）。PC 端支持 **应用窗口 / 全屏 / 选区**，Android 端支持 **全屏 / 选区 / 单应用** 并通过方形悬浮 `FO/XO` 图标操控（单击单页翻译、长按自动翻译、双击菜单）。
3. **游戏内快捷操控**：PC 端按 `F6` / `F8` / `F9` / `F10` 无缝控场（启动请求 UAC 管理员权限仅用于确保热键在管理员权限游戏前台生效）；关闭窗口默认缩入系统托盘驻留。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 本地部署（LM Studio / Ollama）

不想使用云端 API 时，可直接对接本机或局域网电脑运行的开源大模型，全程零 API 费用：

- **Windows PC（零配置自动检测）**：
  1. 在电脑安装并启动 [LM Studio](https://lmstudio.ai/)（进入 `Developer` 页开启本地服务器，默认端口 `1234`）或 [Ollama](https://ollama.com/download)（默认端口 `11434`）。
  2. 打开 Foxo **设置 -> 翻译源**，将顶部切换为 **本地 LM Studio** 或 **本地 Ollama**，软件自动在后台探测端口与已加载/已下载模型并直接选用（免填地址与 API Key，自动绕过系统代理；切回 **在线 AI** 自动恢复原云端配置）。
  3. 详细步骤见在线教程：[Windows 本地 LM Studio 教程](https://miaoyu2233.github.io/Foxo/?platform=desktop#local-lmstudio) · [Windows 本地 Ollama 教程](https://miaoyu2233.github.io/Foxo/?platform=desktop#local-ollama)。
- **Android 手机（免填 IP 局域网自动发现 / 本机端口）**：
  1. 在同一 Wi-Fi 下的电脑开启局域网访问：LM Studio 打开 **Serve on Local Network** 并放行 `1234` 端口；Ollama 设置 `OLLAMA_HOST=0.0.0.0` 并放行 `11434` 端口。
  2. 在手机 Foxo 进入 **设置 -> 翻译源**，切换至 **本地 / 局域网**，选择 `LM Studio` 或 `Ollama` 并点击 **自动检测局域网**，免填 IP 自动扫描同一 Wi-Fi 下的电脑并回填地址与模型（跨网段或自定义端口时支持手动输入 IP，也可点击 **本机 127.0.0.1** 连接本机端口；仅放行私网/回环明文 HTTP，公网严格强制 HTTPS，原云端 API Key 经 Android Keystore 加密保留）。
  3. 详细步骤见在线教程：[Android 局域网 / 本机部署教程](https://miaoyu2233.github.io/Foxo/?platform=mobile#m-local-ai)。
- **模型选型说明**：具体下载哪款本地模型与量化版本，请结合自身显存/内存大小与主要游玩语言自行询问 AI。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 核心特性与技术细节

### 多语言 OCR 引擎与显卡加速

- **日语（默认核心）**：PC 端开启 DirectML 时默认使用内置 `PP-OCRv6_medium_rec_ja_ui_fp16.onnx`（`36.6 MiB`，SHA-256 校验，基于 PaddleOCR Apache-2.0 与 [ExpGiftia/Foxo v0.4.0](https://github.com/ExpGiftia/Foxo/releases/tag/v0.4.0) 菜单微调，首次显卡编译约 `30-50 s` 带进度条，二次启动约 `1.9 s`），纯 CPU 或运行期异常自动回退内置 `PP-OCRv5 mobile`；可在 **设置 -> 性能** 手动切换 `PP-OCRv5 mobile` 或按需下载 FP32 权重（双 SHA-256 校验）。Android 端固定使用内置轻量 `PP-OCRv5 mobile FP16`。
- **韩语与英语扩展**：双端内置 PaddleOCR / RapidOCR 导出的 `korean_PP-OCRv5_rec_mobile`（Apache-2.0，Mixed FP16 约 `6.52 MiB`，PC 纯 CPU 额外内置 FP32 约 `12.86 MiB`）；英语直接复用内置 `PP-OCRv5 mobile`（零额外体积）。韩语与英语模式均自动跳过日语 `cp932` CTC 掩码并保留词间空格；内置通用词典 `data/game_dict_ko.json`（`384` 条）与 `data/game_dict_en.json`（`401` 条，大小写不敏感）。
- **混合调度与 6 桶定形推理**：DirectML GPU 下将行宽归入 6 个定长预热桶（窄行 `8x` `320/512/640`、宽行 `4x` `896/1152/1536`）减少切屏卡顿，未就绪时自动回退 Windows 原生 WinRT OCR 或 CPU RapidOCR。

#### PC 端日语识别模型实测对比

测试环境：Windows 独显 DirectML + 纯 CPU 实测（`onnxruntime 1.24.4`，`ch_PP-OCRv5_det_mobile.onnx` + 6 桶推理 + `cp932` 过滤，60 行日文游戏 UI 集含 25 行 720p 常规菜单与 35 行 1080p 描边/复杂底图小字）：

| 模型选项 | 模型体积 | 60 行规范整行率 (1-CER) | DirectML 整帧 720p / 1080p | DirectML 显存（增量） | 首次冷编译 / 二次启动 | 纯 CPU 25 行耗时 |
| :--- | ---: | ---: | :--- | ---: | :--- | :--- |
| **默认：`V6 medium FP16`（仅 GPU）** | `36.6 MiB`（内置） | **93.3%** (`99.34%`, `+15.0` pp) | `341.6 ms` / `440.5 ms` (**+9.7% / +11.9%**) | `621.4 MiB` (`+59.3 MiB`) | `~46.2 s` / **`1.88 s`** | 自动回退 `v5 mobile` |
| **`PP-OCRv5 mobile`（轻量极速）** | `8.0 MiB` FP16 / `15.9 MiB` CPU | `78.3%` (`97.53%`, 基线) | `311.3 ms` / `393.5 ms`（基线） | `562.1 MiB`（基线） | `~0.5 s` / **`1.72 s`** | `1.09 s` (`1.0x`) |
| **`V6 medium FP32`（按需下载）** | `73.1 MiB` (`~67.4 MB` ZIP) | **93.3%** (`99.34%`) | `351.5 ms` / `448.7 ms` (`+12.9% / +14.0%`) | `729.6 MiB` (`+167.5 MiB`) | `~38.5 s` / `1.93 s` | `11.75 s` (`10.8x`) |
| **`V5 server FP32`（按需下载）** | `80.7 MiB` (`~76.2 MB` ZIP) | `91.7%` (`99.01%`, `+13.3` pp) | `395.7 ms` / `501.1 ms` (`+27.1% / +27.3%`) | `976.2 MiB` (`+414.1 MiB`) | `~22.5 s` / `2.11 s` | `24.25 s` (`22.2x`) |

### 抗动画打断、分区缓存与口语聊天

- **动态背景稳态与容错重试**：仅在已锚定文本区域像素变化时才中断在途翻译，避免背景粒子或角色待机打断翻译；局部失败时保留已成功译文并采用 `2s / 8s / 60s` 有界退避重试（静止页最多 2 次，切屏或 `F8` 立即解锁）。
- **分游戏 L1 LRU + SQLite WAL 缓存**：按激活游戏词库包独立分区（每游戏 `10,000` 条真 LRU 配额 + `2,048` 条 L1 内存热点缓存），防止跨游戏串译；内置 `rapidfuzz` C++ SIMD 模糊匹配加速。
- **`F10` 剪贴板口语聊天（中译日 / 韩 / 英）**：自动跟随当前识别语言，复制中文后按 `F10` 即可结合反向词库译为自然口语外语写回剪贴板（支持 **礼貌** 与 **口语** 两档语气，百炼 `qwen-mt-*` 自动借用 `qwen-flash`），且不污染屏幕缓存，同会话发出的外语被 OCR 扫到时 0ms 自动回显原中文。
- **极简扁平浅暖杏界面与开发者工具**：PC 与 Android 统一浅暖杏视觉体系（`#FFF8F2` / `#FFF0E2` / `#FF9500`）与 60fps 动效；PC 专业模式解锁 **开发者** 分页，支持 **允许录屏（演示模式）**（WGC 窗口独立抓帧防 OBS 录屏自捕获闪烁）与一键脱敏运行日志导出。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 工作原理与安全边界

<div align="center">
  <img src=".github/assets/pipeline-zh.svg" alt="Foxo 零注入实时翻译管线" width="100%">
</div>

| 机制 | 模块 | 说明 |
| :--- | :--- | :--- |
| **零注入与鼠标穿透** | `foxo/capture.py` / `foxo/ui/overlay.py` | 纯外部透明窗口（`WS_EX_TRANSPARENT \| WS_EX_NOACTIVATE`），绝不注入 DLL、绝不读写进程内存或修改游戏文件，永不抢占焦点。 |
| **防自捕获隔离** | `foxo/dxgi_capture.py` / `foxo/wgc_capture.py` | 默认开启 `WDA_EXCLUDEFROMCAPTURE` 让采集端只见原画面、玩家可见译文；开启录屏演示模式后自动切换 WGC 窗口抓取防闪烁。 |
| **全异步后台管线** | `foxo/worker.py` / `android/.../pipeline/` | 抓帧、脏矩形、OCR、缓存与网络请求全部在后台线程执行，窗口失焦自动清屏暂停、切回恢复，支持高 DPI 与 WCAG 对比度融合字色。 |

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 全局热键

在 **设置 -> 快捷键** 中支持自定义组合键并自动检测冲突与占用：

| 默认热键 | 功能 | 说明 |
| :--- | :--- | :--- |
| <kbd>F6</kbd> | **开始 / 停止自动翻译** | 启动或停止持续自动翻译（运行期间自动禁用 `F9` 防冲突） |
| <kbd>F8</kbd> | **强制刷新画面** | 立即丢弃旧任务并重新识别翻译当前画面 |
| <kbd>F9</kbd> | **单页按键翻译** | 关闭自动翻译时生效：按一次译本页，再按一次收起 |
| <kbd>F10</kbd> | **剪贴板口语翻译** | 跟随当前识别语言将剪贴板中文译为自然游戏日语 / 韩语 / 英语写回剪贴板，支持同会话 0ms 回显原中文 |

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## AI 翻译源与游戏词库包

### 内置 AI 快捷预设（OpenAI 兼容接口）

内置 `12` 项预设（支持自动拉取 `/models` 列表，预设旁提供 **跳转到官方 API 页面** 按钮直达对应平台 API Key 页面），固定排序 System Prompt 稳定命中服务端 **Prompt Cache**，并自动为支持的云端模型关闭深度思考以降低首字延迟：

| 预设名称 | 默认模型 | 接口 Base URL | 备注 |
| :--- | :--- | :--- | :--- |
| **DeepSeek Flash** | `deepseek-flash` | `https://api.deepseek.com/v1` | 开箱默认配置，性价比高、中文润色自然 |
| **百炼 Qwen-Flash** | `qwen-flash` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | 阿里云百炼低延迟直出 |
| **百炼 Qwen-MT** | `qwen-mt-flash` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | 阿里机器翻译专精模型 |
| **豆包** | `doubao-1-5-lite-32k` | `https://ark.cn-beijing.volces.com/api/v3` | 自动关闭深度思考 |
| **本地 LM Studio** | 自动检测 | `http://127.0.0.1:1234/v1` | 顶部切换「本地 LM Studio」一键探测，免 API Key，绕过代理 |
| **本地 Ollama** | 自动检测 | `http://127.0.0.1:11434/v1` | 顶部切换「本地 Ollama」一键探测，免 API Key，绕过代理 |
| **OpenAI** | `gpt-4o-mini` | `https://api.openai.com/v1` | OpenAI 官方接口 |
| **OpenRouter** | `openai/gpt-4o-mini` | `https://openrouter.ai/api/v1` | 多模型聚合路由 |
| **OpenCode Zen** | `big-pickle` | `https://opencode.ai/zen/v1` | 兼容接入预设 |
| **Google Gemini** | `gemini-2.5-flash` | `https://generativelanguage.googleapis.com/v1beta/openai` | OpenAI 兼容端点，关闭思考 |
| **xAI Grok** | `grok-4-fast` | `https://api.x.ai/v1` | 高速响应预设 |
| **OpenDesign Go** | `deepseek-v4.1-flash-eco` | `https://amr-link.open-design.ai/v1` | 自动关闭推理加速 |

### 三级游戏词库包与在线商店

- **三级 0ms 本地直替（`foxo/game_pack.py`）**：专有名词精确直替（含数字标签模板如 `残り{0}回`、强化后缀与套装分段） -> 技能/装备描述数值参数化模板 `{0}` -> `rapidfuzz` 2-gram 模糊匹配与滚动截断前缀补全。内置 **《蓝色星原：旅谣》(Azur Promilia JP)** `v1.6.2`（`528` 术语 / `1,777` 直替 + `1,758` BWIKI 参考库）。
- **在线词库商店（`miaoyu2233/Foxo-Packs`）**：PC 与 Android 统一提供 **已安装 / 在线词库 / 制作词库** 三栏管理，支持多镜像回退、SHA-256 校验、保留用户本地改动的 **三方智能合并**（韩服词库包如 `azur_promilia_kr` 按需在线下载）。
- **双轨词库制作与个人派生**：支持选择 `日语 / 韩语 / 英语` 源语言，通过软件内 AI（百炼 / DeepSeek 官方联网）或 PC 内置 AI 编程工具 Skill（`skills/foxo-game-pack-builder/SKILL.md`）新建与增量更新词库；对官方词库执行 AI 补全时自动派生独立个人副本，不污染原官方包。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 项目结构与开发打包

<details>
<summary><b>展开查看工程目录结构</b></summary>

```text
Foxo/
├── foxo/                        # Windows PC 核心与 PySide6 UI
│   ├── __main__.py              # 入口与托盘常驻生命周期
│   ├── config.py                # 路径双态、默认配置、12 项 AI 预设与官方/教程链接
│   ├── capture.py               # 窗口枚举、DWM 边界裁剪、前台门控与 Win32 穿透/防自捕获
│   ├── dxgi_capture.py          # DXGI 单实例抓帧与 OpenCV SIMD 脏矩形
│   ├── wgc_capture.py           # Windows Graphics Capture 窗口独立抓取（演示模式）
│   ├── hotkey.py                # 全局热键 F6/F8-F10 解析、冲突检测与录制
│   ├── clipboard_translate.py   # F10 剪贴板中译外口语翻译、反向词库与会话回显
│   ├── ocr_winrt.py             # Windows 原生 WinRT OCR
│   ├── ocr_advanced.py          # RapidOCR 多尺度与时空滤波
│   ├── ocr_models.py            # DirectML FP16/FP32、PP-OCRv5/v6 与韩语模型管理
│   ├── text_filter.py           # 文本清洗、三语过滤、噪点与回显拦截
│   ├── ocr_layout.py            # 横栏拆框、行/段合并、对齐推断与跨帧锚定
│   ├── color_sampler.py         # 原位边缘底色采样与 WCAG 对比度字色
│   ├── game_pack.py             # rapidfuzz 三级词库包引擎与参考库加载
│   ├── pack_store.py            # 在线词库商店、SHA-256 校验与三方智能合并
│   ├── pack_builder.py          # 双轨词库制作、官方词库个人派生与增量更新
│   ├── translation.py           # 多源翻译、Prompt Cache、本地 Ollama/LM Studio 探测与代理绕过
│   ├── translate_cache.py       # 分游戏隔离 L1 LRU + SQLite WAL 持久化缓存
│   ├── worker.py                # 后台翻译流水线与 6 桶 GPU 推理
│   ├── state.py / logger.py / updater.py / i18n.py / logo.py
│   └── ui/                      # 浅暖杏主题、60fps 动效、自绘组件、设置页、覆盖层与编辑器
├── android/                     # Android 10+ (API 29+, arm64-v8a) Kotlin + Compose 客户端
│   ├── app/build.gradle.kts     # 共享资产同步（词典、PP-OCRv5 日/韩 FP16 模型、协议）
│   └── app/src/                 # AppContainer / FoxoViewModel / ocr / pack / cache / translation / pipeline / capture / overlay / updater / ui / test
├── data/                        # 通用词典 (game_dict*.json)、内置词库包与参考库
├── skills/                      # 内置用户版 AI 编程工具词库制作 Skill
├── installer/                   # PyInstaller (--onedir) + .NET 4.8 WPF LZMS 安装器
├── docs/index.html              # GitHub Pages 单页图文使用教程（桌面版 / 移动版）
├── models/                      # 预置与按需下载的 ONNX OCR 模型目录
├── assets/                      # 图标、字体与翻译源标识
├── tests/                       # pytest 单元测试与 OCR 基准脚本
├── foxo.spec / requirements.txt / pyproject.toml / run_foxo.bat / CHANGELOG.md / LICENSE / NOTICE
```

</details>

```bash
# 从源码运行（Python 3.9+，Windows 10/11）
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install "onnxruntime-directml>=1.19.0"  # 可选：启用 GPU DirectML 加速
python -m foxo

# 运行 PC 端单元测试
.venv\Scripts\python.exe -m pytest tests/

# 构建 Windows 安装程序（输出 dist/Foxo-Setup.exe）
pip install pyinstaller
.venv\Scripts\python.exe installer\build_installer.py

# 运行 Android 单元测试并构建 Release APK
gradle -p android testDebugUnitTest assembleRelease
```

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 致谢与许可证

- **上游与模型致谢**：感谢 [Tangruwo/shiyi-overlay-trans (时译 v3.0)](https://github.com/Tangruwo/shiyi-overlay-trans) 的架构基础；感谢 PaddleOCR / RapidOCR（Apache-2.0）提供的 PP-OCRv5/v6 与韩语识别模型导出，以及 [ExpGiftia/Foxo](https://github.com/ExpGiftia/Foxo) 的日服菜单微调贡献。
- **开源协议**：本项目采用 [GNU AGPL-3.0](LICENSE) 开源（上游版权声明见 [NOTICE](NOTICE)）。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>
