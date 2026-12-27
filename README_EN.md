<div align="center">

<img src=".github/assets/hero-en.svg" alt="Foxo — Zero-injection, safer real-time in-place OCR overlay translator" width="100%">

<br/>

[简体中文](README.md) &nbsp;·&nbsp; **English** &nbsp;&nbsp;|&nbsp;&nbsp; [Preview](#interface-preview) &nbsp;·&nbsp; [Capabilities](#core-capabilities) &nbsp;·&nbsp; [Quick Start](#quick-start) &nbsp;·&nbsp; [Local Deployment](#local-deployment-lm-studio--ollama) &nbsp;·&nbsp; [Pipeline](#pipeline--security) &nbsp;·&nbsp; [Hotkeys](#global-hotkeys) &nbsp;·&nbsp; [AI &amp; Packs](#ai-providers--game-packs) &nbsp;·&nbsp; [Development](#project-structure--development)

<br/>

<img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011%20%C2%B7%20Android%2010%2B-FF9500?style=flat-square&labelColor=1D1D1F" alt="Windows 10 / 11 · Android 10+">
<img src="https://img.shields.io/badge/Python-3.9%2B-57534E?style=flat-square&labelColor=1D1D1F" alt="Python 3.9+">
<img src="https://img.shields.io/badge/UI-PySide6%20%C2%B7%2060fps%20Flat%20UI-FF9500?style=flat-square&labelColor=1D1D1F" alt="PySide6 60fps Flat UI">
<img src="https://img.shields.io/badge/OCR-DirectML%20FP16%20%2F%20WinRT-57534E?style=flat-square&labelColor=1D1D1F" alt="DirectML FP16 and WinRT OCR">
<img src="https://img.shields.io/badge/Version-v0.7.0-C46A00?style=flat-square&labelColor=1D1D1F" alt="Version v0.7.0">
<a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-21833B?style=flat-square&labelColor=1D1D1F" alt="AGPL-3.0 License"></a>

</div>

> **Zero-injection, zero-root, safer real-time in-place OCR overlay translator for Windows PC and Android 10+ games (Simplified Chinese UI on both platforms).**
>
> Built primarily for **Japanese games (Japanese -> Simplified Chinese by default)** with **Korean** and **English** source language support, sharing one codebase and game-pack ecosystem across Windows and Android: instant **Online / Offline Local** mode switching, auto-detecting **Online AI / Local LM Studio / Local Ollama** providers, 0ms 3-tier game packs, GPU-accelerated OCR, click-through adaptive overlays, and PC **F10 clipboard spoken chat translation**.

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Interface Preview

<div align="center">
  <img src=".github/assets/ui-showcase.png" alt="Foxo Main Window and Settings Panel Preview" width="100%">
</div>

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Core Capabilities

<div align="center">
  <img src=".github/assets/features-en.svg" alt="Foxo Core Capabilities Overview" width="100%">
</div>

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Quick Start

- **Windows Installer**: [**Download Foxo-Setup.exe (Latest)**](https://github.com/miaoyu2233/Foxo/releases/latest/download/Foxo-Setup.exe) (~`118 MB` LZMS solid installer, no Python needed, bundles DirectML & OCR models, preserves `config.json`/`data/` on uninstall, silent in-app updates)
- **Android APK**: [**Download Foxo-android-arm64.apk (Latest)**](https://github.com/miaoyu2233/Foxo/releases/latest/download/Foxo-android-arm64.apk) (Android 10+ / `arm64-v8a`, no root, bundled mobile OCR models & in-app updater)
- **Releases & Guide**: [**All GitHub Releases**](https://github.com/miaoyu2233/Foxo/releases/latest) · [**Online Visual Guide (GitHub Pages)**](https://miaoyu2233.github.io/Foxo/)

### Fast Setup

1. **Pick a Game Pack & Mode**: Select or create a game pack from the top bar. Switch to **Local Translation** for offline 0-API UI/gear matching, or stay in **Online Translation** and configure an API key under **Settings -> Translation Source** (pre-filled with **DeepSeek Flash** plus a one-click **Open Official API Page** button) — or use **Local Deployment (LM Studio / Ollama)**.
2. **Choose Source Language & Capture Mode**: Defaults to **Japanese -> Simplified Chinese**, with one-click switching to **Korean** or **English** (never mutates `active_game_pack` or clears cache). PC supports **App Window / Fullscreen / Region**; Android supports **Fullscreen / Region / Single App** controlled by the floating `FO/XO` icon (tap for single-page, long-press for auto, double-tap for menu).
3. **In-Game Control**: Control everything via `F6` / `F8` / `F9` / `F10` on PC (UAC elevation on launch is only for reliable hotkeys over elevated games); closing the window minimizes Foxo to the system tray.

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Local Deployment (LM Studio / Ollama)

Run open-source models locally or on a LAN PC with zero API cost:

- **Windows PC (Zero-Config Auto-Detection)**:
  1. Install and start [LM Studio](https://lmstudio.ai/) (open the `Developer` tab and click **Start Server**, default port `1234`) or [Ollama](https://ollama.com/download) (default port `11434`).
  2. In Foxo **Settings -> Translation Source**, switch the top bar to **Local LM Studio** or **Local Ollama**. Foxo automatically detects the running service and loaded/installed models in the background (no URL or API key typing, automatic localhost proxy bypass; switching back to **Online AI** restores your saved cloud profile).
  3. Detailed walkthroughs: [Windows Local LM Studio Guide](https://miaoyu2233.github.io/Foxo/?platform=desktop#local-lmstudio) · [Windows Local Ollama Guide](https://miaoyu2233.github.io/Foxo/?platform=desktop#local-ollama).
- **Android (Zero-IP LAN Auto-Discovery / On-Device Loopback)**:
  1. Enable LAN access on a PC on the same Wi-Fi: toggle **Serve on Local Network** (allow port `1234`) in LM Studio, or set `OLLAMA_HOST=0.0.0.0` (allow port `11434`) for Ollama.
  2. In Foxo Android **Settings -> Translation Source**, switch to **Local / LAN**, pick `LM Studio` or `Ollama`, and tap **Auto-Scan LAN** — Foxo discovers your PC on the same Wi-Fi and fills in the host and models automatically with no manual IP required (manual IP input remains supported for cross-subnet or custom-port setups, plus **Local 127.0.0.1** for on-device servers; cleartext HTTP is strictly restricted to loopback/RFC1918 private LANs while public hosts require HTTPS, and cloud API keys remain encrypted in Android Keystore).
  3. Detailed walkthrough: [Android LAN / Local Deployment Guide](https://miaoyu2233.github.io/Foxo/?platform=mobile#m-local-ai).
- **Choosing a Local Model**: Which specific model and quantization to download depends on your GPU VRAM, RAM, and primary game language — please ask an AI assistant for an up-to-date recommendation tailored to your hardware.

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Technical Highlights

### Multi-Language OCR & GPU Acceleration

- **Japanese (Primary Default)**: On Windows with DirectML GPU, Foxo defaults to the bundled `PP-OCRv6_medium_rec_ja_ui_fp16.onnx` (`36.6 MiB`, SHA-256 verified, based on PaddleOCR Apache-2.0 and [ExpGiftia/Foxo v0.4.0](https://github.com/ExpGiftia/Foxo/releases/tag/v0.4.0) menu fine-tuning; first DX12 compile ~`30-50s` with progress bar, warm start ~`1.9s`), automatically falling back to bundled `PP-OCRv5 mobile` on CPU or any runtime error. Optional FP32 models (`V6 medium` / `V5 server`) can be downloaded on demand in **Settings -> Performance** with dual SHA-256 verification. Android stays on bundled lightweight `PP-OCRv5 mobile FP16`.
- **Korean & English Extensions**: Both PC and Android bundle PaddleOCR / RapidOCR's `korean_PP-OCRv5_rec_mobile` (Apache-2.0, Mixed FP16 ~`6.52 MiB`, plus FP32 ~`12.86 MiB` for PC CPU); English reuses the bundled `PP-OCRv5 mobile` model with zero extra package weight. Korean and English automatically skip the Japanese `cp932` CTC filter and preserve word spaces; ships with `data/game_dict_ko.json` (`384` terms) and `data/game_dict_en.json` (`401` terms, case-insensitive lookup).
- **6-Bucket DirectML & Hybrid Fallback**: DirectML groups crops into 6 pre-warmed width buckets (narrow `8x` `320/512/640`, wide `4x` `896/1152/1536`) and seamlessly falls back to native Windows WinRT OCR or CPU RapidOCR when unavailable.

#### PC Japanese Recognizer Benchmark

Measured on Windows discrete GPU DirectML + CPU (`onnxruntime 1.24.4`, `ch_PP-OCRv5_det_mobile.onnx` + 6-bucket inference + `cp932` filter, 60-line Japanese game UI suite with 25 clean 720p lines and 35 hard 1080p outlined/textured lines):

| Model Option | Size | 60-Line Norm Acc (1-CER) | DirectML Full 720p / 1080p | DirectML VRAM (Delta) | Cold Compile / Warm Start | CPU 25-Line |
| :--- | ---: | ---: | :--- | ---: | :--- | :--- |
| **Default: `V6 medium FP16` (GPU only)** | `36.6 MiB` (bundled) | **93.3%** (`99.34%`, `+15.0pp`) | `341.6 ms` / `440.5 ms` (**+9.7% / +11.9%**) | `621.4 MiB` (`+59.3 MiB`) | `~46.2 s` / **`1.88 s`** | Auto-fallback to `v5 mobile` |
| **`PP-OCRv5 mobile` (Lightweight)** | `8.0 MiB` FP16 / `15.9 MiB` CPU | `78.3%` (`97.53%`, baseline) | `311.3 ms` / `393.5 ms` (baseline) | `562.1 MiB` (baseline) | `~0.5 s` / **`1.72 s`** | `1.09 s` (`1.0x`) |
| **`V6 medium FP32` (Download)** | `73.1 MiB` (`~67.4 MB` ZIP) | **93.3%** (`99.34%`) | `351.5 ms` / `448.7 ms` (`+12.9% / +14.0%`) | `729.6 MiB` (`+167.5 MiB`) | `~38.5 s` / `1.93 s` | `11.75 s` (`10.8x`) |
| **`V5 server FP32` (Download)** | `80.7 MiB` (`~76.2 MB` ZIP) | `91.7%` (`99.01%`, `+13.3pp`) | `395.7 ms` / `501.1 ms` (`+27.1% / +27.3%`) | `976.2 MiB` (`+414.1 MiB`) | `~22.5 s` / `2.11 s` | `24.25 s` (`22.2x`) |

### Animation Resilience, Partitioned Cache & Spoken Chat

- **Animation-Resilient In-Flight Translation**: Only aborts an in-flight request when stroke pixels inside anchored text boxes change; preserves partial successes with bounded `2s / 8s / 60s` backoff retries (max 2 auto retries on static screens; unlocked immediately by scene cuts or `F8`).
- **Per-Game L1 LRU + SQLite WAL Cache**: Partitioned by active `game_pack` (`10,000` true LRU entries per game + `2,048`-entry L1 memory cache) to prevent cross-game bleed; `rapidfuzz` C++ SIMD accelerates fuzzy and prefix matching.
- **`F10` Clipboard Spoken Chat (ZH -> JA / KO / EN)**: Automatically follows the active source language; copies Chinese chat -> presses `F10` -> writes natural spoken Japanese, Korean, or English back to the clipboard using reverse glossary terms (`Polite` / `Casual` tones; auto-borrows `qwen-flash` on `qwen-mt-*`), with 0ms in-session echo-back when your own message is scanned back on screen.
- **Light Apricot Flat UI & Developer Mode**: Shared Light Apricot palette (`#FFF8F2` / `#FFF0E2` / `#FF9500`) and 60fps motion across PC and Android; PC Pro mode unlocks **Developer** tools including **Allow Screen Recording (Demo Mode)** (per-window WGC capture so OBS records translations without self-capture flicker) and one-click sanitized log export.

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Pipeline & Security

<div align="center">
  <img src=".github/assets/pipeline-en.svg" alt="Foxo Zero-Injection Real-Time Pipeline" width="100%">
</div>

| Guarantee | Module | Implementation |
| :--- | :--- | :--- |
| **Zero-Injection & Click-Through** | `foxo/capture.py` / `foxo/ui/overlay.py` | External transparent overlay (`WS_EX_TRANSPARENT \| WS_EX_NOACTIVATE`); never injects DLLs, reads process memory, hooks graphics APIs, or steals focus. |
| **Capture Exclusion** | `foxo/dxgi_capture.py` / `foxo/wgc_capture.py` | Uses `WDA_EXCLUDEFROMCAPTURE` by default so screen capture sees only the clean game frame; Demo Mode switches to WGC per-window capture for flicker-free OBS recording. |
| **Async Background Pipeline** | `foxo/worker.py` / `android/.../pipeline/` | Capture, SIMD dirty rects, OCR, cache, and network IO stay off the UI thread; App Window mode pauses on unfocus, handles multi-monitor DPR, and blends WCAG-contrasted labels. |

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Global Hotkeys

All shortcuts can be customized in **Settings -> Hotkeys** with conflict and system reservation checks:

| Default Key | Action | Behavior |
| :--- | :--- | :--- |
| <kbd>F6</kbd> | **Toggle Auto Translation** | Start or stop continuous translation (`F9` is disabled while auto mode runs) |
| <kbd>F8</kbd> | **Force Rescan** | Preempt in-flight requests and immediately re-scan the current screen |
| <kbd>F9</kbd> | **Single-Page Translate** | Active when auto mode is off: press once to translate the current page, again to clear |
| <kbd>F10</kbd> | **Clipboard Spoken Translate** | Translates copied Chinese chat into natural Japanese, Korean, or English matching the active source language, with 0ms in-session echo-back |

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## AI Providers & Game Packs

### Built-in OpenAI-Compatible AI Presets

Ships with `12` quick presets (with an **Open Official API Page** button right beside the preset selector and live `/models` discovery), deterministic static System Prompt prefixes for **Prompt Cache** hits, and automatic non-thinking flags on supported cloud models:

| Preset | Default Model | Base URL | Notes |
| :--- | :--- | :--- | :--- |
| **DeepSeek Flash** | `deepseek-flash` | `https://api.deepseek.com/v1` | Default out-of-the-box config, natural Chinese game localization |
| **Bailian Qwen-Flash** | `qwen-flash` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | Low-latency Alibaba Bailian endpoint |
| **Bailian Qwen-MT** | `qwen-mt-flash` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | Dedicated MT model |
| **Doubao** | `doubao-1-5-lite-32k` | `https://ark.cn-beijing.volces.com/api/v3` | Auto-disables thinking |
| **Local LM Studio** | Auto-detected | `http://127.0.0.1:1234/v1` | One-click auto-detect, no API key, automatic localhost proxy bypass |
| **Local Ollama** | Auto-detected | `http://127.0.0.1:11434/v1` | One-click auto-detect, no API key, automatic localhost proxy bypass |
| **OpenAI** | `gpt-4o-mini` | `https://api.openai.com/v1` | Standard OpenAI API |
| **OpenRouter** | `openai/gpt-4o-mini` | `https://openrouter.ai/api/v1` | Multi-model aggregator |
| **OpenCode Zen** | `big-pickle` | `https://opencode.ai/zen/v1` | Compatible preset |
| **Google Gemini** | `gemini-2.5-flash` | `https://generativelanguage.googleapis.com/v1beta/openai` | OpenAI-compatible endpoint, non-thinking mode |
| **xAI Grok** | `grok-4-fast` | `https://api.x.ai/v1` | Fast inference preset |
| **OpenDesign Go** | `deepseek-v4.1-flash-eco` | `https://amr-link.open-design.ai/v1` | Injects zero-reasoning flag |

### Three-Tier Game Packs & Online Store

- **3-Tier 0ms Local Matching (`foxo/game_pack.py`)**: Exact proper nouns (with labeled numeric templates like `残り{0}回`, enhance suffixes, and set-bonus grouping) -> parameterized `{0}` skill/equipment description templates -> `rapidfuzz` 2-gram fuzzy matching & truncated scroll-box completion. Bundles **Azur Promilia (JP)** `v1.6.2` (`528` terms / `1,777` entries + `1,758`-entry BWIKI reference).
- **Online Pack Store (`miaoyu2233/Foxo-Packs`)**: Unified **Installed / Online Packs / Create Pack** tabs on PC and Android with multi-mirror fallback, SHA-256 verification, and **3-way smart merging** that preserves local user edits (online Korean packs such as `azur_promilia_kr` download on demand).
- **Dual-Track Authoring & Personal Fork**: Supports `Japanese / Korean / English` pack creation via in-app Bailian/DeepSeek web search or the bundled PC AI coding tool Skill (`skills/foxo-game-pack-builder/SKILL.md`). Running **AI Complete** on an official pack forks an independent **Personal** copy so the official pack stays clean for future updates.

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Project Structure & Development

<details>
<summary><b>Expand repository layout</b></summary>

```text
Foxo/
├── foxo/                        # Windows PC core & PySide6 UI
│   ├── __main__.py              # Entry point & tray-resident lifecycle
│   ├── config.py                # Dual-mode paths, defaults, 12 AI presets & official/tutorial URLs
│   ├── capture.py               # Window enumeration, DWM bounds, foreground gate & Win32 flags
│   ├── dxgi_capture.py          # Singleton DXGI capture & OpenCV SIMD dirty rects
│   ├── wgc_capture.py           # Windows Graphics Capture per-window capture (Demo Mode)
│   ├── hotkey.py                # Global hotkeys F6/F8-F10, conflict check & recording
│   ├── clipboard_translate.py   # F10 clipboard spoken translation, reverse glossary & echo-back
│   ├── ocr_winrt.py             # Native Windows WinRT OCR
│   ├── ocr_advanced.py          # Multi-scale RapidOCR & temporal filter
│   ├── ocr_models.py            # DirectML FP16/FP32, PP-OCRv5/v6 & Korean model resolver
│   ├── text_filter.py           # OCR text cleaning, 3-language filters & noise/echo guards
│   ├── ocr_layout.py            # Horizontal box split, row/paragraph merge & frame anchoring
│   ├── color_sampler.py         # Perimeter background sampling & WCAG contrast ink
│   ├── game_pack.py             # rapidfuzz 3-tier game pack engine & reference loader
│   ├── pack_store.py            # Online pack store, SHA-256 verification & 3-way merge
│   ├── pack_builder.py          # Dual-track pack authoring, official personal fork & updater
│   ├── translation.py           # Providers, Prompt Cache, Ollama/LM Studio detect & proxy bypass
│   ├── translate_cache.py       # Per-game isolated L1 LRU + SQLite WAL persistent cache
│   ├── worker.py                # Async translation pipeline & 6-bucket GPU inference
│   ├── state.py / logger.py / updater.py / i18n.py / logo.py
│   └── ui/                      # Light Apricot theme, 60fps motion, QPainter widgets, settings & overlay
├── android/                     # Android 10+ (API 29+, arm64-v8a) Kotlin + Compose client
│   ├── app/build.gradle.kts     # Shared asset sync (dicts, PP-OCRv5 JP/KO FP16 models, license)
│   └── app/src/                 # AppContainer / FoxoViewModel / ocr / pack / cache / translation / pipeline / capture / overlay / updater / ui / test
├── data/                        # General dicts (game_dict*.json), built-in pack & reference
├── skills/                      # Bundled AI coding tool skill for custom pack authoring
├── installer/                   # PyInstaller (--onedir) + .NET 4.8 WPF LZMS installer builder
├── docs/index.html              # GitHub Pages single-page tutorial site (Desktop / Mobile)
├── models/                      # Bundled & on-demand ONNX OCR models
├── assets/                      # Icons, fonts & provider emblems
├── tests/                       # pytest unit tests & OCR benchmarks
├── foxo.spec / requirements.txt / pyproject.toml / run_foxo.bat / CHANGELOG.md / LICENSE / NOTICE
```

</details>

```bash
# Run from source (Python 3.9+, Windows 10/11)
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install "onnxruntime-directml>=1.19.0"  # optional GPU acceleration
python -m foxo

# Run PC unit tests
.venv\Scripts\python.exe -m pytest tests/

# Build Windows installer (outputs dist/Foxo-Setup.exe)
pip install pyinstaller
.venv\Scripts\python.exe installer\build_installer.py

# Run Android unit tests & build Release APK
gradle -p android testDebugUnitTest assembleRelease
```

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Acknowledgments & License

- **Upstream & Models**: Grateful to [Tangruwo/shiyi-overlay-trans (ShiYi v3.0)](https://github.com/Tangruwo/shiyi-overlay-trans) for the original architecture foundation; thanks to PaddleOCR / RapidOCR (Apache-2.0) for the PP-OCRv5/v6 and Korean recognition models, and [ExpGiftia/Foxo](https://github.com/ExpGiftia/Foxo) for Japanese menu fine-tuning.
- **License**: Licensed under [GNU AGPL-3.0](LICENSE) (upstream attribution preserved in [NOTICE](NOTICE)).

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>
