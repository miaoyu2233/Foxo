"""设置页简约/专业模式切换单元测试"""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from foxo import config as config_mod
from foxo.config import DEFAULT_CONFIG, config
from foxo.i18n import get_language, set_language, tr
from foxo.ui.settings_window import SettingsPanel, SettingsWindow
from foxo.ui.widgets import AnimatedToggleSwitch, NoWheelSlider


class TestSettingsSimpleAndProMode(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self._orig_settings_mode = config.get('settings_mode', 'simple')
        self._orig_source = config.get('translation_source', 'ai')
        self._orig_ai = dict(config.get('ai') or {})
        self._orig_recording = bool(config.get('allow_screen_recording', False))
        self._orig_log_max_files = int(config.get('log_max_files', 10))
        self._orig_jp_ui_model = config.get('ocr_jp_ui_model', 'default')
        self._orig_use_directml = bool(config.get('use_directml', True))
        self._orig_src_lang = config.get('src_lang', 'ja')
        self._orig_active_pack = config.get('active_game_pack', 'azur_promilia')

    def tearDown(self):
        config['settings_mode'] = self._orig_settings_mode
        config['translation_source'] = self._orig_source
        config['ai'] = self._orig_ai
        config['allow_screen_recording'] = self._orig_recording
        config['log_max_files'] = self._orig_log_max_files
        config['ocr_jp_ui_model'] = self._orig_jp_ui_model
        config['use_directml'] = self._orig_use_directml
        config['src_lang'] = self._orig_src_lang
        config['active_game_pack'] = self._orig_active_pack

    def test_default_settings_mode_and_load_config_validation(self):
        self.assertEqual(DEFAULT_CONFIG['settings_mode'], 'simple')
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({'settings_mode': 'invalid_value'}, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded = config_mod.load_config()
            self.assertEqual(loaded['settings_mode'], 'simple')

            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({'settings_mode': 'pro'}, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded_pro = config_mod.load_config()
            self.assertEqual(loaded_pro['settings_mode'], 'pro')

    def test_mode_toggle_position_and_tab_visibility(self):
        config['settings_mode'] = 'simple'
        config['translation_source'] = 'ai'
        config['ai_mode'] = 'cloud'
        panel = None
        try:
            with patch('foxo.ui.settings_window.save_config') as mock_save:
                panel = SettingsPanel(logo_icon=QIcon())

                mode_idx = panel._nav_layout.indexOf(panel._mode_seg_control)
                reset_idx = panel._nav_layout.indexOf(panel._reset_btn)
                self.assertGreaterEqual(mode_idx, 0)
                self.assertGreater(reset_idx, mode_idx)
                self.assertEqual(panel._mode_seg_control.current_key(), 'simple')

                # 简约模式：翻译源（AI）保留极速并发开关、隐藏底层双开关，保留预设/输入/词库包
                panel._switch_tab('provider')
                self.app.processEvents()
                self.assertEqual(len(panel.api_container.findChildren(AnimatedToggleSwitch)), 1)
                self.assertEqual(len(panel.api_container.findChildren(NoWheelSlider)), 0)
                presets = getattr(panel, '_ai_preset_rows', getattr(panel, '_ai_preset_buttons', {}))
                self.assertGreater(len(presets), 0)
                self.assertIsNotNone(panel._ai_url_edit)

                # 简约模式：界面页仅保留不透明度与字号比例 2 个滑块
                panel._switch_tab('ui')
                self.app.processEvents()
                self.assertEqual(len(panel._content_frame.findChildren(NoWheelSlider)), 2)
                self.assertEqual(len(panel._content_frame.findChildren(AnimatedToggleSwitch)), 3)

                # 简约模式：性能页隐藏全部 22 个微调滑块，仅保留 3 个常用开关（DirectML + 缓存 + 过滤）
                panel._switch_tab('perf')
                self.app.processEvents()
                self.assertEqual(len(panel._content_frame.findChildren(NoWheelSlider)), 0)
                self.assertEqual(len(panel._content_frame.findChildren(AnimatedToggleSwitch)), 3)

                # 切换至专业模式：持久化并立即展开全部选项
                panel.set_settings_mode('pro', animate=False)
                self.app.processEvents()
                self.assertEqual(config['settings_mode'], 'pro')
                self.assertEqual(panel._mode_seg_control.current_key(), 'pro')
                self.assertGreaterEqual(mock_save.call_count, 1)
                self.assertEqual(len(panel._content_frame.findChildren(NoWheelSlider)), 22)

                panel._switch_tab('ui')
                self.app.processEvents()
                self.assertEqual(len(panel._content_frame.findChildren(NoWheelSlider)), 7)

                panel._switch_tab('provider')
                self.app.processEvents()
                self.assertEqual(len(panel.api_container.findChildren(AnimatedToggleSwitch)), 3)
                self.assertEqual(len(panel.api_container.findChildren(NoWheelSlider)), 2)

                # 切回简约模式：立即折叠并持久化
                panel.set_settings_mode('simple', animate=False)
                self.app.processEvents()
                self.assertEqual(config['settings_mode'], 'simple')
                self.assertEqual(panel._mode_seg_control.current_key(), 'simple')
                self.assertEqual(len(panel.api_container.findChildren(AnimatedToggleSwitch)), 1)
        finally:
            if panel is not None:
                panel.close()

    def test_tabs_never_crush_in_both_modes(self):
        config['translation_source'] = 'ai'
        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'):
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.show()
                win.resize(*win._settings_size)
                win.settings_panel.setGeometry(win._panel_rect_for_size(win.width(), win.height()))
                win.settings_panel.show()
                self.app.processEvents()

                for mode in ('simple', 'pro'):
                    win.settings_panel.set_settings_mode(mode, animate=False)
                    tabs = ('provider', 'packs', 'ui', 'perf', 'about', 'developer') if mode == 'pro' else ('provider', 'packs', 'ui', 'perf', 'about')
                    for tab in tabs:
                        win.settings_panel._switch_tab(tab)
                        self.app.processEvents()
                        cf = win.settings_panel._content_frame
                        self.assertGreaterEqual(
                            cf.height(),
                            cf.minimumSizeHint().height(),
                            f'Mode {mode} tab {tab} crushed: {cf.height()} < {cf.minimumSizeHint().height()}',
                        )
                    self.assertNotIn('general', win.settings_panel._nav_buttons)
        finally:
            if win is not None:
                win.close()

    def test_new_i18n_keys_have_english_translations(self):
        orig_lang = get_language()
        keys = [
            '简约',
            '专业',
            '切换设置模式：简约模式仅保留常用设置，专业模式显示全部底层参数',
            '常用引擎设置',
            '默认配置已针对主流游戏优化；仅在出现黑屏或识别异常时调整引擎。',
            '选择常用截屏与 OCR 引擎，更多底层参数请切换至专业模式',
            '调整原位覆盖层外观、字号与全局热键说明',
            '当前为简约模式，已内置《蓝色星原》最优默认参数并隐藏底层微调项；如需精细调节，请在左下角切换至「专业」模式。',
            '简约模式已隐藏圆角、边距与位置容差等微调项，可在左下角切换至「专业」模式调节。',
            '恢复默认',
            'AI 高并发极速模式',
            'AI 最大并发数',
            '极速模式每批条数',
            '显卡加速 OCR (DirectML)',
            '日文 PP-OCRv4 轻量模型',
            '下载日文模型 (9.3MB)',
            '开发者',
            '录屏演示模式、调试信息与恢复出厂配置',
            '录屏与演示',
            '允许录屏（演示模式）',
            '关闭覆盖层防截屏保护以便 OBS 等录屏软件采集，同时自动改用 Windows 窗口级独立抓取避免自捕获闪烁（建议游戏窗口化或无边框全屏）',
            '开启允许录屏（演示模式）',
            '提示：当前环境未检测到 windows-capture 组件，开启后将无法使用 WGC 窗口级独立抓取，自动翻译可能出现自捕获闪烁。',
            '允许录屏（演示模式）: 已开启',
            '允许录屏（演示模式）: 未开启',
            '录屏演示模式、日志导出、调试信息与恢复出厂配置',
            '运行日志',
            '日志文件数量上限',
            '{v} 个',
            '超过上限时自动删除最早的日志文件（单文件上限 2 MB），避免长期运行占用过多空间',
            '当前日志：{count} 个文件 / {size}',
            '当前日志：不可用',
            '导出日志',
            '打开目录',
            '清空日志',
            '导出运行日志',
            '日志导出成功',
            '日志导出失败',
            '打开日志目录失败',
            '确认清空日志？',
            '将删除所有历史运行日志文件，仅保留当前会话的空白日志。是否继续？',
            '配置 AI 兼容接口与快捷预设',
            '正在请求翻译接口...',
            '编辑词库',
            'RapidOCR 日文识别',
            '默认推荐（V6 FP16 / CPU v5）',
            'PP-OCRv5 mobile（轻量极速）',
            'V6 medium FP32（按需下载）',
            'V5 server FP32（按需下载）',
            '内置日服 UI 微调 V6 medium FP16（36.6 MB，仅显卡）：实测 60 行日文游戏 UI 规范整行率 93.3%（较 v5 mobile +15.0 百分点），DirectML 实测整帧约慢 9.7%～11.9%、显存仅增 59 MB；首次编译约 46 秒，二次启动约 1.9 秒。纯 CPU 或异常时自动回退内置 v5 mobile。',
            '内置 PP-OCRv5 mobile（DirectML FP16 8.0 MB / CPU FP32 15.9 MB）：速度最快、显存与冷启动最低（DirectML 实测显存 562 MB，首次预热 0.5 秒；60 行日文游戏 UI 78.3%）。适合低显存显卡或纯 CPU 环境。',
            '按需下载 V6 medium FP32（约 67.4 MB ZIP，SHA-256 校验）：实测精度与 V6 FP16 完全一致（93.3%），DirectML 实测整帧慢 12.9%～14.0%、显存增 168 MB；纯 CPU 实测慢 10.8 倍，不建议纯 CPU 使用。',
            '按需下载 V5 server FP32（约 76.2 MB ZIP，SHA-256 校验）：实测 60 行日文游戏 UI 91.7%（+13.3 百分点），DirectML 实测整帧慢 27.1%～27.3%、显存增 414 MB；纯 CPU 实测慢 22.2 倍，仅建议高显存独显对比使用。',
            'PP-OCRv6 medium FP16（默认）已就绪',
            'DirectML 已自动回退 PP-OCRv5 mobile',
            'CPU 模式',
            '自动回退内置 PP-OCRv5 mobile',
            '预热编译中...',
            '编译中...',
            '编译中 {pct}%',
            '正在加载显卡识别模型...',
            '显卡模型编译中 ({cur}/{tot} · {pct}%)',
            '首次约需半分钟，之后约 1–2 秒',
            '首次显卡编译优化中...',
            '首次显卡编译优化中 ({cur}/{tot})...',
            '首次显卡编译优化中（加载模型，首次约 30-50 秒，二次启动约 1-2 秒）...',
            '首次显卡编译优化中 ({cur}/{tot})，首次约 30-50 秒，二次启动约 1-2 秒...',
            '识别语言',
            '选择识别语言',
            '日语',
            '韩语',
            '英语',
            '简体中文',
            '默认 · 日语 -> 简体中文',
            '韩语游戏实时原地翻译',
            '英语游戏实时原地翻译',
            '源语言',
            '决定词库原文语言与提示词模板',
            '日语 -> 简体中文',
            '韩语 -> 简体中文',
            '英语 -> 简体中文',
            '当前识别语言为韩语，自动使用内置韩语 PP-OCRv5 轻量模型；上方日文模型选项仅在日语模式下生效。',
            '使用独显/核显加速 RapidOCR 模型识别，兼顾高精度与低延迟',
            'Windows 原生 WinRT OCR（韩语 ko-KR）',
            'Windows 原生 WinRT OCR（英语 en-US）',
            '使用系统 WinRT',
            '韩语 PP-OCRv5 已就绪',
            '韩语模型已就绪',
            '韩语 PP-OCRv5 模型未找到（将自动回退 WinRT）',
            '韩语模型缺失',
            '英语 PP-OCRv5 已就绪',
            '英语模型已就绪',
            'PP-OCRv5 模型未找到（将自动回退 WinRT）',
            '剪贴板翻译（中 -> 韩）',
            '剪贴板翻译（中 -> 英）',
            '将剪贴板中的中文口语翻译为韩语并写回，支持当前韩语词库；按 Ctrl+V 直接粘贴',
            '将剪贴板中的中文口语翻译为英语并写回，支持当前英语词库；按 Ctrl+V 直接粘贴',
            '自动跟随当前识别语言（中译日 / 中译韩 / 中译英）：礼貌适合野队与陌生玩家（日语敬体 / 韩语 존댓말 / 礼貌英语），口语适合熟人与公会聊天（日语简体 / 韩语 반말 / 轻松口语英语）；不写入屏幕缓存，发出的外语在本次运行内自动直替回原中文；使用百炼 qwen-mt 时自动借用 qwen-flash。',
            '当前剪贴板内容已是韩文，已跳过',
            '当前剪贴板内容已是英文，已跳过',
            '模型已校验就绪',
            '{name} 日服 UI 模型：已就绪（SHA-256 已校验）',
            '{name} 已校验（仅日语且开启日文增强时生效）',
            '{name} 日服 UI 模型：未下载（当前回退默认模型）',
            '下载 {name} (~{mb:.0f}MB)',
            '正在下载 {name} 日服 UI 模型（完成后校验 SHA-256）...',
            '正在下载 {name} 模型... {pct}%',
            '正在下载 {name} 模型... {mb:.1f}MB',
            '模型下载失败：{err}',
            '在线 AI',
            '本地 Ollama',
            '本地 LM Studio',
            '跳转到官方 API 页面',
            '官网',
            '自动检测本机 Ollama 服务与已下载模型，无需填写地址或 API Key，本地推理自动绕过系统代理。',
            '自动检测本机 LM Studio 服务与已加载模型，无需填写地址或 API Key，本地推理自动绕过系统代理。',
            '本地 {name} 自动检测',
            '正在自动检测本地 {name}...',
            '重新检测',
            '检测中...',
            '当前模型',
            '检测模型中...',
            '暂未检测到可用模型',
            '{model}（已加载）',
            '接口地址：{url} · 无需 API Key',
            '已检测到本地 {name}（{n} 个模型），已自动选用 {model}',
            '已检测到本地 {name}（{n} 个模型），当前使用 {model}',
            '已检测到 {name} 服务，但未找到可用模型',
            '未检测到本地 {name} 服务，请先启动后点击重新检测',
            '已检测到 Ollama 服务，但尚未下载任何模型（请先执行 ollama pull）',
            '未检测到本地 Ollama 服务（默认端口 11434），请先启动 Ollama',
            '已检测到 LM Studio 服务，但尚未加载模型（请在 LM Studio 中加载模型并开启本地服务器）',
            '未检测到本地 LM Studio 服务（默认端口 1234），请先启动 LM Studio 并开启本地服务器',
            '支持阿里云百炼 / DeepSeek / 豆包 / OpenAI / OpenRouter / OpenCode / Gemini / Grok，结合词库精准翻译游戏文本。',
        ]
        try:
            with patch('foxo.config.save_config'):
                set_language('en')
                for k in keys:
                    self.assertNotEqual(tr(k), k, f'Missing English translation for: {k}')
        finally:
            with patch('foxo.config.save_config'):
                set_language(orig_lang)

    def test_developer_tab_visibility_and_recording_mode_confirm(self):
        self.assertFalse(DEFAULT_CONFIG['allow_screen_recording'])
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({'allow_screen_recording': True}, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded = config_mod.load_config()
            self.assertTrue(loaded['allow_screen_recording'])

        config['settings_mode'] = 'simple'
        config['allow_screen_recording'] = False
        panel = None
        try:
            with patch('foxo.ui.settings_window.save_config'):
                panel = SettingsPanel(logo_icon=QIcon())
                self.assertIn('developer', panel._nav_buttons)
                self.assertTrue(panel._nav_buttons['developer'].isHidden())

                # 开启专业模式：显示开发者导航页
                panel.set_settings_mode('pro', animate=False)
                self.app.processEvents()
                self.assertFalse(panel._nav_buttons['developer'].isHidden())

                panel._switch_tab('developer')
                self.app.processEvents()
                sw = panel._recording_mode_switch
                self.assertIsNotNone(sw)
                self.assertFalse(sw.isChecked())

                emitted = []
                panel.recording_mode_changed.connect(lambda v: emitted.append(bool(v)))

                # 开启时弹窗提醒：点「否」回滚开关且不改配置
                with patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.No) as mock_box:
                    sw.setChecked(True)
                    self.app.processEvents()
                mock_box.assert_called_once()
                self.assertFalse(sw.isChecked())
                self.assertFalse(config['allow_screen_recording'])
                self.assertEqual(emitted, [])

                # 点「是」确认开启：保存配置并发射信号
                with patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.Yes) as mock_box:
                    sw.setChecked(True)
                    self.app.processEvents()
                mock_box.assert_called_once()
                self.assertTrue(sw.isChecked())
                self.assertTrue(config['allow_screen_recording'])
                self.assertEqual(emitted, [True])

                # 关闭时无需弹窗，直接保存并发射信号
                with patch('foxo.ui.settings_window._show_message_box') as mock_box:
                    sw.setChecked(False)
                    self.app.processEvents()
                mock_box.assert_not_called()
                self.assertFalse(config['allow_screen_recording'])
                self.assertEqual(emitted, [True, False])

                # 切回简约模式：隐藏开发者页并从 developer 回退至 provider
                panel.set_settings_mode('simple', animate=False)
                self.app.processEvents()
                self.assertTrue(panel._nav_buttons['developer'].isHidden())
                self.assertEqual(panel._current_tab, 'provider')
        finally:
            if panel is not None:
                panel.close()

    def test_recording_mode_overlay_affinity_and_wgc_gate(self):
        import numpy as np
        from foxo import wgc_capture as wc
        from foxo.ui.overlay import TranslationOverlay

        # 1) WGC 基础转换与区域裁剪 + 假句柄安全回退
        self.assertEqual(wc.capture_window_wgc_ex(12345, (0, 0, 100, 100)), ('fallback', None))
        bgra = np.zeros((120, 220, 4), dtype=np.uint8)
        bgra[:, :, 0] = 255
        bgra[10:110, 10:210, 0] = 0
        bgra[10:110, 10:210, 2] = 255
        rgb = wc._bgra_to_rgb(bgra)
        self.assertEqual(rgb[0, 0].tolist(), [0, 0, 255])
        with patch.object(wc, '_get_raw_rects', return_value=[(100, 100, 200, 100), (90, 90, 220, 120)]):
            cropped = wc._align_frame_to_rect(rgb, 999, (100, 100, 200, 100))
        self.assertEqual(cropped.shape, (100, 200, 3))
        self.assertEqual(cropped[0, 0].tolist(), [255, 0, 0])

        full_rgb = np.zeros((300, 400, 3), dtype=np.uint8)
        full_rgb[50:150, 60:160] = [12, 34, 56]
        with patch.object(wc, '_get_foreground_external_root', return_value=777), \
             patch.object(wc, 'get_window_rect', return_value=(100, 200, 400, 300)), \
             patch.object(wc, 'capture_window_wgc_ex', return_value=('ok', full_rgb)):
            st, reg = wc.capture_region_wgc_ex(160, 250, 100, 100)
        self.assertEqual(st, 'ok')
        self.assertEqual(reg.shape, (100, 100, 3))
        self.assertEqual(reg[0, 0].tolist(), [12, 34, 56])

        # 2) 覆盖层防截屏属性随 allow_screen_recording 切换
        overlay = TranslationOverlay()
        try:
            overlay.winId()  # 触发本地窗口句柄创建
            config['allow_screen_recording'] = False
            with patch('foxo.ui.overlay.set_exclude_from_capture') as mock_exc:
                overlay.sync_capture_affinity()
            mock_exc.assert_called_once_with(overlay, True)

            config['allow_screen_recording'] = True
            with patch('foxo.ui.overlay.set_exclude_from_capture') as mock_exc:
                overlay.sync_capture_affinity()
            mock_exc.assert_called_once_with(overlay, False)
        finally:
            overlay.close()

        # 3) _capture_precheck_frame 仅在 use_wgc=True 时优先调用 WGC
        fake_wgc_frame = np.full((100, 120, 3), 77, dtype=np.uint8)
        fake_mss_frame = np.full((100, 120, 3), 33, dtype=np.uint8)
        with patch('foxo.ui.settings_window._capture_window_wgc_ex', return_value=('ok', fake_wgc_frame)) as mock_wgc, \
             patch('foxo.ui.settings_window.capture_region', return_value=fake_mss_frame):
            st_off, im_off, _ = SettingsWindow._capture_precheck_frame(
                'window', (0, 0, 120, 100), False, True, target_hwnd=12345, use_wgc=False
            )
            mock_wgc.assert_not_called()
            self.assertEqual(st_off, 'ok')
            self.assertIs(im_off, fake_mss_frame)

            st_on, im_on, _ = SettingsWindow._capture_precheck_frame(
                'window', (0, 0, 120, 100), False, True, target_hwnd=12345, use_wgc=True
            )
            mock_wgc.assert_called_once()
            self.assertEqual(st_on, 'ok')
            self.assertIs(im_on, fake_wgc_frame)

    def test_developer_tab_log_limit_export_and_clear(self):
        import zipfile
        self.assertEqual(DEFAULT_CONFIG['log_max_files'], 10)
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            for raw, expected in ((1, 3), (99, 30), ('bad', 10), (15, 15)):
                with open(cfg_path, 'w', encoding='utf-8') as f:
                    json.dump({'log_max_files': raw}, f)
                with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                    loaded = config_mod.load_config()
                self.assertEqual(loaded['log_max_files'], expected)

            logs_dir = os.path.join(tmpdir, 'logs')
            os.makedirs(logs_dir, exist_ok=True)
            for idx in range(5):
                p = os.path.join(logs_dir, f'foxo_20261208_16000{idx}_999.log')
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(f'entry-{idx}\n')
                os.utime(p, (1700000000 + idx * 10, 1700000000 + idx * 10))

            config['settings_mode'] = 'pro'
            config['log_max_files'] = 10
            panel = None
            try:
                from foxo import logger as logger_mod
                with patch('foxo.ui.settings_window.save_config'), \
                     patch.object(logger_mod, 'LOGS_DIR', logs_dir), \
                     patch('foxo.ui.settings_window.LOGS_DIR', logs_dir):
                    panel = SettingsPanel(logo_icon=QIcon())
                    panel._switch_tab('developer')
                    self.app.processEvents()

                    self.assertIsNotNone(panel._dev_log_limit_slider)
                    self.assertIsNotNone(panel._dev_export_log_btn)
                    self.assertIsNotNone(panel._dev_clear_log_btn)
                    self.assertIn('5', panel._dev_log_stats_label.text())

                    # 调低日志文件数量上限至 3：自动删除最早的 2 份日志并刷新统计
                    panel._dev_log_limit_slider.setValue(3)
                    self.app.processEvents()
                    self.assertEqual(config['log_max_files'], 3)
                    self.assertEqual(len(logger_mod.list_log_files(logs_dir)), 3)
                    self.assertIn('3', panel._dev_log_stats_label.text())

                    # 导出日志生成有效 zip
                    export_zip = os.path.join(tmpdir, 'foxo_export.zip')
                    with patch('foxo.ui.settings_window.QFileDialog.getSaveFileName', return_value=(export_zip, 'ZIP Archive (*.zip)')), \
                         patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.No) as mock_box:
                        panel._on_export_logs()
                    mock_box.assert_called_once()
                    self.assertTrue(os.path.isfile(export_zip))
                    with zipfile.ZipFile(export_zip, 'r') as zf:
                        names = zf.namelist()
                        self.assertIn('diagnostics.json', names)
                        self.assertEqual(len([n for n in names if n.startswith('logs/')]), 3)

                    # 清空日志
                    with patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.Yes):
                        panel._on_clear_logs()
                    self.assertEqual(len(logger_mod.list_log_files(logs_dir)), 0)
                    self.assertIn('0', panel._dev_log_stats_label.text())
            finally:
                if panel is not None:
                    panel.close()

    def test_provider_tab_removes_free_provider_switcher(self):
        from PySide6.QtWidgets import QLabel
        config['settings_mode'] = 'simple'
        config['translation_source'] = 'mymemory'
        panel = None
        try:
            with patch('foxo.ui.settings_window.save_config'):
                panel = SettingsPanel(logo_icon=QIcon())
                panel._switch_tab('provider')
                self.app.processEvents()
                self.assertEqual(panel.current_provider, 'ai')
                self.assertEqual(config['translation_source'], 'ai')
                self.assertIsNone(getattr(panel, '_seg_control', None))
                all_texts = [lbl.text() for lbl in panel._content_frame.findChildren(QLabel)]
                for txt in all_texts:
                    self.assertNotIn('免配置免费体验', txt)
                    self.assertNotIn('MyMemory', txt)
                    self.assertNotIn('50,000', txt)
        finally:
            if panel is not None:
                panel.close()

    def test_packs_tab_cards_never_overflow_embedded_viewport(self):
        """设置「词库包」页各子页在中英文与有远程更新/重置按钮时均不得超出嵌入式视口宽度"""
        from PySide6.QtCore import Qt
        from foxo import i18n
        from foxo.pack_store import PackCatalogResult, RemotePackItem, RemotePackReference

        orig_lang = i18n.get_language()
        config['settings_mode'] = 'pro'
        fake_remote = RemotePackItem(
            pack_id='azur_promilia',
            name='蓝色星原：旅谣 (Azur Promilia JP)',
            version='1.9.0',
            src_lang='ja',
            dest_lang='zh-CN',
            path='packs/azur_promilia.json',
            sha256='0' * 64,
            terms_count=528,
            entries_count=1777,
            description='官方日服词库包，涵盖角色、奇波、技能、装备、料理及UI。',
            updated_at='2026-12-18',
            size_bytes=256000,
            reference=RemotePackReference(
                path='references/azur_promilia.json',
                sha256='1' * 64,
                size_bytes=102400,
            ),
        )
        try:
            for lang in ('zh-CN', 'en'):
                i18n.set_language(lang)
                panel = SettingsPanel(embedded=True, logo_icon=QIcon())
                try:
                    panel.setAttribute(Qt.WA_DontShowOnScreen, True)
                    panel.resize(852, 499)
                    panel.show()
                    panel._pack_catalog = PackCatalogResult(
                        status='ok',
                        repo_source='miaoyu2233/Foxo-Packs',
                        packs=[fake_remote],
                    )
                    panel._pack_updates = {'azur_promilia': fake_remote}
                    panel._switch_tab('packs')
                    self.app.processEvents()
                    for sub in ('installed', 'online', 'create'):
                        panel._on_packs_sub_tab_changed(sub)
                        self.app.processEvents()
                        vp_w = panel._scroll.viewport().width()
                        cf_w = panel._content_frame.width()
                        cf_min = panel._content_frame.minimumSizeHint().width()
                        self.assertLessEqual(
                            cf_min, vp_w,
                            f'Packs sub-tab {sub!r} ({lang}) min width {cf_min} > viewport {vp_w}',
                        )
                        self.assertLessEqual(
                            cf_w, vp_w,
                            f'Packs sub-tab {sub!r} ({lang}) width {cf_w} > viewport {vp_w}',
                        )
                finally:
                    panel.close()
        finally:
            i18n.set_language(orig_lang)

    def test_jp_ui_model_selector_and_async_download_ui(self):
        """性能页日服 UI 识别模型选择器应标注默认推荐、展示准确率/速度对比，并支持后台线程一键下载"""
        import threading
        from PySide6.QtWidgets import QLabel

        orig_lang = get_language()
        config['settings_mode'] = 'simple'
        config['src_lang'] = 'ja'
        config['ocr_jp_ui_model'] = 'default'
        panel = None
        try:
            with patch('foxo.ui.settings_window.save_config'), \
                 patch('foxo.ui.settings_window.reset_ocr_engine'), \
                 patch('foxo.ui.settings_window.reset_dedup_state'):
                set_language('zh-CN')
                config['use_directml'] = True
                panel = SettingsPanel(logo_icon=QIcon())
                panel.setAttribute(Qt.WA_DontShowOnScreen, True)
                panel.resize(852, 560)
                panel.show()
                panel._switch_tab('perf')
                self.app.processEvents()

                combo = panel._jp_ui_model_combo
                desc_lbl = panel._jp_ui_model_desc_label
                pbar = panel._ocr_warmup_progress_bar
                self.assertIsNotNone(combo)
                self.assertIsNotNone(desc_lbl)
                self.assertIsNotNone(pbar)
                self.assertTrue(pbar.isHidden())
                self.assertEqual(combo.count(), 4)
                if self.app.platformName() != 'offscreen':
                    self.assertLessEqual(combo.sizeHint().width(), combo.width())
                self.assertEqual(combo.itemData(0), 'default')
                self.assertIn('推荐', combo.itemText(0))
                self.assertEqual(combo.itemData(1), 'v5_mobile')
                self.assertEqual(combo.itemData(2), 'ja_ui')
                self.assertEqual(combo.itemData(3), 'ja_server')
                # 禁止为下拉项设置原生 Qt.ToolTipRole，避免悬停时弹出系统黑底 QToolTip
                for i in range(combo.count()):
                    self.assertIsNone(combo.itemData(i, Qt.ToolTipRole))

                # 说明文字应位于下拉选框正下方同一右列容器，且仅展示当前选中模型
                self.assertIs(desc_lbl.parentWidget(), combo.parentWidget())
                self.assertGreaterEqual(desc_lbl.geometry().top(), combo.geometry().bottom())
                self.assertLessEqual(abs(desc_lbl.geometry().left() - combo.geometry().left()), 2)
                self.assertIn('93.3%', desc_lbl.text())
                self.assertIn('59 MB', desc_lbl.text())
                self.assertNotIn('414 MB', desc_lbl.text())
                self.assertNotIn('562 MB', desc_lbl.text())

                # 纯 CPU 模式下选择 default 时明确提示自动回退内置 PP-OCRv5 mobile
                config['use_directml'] = False
                with patch('foxo.ui.settings_window.is_japan_rec_model_ready', return_value=True):
                    panel._refresh_ocr_gpu_model_bar()
                    self.app.processEvents()
                    self.assertIn('CPU', panel._ocr_model_status_label.text())
                    self.assertIn('PP-OCRv5 mobile', panel._ocr_model_status_label.text())

                # DirectML 就绪且 V6 FP16 就绪时显示默认 V6 FP16 已就绪
                config['use_directml'] = True
                with patch('foxo.ui.settings_window._DIRECTML_AVAILABLE', True), \
                     patch('foxo.ui.settings_window.is_v6_fp16_runtime_fallback_active', return_value=False), \
                     patch('foxo.ui.settings_window.is_v6_fp16_model_ready', return_value=True):
                    panel._refresh_ocr_gpu_model_bar()
                    self.app.processEvents()
                    self.assertIn('PP-OCRv6 medium FP16', panel._ocr_model_status_label.text())

                # 显卡编译预热进度条在编译期间显示并更新，完成后自动隐藏
                panel.set_ocr_warmup_progress(3, 7, 'bucket_640')
                self.app.processEvents()
                self.assertFalse(pbar.isHidden())
                self.assertAlmostEqual(pbar.progress_ratio(), 3.0 / 7.0, places=3)
                self.assertIn('3/6', panel._ocr_model_status_label.text())
                self.assertFalse(panel._ocr_model_btn.isEnabled())
                panel.set_ocr_warmup_progress(7, 7, 'done')
                self.app.processEvents()
                self.assertTrue(pbar.isHidden())

                # 切换至 v5_mobile：说明文字动态切换为 PP-OCRv5 mobile
                combo.setCurrentIndex(1)
                self.app.processEvents()
                self.assertEqual(config['ocr_jp_ui_model'], 'v5_mobile')
                self.assertIn('562 MB', desc_lbl.text())
                self.assertNotIn('59 MB', desc_lbl.text())

                # 切换至 ja_ui：说明文字动态切换为 V6 medium FP32，且未下载时展示一键下载按钮
                with patch('foxo.ui.settings_window.is_jp_ui_model_downloaded', return_value=False):
                    combo.setCurrentIndex(2)
                    self.app.processEvents()
                    self.assertEqual(config['ocr_jp_ui_model'], 'ja_ui')
                    self.assertTrue(panel._ocr_model_btn.isEnabled())
                    self.assertIn('PP-OCRv6', panel._ocr_model_btn.text())
                    self.assertIn('168 MB', desc_lbl.text())
                    self.assertNotIn('414 MB', desc_lbl.text())

                    # 切换至 ja_server：说明文字动态切换为 V5 server FP32
                    combo.setCurrentIndex(3)
                    self.app.processEvents()
                    self.assertEqual(config['ocr_jp_ui_model'], 'ja_server')
                    self.assertIn('414 MB', desc_lbl.text())
                    self.assertNotIn('168 MB', desc_lbl.text())

                    # 切回 ja_ui 继续验证后台下载流程
                    combo.setCurrentIndex(2)
                    self.app.processEvents()

                # 点击下载在后台线程调用 download_jp_ui_model，绝不阻塞主线程
                main_tid = threading.get_ident()
                call_info = {}

                def _fake_download(model_key, progress_cb=None, cancel_event=None):
                    call_info['model_key'] = model_key
                    call_info['thread_id'] = threading.get_ident()
                    if progress_cb:
                        progress_cb(33_700_000, 67_400_000)
                    return 'models/ocr/PP-OCRv6_medium_rec_ja_ui.onnx'

                with patch('foxo.ui.settings_window.download_jp_ui_model', side_effect=_fake_download), \
                     patch('foxo.ui.settings_window.is_jp_ui_model_downloaded', return_value=True), \
                     patch('foxo.ui.settings_window.get_jp_ui_model_path', return_value='models/ocr/PP-OCRv6_medium_rec_ja_ui.onnx'):
                    panel._on_download_jp_model_clicked()
                    worker = panel._ocr_model_download_thread
                    self.assertIsNotNone(worker)
                    self.assertTrue(worker.wait(5000))
                    self.app.processEvents()

                self.assertEqual(call_info.get('model_key'), 'ja_ui')
                self.assertNotEqual(call_info.get('thread_id'), main_tid)
                self.assertFalse(panel._ocr_model_btn.isEnabled())
                self.assertEqual(panel._ocr_model_btn.text(), tr('模型已校验就绪'))
                self.assertIn('SHA-256', panel._ocr_model_status_label.text())

                # 回归测试：finished_ok 在 worker.isRunning() 仍为 True 时先抵达，UI 仍须立刻转为已就绪而非卡在下载中
                from PySide6.QtCore import QThread, Signal

                hold_exit = threading.Event()
                emitted_ok = threading.Event()

                class _SlowExitDownloadThread(QThread):
                    progress = Signal(int, int)
                    finished_ok = Signal(str)
                    failed = Signal(str)

                    def __init__(self, model_key='default', parent=None):
                        super().__init__(parent)
                        self.model_key = model_key

                    def cancel(self):
                        hold_exit.set()

                    def run(self):
                        self.finished_ok.emit('models/ocr/PP-OCRv5_server_rec_ja_ui.onnx')
                        emitted_ok.set()
                        hold_exit.wait(3.0)

                config['ocr_jp_ui_model'] = 'ja_server'
                with patch('foxo.ui.settings_window._OcrModelDownloadThread', _SlowExitDownloadThread), \
                     patch('foxo.ui.settings_window.is_jp_ui_model_downloaded', return_value=True), \
                     patch('foxo.ui.settings_window.get_jp_ui_model_path', return_value='models/ocr/PP-OCRv5_server_rec_ja_ui.onnx'):
                    panel._on_download_jp_model_clicked()
                    slow_worker = panel._ocr_model_download_thread
                    self.assertIsNotNone(slow_worker)
                    self.assertTrue(emitted_ok.wait(3.0))
                    # 线程仍在运行期间处理事件循环，验证 _on_ok 已立即刷新为就绪态
                    for _ in range(10):
                        self.app.processEvents()
                        if panel._ocr_model_btn.text() == tr('模型已校验就绪'):
                            break
                    self.assertTrue(slow_worker.isRunning())
                    self.assertEqual(panel._ocr_model_btn.text(), tr('模型已校验就绪'))
                    self.assertIn('SHA-256', panel._ocr_model_status_label.text())
                    hold_exit.set()
                    self.assertTrue(slow_worker.wait(5000))
                    self.app.processEvents()
                    self.assertEqual(panel._ocr_model_btn.text(), tr('模型已校验就绪'))
                    self.assertNotIn(slow_worker, panel._retiring_threads)
        finally:
            with patch('foxo.config.save_config'):
                set_language(orig_lang)
            if panel is not None:
                panel.close()

    def test_precheck_and_dispatch_wire_pr3_reliability_helpers(self):
        """预检与轮询派发应接入锚定文本像素变化检测、覆盖层修复与退避重试钩子"""
        import numpy as np

        orig_confirm = config.get('frame_confirm_frames', 2)
        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'):
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.mode = 'fullscreen'
                win.running = True
                win._pending_change_frames = 0
                fake_img = np.zeros((40, 40, 3), dtype=np.uint8)
                fake_hash = np.zeros((64, 64), dtype=np.uint8)
                win._last_frame_hash = fake_hash.copy()

                # 全屏帧差未超阈值但锚定文本框像素变化时，不应跳过派发
                with patch('foxo.ui.settings_window.anchored_text_pixels_changed', return_value=True) as mock_changed, \
                     patch.object(win, 'dispatch_worker') as mock_dispatch:
                    config['frame_confirm_frames'] = 1
                    win._apply_precheck_result('ok', fake_img, fake_hash.copy(), None)
                mock_changed.assert_called_once()
                mock_dispatch.assert_called_once()

                # reconcile_overlay_labels 返回 True 时应重置帧哈希以触发重译
                win._last_frame_hash = fake_hash.copy()
                win._pending_change_frames = 2
                with patch('foxo.ui.settings_window.reconcile_overlay_labels', return_value=True) as mock_rec, \
                     patch('foxo.ui.settings_window.translation_retry_due', return_value=False), \
                     patch.object(win, '_capture_precheck_frame', return_value=('error', None, None)):
                    win.check_and_dispatch(async_capture=False)
                mock_rec.assert_called_once_with(win.overlay)
                self.assertIsNone(win._last_frame_hash)
                self.assertEqual(win._pending_change_frames, 0)

                # translation_retry_due 返回 True 时同样应重置帧哈希以触发重试
                win._last_frame_hash = fake_hash.copy()
                win._pending_change_frames = 1
                with patch('foxo.ui.settings_window.reconcile_overlay_labels', return_value=False), \
                     patch('foxo.ui.settings_window.translation_retry_due', return_value=True) as mock_retry, \
                     patch.object(win, '_capture_precheck_frame', return_value=('error', None, None)):
                    win.check_and_dispatch(async_capture=False)
                mock_retry.assert_called_once()
                self.assertIsNone(win._last_frame_hash)
                self.assertEqual(win._pending_change_frames, 0)

                # 编译期间顶部进度条可见、开始/单页翻译按钮置灰禁用且热键入口被拦截，完成后恢复可用
                win.running = False
                win._manual_page_active = False
                win._on_ocr_warmup_progress(0, 7, 'load')
                self.app.processEvents()
                self.assertTrue(win._ocr_compiling)
                self.assertFalse(win._ocr_compile_banner.isHidden())
                self.assertTrue(win._ocr_compile_banner.is_compiling())
                self.assertEqual(win._ocr_compile_banner.percent_text(), '0%')
                self.assertFalse(win.btn_toggle.isEnabled())
                self.assertFalse(win.btn_manual_once.isEnabled())

                with patch.object(win, 'start_translation') as mock_start, \
                     patch.object(win, 'dispatch_worker') as mock_manual_dispatch:
                    win.toggle_translation()
                    win.trigger_manual_page_translation()
                mock_start.assert_not_called()
                mock_manual_dispatch.assert_not_called()

                win._on_ocr_warmup_progress(3, 7, 'bucket_640')
                self.app.processEvents()
                self.assertIn('43%', win.status_label.text())
                self.assertIn('3/6', win._ocr_compile_banner.title_text())
                self.assertEqual(win._ocr_compile_banner.percent_text(), '43%')
                self.assertFalse(win.btn_toggle.isEnabled())
                self.assertFalse(win.btn_manual_once.isEnabled())

                # 禁用态主按钮应绘制中性柔和灰，而非高亮暖橙 #FF9500
                win.btn_toggle.resize(220, 46)
                btn_img = win.btn_toggle.grab().toImage()
                sample = btn_img.pixelColor(btn_img.width() // 2, 8)
                self.assertLess(abs(sample.red() - sample.blue()), 25)
                self.assertLess(sample.red() - sample.green(), 15)

                win._on_ocr_warmup_progress(7, 7, 'done')
                self.app.processEvents()
                self.assertFalse(win._ocr_compiling)
                self.assertTrue(win._ocr_compile_banner.isHidden())
                self.assertTrue(win.btn_toggle.isEnabled())
                self.assertTrue(win.btn_manual_once.isEnabled())
                self.assertEqual(win.status_label.text(), tr('已停止'))

                win.running = True
                win.status_label.setText('翻译中')
                win._on_ocr_warmup_progress(3, 7, 'bucket_640')
                self.assertEqual(win.status_label.text(), '翻译中')
                win._on_ocr_warmup_progress(7, 7, 'done')
        finally:
            config['frame_confirm_frames'] = orig_confirm
            if win is not None:
                win.overlay.close()
                win.close()
                self.app.processEvents()

    def test_korean_src_lang_switcher_independence_and_ui_sync(self):
        """主页日语/韩语切换应严格独立于游戏词库与缓存，并同步性能页状态、F10 剪贴板标签与制作词库源语言"""
        orig_lang = get_language()
        orig_warmup = config.get('ocr_warmup', True)
        config['src_lang'] = 'ja'
        config['active_game_pack'] = 'azur_promilia'
        config['ocr_engine'] = 'auto'
        config['use_directml'] = True
        config['ocr_warmup'] = True
        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.SettingsWindow._preload_ocr') as mock_preload, \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'), \
                 patch('foxo.ui.settings_window.reset_ocr_engine') as mock_reset_ocr, \
                 patch('foxo.ui.settings_window.reset_dedup_state') as mock_reset_dedup, \
                 patch('foxo.translate_cache.clear') as mock_cache_clear:
                set_language('zh-CN')
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.show()
                self.app.processEvents()

                from foxo.ui.widgets import is_window_drag_target

                self.assertEqual(win.src_lang_seg.current_key(), 'ja')
                self.assertEqual(win._src_lang_pill.current_lang(), 'ja')
                self.assertEqual(win._src_lang_pill.src_label(), tr('日语'))
                self.assertEqual(win._src_lang_pill.text(), f"{tr('日语')} → {tr('简体中文')}")
                self.assertEqual(win._src_lang_pill.height(), win._game_pack_btn.height())
                self.assertIsNotNone(win._src_lang_pill.parentWidget())
                self.assertIs(win._src_lang_pill.parentWidget(), win._game_pack_btn.parentWidget())
                pill_center = win._src_lang_pill.mapTo(win, win._src_lang_pill.rect().center())
                self.assertFalse(is_window_drag_target(win, pill_center))
                self.assertEqual(win._header_tagline_lbl.text(), tr('日语游戏实时原地翻译'))
                self.assertEqual(
                    win._home_hotkey_descs['clipboard_translate'].text(),
                    tr('剪贴板翻译（中 -> 日）'),
                )

                # 通过顶栏语言胶囊下拉选择切换至韩语：持久化 src_lang='ko'，绝不修改 active_game_pack，绝不清缓存
                win._src_lang_pill.open_popup()
                self.app.processEvents()
                self.assertIsNotNone(win._src_lang_pill._popup)
                self.assertEqual(len(win._src_lang_pill._popup._rows), 3)
                self.assertEqual(win._src_lang_pill._popup._rows[0].pack_id(), 'ja')
                self.assertEqual(win._src_lang_pill._popup._rows[0]._subtitle, tr('默认 · 日语 -> 简体中文'))
                win._src_lang_pill._popup._on_pick('ko')
                self.app.processEvents()
                self.assertEqual(config['src_lang'], 'ko')
                self.assertEqual(config['active_game_pack'], 'azur_promilia')
                mock_cache_clear.assert_not_called()
                mock_reset_ocr.assert_called()
                mock_reset_dedup.assert_called()
                mock_preload.assert_called()
                self.assertEqual(win.src_lang_seg.current_key(), 'ko')
                self.assertEqual(win._src_lang_pill.current_lang(), 'ko')
                self.assertEqual(win._src_lang_pill.src_label(), tr('韩语'))
                self.assertEqual(win._src_lang_pill.text(), f"{tr('韩语')} → {tr('简体中文')}")
                self.assertEqual(win._header_tagline_lbl.text(), tr('韩语游戏实时原地翻译'))
                self.assertEqual(
                    win._home_hotkey_descs['clipboard_translate'].text(),
                    tr('剪贴板翻译（中 -> 韩）'),
                )

                # 性能页在韩语模式下隐藏日文专用下拉行（简约与专业模式均生效），仅保留韩语 PP-OCRv5 状态栏
                sp = win.settings_panel
                with patch('foxo.ui.settings_window.is_korean_rec_model_ready', return_value=True):
                    sp.set_settings_mode('simple', animate=False)
                    sp._switch_tab('perf')
                    self.app.processEvents()
                    self.assertTrue(sp._jp_ui_model_row.isHidden())
                    self.assertIn('韩语 PP-OCRv5', sp._ocr_model_status_label.text())

                    sp.set_settings_mode('pro', animate=False)
                    sp._switch_tab('perf')
                    self.app.processEvents()
                    self.assertTrue(sp._jp_ui_model_row.isHidden())
                    self.assertIn('韩语 PP-OCRv5', sp._ocr_model_status_label.text())

                    sp.set_settings_mode('simple', animate=False)
                    self.app.processEvents()

                # 快捷键页在韩语模式下同步展示中 -> 韩
                sp._switch_tab('hotkeys')
                self.app.processEvents()
                self.assertEqual(
                    sp._hotkey_rows['clipboard_translate']['name_lbl'].text(),
                    tr('剪贴板翻译（中 -> 韩）'),
                )

                # 词库包 -> 制作词库页支持选择韩语并透传 src_lang='ko' 给外部 Skill 提示词与内置构建
                sp._switch_tab('packs')
                sp._on_packs_sub_tab_changed('create')
                self.app.processEvents()
                self.assertIsNotNone(sp._pack_src_lang_seg)
                self.assertEqual(sp._pack_src_lang_seg.current_key(), 'ko')
                sp._pack_src_lang_seg.set_current('ja', animate=False)
                sp._on_pack_src_lang_changed('ja')
                self.assertEqual(sp._get_pack_build_src_lang(), 'ja')
                sp._pack_src_lang_seg.set_current('ko', animate=False)
                sp._on_pack_src_lang_changed('ko')
                self.assertEqual(sp._get_pack_build_src_lang(), 'ko')

                sp._pack_game_name_edit.setText('아주르 프로밀리아')
                with patch('foxo.ui.settings_window.build_external_pack_prompt', return_value=('PROMPT', 'azur_kr', 'x.json')) as mock_ext:
                    sp._on_pack_build_mode_changed('external')
                    self.app.processEvents()
                self.assertEqual(mock_ext.call_args.kwargs.get('src_lang'), 'ko')

                # 切换至英语：验证顶栏胶囊/主页三段开关/性能页隐藏日文行与英语状态/F10 中->英/制作词库 src_lang='en'
                win._src_lang_pill.open_popup()
                self.app.processEvents()
                win._src_lang_pill._popup._on_pick('en')
                self.app.processEvents()
                self.assertEqual(config['src_lang'], 'en')
                self.assertEqual(config['active_game_pack'], 'azur_promilia')
                mock_cache_clear.assert_not_called()
                self.assertEqual(win.src_lang_seg.current_key(), 'en')
                self.assertEqual(win._src_lang_pill.current_lang(), 'en')
                self.assertEqual(win._src_lang_pill.src_label(), tr('英语'))
                self.assertEqual(win._src_lang_pill.text(), f"{tr('英语')} → {tr('简体中文')}")
                self.assertEqual(win._header_tagline_lbl.text(), tr('英语游戏实时原地翻译'))
                self.assertEqual(
                    win._home_hotkey_descs['clipboard_translate'].text(),
                    tr('剪贴板翻译（中 -> 英）'),
                )
                with patch('foxo.ui.settings_window.is_japan_rec_model_ready', return_value=True):
                    sp.set_settings_mode('simple', animate=False)
                    sp._switch_tab('perf')
                    self.app.processEvents()
                    self.assertTrue(sp._jp_ui_model_row.isHidden())
                    self.assertIn('英语 PP-OCRv5', sp._ocr_model_status_label.text())
                    sp.set_settings_mode('pro', animate=False)
                    sp._switch_tab('perf')
                    self.app.processEvents()
                    self.assertTrue(sp._jp_ui_model_row.isHidden())
                    sp.set_settings_mode('simple', animate=False)
                    self.app.processEvents()
                sp._switch_tab('hotkeys')
                self.app.processEvents()
                self.assertEqual(
                    sp._hotkey_rows['clipboard_translate']['name_lbl'].text(),
                    tr('剪贴板翻译（中 -> 英）'),
                )
                sp._switch_tab('packs')
                sp._on_packs_sub_tab_changed('create')
                self.app.processEvents()
                sp._pack_src_lang_seg.set_current('en', animate=False)
                sp._on_pack_src_lang_changed('en')
                self.assertEqual(sp._get_pack_build_src_lang(), 'en')
                sp._pack_game_name_edit.setText('Elden Ring')
                with patch('foxo.ui.settings_window.build_external_pack_prompt', return_value=('PROMPT_EN', 'elden_ring', 'x.json')) as mock_ext_en:
                    sp._on_pack_build_mode_changed('external')
                    self.app.processEvents()
                self.assertEqual(mock_ext_en.call_args.kwargs.get('src_lang'), 'en')

                # 切回日语：恢复日文下拉行显示与中 -> 日标签（简约与专业模式均生效），词库依旧不变
                win.set_src_lang('ja', animate=False)
                self.app.processEvents()
                self.assertEqual(config['src_lang'], 'ja')
                self.assertEqual(config['active_game_pack'], 'azur_promilia')
                self.assertEqual(win._src_lang_pill.current_lang(), 'ja')
                self.assertEqual(win._src_lang_pill.src_label(), tr('日语'))
                self.assertEqual(win._src_lang_pill.text(), f"{tr('日语')} → {tr('简体中文')}")
                self.assertEqual(win._header_tagline_lbl.text(), tr('日语游戏实时原地翻译'))
                sp._switch_tab('perf')
                self.app.processEvents()
                self.assertFalse(sp._jp_ui_model_row.isHidden())
                self.assertTrue(sp._jp_ui_model_combo.isEnabled())
                sp.set_settings_mode('pro', animate=False)
                sp._switch_tab('perf')
                self.app.processEvents()
                self.assertFalse(sp._jp_ui_model_row.isHidden())
                self.assertTrue(sp._jp_ui_model_combo.isEnabled())
                sp.set_settings_mode('simple', animate=False)
                self.app.processEvents()
                self.assertEqual(
                    win._home_hotkey_descs['clipboard_translate'].text(),
                    tr('剪贴板翻译（中 -> 日）'),
                )
        finally:
            config['ocr_warmup'] = orig_warmup
            with patch('foxo.config.save_config'):
                set_language(orig_lang)
            if win is not None:
                win.overlay.close()
                win.close()
                self.app.processEvents()

    def test_language_labels_have_no_code_suffixes_and_no_clipping(self):
        """验证顶栏胶囊、下拉菜单与三段源语言切换器在中英双语下均无冗余语言代码后缀、日语默认居首且无裁切"""
        import re
        from PySide6.QtGui import QFont, QFontMetrics
        from foxo.config import DEFAULT_CONFIG
        from foxo.ui.settings_window import SettingsWindow
        from foxo.ui.widgets import ui_font

        self.assertEqual(DEFAULT_CONFIG.get('src_lang'), 'ja')
        code_re = re.compile(r'(?<![A-Za-z0-9_])(JA|KO|EN|ZH|JP|KR|CN)(?![A-Za-z0-9_])')

        orig_lang = get_language()
        orig_warmup = config.get('ocr_warmup', True)
        config['ocr_warmup'] = False
        try:
            for ui_lang, expected_ja_pill, expected_segs, default_marker in (
                ('zh', '日语 → 简体中文', ['日语', '韩语', '英语'], '默认'),
                ('en', 'Japanese → Chinese', ['Japanese', 'Korean', 'English'], 'Default'),
            ):
                win = None
                try:
                    with patch('foxo.config.save_config'), \
                         patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                         patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
                         patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                         patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                         patch('foxo.ui.settings_window.save_config'), \
                         patch('foxo.ui.settings_window.reset_ocr_engine'), \
                         patch('foxo.ui.settings_window.reset_dedup_state'):
                        set_language(ui_lang)
                        config['src_lang'] = 'ja'
                        win = SettingsWindow()
                        win.setAttribute(Qt.WA_DontShowOnScreen, True)
                        win.show()
                        self.app.processEvents()

                        # 顶栏胶囊默认日语，且所有三种语言均无冗余英文代码后缀
                        self.assertEqual(win._src_lang_pill.text(), expected_ja_pill)
                        for code in ('ja', 'ko', 'en'):
                            win._src_lang_pill.set_current_lang(code)
                            pill_txt = win._src_lang_pill.text()
                            self.assertIsNone(code_re.search(pill_txt), f'{ui_lang}/{code}: {pill_txt}')
                        win._src_lang_pill.set_current_lang('ja')

                        # 下拉菜单首项为日语并标注默认，且无代码后缀、副标题不溢出裁切
                        win._src_lang_pill.open_popup()
                        self.app.processEvents()
                        popup = win._src_lang_pill._popup
                        self.assertIsNotNone(popup)
                        rows = popup._rows
                        self.assertEqual([r.pack_id() for r in rows], ['ja', 'ko', 'en'])
                        self.assertIn(default_marker, rows[0]._subtitle)
                        fm_sub = QFontMetrics(ui_font(8.1, QFont.Medium))
                        # row 可用文字宽度 = 卡片宽度 - 2*8(inner margin) - 2(border) - 14(left) - 30(right check)
                        avail_sub_w = (popup.width() - popup.SHADOW_MARGIN * 2) - 62
                        for r in rows:
                            self.assertIsNone(code_re.search(r._title), f'{ui_lang} title: {r._title}')
                            self.assertIsNone(code_re.search(r._subtitle), f'{ui_lang} sub: {r._subtitle}')
                            self.assertLessEqual(
                                fm_sub.horizontalAdvance(r._subtitle),
                                avail_sub_w,
                                f'{ui_lang} subtitle clipped: {r._subtitle}',
                            )
                        win._src_lang_pill.close_popup()

                        # 主页三段切换器与翻译模式切换器等宽对齐，不挂载多余语言说明悬停卡片，且每段文字不裁切
                        self.assertFalse(hasattr(win, '_src_lang_tooltip'))
                        seg = win.src_lang_seg
                        self.assertIsNone(getattr(seg, '_foxo_hover_tooltip_filter', None))
                        self.assertEqual([lbl for _, lbl in seg._options], expected_segs)
                        self.assertEqual(seg.width(), win.trans_mode_seg.width())
                        seg_cell_w = (seg.width() - 2.0 * seg._pad) / len(seg._options)
                        fm_seg = QFontMetrics(ui_font(seg._font_size, QFont.Bold))
                        for _, lbl in seg._options:
                            self.assertIsNone(code_re.search(lbl), f'{ui_lang} seg: {lbl}')
                            self.assertLess(
                                fm_seg.horizontalAdvance(lbl),
                                seg_cell_w - 4.0,
                                f'{ui_lang} seg clipped: {lbl} ({fm_seg.horizontalAdvance(lbl)} vs {seg_cell_w})',
                            )

                        # 词库包 -> 制作词库 三段切换器同样无后缀且不裁切
                        sp = win.settings_panel
                        sp._switch_tab('packs')
                        sp._on_packs_sub_tab_changed('create')
                        self.app.processEvents()
                        pseg = sp._pack_src_lang_seg
                        self.assertIsNotNone(pseg)
                        self.assertEqual([lbl for _, lbl in pseg._options], expected_segs)
                        pseg_cell_w = (pseg.width() - 2.0 * pseg._pad) / len(pseg._options)
                        for _, lbl in pseg._options:
                            self.assertLess(
                                fm_seg.horizontalAdvance(lbl),
                                pseg_cell_w - 4.0,
                                f'{ui_lang} pack seg clipped: {lbl}',
                            )
                finally:
                    if win is not None:
                        win.overlay.close()
                        win.close()
                        self.app.processEvents()
        finally:
            config['ocr_warmup'] = orig_warmup
            with patch('foxo.config.save_config'):
                set_language(orig_lang)

    def test_local_ollama_and_lmstudio_zero_config_auto_detect_ui(self):
        """验证翻译源页 在线 AI / 本地 Ollama / 本地 LM Studio 切换、云端快照保留、自动检测与无线程泄漏"""
        import copy
        from foxo.ui.settings_window import SettingsWindow, _TestTranslationThread

        orig_lang = get_language()
        orig_warmup = config.get('ocr_warmup', True)
        orig_mode = config.get('ai_mode', 'cloud')
        orig_cloud = copy.deepcopy(config.get('ai_cloud_profile', {}))
        orig_ai = copy.deepcopy(config.get('ai', {}))
        config['ocr_warmup'] = False
        config['ai_mode'] = 'cloud'
        config['ai_cloud_profile'] = {}
        config['ai'] = {
            'base_url': 'https://api.deepseek.com/v1',
            'api_key': 'sk-cloud-keep-123',
            'model': 'deepseek-chat',
        }

        ollama_ok = {
            'ok': True,
            'running': True,
            'backend': 'ollama',
            'base_url': 'http://127.0.0.1:11434/v1',
            'models': ['qwen2.5:7b', 'gemma3:4b'],
            'loaded_models': ['qwen2.5:7b'],
            'recommended_model': 'qwen2.5:7b',
            'error': '',
        }
        lmstudio_ok = {
            'ok': True,
            'running': True,
            'backend': 'lmstudio',
            'base_url': 'http://127.0.0.1:1234/v1',
            'models': ['qwen2.5-7b-instruct', 'llama-3.1-8b'],
            'loaded_models': ['qwen2.5-7b-instruct'],
            'recommended_model': 'qwen2.5-7b-instruct',
            'error': '',
        }
        lmstudio_down = {
            'ok': False,
            'running': False,
            'backend': 'lmstudio',
            'base_url': 'http://127.0.0.1:1234/v1',
            'models': [],
            'loaded_models': [],
            'recommended_model': '',
            'error': '未检测到本地 LM Studio 服务（默认端口 1234），请先启动 LM Studio 并开启本地服务器',
        }

        detect_state = {'lmstudio': lmstudio_ok}

        def _fake_detect(backend, custom_base_url='', timeout=2.5):
            if backend == 'ollama':
                return dict(ollama_ok)
            return dict(detect_state['lmstudio'])

        win = None
        try:
            with patch('foxo.config.save_config'), \
                 patch('foxo.ui.settings_window.save_config'), \
                 patch('foxo.ui.settings_window.detect_local_ai_service', side_effect=_fake_detect) as mock_detect, \
                 patch('foxo.ui.settings_window.QDesktopServices.openUrl') as mock_open_url, \
                 patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'):
                set_language('zh')
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.show()
                sp = win.settings_panel
                sp._switch_tab('provider')
                self.app.processEvents()

                self.assertIsNotNone(sp._ai_mode_seg)
                self.assertEqual(sp._ai_mode_seg._keys, ['cloud', 'lmstudio', 'ollama'])
                self.assertEqual(sp._ai_mode_seg.current_key(), 'cloud')
                self.assertEqual(config['ai']['api_key'], 'sk-cloud-keep-123')

                def _wait_detect():
                    th = sp._local_detect_thread
                    if th is not None:
                        th.wait(2000)
                    self.app.processEvents()

                # 1. 切换至本地 Ollama：快照云端配置、自动检测并填充下拉框（已加载标记 + 原始模型 ID）
                sp._on_ai_mode_changed('ollama')
                _wait_detect()

                self.assertEqual(config['ai_mode'], 'ollama')
                self.assertEqual(config['ai_cloud_profile'].get('api_key'), 'sk-cloud-keep-123')
                self.assertEqual(config['ai_cloud_profile'].get('base_url'), 'https://api.deepseek.com/v1')
                self.assertEqual(config['ai_cloud_profile'].get('model'), 'deepseek-chat')
                self.assertEqual(config['ai']['base_url'], 'http://127.0.0.1:11434/v1')
                self.assertEqual(config['ai']['api_key'], '')
                self.assertEqual(config['ai']['model'], 'qwen2.5:7b')
                self.assertIsNotNone(sp._local_model_combo)
                self.assertTrue(sp._local_model_combo.isEnabled())
                self.assertEqual(sp._local_model_combo.count(), 2)
                self.assertEqual(sp._local_model_combo.itemText(0), tr('{model}（已加载）', model='qwen2.5:7b'))
                self.assertEqual(sp._local_model_combo.itemData(0), 'qwen2.5:7b')
                self.assertEqual(sp._local_model_combo.itemText(1), 'gemma3:4b')
                self.assertEqual(sp._local_model_combo.itemData(1), 'gemma3:4b')
                self.assertIn('qwen2.5:7b', sp._local_status_lbl.text())
                self.assertIn('http://127.0.0.1:11434/v1', sp._local_endpoint_lbl.text())

                # 验证本地 Ollama「本地部署教程」按钮可见、不裁切并跳转对应教程锚点
                from PySide6.QtCore import QUrl
                tut_btn = sp._local_tutorial_btn
                self.assertIsNotNone(tut_btn)
                self.assertFalse(tut_btn.isHidden())
                self.assertEqual(tut_btn.text(), '本地部署教程')
                self.assertGreaterEqual(tut_btn.width(), tut_btn.fontMetrics().horizontalAdvance(tut_btn.text()) + 12)
                mock_open_url.reset_mock()
                tut_btn.click()
                mock_open_url.assert_called_once_with(
                    QUrl('https://miaoyu2233.github.io/Foxo/?platform=desktop#local-ollama')
                )

                # 手动切换下拉框到第二个模型：立即写入原始 model ID
                sp._local_model_combo.setCurrentIndex(1)
                self.app.processEvents()
                self.assertEqual(config['ai']['model'], 'gemma3:4b')

                # 主页模型栏与测试翻译链路均认可空 api_key + 有效本地模型
                win._refresh_model_latency_bar()
                self.assertEqual(win.model_info_label.text(), 'Ollama · gemma3:4b')
                with patch('foxo.translation.translate_ai_chunk', return_value=({0: '魔法攻击力提升15%'}, None)) as mock_chunk:
                    th = _TestTranslationThread('魔法攻撃力が15%上昇', 'ai')
                    results = []
                    th.completed.connect(results.append)
                    th.run()
                    self.assertTrue(results and results[0]['ok'])
                    self.assertEqual(mock_chunk.call_args.kwargs.get('api_key'), '')
                    self.assertEqual(mock_chunk.call_args.kwargs.get('model'), 'gemma3:4b')

                # 2. 切换至本地 LM Studio：自动检测已加载模型，再验证服务未启动状态
                sp._on_ai_mode_changed('lmstudio')
                _wait_detect()
                self.assertEqual(config['ai_mode'], 'lmstudio')
                self.assertEqual(config['ai']['base_url'], 'http://127.0.0.1:1234/v1')
                self.assertEqual(config['ai']['api_key'], '')
                self.assertEqual(config['ai']['model'], 'qwen2.5-7b-instruct')
                self.assertEqual(sp._local_model_combo.itemData(0), 'qwen2.5-7b-instruct')
                self.assertEqual(sp._local_model_combo.itemText(0), tr('{model}（已加载）', model='qwen2.5-7b-instruct'))

                # 验证本地 LM Studio「本地部署教程」按钮可见、不裁切并跳转对应教程锚点
                tut_btn_lm = sp._local_tutorial_btn
                self.assertIsNotNone(tut_btn_lm)
                self.assertFalse(tut_btn_lm.isHidden())
                self.assertEqual(tut_btn_lm.text(), '本地部署教程')
                self.assertGreaterEqual(
                    tut_btn_lm.width(),
                    tut_btn_lm.fontMetrics().horizontalAdvance(tut_btn_lm.text()) + 12,
                )
                mock_open_url.reset_mock()
                tut_btn_lm.click()
                mock_open_url.assert_called_once_with(
                    QUrl('https://miaoyu2233.github.io/Foxo/?platform=desktop#local-lmstudio')
                )

                # 服务未启动时清晰提示且禁用下拉框
                detect_state['lmstudio'] = lmstudio_down
                sp._start_local_ai_detect('lmstudio')
                _wait_detect()
                self.assertFalse(sp._local_model_combo.isEnabled())
                self.assertIn('LM Studio', sp._local_status_lbl.text())

                # 3. 切回在线 AI：云端 API Key / URL / 模型完整恢复
                sp._on_ai_mode_changed('cloud')
                self.app.processEvents()
                self.assertEqual(config['ai_mode'], 'cloud')
                self.assertEqual(config['ai']['base_url'], 'https://api.deepseek.com/v1')
                self.assertEqual(config['ai']['api_key'], 'sk-cloud-keep-123')
                self.assertEqual(config['ai']['model'], 'deepseek-chat')
                self.assertEqual(sp._ai_key_edit.text(), 'sk-cloud-keep-123')
                self.assertEqual(sp._ai_url_edit.text(), 'https://api.deepseek.com/v1')
                self.assertGreaterEqual(mock_detect.call_count, 3)

                # 验证关闭时无残留线程
                sp.wait_threads(2000)
                self.assertIsNone(sp._local_detect_thread)
                self.assertEqual(len(sp._retiring_threads), 0)
        finally:
            config['ocr_warmup'] = orig_warmup
            config['ai_mode'] = orig_mode
            config['ai_cloud_profile'] = orig_cloud
            config['ai'] = orig_ai
            with patch('foxo.config.save_config'):
                set_language(orig_lang)
            if win is not None:
                win.overlay.close()
                win.close()
                self.app.processEvents()

    def test_deepseek_default_and_official_api_jump_button(self):
        """验证默认 AI 为 DeepSeek Flash（无默认徽标）以及快捷预设旁「官方 API」跳转按钮的显示/隐藏与 URL 校验"""
        import copy
        from PySide6.QtCore import QUrl
        from foxo.config import DEFAULT_CONFIG, AI_PRESETS, AI_PRESET_CONSOLE_URLS

        self.assertEqual(DEFAULT_CONFIG['ai']['base_url'], 'https://api.deepseek.com/v1')
        self.assertEqual(DEFAULT_CONFIG['ai']['model'], 'deepseek-flash')
        self.assertEqual(AI_PRESETS[0][0], 'DeepSeek Flash')
        self.assertNotIn('默认', AI_PRESETS[0][0])
        self.assertNotIn('default', AI_PRESETS[0][0].lower())
        self.assertNotIn('recommend', AI_PRESETS[0][0].lower())

        orig_lang = get_language()
        orig_mode = config.get('ai_mode', 'cloud')
        orig_ai = copy.deepcopy(config.get('ai', {}))
        config['ai_mode'] = 'cloud'
        config['ai'] = dict(DEFAULT_CONFIG['ai'])

        panel = None
        try:
            with patch('foxo.config.save_config'), \
                 patch('foxo.ui.settings_window.save_config'), \
                 patch('foxo.ui.settings_window.QDesktopServices.openUrl') as mock_open:
                set_language('zh')
                panel = SettingsPanel(logo_icon=QIcon())
                panel.setAttribute(Qt.WA_DontShowOnScreen, True)
                panel.show()
                panel._switch_tab('provider')
                self.app.processEvents()

                # 默认 DeepSeek Flash：标题不含「默认」/「Default」，「官方 API」按钮可见且点击跳转 DeepSeek 控制台
                self.assertEqual(panel._ai_preset_toggle_btn._title, 'DeepSeek Flash')
                self.assertNotIn('默认', panel._ai_preset_toggle_btn._title)
                self.assertNotIn('Default', panel._ai_preset_toggle_btn._title)
                btn = panel._ai_official_api_btn
                self.assertIsNotNone(btn)
                self.assertEqual(btn.text(), '跳转到官方 API 页面')
                self.assertGreaterEqual(btn.width(), btn.fontMetrics().horizontalAdvance(btn.text()) + 12)
                self.assertFalse(btn.isHidden())
                self.assertTrue(btn.isEnabled())

                btn.click()
                self.app.processEvents()
                mock_open.assert_called_once_with(QUrl('https://platform.deepseek.com/api_keys'))

                # 切换其他主流预设（百炼 / OpenAI / Gemini）：点击分别跳转各自官方 https:// API 页面
                for preset_name in ('百炼 Qwen-Flash', 'OpenAI', 'Google Gemini'):
                    mock_open.reset_mock()
                    row_idx = [p[0] for p in AI_PRESETS].index(preset_name)
                    panel._ai_preset_table.cellClicked.emit(row_idx, 0)
                    self.app.processEvents()
                    self.assertFalse(btn.isHidden())
                    self.assertTrue(btn.isEnabled())
                    btn.click()
                    self.app.processEvents()
                    expected_url = AI_PRESET_CONSOLE_URLS[preset_name]
                    self.assertTrue(expected_url.startswith('https://'))
                    mock_open.assert_called_once_with(QUrl(expected_url))

                # 自定义未知地址：按钮干净隐藏且不会触发跳转
                mock_open.reset_mock()
                panel._ai_url_edit.setText('https://my-unknown-custom-relay.example/v1')
                self.app.processEvents()
                self.assertTrue(btn.isHidden())
                self.assertFalse(btn.isEnabled())

                # 切回 DeepSeek 自定义模型名：按 host 仍能匹配并显示官方 API 按钮
                panel._ai_url_edit.setText('https://api.deepseek.com/v1')
                panel._ai_model_combo.setCurrentText('deepseek-chat')
                self.app.processEvents()
                self.assertFalse(btn.isHidden())
                self.assertTrue(btn.isEnabled())
                btn.click()
                mock_open.assert_called_once_with(QUrl('https://platform.deepseek.com/api_keys'))

                # 英文模式下按钮文案与宽度同样不裁切
                set_language('en')
                panel._switch_tab('provider')
                self.app.processEvents()
                btn_en = panel._ai_official_api_btn
                self.assertIsNotNone(btn_en)
                self.assertEqual(btn_en.text(), 'Open Official API Page')
                self.assertGreaterEqual(btn_en.width(), btn_en.fontMetrics().horizontalAdvance(btn_en.text()) + 12)
        finally:
            config['ai_mode'] = orig_mode
            config['ai'] = orig_ai
            with patch('foxo.config.save_config'):
                set_language(orig_lang)
            if panel is not None:
                panel.close()
                self.app.processEvents()

    def test_audit_ui_p0_p1_regressions(self):
        """回归验证 #235 P0/P1 修复：dispatch_worker 透传 src_lang、F10 线程回收、三语测试弹窗、三语全局词典、启动前预检与在线包语言标签"""
        import copy
        from unittest.mock import MagicMock
        from foxo.ui.settings_window import (
            SettingsWindow,
            _TestTranslationThread,
            _TranslationTestDialog,
            _format_pack_lang_pair,
            _TEST_SAMPLE_BY_LANG,
        )
        from foxo.ui.game_dict_dialog import GameDictDialog
        from foxo.config import game_dict, game_dict_ko, game_dict_en

        # P1 #6: 在线词库语言对本地化格式化
        self.assertEqual(_format_pack_lang_pair('ja', 'zh-CN'), '日语 -> 简体中文')
        self.assertEqual(_format_pack_lang_pair('ko', 'zh-CN'), '韩语 -> 简体中文')
        self.assertEqual(_format_pack_lang_pair('en', 'zh-CN'), '英语 -> 简体中文')

        orig_lang = get_language()
        orig_src = config.get('src_lang', 'ja')
        orig_warmup = config.get('ocr_warmup', True)
        orig_mode = config.get('translation_mode', 'online')
        orig_ai_mode = config.get('ai_mode', 'cloud')
        orig_ai = copy.deepcopy(config.get('ai', {}))
        orig_pack = config.get('active_game_pack', 'azur_promilia')
        config['ocr_warmup'] = False

        win = None
        dlg_dict = None
        try:
            with patch('foxo.config.save_config'), \
                 patch('foxo.ui.settings_window.save_config'), \
                 patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'):
                set_language('zh')
                config['src_lang'] = 'ko'
                config['translation_mode'] = 'online'
                config['ai_mode'] = 'cloud'
                config['ai'] = {
                    'base_url': 'https://api.deepseek.com/v1',
                    'api_key': 'sk-test-valid',
                    'model': 'deepseek-flash',
                }
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.show()
                self.app.processEvents()

                # P0 #1: dispatch_worker 必须把当前 src_lang ('ko' / 'en' / 'ja') 透传给 TranslationWorker
                created_src_langs = []

                class _FakeWorker:
                    def __init__(self, src_lang, dest_lang, **_kw):
                        created_src_langs.append(src_lang)
                        for sig in (
                            'result_ready', 'batch_start', 'prune_stale', 'ai_latency',
                            'batch_done', 'finished_status', 'finished_error',
                            'overlay_geometry', 'progress', 'recheck_needed', 'finished',
                        ):
                            setattr(self, sig, MagicMock())
                    def isRunning(self):
                        return False
                    def start(self):
                        pass

                with patch('foxo.ui.settings_window.TranslationWorker', _FakeWorker):
                    for lang in ('ko', 'en', 'ja'):
                        win.set_src_lang(lang, animate=False)
                        win.worker = None
                        win.dispatch_worker()
                    win.worker = None
                self.assertEqual(created_src_langs, ['ko', 'en', 'ja'])

                # P0 #2: 快速连按 F10 时，前一个仍在运行的 _clip_thread 必须被安全移入 _retiring_clip_threads
                fake_prev = MagicMock()
                fake_prev.isRunning.return_value = True
                win._clip_thread = fake_prev

                class _FakeClipThread:
                    def __init__(self, *a, **kw):
                        self.finished_result = MagicMock()
                        self.finished = MagicMock()
                    def isRunning(self):
                        return False
                    def start(self):
                        pass

                fake_clip = MagicMock()
                fake_clip.text.return_value = '你好队友'
                with patch('foxo.ui.settings_window.QApplication.clipboard', return_value=fake_clip), \
                     patch('foxo.ui.settings_window._ClipboardTranslateThread', _FakeClipThread):
                    win.trigger_clipboard_translation()
                self.assertIn(fake_prev, win._retiring_clip_threads)
                win._clip_thread = None
                win._retiring_clip_threads.clear()

                # P1 #3: 测试翻译弹窗与线程跟随当前 src_lang（韩语 / 英语样本与源语言参数）
                for lang, hdr_expect in (('ko', '原文（韩语）'), ('en', '原文（英语）'), ('ja', '原文（日语）')):
                    config['src_lang'] = lang
                    tdlg = _TranslationTestDialog(parent=win, provider='ai', src_lang=lang)
                    self.assertEqual(tdlg._text, _TEST_SAMPLE_BY_LANG[lang])
                    self.assertEqual(tdlg.src_header_label.text(), hdr_expect)
                    tdlg.close()
                    with patch('foxo.translation.translate_ai_chunk', return_value=({0: '译文'}, None)) as mock_c:
                        th = _TestTranslationThread(_TEST_SAMPLE_BY_LANG[lang], 'ai', src_lang=lang)
                        th.run()
                        self.assertEqual(mock_c.call_args.args[2], lang)
                        th.deleteLater()

                # P1 #5: 在线模式下本地空模型或云端缺 Key 时，toggle_translation 拦截而不隐藏主窗口
                config['translation_mode'] = 'online'
                config['ai_mode'] = 'lmstudio'
                config['ai'] = {'base_url': 'http://127.0.0.1:1234/v1', 'api_key': '', 'model': ''}
                win.running = False
                win.show()
                with patch.object(win, 'start_translation') as mock_start, \
                     patch.object(win, '_show_toast') as mock_toast:
                    win.toggle_translation()
                mock_start.assert_not_called()
                mock_toast.assert_called_once()
                self.assertTrue(win.isVisible())

                config['ai_mode'] = 'cloud'
                config['ai'] = {'base_url': 'https://api.deepseek.com/v1', 'api_key': '', 'model': 'deepseek-flash'}
                with patch.object(win, 'start_translation') as mock_start2, \
                     patch.object(win, '_show_toast') as mock_toast2:
                    win.toggle_translation()
                mock_start2.assert_not_called()
                mock_toast2.assert_called_once()

                # P1 #4: GameDictDialog 支持分别查看/编辑日语、韩语、英语通用词典，并在无游戏包时默认选中当前语言词典
                config['active_game_pack'] = 'none'
                config['src_lang'] = 'ko'
                dlg_dict = GameDictDialog()
                dlg_dict.setAttribute(Qt.WA_DontShowOnScreen, True)
                self.assertEqual(dlg_dict._current_target_id(), '__global_ko__')
                self.assertIs(dlg_dict._get_active_terms_dict(), game_dict_ko)
                idx_en = dlg_dict.target_combo.findData('__global_en__')
                self.assertGreaterEqual(idx_en, 0)
                dlg_dict.target_combo.setCurrentIndex(idx_en)
                self.assertIs(dlg_dict._get_active_terms_dict(), game_dict_en)
                idx_ja = dlg_dict.target_combo.findData('__global_ja__')
                self.assertGreaterEqual(idx_ja, 0)
                dlg_dict.target_combo.setCurrentIndex(idx_ja)
                self.assertIs(dlg_dict._get_active_terms_dict(), game_dict)
        finally:
            config['src_lang'] = orig_src
            config['ocr_warmup'] = orig_warmup
            config['translation_mode'] = orig_mode
            config['ai_mode'] = orig_ai_mode
            config['ai'] = orig_ai
            config['active_game_pack'] = orig_pack
            with patch('foxo.config.save_config'):
                set_language(orig_lang)
            if dlg_dict is not None:
                dlg_dict.close()
            if win is not None:
                win.overlay.close()
                win.close()
            self.app.processEvents()


if __name__ == '__main__':
    unittest.main()
