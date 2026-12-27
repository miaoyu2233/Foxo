<div align="center">

<img src=".github/assets/hero-en.svg" alt="Foxo — Zero-injection, safer real-time in-place OCR overlay translator" width="100%">

<br/>

[简体中文](README.md) &nbsp;·&nbsp; **English** &nbsp;&nbsp;|&nbsp;&nbsp; [Preview](#interface-preview) &nbsp;·&nbsp; [Capabilities](#core-capabilities) &nbsp;·&nbsp; [Pipeline](#pipeline--security) &nbsp;·&nbsp; [Quick Start](#quick-start) &nbsp;·&nbsp; [Hotkeys](#global-hotkeys) &nbsp;·&nbsp; [AI &amp; Packs](#ai-providers--game-packs) &nbsp;·&nbsp; [Development](#project-structure--development)

<br/>

<img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011%20%C2%B7%20Android%2010%2B-FF9500?style=flat-square&labelColor=1D1D1F" alt="Windows 10 / 11 · Android 10+">
<img src="https://img.shields.io/badge/Python-3.9%2B-57534E?style=flat-square&labelColor=1D1D1F" alt="Python 3.9+">
<img src="https://img.shields.io/badge/UI-PySide6%20%C2%B7%2060fps%20Flat%20UI-FF9500?style=flat-square&labelColor=1D1D1F" alt="PySide6 60fps Flat UI">
<img src="https://img.shields.io/badge/OCR-DirectML%20FP16%20%2F%20WinRT-57534E?style=flat-square&labelColor=1D1D1F" alt="DirectML FP16 and WinRT OCR">
<img src="https://img.shields.io/badge/Version-v0.7.0-C46A00?style=flat-square&labelColor=1D1D1F" alt="Version v0.7.0">
<a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-21833B?style=flat-square&labelColor=1D1D1F" alt="AGPL-3.0 License"></a>

</div>

> **Zero-injection, zero-root, safer real-time in-place OCR overlay translator for Windows PC and Android 10+ games.**
>
> Built primarily for Japanese game UIs (**Japanese -> Simplified Chinese** by default, with Korean and English also supported) across Windows 10/11 and Android 10+, sharing one repository and unified game packs: instant **Online / Offline Local** mode switching, multi-game custom pack building & 0ms matching, PP-OCRv5 Mobile (DirectML FP16 / ONNX Runtime) with `cp932` filtering, adaptive-blending click-through overlays, and PC **F10 clipboard Chinese-to-Japanese spoken chat**.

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

### Out-of-the-Box Azur Promilia Default Tuning

Foxo ships pre-tuned for Azur Promilia's 3D dynamic backgrounds and stylized Japanese UI—no preset switching required (Pro mode overrides remain available in Settings):

| Component | Default Setting | Behavior |
| :--- | :--- | :--- |
| **OCR Resolution** | Fullscreen `1280 px` / Subtitle `896 px` | Crisp small outlined text; `unclip_ratio=15/14` + box tightening match native glyph height |
| **GPU & FP16 JP OCR** | `DirectML GPU FP16` + `PP-OCRv5 Mobile` | Auto-prioritizes 6-bucket FP16 GPU recognition, `cp932` CTC filter & box reuse; falls back cleanly to WinRT |
| **Cadence & Focus Gate** | Fullscreen `150 ms` / Subtitle `100 ms` / Stable `500 ms` | DXGI unchanged skip + OpenCV SIMD dirty rects; auto-pauses & clears when target window loses focus |
| **Adaptive Streaming AI** | `8` max concurrent · `6` short items/chunk | Express lane + static system prefix sharing **Prompt Cache**, auto-merging batches under high TTFT |
| **Game Pack** | `azur_promilia` (`v1.6.2`, `86%` fuzzy threshold) | `528` AI core terms + `1,777` skill/anima/gear/dish/kibo/talent direct replacements resolved at 0ms |

### DirectML FP16 GPU Acceleration & Hybrid OCR

- **FP16 6-Bucket Fixed-Shape Inference (`ocr_directml_fp16=True`)**: Ships with `ch_PP-OCRv5_rec_mobile_fp16.onnx` (~`49%` smaller, auto-falling back to FP32 if needed while keeping `ch_PP-OCRv5_det_mobile.onnx` in FP32 for recall). Recognized text lines are grouped into `6` pre-warmed fixed-shape buckets (narrow `8x` `320/512/640`, wide `4x` `896/1152/1536`) with preallocated tensor buffers, `cp932` CTC character filtering in Japanese mode, same-row fragment merging, and box-level dirty-rect skipping to boost outlined text accuracy and eliminate menu stalls.
- **Smart Routing & Bundled Models (`ocr_engine='auto'`)**: Automatically prioritizes RapidOCR DirectML GPU (NVIDIA / AMD / Intel) with local PP-OCRv5 weights (keeping v4 fallback), falling back seamlessly to zero-VRAM Windows WinRT OCR (with large-frame tiling) or CPU RapidOCR. The `Foxo-Setup.exe` installer pre-bundles DirectML and the PP-OCRv5 Mobile FP16/FP32 weights; source users can also pull weights in **Settings -> Performance**.

#### Japanese UI Recognizers (PC DirectML Default V6 FP16) & Numeric Terms

- **Bundled `PP-OCRv6 medium FP16` Default on PC DirectML**: On Windows with DirectML enabled and Japanese input, Foxo defaults to the bundled `PP-OCRv6_medium_rec_ja_ui_fp16.onnx` (`36.6 MiB`, FP32 I/O + embedded dictionary, SHA-256 verified, derived from PaddleOCR under Apache License 2.0 and [ExpGiftia/Foxo v0.4.0](https://github.com/ExpGiftia/Foxo/releases/tag/v0.4.0) fine-tuned on 4,932 synthetic Japanese game-menu lines). On CPU-only setups or if any non-finite output/load error occurs at runtime, Foxo automatically falls back to the bundled `PP-OCRv5 mobile` model. First-run DX12 shader compilation takes ~`30-50s` (tracked with a live progress bar in Settings and Home status), while subsequent warm starts take ~`1.9s`. The Android app remains on the lightweight bundled `PP-OCRv5 mobile` model.
- **Optional On-Demand Downloads (Windows)**: Under **Settings -> Performance -> RapidOCR Japanese Recognition**, you can switch anytime to lightweight `PP-OCRv5 mobile`, or download optional FP32 weights in the background (`PP-OCRv6 medium FP32` ~`67.4 MB` ZIP or `PP-OCRv5 server FP32` ~`76.2 MB` ZIP, with automatic mirror fallback, 100 MB cap, and dual outer ZIP + inner ONNX SHA-256 verification).
- **Measured Local Benchmarks** (Windows discrete GPU DirectML + CPU benchmark, `onnxruntime 1.24.4`, Foxo production pipeline with `ch_PP-OCRv5_det_mobile.onnx`, 6-bucket inference, and `cp932` filtering; 60-line Japanese game-UI suite with 25 clean 720p lines + 35 hard 1080p outlined/noisy-bg lines):

| Model Option | Model Size | 60-Line JP UI Norm Acc (1-CER) | DirectML GPU Full 720p / 1080p (vs v5 mobile) | DirectML Dedicated VRAM (Delta) | Cold Compile / Warm Start | CPU Benchmark 25-Line |
| :--- | ---: | ---: | :--- | ---: | :--- | :--- |
| **Default: `V6 medium FP16` (GPU only)** | `36.6 MiB` (bundled) | **93.3%** (`99.34%`, `+15.0pp`) | `341.6 ms` / `440.5 ms` (**+9.7% / +11.9%**) | `621.4 MiB` (`+59.3 MiB`) | `~46.2 s` / **`1.88 s`** | Auto-fallback to `v5 mobile` |
| **`PP-OCRv5 mobile` (Lightweight)** | `8.0 MiB` FP16 / `15.9 MiB` CPU (bundled) | `78.3%` (`97.53%`, baseline) | `311.3 ms` / `393.5 ms` (baseline) | `562.1 MiB` (baseline) | `~0.5 s` / **`1.72 s`** | `1.09 s` (`1.0x` baseline) |
| **`V6 medium FP32` (Download)** | `73.1 MiB` (`~67.4 MB` ZIP) | **93.3%** (`99.34%`, matches FP16) | `351.5 ms` / `448.7 ms` (`+12.9% / +14.0%`) | `729.6 MiB` (`+167.5 MiB`) | `~38.5 s` / `1.93 s` | `11.75 s` (`10.8x` slower) |
| **`V5 server FP32` (Download)** | `80.7 MiB` (`~76.2 MB` ZIP) | `91.7%` (`99.01%`, `+13.3pp`) | `395.7 ms` / `501.1 ms` (`+27.1% / +27.3%`) | `976.2 MiB` (`+414.1 MiB`) | `~22.5 s` / `2.11 s` | `24.25 s` (`22.2x` slower) |

- **Numeric `terms` Templates**: Game pack `terms` support labeled numeric templates (for example, `"残り{0}回": "{0} attempts left"` translates `残り12回` directly to `12 attempts left`); repeated placeholders must match, while numeric-only and ambiguous entries are skipped.

#### Additional Languages: Korean & English -> Simplified Chinese (PC & Android, Japanese Default)

- **Bundled Korean PP-OCRv5 Mobile Model (Apache-2.0) & Zero-Overhead English OCR**: While Foxo remains primarily focused on Japanese games (**Japanese -> Simplified Chinese** by default), both PC and Android ship with PaddleOCR / RapidOCR's `korean_PP-OCRv5_rec_mobile` (Mixed FP16 ~`6.52 MiB`, plus FP32 ~`12.86 MiB` for PC CPU, reusing `ch_PP-OCRv5_det_mobile.onnx` and `ppocrv5_korean_dict.txt`). English mode directly reuses the bundled `PP-OCRv5 mobile` model and dictionary with zero extra package size. Both Korean and English modes automatically skip the Japanese `cp932` CTC filter and preserve word spacing across WinRT and RapidOCR.
- **Independent 3-Language Switch & Pack/Cache Isolation**: The PC top-bar language dropdown pill, PC Home card, and Android Home screen provide an independent **Source Language (`Japanese / Korean / English`, defaulting to Japanese)** switch that never mutates `active_game_pack` or clears translation cache. Ships with `data/game_dict_ko.json` (384 universal Korean game UI terms) and `data/game_dict_en.json` (401 universal English game UI terms with case-insensitive lookup); active game packs only apply when their `src_lang` matches the active source language. **Settings -> Packs -> Create Pack** lets you choose `Japanese`, `Korean`, or `English` for new packs, and online Korean packs (such as `azur_promilia_kr`) can be downloaded on demand from the **Online Pack Store**.
- **`F10` Auto-Follows Active Source Language**: `F10` automatically translates copied Chinese chat into natural spoken Japanese (default), Korean, or English (`Polite` / `Casual`) matching the active source language, with reverse glossary recall and 0ms in-session echo-back.

### Online / Offline Dual Mode, L1+WAL Cache & `rapidfuzz` Packs

- **Online / Offline Local Mode (`translation_mode`)**: Switch instantly on the Home bar. **Local** mode makes zero network API calls and resolves text strictly via the active game pack, general dictionary, and local cache (leaving misses untouched).
- **Animation-Resilient In-Flight Translation & Bounded Retries**: In-flight translation waits only abort when stroke pixels inside anchored text regions actually change, preventing idle character motion or background particles outside text boxes from interrupting translations; also reconciles single-character UI edits, counter digit updates, and missing overlay labels while preserving partial translation successes with bounded per-session retry backoff (`2s / 8s / 60s`, up to 2 auto retries on a static screen, unlocked immediately by screen changes or `F8`).
- **Per-Game Isolated 2,048-Entry L1 LRU + SQLite WAL Cache**: Partitioned by active `game_pack` (10,000 true LRU entries per game with lossless legacy migration) to prevent cross-game translation bleed. Hot lookups resolve directly from an in-memory `OrderedDict` with deferred `last_used_at` batch writeback and AI/MT `tier` isolation; inspect per-game/total counts, clear only the current game, or run `VACUUM` under **Settings -> Performance**.
- **`rapidfuzz` C++ SIMD & Noise Cleaning**: Fuzzy/prefix matching and cross-frame retention checks use `rapidfuzz.distance.Indel` (~`53x` faster than pure Python, with `SequenceMatcher` fallback); `ocr_winrt.py` trims leading UI icon misreads while `worker.py` isolates standalone stat lines, merges same-row fragments with left-edge alignment anchoring, preserves quest `◆` bullets, and blocks `0000000` / long HUD UID artifacts.

### Clipboard Chinese-to-Japanese / Korean / English Spoken Chat & Session Echo-Back (`F10`)

- **One-Key In-Game Chat Loop**: Works independently of Auto Translation and automatically follows the active **Source Language** (Chinese to Japanese by default, or Korean / English when switched). Copy Chinese chat text (`Ctrl+C`), press `F10` to translate it into natural spoken Japanese, Korean, or English in the background and write it back to the clipboard, then press `Ctrl+V` to paste directly into game chat. Displays a non-activating, edge-clamped `ClipboardStatusToast` beside the cursor with empty/length (`500` chars)/already-target-language/overwrite-race guards.
- **Reverse Game-Pack Recall & Dual Tones**: Builds a reverse glossary from the active language-matching game pack and general dictionary so skill, item, character, and dungeon terms stay accurate; toggle between **Polite** (default: Japanese keigo / Korean jondaetmal / polite English, for random teammates) and **Casual** (Japanese plain / Korean banmal / casual English, for friends/guilds) under **Settings -> Hotkeys**; automatically borrows `qwen-flash` when using DashScope `qwen-mt-*` models.
- **0ms In-Session Echo-Back**: Never pollutes the screen SQLite cache. Sent Japanese or Korean messages are held in a transient in-memory session table (cleared on exit) so when screen OCR reads your own chat message back (even with nickname colon prefixes or minor OCR jitter), it replaces back to your original Chinese in 0ms.

### Adaptive Streaming AI, Flat Single-Window UI & Recording Demo Mode

- **Adaptive AI Concurrency & Live Benchmark**: Deterministic cross-screen System Prompt prefixes maximize server **Prompt Cache** hits while per-chunk single-pass regex injects only relevant terms, with automatic `response_format=json_object` fallback and in-flight HTTP socket preemption on scene cuts. Click **Test Japanese Translation** to benchmark live `TTFT`, `tok/s`, and duration.
- **Flat `900x636` Single-Window UI, Cross-Platform Light Apricot Theme & Desktop Toasts**: Both PC and Android share the soft zero-gray **Light Apricot** flat design system—canvas `#FFF8F2`, card/input `#FFF0E2`, elevated/selected `#FFFDF9`, hover `#FFE7D1`, segmented track `#FCE2C9`, System Orange `#FF9500` accents, and the flat `FO / XO` vector mark, unified via `foxo/ui/theme.py` on PC and `FoxoTheme.kt` on Android. Top tabs slide smoothly between the Home workbench and Settings; includes a searchable flat Window Picker, minimizes to the Windows system tray on close, and replaces native OS tray balloons with custom non-activating, capture-excluded `FoxoToastPopup` cards (pause-on-hover countdown, click to restore or open updates).
- **Allow Screen Recording (Demo Mode) via WGC & Sanitized Logs**: Switching Settings to **Pro** mode unlocks the **Developer** tab with **Allow Screen Recording (Demo Mode)** (off by default). When enabled, Foxo disables `WDA_EXCLUDEFROMCAPTURE` on the overlay so OBS Display Capture can record translations (preserving adaptive blending and animations), while switching capture to Windows Graphics Capture (`WGC`, `windows-capture`) per-window capture to prevent self-capture flicker; turning it off immediately restores default capture exclusion. The tab also manages rotating local diagnostic logs (`logs/`, 2 MB per file, configurable 3–30 files / 20 MB total cap, auto-capturing stdout/stderr and uncaught exceptions) with one-click sanitized ZIP export (`diagnostics.json` + automatic redaction of API keys, Bearer tokens, secrets, and emails), open-folder, and clear-logs controls.

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Pipeline & Security

<div align="center">
  <img src=".github/assets/pipeline-en.svg" alt="Foxo Zero-Injection Real-Time Pipeline" width="100%">
</div>

| Guarantee | Module | Technical Implementation |
| :--- | :--- | :--- |
| **Zero-Injection & Click-Through (`WS_EX_TRANSPARENT \| WS_EX_NOACTIVATE`)** | `foxo/capture.py` / `foxo/ui/overlay.py` | Runs strictly as an external transparent overlay. Never injects DLLs, reads process memory, modifies game files, or hooks rendering APIs; never steals focus, making it inherently safer. |
| **Native Capture Exclusion (`WDA_EXCLUDEFROMCAPTURE`)** | `foxo/capture.py` / `foxo/dxgi_capture.py` / `foxo/wgc_capture.py` | Native Windows 10 (2004+) / 11 display affinity hides Foxo labels from desktop capture while keeping them visible to the player, preventing OCR self-capture flicker loops; Pro-mode **Developer -> Allow Screen Recording (Demo Mode)** can opt in to WGC per-window capture so OBS can record translations without flicker. |
| **Foreground Gating & Async Workers** | `foxo/capture.py` / `foxo/worker.py` / `foxo/ui/overlay.py` | Capture, SIMD dirty rects, OCR, and network IO stay off the Qt main thread; App Window mode tracks `GetForegroundWindow` and DWM visible bounds to pause/clear on unfocus, convert per-monitor DPR accurately, and batch-paint WCAG-contrasted labels. |

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Quick Start

- **Direct Downloads (Latest Release)**:
  - Windows Installer: [**Download Foxo-Setup.exe**](https://github.com/miaoyu2233/Foxo/releases/latest/download/Foxo-Setup.exe)
  - Android APK: [**Download Foxo-android-arm64.apk**](https://github.com/miaoyu2233/Foxo/releases/latest/download/Foxo-android-arm64.apk)
  - Release Page: [**View all GitHub Releases**](https://github.com/miaoyu2233/Foxo/releases/latest)
- **Visual User Guide**: [**Foxo Online Guide (GitHub Pages)**](https://miaoyu2233.github.io/Foxo/)

### Requirements

- **OS**: Windows 10 (2004+) / Windows 11, or Android 10+ (`API 29+`, `arm64-v8a`)
- **Python**: 3.9+ (when running from source)
- **OCR & Optional GPU Acceleration**:
  - Install `onnxruntime-directml>=1.19.0` with the bundled or downloaded PP-OCRv5 Mobile models (`models/ocr/`) for GPU-accelerated stylized-font OCR and `cp932` character filtering;
  - Or install the Windows **Japanese** language pack to enable native VRAM-free WinRT OCR; otherwise Foxo falls back automatically to CPU RapidOCR.

### Run from Source

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate

# 2. Install core dependencies (includes PySide6, dxcam, rapidfuzz, rapidocr, etc.)
pip install -r requirements.txt

# (Optional) Enable DirectML GPU acceleration for RapidOCR (NVIDIA / AMD / Intel)
pip install "onnxruntime-directml>=1.19.0"
# Or install the optional gpu extra: pip install -e ".[gpu]"

# 3. Launch Foxo (or double-click run_foxo.bat)
python -m foxo
```

### Windows Installer (`Foxo-Setup.exe`)

- Building with `.venv\Scripts\python.exe installer\build_installer.py` produces a warm-porcelain WPF LZMS solid-compressed installer `dist/Foxo-Setup.exe` (~`118 MB`, with SHA-256 verification) pre-bundling DirectML and the PP-OCRv5 Mobile (FP16 / FP32) models and dictionary — run it to install without Python or extra downloads, choose an install path, create desktop/Start Menu shortcuts, uninstall cleanly while preserving `config.json`/`data/`, and automatically migrate legacy `v0.4.0` single-file folders (Foxo requests Windows UAC elevation on launch solely so `F6/F8–F10` global hotkeys work reliably inside elevated games).
- On first launch, built-in `data/**/*.json` dictionaries, game packs, and `skills/**/*.md` pack-builder skills are seeded beside `Foxo.exe` without overwriting user modifications; `config.json`, `translate_cache.db`, and `logs/` stay in the installation folder.
- The **About** page supports checking and silently installing updates from GitHub official releases with automatic mirror fallback.

### Android App (Foxo-android-arm64.apk)

- **No-Root In-Place Overlay**: Targets **Android 10+ (`API 29+`, `arm64-v8a`)** with **No Root required**; captures the screen via a system `MediaProjection` foreground service and renders an external click-through overlay (`FLAG_NOT_FOCUSABLE | FLAG_NOT_TOUCHABLE`) so players can tap game controls normally.
- **Floating Square `FO/XO` Icon Gestures**: Drag freely anywhere with automatic idle edge-snap dimming; **Tap** for single-page translate / toggle off, **Long press** to toggle continuous auto translation, and **Double tap** to open the quick menu.
- **Three Performance Tiers & Three Capture Modes**: Auto translation provides **Low / Standard / High** performance tiers (default **High**, matching PC's `150 ms` fullscreen / `100 ms` region / `500 ms` stable cadence) and **Fullscreen / Region / Android 14+ Single App** capture modes.
- **Shared Core Engines, LAN/Local AI & In-App Updater**: Bundles PP-OCRv5 Mobile (`ONNX Runtime`) with `cp932` filtering, the shared 3-tier game pack engine (`azur_promilia` `v1.6.2`, **Online Pack Store** with 3-way smart merge & reset-official, **in-app AI pack creation / completion**, and JSON / CSV / TSV import), partitioned SQLite WAL + L1 LRU cache, 12 OpenAI-compatible AI presets + offline **Local** pack mode + **Local / LAN** AI auto-detection (connects to a LAN PC's Ollama / LM Studio over Wi-Fi or on-device `127.0.0.1`, with strict private-network HTTP protection), and an in-app GitHub/mirror update checker & APK downloader/installer under **Settings -> Floating & General** (`设置 -> 悬浮通用`).

### Recommended In-Game Setup

1. Use the top-bar **Current Game** dropdown to switch or create a game pack, and run your game in **Borderless Windowed** or **Windowed** mode (exclusive fullscreen prevents OS-level topmost overlays).
2. Open **Settings -> Provider**, pick an AI preset (such as **Bailian Qwen-Flash** or **DeepSeek Flash**) and fill in your API Key, use local **Ollama**, or toggle **Local** mode on Home for fully offline translation.
3. On **Home**, choose **Fullscreen**, **App Window** (searchable window picker), or **Region** (with optional **Sentence Mode**).
4. Start translating and control everything in-game via `F6` / `F8` / `F9` / `F10` (`F10` translates copied Chinese chat to natural Japanese for `Ctrl+V`); closing the window minimizes Foxo to the system tray with warm flat desktop toast alerts (exit via the tray menu).

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Global Hotkeys

All shortcuts can be customized in **Settings -> Hotkeys** with automatic combo conflict and system reservation checks:

| Default Key | Action | Behavior |
| :--- | :--- | :--- |
| <kbd>F6</kbd> | **Toggle Auto Translation** | Start or stop continuous background capture and translation (`F9` is disabled while auto mode runs) |
| <kbd>F8</kbd> | **Force Rescan** | Preempt in-flight requests and re-capture / re-translate the current frame immediately |
| <kbd>F9</kbd> | **Single-Page Translate** | Active when auto translation is off: press once to translate the current page, press again to clear |
| <kbd>F10</kbd> | **Clipboard Translate (To Japanese)** | Independent of auto translation: translates copied Chinese chat into natural spoken Japanese (or Korean / English matching the active source language) using the active game pack and writes back to clipboard (`Ctrl+V` to paste), with Polite/Casual tones and 0ms in-session echo-back |

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## AI Providers & Game Packs

### Built-in OpenAI-Compatible AI Presets

Foxo ships with `12` quick presets (with an **Open Official API Page** button right beside the preset selector to jump straight to each provider's official API key page), live `/models` discovery with fuzzy dropdown filtering (preserving custom manual entries), and a top **Online AI / Local Ollama / Local LM Studio** mode switcher in **Settings -> Translation Source** (local modes auto-detect the running service and loaded/installed models with zero URL/API-key typing and automatic localhost proxy bypass, while seamlessly preserving and restoring your cloud profile when switching back), plus deterministic static System Prompt prefixes for server **Prompt Cache** hits and automatic non-thinking speed flags:

| Preset | Default Model | Base URL | Notes |
| :--- | :--- | :--- | :--- |
| **DeepSeek Flash** | `deepseek-flash` | `https://api.deepseek.com/v1` | Default out-of-the-box config, cost-efficient natural game localization |
| **Bailian Qwen-Flash** | `qwen-flash` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | Low-latency Alibaba Bailian endpoint |
| **Bailian Qwen-MT** | `qwen-mt-flash` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | Dedicated machine-translation model |
| **Doubao** | `doubao-1-5-lite-32k` | `https://ark.cn-beijing.volces.com/api/v3` | Auto-disables thinking overhead |
| **Local Ollama** | `qwen2.5:7b` (auto-detected) | `http://127.0.0.1:11434/v1` | One-click auto-detect for local Ollama models, no API key required, automatic localhost proxy bypass |
| **Local LM Studio** | Auto-detected loaded model | `http://127.0.0.1:1234/v1` | One-click auto-detect for LM Studio local server & loaded models, no API key required, automatic localhost proxy bypass |
| **OpenAI** | `gpt-4o-mini` | `https://api.openai.com/v1` | Standard OpenAI endpoint |
| **OpenRouter** | `openai/gpt-4o-mini` | `https://openrouter.ai/api/v1` | Multi-model aggregator |
| **OpenCode Zen** | `big-pickle` | `https://opencode.ai/zen/v1` | Compatible endpoint preset |
| **Google Gemini** | `gemini-2.5-flash` | `https://generativelanguage.googleapis.com/v1beta/openai` | OpenAI-compatible endpoint, non-thinking mode |
| **xAI Grok** | `grok-4-fast` | `https://api.x.ai/v1` | Fast inference preset |
| **OpenDesign Go** | `deepseek-v4.1-flash-eco` | `https://amr-link.open-design.ai/v1` | Injects zero-reasoning speed flag |

> For offline zero-API UI, skill, and equipment translation, switch to **Local Translation** mode on the home tab (game packs + local cache only).

### Three-Tier Game Pack Engine (`foxo/game_pack.py`)

To resolve skill upgrades, gear affixes, truncated scroll-box text, and minor OCR typos instantly without touching the LLM:

1. **Exact Proper-Noun & Static Entry Hit (`0 ms`)**: Checks the active game pack before `data/game_dict.json`, with `NFKC` / fullwidth digit normalization, `+N`/`+N%`/`Lv.N` suffix preservation, `2/4点セット` set-bonus grouping, and unambiguous katakana dakuten fallback.
2. **Numeric Parameter Templates (`{0}`)**: Extracts numbers and percentages into placeholders with order-independent slot mapping so upgraded skills/items match and refill live values.
3. **2-Gram Fuzzy & Truncated Prefix Completion**: Inverted 2-gram index powered by `rapidfuzz` SIMD + a bounded 512-entry fuzzy LRU cache, plus prefix completion for scroll-clipped descriptions.

Includes the built-in **Azur Promilia (JP)** pack (`data/packs/azur_promilia.json`, `v1.6.2`, `528` AI core terms + `1,777` skill/anima/class-banner/gear/dish/kibo/home-talent direct replacements) paired with a `1,758`-entry official BWIKI reference library (`data/references/azur_promilia.json`). Switch active packs instantly from the top-bar **Current Game** dropdown, or manage packs across the unified **Installed / Online Packs / Create Pack** tabs on both PC and Android:

- **Online Game Pack Store (`miaoyu2233/Foxo-Packs`)**: Supports silent startup update checks with badge alerts, automatic fallback across GitHub Raw / jsDelivr / mirrors plus custom pack sources, strict SHA-256 verification, and **3-way smart merging** that applies official additions and fixes while preserving all local user edits, additions, deletions, and disabled entries—plus **Update All** and one-click **Reset Official**.
- **Dual-Track Pack Authoring & Official Pack Personal Fork**: Edit entries interactively in the 3-tab editor, or create and incrementally update custom packs for any genre (RPG / Galgame / SLG / general) via built-in Bailian Qwen / DeepSeek web search or the bundled PC AI coding tool Skill (`skills/foxo-game-pack-builder/SKILL.md`) with validated JSON import. Running **AI Complete** on an official or built-in pack leaves the original official file untouched and creates an independent **Personal** fork, so the official pack remains clean for future online updates.

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

<details>
<summary><b>Design System &amp; Motion Tokens</b></summary>

<br/>

| Token Layer | Values | Source |
| :--- | :--- | :--- |
| **Surfaces** | Light Apricot flat canvas `#FFF8F2` · card/input `#FFF0E2` · elevated/selected `#FFFDF9` · hover `#FFE7D1` · segmented track `#FCE2C9` | `foxo/ui/theme.py` & `FoxoTheme.kt` |
| **Borders & Ink** | Hairlines `#F7DEC8` / `#F0CFAF` · ink `#1D1D1F` / `#57534E` / `#857467` | `foxo/ui/theme.py` & `FoxoTheme.kt` |
| **Brand Accent** | System Orange `#FF9500` / `#C46A00`, soft pill `#FFEAD4`, flat `FO / XO` vector mark | `foxo/ui/theme.py`, `foxo/logo.py` & `FoxoLogo.kt` |
| **Typography** | Royalty-free `Noto Sans SC` (`SIL OFL 1.1`), Medium 500 / Bold 700, `PreferNoHinting` + grayscale AA | `foxo/ui/widgets.py` (`ui_font`) |
| **Motion & Layout** | PC `900x636` top-tab single window + Android Compose screens, 3 motion tiers (`performance`, `balanced`, `comfort`), directional transitions & elastic switches | `foxo/ui/motion.py` & `FoxoMotion.kt` |
| **Overlay Defaults** | Borderless perimeter color blending + WCAG contrast ink, `92%` opacity, `0.80x` base scale, batch painting | `foxo/ui/overlay.py` & `TranslationOverlayView.kt` |

</details>

## Project Structure & Development

<details>
<summary><b>Expand repository layout</b></summary>

```text
Foxo/
├── foxo/
│   ├── __main__.py              # Entry point & tray-resident app lifecycle (python -m foxo)
│   ├── config.py                # Dual-mode paths, Azur Promilia defaults, F6/F8-F10 hotkeys & 11 AI presets
│   ├── capture.py               # Window enumeration, DWM bounds, foreground gate, mss & Win32 flags
│   ├── dxgi_capture.py          # Singleton DXGI capture, unchanged skip & OpenCV SIMD dirty rects
│   ├── wgc_capture.py           # Windows Graphics Capture per-window capture for Developer Demo Mode
│   ├── hotkey.py                # Customizable global hotkeys (F6/F8-F10), conflict check & suspend/resume
│   ├── clipboard_translate.py   # Clipboard ZH->JA spoken translation, reverse glossary & session echo-back
│   ├── ocr_winrt.py             # Persistent WinRT OCR loop & leading icon token trimming
│   ├── ocr_advanced.py          # Multi-scale RapidOCR, DirectML safety & temporal filter
│   ├── ocr_models.py            # DirectML FP16/FP32 detection & PP-OCRv5 mirror downloader
│   ├── color_sampler.py         # Perimeter median bg sampling, inner-corner sample & WCAG ink
│   ├── game_pack.py             # rapidfuzz 3-tier game pack engine, prefix completion & reference loader
│   ├── pack_store.py            # Online pack store, multi-mirror fallback, SHA-256 check & 3-way merge
│   ├── pack_builder.py          # Dual-track custom pack builder, official-pack personal fork & AI updater
│   ├── text_filter.py           # OCR text cleaning, language/noise/echo filters & rapidfuzz similarity
│   ├── ocr_layout.py            # Horizontal box split, row/paragraph merge, alignment & frame anchoring
│   ├── translation.py           # Providers, static+dynamic glossary, TTFT-adaptive AI & Socket cancel
│   ├── translate_cache.py       # Per-game isolated L1 memory LRU + SQLite WAL persistent cache & VACUUM
│   ├── worker.py                # Async pipeline (FP16 6-bucket / box reuse / scheduling / single-shot)
│   ├── state.py                 # Cross-frame state container
│   ├── logger.py                # Local rotating diagnostic logs & sanitized export
│   ├── updater.py               # GitHub release & mirror update checker / installer
│   ├── i18n.py                  # Bilingual UI string dictionary
│   ├── logo.py                  # Flat rounded-square FO/XO vector logo renderer
│   └── ui/
│       ├── theme.py             # Centralized theme engine (unified Light Apricot palette)
│       ├── motion.py            # 60fps easing, dual-axis smooth scrollbars, indicators & transitions
│       ├── widgets.py           # Pure QPainter controls, top-bar GamePackDropdownButton & FoxoToastPopup
│       ├── settings_window.py   # 900x636 single-window workbench, settings (incl. Packs/Developer), picker & tray
│       ├── overlay.py           # Adaptive-blending overlay (DPR sync, batch paint, capture affinity & clipboard toast)
│       ├── game_dict_dialog.py  # 3-tab dictionary, game pack & reference editor
│       ├── region_selector.py   # High-DPI region selection overlay
│       └── welcome_wizard.py    # Onboarding wizard dialog
├── android/                     # Android 10+ (API 29+, arm64-v8a) Kotlin + Compose client project
│   ├── app/build.gradle.kts     # Gradle build config (syncs version from foxo/__init__.py & shared data/models)
│   └── app/src/
│       ├── main/java/com/foxo/android/
│       │   ├── AppContainer.kt  # Process-scoped dependency container (config/cache/packs/translator/updater)
│       │   ├── FoxoViewModel.kt # Configuration-surviving UI state & pack/sync/update coroutine coordinator
│       │   ├── config/          # Persistent settings, 3 performance tiers (Low/Standard/High) & 11 AI presets
│       │   ├── ocr/             # PP-OCRv5 Mobile (ONNX Runtime), cp932 CTC filter & perimeter color sampler
│       │   ├── pack/            # Shared 3-tier pack engine, Online Pack Store (3-way merge) & AI PackBuilder
│       │   ├── cache/           # Per-game isolated SQLite WAL + L1 LRU cache
│       │   ├── translation/     # OpenAI-compatible streaming/non-streaming AI & offline Local pack mode
│       │   ├── pipeline/        # Background capture-OCR-translate pipeline & floating state contract
│       │   ├── capture/         # MediaProjection FGS, Android 14+ Single App capture & frame diffing
│       │   ├── overlay/         # Floating square FO/XO gesture controller, region selector & click-through overlay
│       │   ├── updater/         # GitHub official & mirror release checker + APK downloader/installer
│       │   └── ui/              # Unified Light Apricot FoxoTheme.kt, Compose components & Home/Packs/Settings UI
│       └── test/                # JUnit / Robolectric unit & launch smoke tests
├── data/
│   ├── game_dict.json           # General game UI glossary seed
│   ├── packs/
│   │   └── azur_promilia.json   # Azur Promilia (JP) terms & description pack (v1.6.2)
│   └── references/
│       └── azur_promilia.json   # Azur Promilia BWIKI reference dataset (1,758 entries)
├── skills/
│   └── foxo-game-pack-builder/
│       └── SKILL.md             # Bundled AI coding tool skill for custom game pack authoring
├── installer/
│   ├── build_installer.py       # PyInstaller (--onedir) + WPF LZMS solid installer builder
│   └── src/                     # .NET 4.8 WPF warm-porcelain installer/uninstaller source
├── docs/
│   └── index.html               # GitHub Pages single-page user tutorial site
├── models/                      # Bundled & on-demand PP-OCRv5 Mobile FP16/FP32 ONNX models
├── assets/                      # Runtime icons, fonts & provider emblems
├── tests/                       # pytest unit tests & OCR benchmarks
├── foxo.spec                    # PyInstaller --onedir build spec (models, JSON packs & skills)
├── requirements.txt
├── pyproject.toml
├── run_foxo.bat
├── CHANGELOG.md
├── LICENSE
└── NOTICE
```

</details>

```bash
# Run PC unit test suite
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

- **Upstream**: Grateful to [Tangruwo/shiyi-overlay-trans (ShiYi v3.0)](https://github.com/Tangruwo/shiyi-overlay-trans) for the original architecture foundation and open-source inspiration.
- **License**: Licensed under [GNU AGPL-3.0](LICENSE) (upstream attribution preserved in [NOTICE](NOTICE)).

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>
