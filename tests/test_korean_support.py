"""PC 端韩语 -> 简体中文 (ko -> zh-CN) 核心能力单元测试（全 Mock，零真实 API 与落盘污染）"""

import hashlib
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np

from foxo import clipboard_translate as clip_mod
from foxo import config as config_mod
from foxo import game_pack as gp_mod
from foxo import ocr_layout as layout_mod
from foxo import ocr_models as models_mod
from foxo import ocr_winrt as winrt_mod
from foxo import pack_builder as pb_mod
from foxo import text_filter as filter_mod
from foxo import translation as trans_mod
from foxo import worker as worker_mod
from foxo.config import config


def _make_winrt_word(text, x, y=10.0, w=None, h=20.0):
    width = float(w if w is not None else max(12.0, len(text) * 14.0))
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


class TestKoreanConfigAndDict(unittest.TestCase):
    def test_load_config_allows_ja_and_ko_only(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            for raw_lang, expected in (('ko', 'ko'), ('ja', 'ja'), ('fr', 'ja'), ('', 'ja')):
                with open(cfg_path, 'w', encoding='utf-8') as f:
                    json.dump({'src_lang': raw_lang, 'dest_lang': 'en'}, f)
                with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                    loaded = config_mod.load_config()
                self.assertEqual(loaded['src_lang'], expected)
                self.assertEqual(loaded['dest_lang'], 'zh-CN')

    def test_bundled_game_dict_ko_valid_and_selectable(self):
        dict_path = os.path.join(config_mod.DATA_DIR, 'game_dict_ko.json')
        self.assertTrue(os.path.isfile(dict_path))
        with open(dict_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        self.assertIsInstance(data, dict)
        self.assertGreaterEqual(len(data), 200)
        self.assertEqual(data['확인'], '确认')
        self.assertEqual(data['설정'], '设置')
        self.assertEqual(data['공격력'], '攻击力')
        self.assertEqual(data['게임으로 돌아가기'], '返回游戏')

        self.assertIs(config_mod.get_general_dict('ko'), config_mod.game_dict_ko)
        self.assertIs(config_mod.get_general_dict('ja'), config_mod.game_dict)

    def test_kr_pack_not_bundled_in_fy_repo(self):
        bundled_kr = os.path.join(config_mod.DATA_DIR, 'packs', 'azur_promilia_kr.json')
        self.assertFalse(os.path.exists(bundled_kr))


class TestKoreanOcrModelsAndRouting(unittest.TestCase):
    def setUp(self):
        self._orig_cfg = dict(config)
        worker_mod.reset_ocr_engine()

    def tearDown(self):
        config.clear()
        config.update(self._orig_cfg)
        worker_mod.reset_ocr_engine()

    def test_bundled_korean_ocr_models_present_and_verified(self):
        ko_onnx, ko_dict = models_mod.get_korean_rec_model_paths()
        ko_fp16 = models_mod.get_korean_rec_fp16_path()
        self.assertTrue(models_mod.is_korean_rec_model_ready())
        self.assertIsNotNone(ko_onnx)
        self.assertIsNotNone(ko_fp16)
        self.assertIsNotNone(ko_dict)

        def _sha256(path):
            h = hashlib.sha256()
            with open(path, 'rb') as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(chunk)
            return h.hexdigest().lower()

        self.assertEqual(_sha256(ko_onnx), models_mod.KOREAN_REC_ONNX_SHA256)
        self.assertEqual(_sha256(ko_fp16), models_mod.KOREAN_REC_FP16_ONNX_SHA256)
        self.assertEqual(_sha256(ko_dict), models_mod.KOREAN_DICT_SHA256)

    def test_get_ocr_korean_directml_and_cpu_skips_ja_models_and_cp932_filter(self):
        created_kwargs = []

        class _FakeRapidOCR:
            def __init__(self, **kwargs):
                created_kwargs.append(dict(kwargs))
                self.text_rec = SimpleNamespace(
                    rec_batch_num=6,
                    postprocess_op=SimpleNamespace(character=['', '가', '나'] + ['a'] * 11945),
                )

        config['src_lang'] = 'ko'
        config['use_directml'] = True
        config['ocr_directml_fp16'] = True
        config['ocr_jp_ui_model'] = 'default'

        with patch('rapidocr_onnxruntime.RapidOCR', _FakeRapidOCR), \
             patch.object(worker_mod, '_ensure_ort_patched', return_value=True), \
             patch.object(worker_mod, 'is_directml_available', return_value=True), \
             patch.object(worker_mod, 'get_v5_det_model_path', return_value='/models/ch_PP-OCRv5_det_mobile.onnx'), \
             patch.object(worker_mod, 'get_korean_rec_model_paths', return_value=('/models/korean_PP-OCRv5_rec_mobile.onnx', '/models/ppocrv5_korean_dict.txt')), \
             patch.object(worker_mod, 'get_korean_rec_fp16_path', return_value='/models/korean_PP-OCRv5_rec_mobile_fp16.onnx'), \
             patch.object(worker_mod, 'get_jp_ui_model_path', side_effect=AssertionError('must not probe JP UI model in ko mode')):
            m_dml = worker_mod._get_ocr()

        self.assertEqual(len(created_kwargs), 1)
        self.assertEqual(created_kwargs[0]['det_model_path'], '/models/ch_PP-OCRv5_det_mobile.onnx')
        self.assertEqual(created_kwargs[0]['rec_model_path'], '/models/korean_PP-OCRv5_rec_mobile_fp16.onnx')
        self.assertEqual(created_kwargs[0]['rec_keys_path'], '/models/ppocrv5_korean_dict.txt')
        self.assertFalse(isinstance(m_dml.text_rec.postprocess_op, worker_mod._LangFilteredCTCDecode))
        self.assertFalse(getattr(m_dml, '_foxo_is_v6_fp16', False))

        # CPU 模式应使用 FP32 韩文模型（CPU 上更快）
        config['use_directml'] = False
        with patch('rapidocr_onnxruntime.RapidOCR', _FakeRapidOCR), \
             patch.object(worker_mod, '_ensure_ort_patched', return_value=True), \
             patch.object(worker_mod, 'is_directml_available', return_value=False), \
             patch.object(worker_mod, 'get_v5_det_model_path', return_value='/models/ch_PP-OCRv5_det_mobile.onnx'), \
             patch.object(worker_mod, 'get_korean_rec_model_paths', return_value=('/models/korean_PP-OCRv5_rec_mobile.onnx', '/models/ppocrv5_korean_dict.txt')), \
             patch.object(worker_mod, 'get_korean_rec_fp16_path', return_value='/models/korean_PP-OCRv5_rec_mobile_fp16.onnx'):
            m_cpu = worker_mod._get_ocr()

        self.assertEqual(len(created_kwargs), 2)
        self.assertEqual(created_kwargs[1]['rec_model_path'], '/models/korean_PP-OCRv5_rec_mobile.onnx')
        self.assertIsNot(m_cpu, m_dml)

        # 切回 ja 后必须触发重建并安装日文 CTC 过滤
        config['src_lang'] = 'ja'
        with patch('rapidocr_onnxruntime.RapidOCR', _FakeRapidOCR), \
             patch.object(worker_mod, '_ensure_ort_patched', return_value=True), \
             patch.object(worker_mod, 'is_directml_available', return_value=False), \
             patch.object(worker_mod, 'get_jp_ui_model_path', return_value=None), \
             patch.object(worker_mod, 'get_v5_det_model_path', return_value='/models/ch_PP-OCRv5_det_mobile.onnx'), \
             patch.object(worker_mod, 'get_japan_rec_model_paths', return_value=('/models/ch_PP-OCRv5_rec_mobile.onnx', '/models/ppocrv5_dict.txt')):
            m_ja = worker_mod._get_ocr()

        self.assertEqual(len(created_kwargs), 3)
        self.assertEqual(created_kwargs[2]['rec_model_path'], '/models/ch_PP-OCRv5_rec_mobile.onnx')
        self.assertIsInstance(m_ja.text_rec.postprocess_op, worker_mod._LangFilteredCTCDecode)

    def test_should_use_winrt_korean_routing(self):
        config['ocr_engine'] = 'auto'
        config['use_directml'] = True
        with patch.object(worker_mod, 'is_directml_available', return_value=True), \
             patch.object(worker_mod, 'is_korean_rec_model_ready', return_value=True):
            self.assertFalse(worker_mod._should_use_winrt('ko'))

        fake_winrt = SimpleNamespace(has_language=lambda lang: lang == 'ko')
        config['ocr_engine'] = 'winrt'
        with patch.object(worker_mod, '_HAS_WINRT_OCR', True), \
             patch.object(worker_mod, '_winrt_ocr', fake_winrt):
            self.assertTrue(worker_mod._should_use_winrt('ko'))

        config['ocr_engine'] = 'auto'
        config['use_directml'] = False
        with patch.object(worker_mod, '_HAS_WINRT_OCR', True), \
             patch.object(worker_mod, '_winrt_ocr', fake_winrt):
            self.assertTrue(worker_mod._should_use_winrt('ko'))

    def test_foxo_spec_whitelists_korean_models(self):
        spec_path = os.path.join(config_mod.BUNDLE_DIR, 'foxo.spec')
        with open(spec_path, 'r', encoding='utf-8') as f:
            content = f.read()
        self.assertIn('korean_PP-OCRv5_rec_mobile.onnx', content)
        self.assertIn('korean_PP-OCRv5_rec_mobile_fp16.onnx', content)
        self.assertIn('ppocrv5_korean_dict.txt', content)


class TestKoreanWinrtTextFilterAndLayout(unittest.TestCase):
    def test_winrt_join_preserves_korean_spaces_and_keeps_ja_tight(self):
        ko_words = [
            _make_winrt_word('게임으로', 10, w=56),
            _make_winrt_word('돌아가기', 76, w=56),
        ]
        self.assertEqual(winrt_mod._join_ocr_words(ko_words), '게임으로 돌아가기')

        ko_num = [
            _make_winrt_word('보상', 10, w=28),
            _make_winrt_word('120개', 48, w=40),
        ]
        self.assertEqual(winrt_mod._join_ocr_words(ko_num), '보상 120개')

        ja_words = [
            _make_winrt_word('ゲーム', 10, w=42),
            _make_winrt_word('開始', 54, w=28),
        ]
        self.assertEqual(winrt_mod._join_ocr_words(ja_words), 'ゲーム開始')

        # 正常韩文词间距（10px / 20px = 0.50 * line_h）不得被误拆成两个独立按钮
        groups = winrt_mod._split_ocr_line_words(ko_words)
        self.assertEqual(len(groups), 1)

    def test_winrt_resolve_language_tag_ko(self):
        with patch.object(winrt_mod, 'get_available_languages', return_value=['en-US', 'ja', 'ko-KR']):
            self.assertEqual(winrt_mod.resolve_language_tag('ko'), 'ko-KR')

    def test_text_filter_korean_accept_reject_clean_and_echo(self):
        self.assertTrue(filter_mod._should_translate('확인', 'ko', 'zh-CN'))
        self.assertTrue(filter_mod._should_translate('보상 120개', 'ko', 'zh-CN'))
        self.assertTrue(filter_mod._should_translate('공격력 +15%', 'ko', 'zh-CN'))
        self.assertTrue(filter_mod._should_translate('남은 횟수 3/10회', 'ko', 'zh-CN'))
        self.assertTrue(filter_mod._should_translate('게임으로 돌아가기', 'ko', 'zh-CN'))

        self.assertFalse(filter_mod._should_translate('0000000', 'ko', 'zh-CN'))
        self.assertFalse(filter_mod._should_translate('All Rights Reserved', 'ko', 'zh-CN'))
        self.assertFalse(filter_mod._should_translate('简体中文界面提示', 'ko', 'zh-CN'))
        self.assertFalse(filter_mod._should_translate('Settings', 'ko', 'zh-CN'))

        self.assertEqual(filter_mod._clean_ocr_text('◆보상 수령', 'ko'), '보상 수령')
        self.assertEqual(filter_mod._clean_ocr_text('120개 보상', 'ko'), '120개 보상')

        self.assertTrue(filter_mod._is_untranslated_echo('게임 시작', '게임 시작', 'ko', 'zh-CN'))
        self.assertFalse(filter_mod._is_untranslated_echo('게임 시작', '开始游戏', 'ko', 'zh-CN'))
        self.assertFalse(filter_mod._is_redundant_identical_translation('설정', '설정', 'ko', 'zh-CN'))

    def test_layout_preserves_spaces_for_korean_fragments_and_paragraphs(self):
        frag_boxes = [
            ([[10, 10], [70, 10], [70, 30], [10, 30]], '게임으로'),
            ([[76, 10], [140, 10], [140, 30], [76, 30]], '돌아가기'),
        ]
        merged_row = layout_mod._merge_same_row_fragments(frag_boxes, src_lang='ko')
        self.assertEqual(len(merged_row), 1)
        self.assertEqual(merged_row[0][1], '게임으로 돌아가기')

        para_boxes = [
            ([[10, 10], [220, 10], [220, 30], [10, 30]], '적에게 공격력의 120%에'),
            ([[10, 36], [200, 36], [200, 56], [10, 56]], '해당하는 피해를 입힙니다.'),
        ]
        merged_para = layout_mod._merge_lines_into_paragraphs(para_boxes, src_lang='ko')
        self.assertEqual(len(merged_para), 1)
        self.assertEqual(merged_para[0][1], '적에게 공격력의 120%에 해당하는 피해를 입힙니다.')


class TestKoreanPackIsolationAndTranslation(unittest.TestCase):
    def setUp(self):
        self._orig_cfg = dict(config)

    def tearDown(self):
        config.clear()
        config.update(self._orig_cfg)

    def test_pack_language_isolation_without_mutating_active_pack(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ja_pack = {
                'meta': {'id': 'demo_ja', 'name': 'Demo JA', 'src_lang': 'ja', 'dest_lang': 'zh-CN'},
                'terms': {'キボ': '奇波', '공격력': '错误日包覆盖'},
                'entries': [{'category': 'skill', 'src': '攻撃力が{0}%上昇する', 'dst': '攻击力提升{0}%'}],
            }
            ko_pack = {
                'meta': {'id': 'demo_ko', 'name': 'Demo KO', 'src_lang': 'ko', 'dest_lang': 'zh-CN'},
                'terms': {'키보': '奇波', '성림자': '星临者'},
                'entries': [{'category': 'skill', 'src': '공격력이 {0}% 증가합니다.', 'dst': '攻击力提升{0}%。'}],
            }
            with open(os.path.join(tmpdir, 'demo_ja.json'), 'w', encoding='utf-8') as f:
                json.dump(ja_pack, f, ensure_ascii=False)
            with open(os.path.join(tmpdir, 'demo_ko.json'), 'w', encoding='utf-8') as f:
                json.dump(ko_pack, f, ensure_ascii=False)

            mgr = gp_mod.GamePackManager(packs_dir=tmpdir)
            config['active_game_pack'] = 'demo_ja'
            config['src_lang'] = 'ko'

            with patch.object(gp_mod, 'pack_manager', mgr):
                # 切到 ko 时不修改 active_game_pack，但 JA 包不得参与韩语查表或提示词注入
                self.assertEqual(config['active_game_pack'], 'demo_ja')
                self.assertIsNone(mgr.get_active_pack_for_lang('ko'))
                self.assertEqual(mgr.get_active_terms('ko'), {})
                self.assertIsNone(mgr.match_active('キボ', src_lang='ko'))
                # 通用词典应命中 game_dict_ko 而非 JA 包中的干扰项
                self.assertEqual(trans_mod.lookup_glossary_exact('공격력', src_lang='ko'), '攻击力')
                self.assertIsNone(trans_mod.lookup_glossary_exact('キボ', src_lang='ko'))

                # 选中 KO 包时，ko 命中 KO 包，ja 不受 KO 包污染
                config['active_game_pack'] = 'demo_ko'
                self.assertEqual(trans_mod.lookup_glossary_exact('성림자', src_lang='ko'), '星临者')
                self.assertEqual(
                    trans_mod.lookup_glossary_exact('공격력이 25% 증가합니다.', src_lang='ko'),
                    '攻击力提升25%。',
                )
                self.assertIsNone(trans_mod.lookup_glossary_exact('성림자', src_lang='ja'))

    def test_korean_ai_prompts_and_lang_maps(self):
        p_static = trans_mod.build_ai_static_system_prompt('ko', 'zh-CN', is_batch=True)
        self.assertIn('Korean', p_static)
        self.assertIn('Simplified Chinese', p_static)
        self.assertNotIn('キポ', p_static)
        self.assertEqual(p_static, trans_mod.build_ai_static_system_prompt('ko', 'zh-CN', is_batch=True))

        self.assertEqual(trans_mod.BAIDU_LANG_MAP['ko'], 'kor')
        self.assertEqual(trans_mod.DEEPL_LANG_MAP['ko'], 'KO')
        self.assertTrue(trans_mod.is_target_language('게임 시작', 'ko'))
        self.assertFalse(trans_mod.is_target_language('ゲーム開始', 'ko'))


class TestKoreanClipboardAndPackBuilder(unittest.TestCase):
    def setUp(self):
        self._orig_cfg = dict(config)
        clip_mod.clear_clipboard_echo()

    def tearDown(self):
        config.clear()
        config.update(self._orig_cfg)
        clip_mod.clear_clipboard_echo()

    def test_clipboard_follows_src_lang_ko_prompt_validation_and_echo(self):
        self.assertEqual(
            clip_mod.resolve_clipboard_target_lang({'src_lang': 'ko', 'clipboard_dest_lang': 'ja'}),
            'ko',
        )
        self.assertEqual(
            clip_mod.validate_clipboard_input('잠시만 기다려 주세요~', dest_lang='ko')[2],
            'already_korean',
        )
        ok, cleaned, code = clip_mod.validate_clipboard_input('稍微等我一下', dest_lang='ko')
        self.assertTrue(ok)
        self.assertEqual(cleaned, '稍微等我一下')
        self.assertEqual(code, '')

        p_polite = clip_mod.build_clipboard_system_prompt('polite', dest='ko')
        p_casual = clip_mod.build_clipboard_system_prompt('casual', dest='ko')
        self.assertIn('해요체', p_polite)
        self.assertIn('반말', p_casual)
        self.assertIn('Korean', p_polite)
        self.assertEqual(p_polite, clip_mod.build_clipboard_system_prompt('polite', dest='ko'))

        # 反向词库：传入 JA 包 + target_lang='ko' 时忽略 JA 包并使用 game_dict_ko
        ja_pack = gp_mod.GamePack('ja_only', {
            'meta': {'id': 'ja_only', 'name': 'JA', 'src_lang': 'ja'},
            'terms': {'キボ': '奇波'},
        })
        rev_ko = clip_mod.build_reverse_glossary(pack=ja_pack, target_lang='ko')
        self.assertNotIn('奇波', rev_ko)
        self.assertEqual(rev_ko.get('攻击力'), '공격력')

        # translate_clipboard_text 端到端 Mock（zh-CN -> ko）+ 回显隔离
        cfg = {
            'src_lang': 'ko',
            'translation_mode': 'online',
            'translation_source': 'ai',
            'ai_use_glossary': True,
            'ai_disable_thinking': True,
            'clipboard_tone': 'polite',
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
                'choices': [{'message': {'content': '잠시만요~ 키보 챙기고 갈게요!'}, 'finish_reason': 'stop'}],
            })

        with patch.object(clip_mod._session, 'post', side_effect=_fake_post):
            res = clip_mod.translate_clipboard_text(
                '等一下，我带个奇波就来',
                cfg=cfg,
                reverse_glossary={'奇波': '키보'},
            )

        self.assertTrue(res['ok'])
        self.assertEqual(res['dest_lang'], 'ko')
        self.assertEqual(res['translated'], '잠시만요~ 키보 챙기고 갈게요!')
        self.assertIn('해요체', calls[0]['messages'][0]['content'])
        self.assertIn('奇波 => 키보', calls[0]['messages'][1]['content'])

        # 回显仅在 (ko, zh-CN) 命中，不污染 (ja, zh-CN)
        self.assertEqual(
            clip_mod.lookup_clipboard_echo('잠시만요~ 키보 챙기고 갈게요!', src_lang='ko', dest_lang='zh-CN'),
            '等一下，我带个奇波就来',
        )
        self.assertIsNone(
            clip_mod.lookup_clipboard_echo('잠시만요~ 키보 챙기고 갈게요!', src_lang='ja', dest_lang='zh-CN')
        )

    def test_pack_builder_korean_prompts_and_build(self):
        prompt, pid, _ = pb_mod.build_external_pack_prompt('蓝色星原韩服', src_lang='ko', dest_lang='zh-CN')
        self.assertIn('ko -> zh-CN', prompt)
        self.assertIn('KR/ZH', prompt)
        self.assertTrue(pid)

        s1 = _mock_http_resp({'choices': [{'message': {'content': json.dumps({
            'orig_title': '아주르 프로밀리아',
            'zh_title': '蓝色星原：旅谣',
            'suggested_id': 'azur_promilia_kr_test',
            'genre': 'Action RPG',
            'archetype': 'rpg_action',
            'familiarity': 'high',
        }, ensure_ascii=False)}}]})
        s2 = _mock_http_resp({'choices': [{'message': {'content': json.dumps({
            'terms': {'키보': '奇波', '성림자': '星临者'}
        }, ensure_ascii=False)}}]})
        s3 = _mock_http_resp({'choices': [{'message': {'content': json.dumps({
            'entries': [{'category': 'ui', 'src': '게임으로 돌아가기', 'dst': '返回游戏'}]
        }, ensure_ascii=False)}}]})

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch('foxo.pack_builder._session.post', side_effect=[s1, s2, s3]) as mock_post:
                res = pb_mod.build_game_pack_with_ai(
                    game_name='蓝色星原韩服',
                    ai_cfg={'base_url': 'https://api.deepseek.com', 'api_key': 'sk-mock', 'model': 'deepseek-flash'},
                    translation_source='ai',
                    tier='core',
                    src_lang='ko',
                    dest_lang='zh-CN',
                    packs_dir=tmpdir,
                )
            self.assertEqual(res['pack_id'], 'azur_promilia_kr_test')
            self.assertEqual(mock_post.call_count, 3)
            self.assertIn('Korean-to-Simplified-Chinese', mock_post.call_args_list[0].kwargs['json']['messages'][0]['content'])
            self.assertIn('KO-to-ZH-CN', mock_post.call_args_list[1].kwargs['json']['messages'][0]['content'])
            with open(os.path.join(tmpdir, 'azur_promilia_kr_test.json'), 'r', encoding='utf-8') as f:
                saved = json.load(f)
            self.assertEqual(saved['meta']['src_lang'], 'ko')


if __name__ == '__main__':
    unittest.main()
