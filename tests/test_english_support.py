"""PC 端英语 -> 简体中文 (en -> zh-CN) 核心能力单元测试（全 Mock，零真实 API 与落盘污染）"""

import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from foxo import clipboard_translate as clip_mod
from foxo import config as config_mod
from foxo import game_pack as gp_mod
from foxo import ocr_layout as layout_mod
from foxo import ocr_winrt as winrt_mod
from foxo import pack_builder as pb_mod
from foxo import text_filter as filter_mod
from foxo import translation as trans_mod
from foxo import worker as worker_mod
from foxo.config import config


def _make_winrt_word(text, x, y=10.0, w=None, h=20.0):
    width = float(w if w is not None else max(12.0, len(text) * 10.0))
    return SimpleNamespace(
        text=text,
        bounding_rect=SimpleNamespace(x=float(x), y=float(y), width=width, height=float(h)),
    )


def _mock_http_resp(payload_dict, status_code=200):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = json.dumps(payload_dict, ensure_ascii=False)
    resp.json.return_value = payload_dict
    resp.close.return_value = None
    return resp


class TestEnglishConfigAndDict(unittest.TestCase):
    def test_load_config_allows_ja_ko_en(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            for raw_lang, expected in (('en', 'en'), ('ko', 'ko'), ('ja', 'ja'), ('fr', 'ja'), ('', 'ja')):
                with open(cfg_path, 'w', encoding='utf-8') as f:
                    json.dump({'src_lang': raw_lang, 'dest_lang': 'en'}, f)
                with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                    loaded = config_mod.load_config()
                self.assertEqual(loaded['src_lang'], expected)
                self.assertEqual(loaded['dest_lang'], 'zh-CN')

    def test_bundled_game_dict_en_valid_and_case_insensitive_lookup(self):
        dict_path = os.path.join(config_mod.DATA_DIR, 'game_dict_en.json')
        self.assertTrue(os.path.isfile(dict_path))
        with open(dict_path, 'r', encoding='utf-8') as f:
            raw = f.read()
        dups = []

        def _hook(pairs):
            d = {}
            for k, v in pairs:
                if k in d:
                    dups.append(k)
                d[k] = v
            return d

        data = json.loads(raw, object_pairs_hook=_hook)
        self.assertEqual(dups, [])
        self.assertGreaterEqual(len(data), 260)
        self.assertEqual(data['Settings'], '设置')
        self.assertEqual(data['New Game'], '新游戏')
        self.assertEqual(data['Critical Rate'], '暴击率')
        self.assertIs(config_mod.get_general_dict('en'), config_mod.game_dict_en)
        self.assertIs(config_mod.get_general_dict('ja'), config_mod.game_dict)
        self.assertIs(config_mod.get_general_dict('ko'), config_mod.game_dict_ko)

        # 大小写不敏感查表：SETTINGS / settings / Settings 均命中
        with patch.dict(config, {'src_lang': 'en', 'active_game_pack': 'none'}):
            self.assertEqual(trans_mod.lookup_glossary_exact('Settings', src_lang='en'), '设置')
            self.assertEqual(trans_mod.lookup_glossary_exact('SETTINGS', src_lang='en'), '设置')
            self.assertEqual(trans_mod.lookup_glossary_fast('new game', src_lang='en'), '新游戏')
            self.assertEqual(trans_mod.lookup_glossary_exact('CRITICAL RATE', src_lang='en'), '暴击率')


class TestEnglishOcrRouting(unittest.TestCase):
    def setUp(self):
        self._orig_cfg = dict(config)
        worker_mod.reset_ocr_engine()

    def tearDown(self):
        config.clear()
        config.update(self._orig_cfg)
        worker_mod.reset_ocr_engine()

    def test_get_ocr_english_reuses_v5_mobile_without_jp_v6_or_cp932_mask(self):
        created_kwargs = []

        class _FakeRapidOCR:
            def __init__(self, **kwargs):
                created_kwargs.append(dict(kwargs))
                self.text_rec = SimpleNamespace(
                    rec_batch_num=6,
                    postprocess_op=SimpleNamespace(character=['', 'A', 'B'] + ['a'] * 12000),
                )

        config['src_lang'] = 'en'
        config['use_directml'] = True
        config['ocr_directml_fp16'] = True
        config['ocr_jp_ui_model'] = 'default'

        with patch('rapidocr_onnxruntime.RapidOCR', _FakeRapidOCR), \
             patch.object(worker_mod, '_ensure_ort_patched', return_value=True), \
             patch.object(worker_mod, 'is_directml_available', return_value=True), \
             patch.object(worker_mod, 'get_v5_det_model_path', return_value='/models/ch_PP-OCRv5_det_mobile.onnx'), \
             patch.object(worker_mod, 'get_japan_rec_model_paths', return_value=('/models/ch_PP-OCRv5_rec_mobile.onnx', '/models/ppocrv5_dict.txt')), \
             patch.object(worker_mod, 'get_fp16_sibling_path', return_value='/models/ch_PP-OCRv5_rec_mobile_fp16.onnx'), \
             patch.object(worker_mod, 'get_jp_ui_model_path', side_effect=AssertionError('must not probe JP UI model in en mode')), \
             patch.object(worker_mod, 'get_korean_rec_model_paths', side_effect=AssertionError('must not probe KO model in en mode')):
            m_dml = worker_mod._get_ocr()
            self.assertEqual(worker_mod.get_active_en_rec_kind(), 'v5_en_fp16')

        self.assertEqual(len(created_kwargs), 1)
        self.assertEqual(created_kwargs[0]['det_model_path'], '/models/ch_PP-OCRv5_det_mobile.onnx')
        self.assertEqual(created_kwargs[0]['rec_model_path'], '/models/ch_PP-OCRv5_rec_mobile_fp16.onnx')
        self.assertEqual(created_kwargs[0]['rec_keys_path'], '/models/ppocrv5_dict.txt')
        self.assertFalse(isinstance(m_dml.text_rec.postprocess_op, worker_mod._LangFilteredCTCDecode))
        self.assertFalse(getattr(m_dml, '_foxo_is_v6_fp16', False))

        # CPU 模式使用 FP32 ch_PP-OCRv5_rec_mobile.onnx
        config['use_directml'] = False
        with patch('rapidocr_onnxruntime.RapidOCR', _FakeRapidOCR), \
             patch.object(worker_mod, '_ensure_ort_patched', return_value=True), \
             patch.object(worker_mod, 'is_directml_available', return_value=False), \
             patch.object(worker_mod, 'get_v5_det_model_path', return_value='/models/ch_PP-OCRv5_det_mobile.onnx'), \
             patch.object(worker_mod, 'get_japan_rec_model_paths', return_value=('/models/ch_PP-OCRv5_rec_mobile.onnx', '/models/ppocrv5_dict.txt')):
            m_cpu = worker_mod._get_ocr()
            self.assertEqual(worker_mod.get_active_en_rec_kind(), 'v5_en_fp32')

        self.assertEqual(len(created_kwargs), 2)
        self.assertEqual(created_kwargs[1]['rec_model_path'], '/models/ch_PP-OCRv5_rec_mobile.onnx')
        self.assertIsNot(m_cpu, m_dml)

        # 切到 ja 后必须重建并安装 cp932 CTC 过滤
        config['src_lang'] = 'ja'
        with patch('rapidocr_onnxruntime.RapidOCR', _FakeRapidOCR), \
             patch.object(worker_mod, '_ensure_ort_patched', return_value=True), \
             patch.object(worker_mod, 'is_directml_available', return_value=False), \
             patch.object(worker_mod, 'get_jp_ui_model_path', return_value=None), \
             patch.object(worker_mod, 'get_v5_det_model_path', return_value='/models/ch_PP-OCRv5_det_mobile.onnx'), \
             patch.object(worker_mod, 'get_japan_rec_model_paths', return_value=('/models/ch_PP-OCRv5_rec_mobile.onnx', '/models/ppocrv5_dict.txt')):
            m_ja = worker_mod._get_ocr()

        self.assertEqual(len(created_kwargs), 3)
        self.assertIsInstance(m_ja.text_rec.postprocess_op, worker_mod._LangFilteredCTCDecode)

    def test_should_use_winrt_english_routing(self):
        config['ocr_engine'] = 'auto'
        config['use_directml'] = True
        with patch.object(worker_mod, 'is_directml_available', return_value=True), \
             patch.object(worker_mod, 'is_japan_rec_model_ready', return_value=True):
            self.assertFalse(worker_mod._should_use_winrt('en'))

        fake_winrt = SimpleNamespace(has_language=lambda lang: lang == 'en')
        config['ocr_engine'] = 'winrt'
        with patch.object(worker_mod, '_HAS_WINRT_OCR', True), \
             patch.object(worker_mod, '_winrt_ocr', fake_winrt):
            self.assertTrue(worker_mod._should_use_winrt('en'))

        config['ocr_engine'] = 'auto'
        config['use_directml'] = False
        with patch.object(worker_mod, '_HAS_WINRT_OCR', True), \
             patch.object(worker_mod, '_winrt_ocr', fake_winrt):
            self.assertTrue(worker_mod._should_use_winrt('en'))


class TestEnglishFilteringAndSpacing(unittest.TestCase):
    def test_short_english_ui_labels_preserved_and_garbage_filtered(self):
        for valid in (
            'Play', 'Back', 'Exit', 'Save', 'Load', 'Shop', 'Map',
            'OK', 'ATK', 'DEF', 'Start Game', 'Lv.50 Boss', 'Critical Rate +15%',
        ):
            self.assertTrue(
                filter_mod._should_translate(valid, 'en', 'zh-CN'),
                f'Expected English label to be translated: {valid!r}',
            )

        for noise in (
            'https://example.com/game',
            'www.example.com',
            'C:/games/save.dat',
            '12:30',
            '1,200/3,000',
            '+15%',
            'Lv.50',
            'player_max_hp',
            '0000000',
            '简体中文界面提示',
        ):
            self.assertFalse(
                filter_mod._should_translate(noise, 'en', 'zh-CN'),
                f'Expected noise to be filtered: {noise!r}',
            )

        self.assertEqual(filter_mod._clean_ocr_text('◆Main Quest', 'en'), 'Main Quest')

    def test_english_spaces_preserved_across_winrt_row_merge_and_paragraphs(self):
        en_words = [
            _make_winrt_word('Start', 10, w=45),
            _make_winrt_word('New', 62, w=34),
            _make_winrt_word('Game', 103, w=44),
        ]
        self.assertEqual(winrt_mod._join_ocr_words(en_words), 'Start New Game')
        self.assertEqual(len(winrt_mod._split_ocr_line_words(en_words)), 1)

        frag_boxes = [
            ([[10, 10], [60, 10], [60, 30], [10, 30]], 'New'),
            ([[66, 10], [126, 10], [126, 30], [66, 30]], 'Game'),
        ]
        merged_row = layout_mod._merge_same_row_fragments(frag_boxes, src_lang='en')
        self.assertEqual(len(merged_row), 1)
        self.assertEqual(merged_row[0][1], 'New Game')

        para_boxes = [
            ([[10, 10], [240, 10], [240, 30], [10, 30]], 'Deals 120% Fire damage to'),
            ([[10, 36], [220, 36], [220, 56], [10, 56]], 'all nearby enemies.'),
        ]
        merged_para = layout_mod._merge_lines_into_paragraphs(para_boxes, src_lang='en')
        self.assertEqual(len(merged_para), 1)
        self.assertEqual(merged_para[0][1], 'Deals 120% Fire damage to all nearby enemies.')


class TestEnglishPackIsolationTranslationClipboardAndBuilder(unittest.TestCase):
    def setUp(self):
        self._orig_cfg = dict(config)
        clip_mod.clear_clipboard_echo()

    def tearDown(self):
        config.clear()
        config.update(self._orig_cfg)
        clip_mod.clear_clipboard_echo()

    def test_pack_language_isolation_for_en(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ja_pack = {
                'meta': {'id': 'demo_ja', 'name': 'Demo JA', 'src_lang': 'ja', 'dest_lang': 'zh-CN'},
                'terms': {'キボ': '奇波', 'Settings': '错误日包覆盖'},
                'entries': [],
            }
            en_pack = {
                'meta': {'id': 'demo_en', 'name': 'Demo EN', 'src_lang': 'en', 'dest_lang': 'zh-CN'},
                'terms': {'Starborn': '星临者'},
                'entries': [{'category': 'skill', 'src': 'Increases ATK by {0}% for {1}s.', 'dst': '攻击力提升{0}%，持续{1}秒。'}],
            }
            with open(os.path.join(tmpdir, 'demo_ja.json'), 'w', encoding='utf-8') as f:
                json.dump(ja_pack, f, ensure_ascii=False)
            with open(os.path.join(tmpdir, 'demo_en.json'), 'w', encoding='utf-8') as f:
                json.dump(en_pack, f, ensure_ascii=False)

            mgr = gp_mod.GamePackManager(packs_dir=tmpdir)
            config['active_game_pack'] = 'demo_ja'
            config['src_lang'] = 'en'

            with patch.object(gp_mod, 'pack_manager', mgr):
                # 切到 en 时不修改 active_game_pack，且跳过 JA 包
                self.assertEqual(config['active_game_pack'], 'demo_ja')
                self.assertIsNone(mgr.get_active_pack_for_lang('en'))
                self.assertEqual(trans_mod.lookup_glossary_exact('Settings', src_lang='en'), '设置')
                self.assertIsNone(trans_mod.lookup_glossary_exact('キボ', src_lang='en'))

                # 选中 EN 包时，仅在 en 模式命中
                config['active_game_pack'] = 'demo_en'
                self.assertEqual(trans_mod.lookup_glossary_exact('Starborn', src_lang='en'), '星临者')
                self.assertEqual(
                    trans_mod.lookup_glossary_exact('Increases ATK by 30% for 8s.', src_lang='en'),
                    '攻击力提升30%，持续8秒。',
                )
                self.assertIsNone(trans_mod.lookup_glossary_exact('Starborn', src_lang='ja'))

    def test_english_ai_prompt_and_provider_lang_codes(self):
        p = trans_mod.build_ai_static_system_prompt('en', 'zh-CN', is_batch=True)
        self.assertIn('English', p)
        self.assertIn('Simplified Chinese', p)
        self.assertNotIn('キポ', p)
        self.assertEqual(p, trans_mod.build_ai_static_system_prompt('en', 'zh-CN', is_batch=True))

        self.assertEqual(trans_mod.BAIDU_LANG_MAP['en'], 'en')
        self.assertEqual(trans_mod.DEEPL_LANG_MAP['en'], 'EN')
        self.assertTrue(trans_mod.is_target_language('Start Game', 'en'))

    def test_clipboard_en_polite_casual_validation_and_echo(self):
        self.assertEqual(
            clip_mod.resolve_clipboard_target_lang({'src_lang': 'en', 'clipboard_dest_lang': 'ja'}),
            'en',
        )
        self.assertEqual(
            clip_mod.validate_clipboard_input('Wait a sec, brb!', dest_lang='en')[2],
            'already_english',
        )
        ok, cleaned, code = clip_mod.validate_clipboard_input('稍等一下，我马上来', dest_lang='en')
        self.assertTrue(ok)
        self.assertEqual(cleaned, '稍等一下，我马上来')
        self.assertEqual(code, '')

        p_polite = clip_mod.build_clipboard_system_prompt('polite', dest='en')
        p_casual = clip_mod.build_clipboard_system_prompt('casual', dest='en')
        self.assertIn('English', p_polite)
        self.assertIn('One moment please!', p_polite)
        self.assertIn('sec, brb', p_casual)
        self.assertEqual(p_polite, clip_mod.build_clipboard_system_prompt('polite', dest='en'))

        ja_pack = gp_mod.GamePack('ja_only', {
            'meta': {'id': 'ja_only', 'name': 'JA', 'src_lang': 'ja'},
            'terms': {'キボ': '奇波'},
        })
        rev_en = clip_mod.build_reverse_glossary(pack=ja_pack, target_lang='en')
        self.assertNotIn('奇波', rev_en)
        self.assertEqual(rev_en.get('暴击率'), 'Crit Rate')

        cfg = {
            'src_lang': 'en',
            'translation_mode': 'online',
            'translation_source': 'ai',
            'ai_use_glossary': True,
            'ai_disable_thinking': True,
            'clipboard_tone': 'casual',
            'clipboard_src_lang': 'zh-CN',
            'clipboard_dest_lang': 'ja',
            'ai': {
                'base_url': 'https://api.deepseek.com/v1',
                'api_key': 'sk-test-mock',
                'model': 'deepseek-flash',
            },
        }
        calls = []

        def _fake_post(url, json=None, headers=None, timeout=None, stream=False):
            calls.append(dict(json or {}))
            return _mock_http_resp({
                'choices': [{'message': {'content': 'one more run?'}, 'finish_reason': 'stop'}],
            })

        with patch.object(clip_mod._session, 'post', side_effect=_fake_post):
            res = clip_mod.translate_clipboard_text('再来一把？', cfg=cfg, reverse_glossary={})

        self.assertTrue(res['ok'])
        self.assertEqual(res['dest_lang'], 'en')
        self.assertEqual(res['translated'], 'one more run?')
        self.assertIn('sec, brb', calls[0]['messages'][0]['content'])

        # 回显仅在 (en, zh-CN) 命中
        self.assertEqual(
            clip_mod.lookup_clipboard_echo('one more run?', src_lang='en', dest_lang='zh-CN'),
            '再来一把？',
        )
        self.assertIsNone(
            clip_mod.lookup_clipboard_echo('one more run?', src_lang='ja', dest_lang='zh-CN')
        )

    def test_pack_builder_english_prompts_and_build(self):
        prompt, pid, _ = pb_mod.build_external_pack_prompt('Elden Ring', src_lang='en', dest_lang='zh-CN')
        self.assertIn('en -> zh-CN', prompt)
        self.assertIn('EN/ZH', prompt)
        self.assertTrue(pid)

        s1 = _mock_http_resp({'choices': [{'message': {'content': json.dumps({
            'orig_title': 'Demo RPG',
            'zh_title': '演示物语',
            'suggested_id': 'demo_rpg_en',
            'genre': 'Action RPG',
            'archetype': 'rpg_action',
            'familiarity': 'high',
        }, ensure_ascii=False)}}]})
        s2 = _mock_http_resp({'choices': [{'message': {'content': json.dumps({
            'terms': {'Starlight Blade': '星光之刃', 'Guild Hall': '公会大厅'}
        }, ensure_ascii=False)}}]})
        s3 = _mock_http_resp({'choices': [{'message': {'content': json.dumps({
            'entries': [{'category': 'ui', 'src': 'Return to Title', 'dst': '返回标题'}]
        }, ensure_ascii=False)}}]})

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch('foxo.pack_builder._session.post', side_effect=[s1, s2, s3]) as mock_post:
                res = pb_mod.build_game_pack_with_ai(
                    game_name='Demo RPG',
                    ai_cfg={'base_url': 'https://api.deepseek.com', 'api_key': 'sk-mock', 'model': 'deepseek-flash'},
                    translation_source='ai',
                    tier='core',
                    src_lang='en',
                    dest_lang='zh-CN',
                    packs_dir=tmpdir,
                )
            self.assertEqual(res['pack_id'], 'demo_rpg_en')
            self.assertEqual(mock_post.call_count, 3)
            self.assertIn('English-to-Simplified-Chinese', mock_post.call_args_list[0].kwargs['json']['messages'][0]['content'])
            self.assertIn('EN-to-ZH-CN', mock_post.call_args_list[1].kwargs['json']['messages'][0]['content'])
            with open(os.path.join(tmpdir, 'demo_rpg_en.json'), 'r', encoding='utf-8') as f:
                saved = json.load(f)
            self.assertEqual(saved['meta']['src_lang'], 'en')


if __name__ == '__main__':
    unittest.main()
