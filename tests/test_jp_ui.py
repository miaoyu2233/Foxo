"""Regression tests for optional Japanese UI models and short numeric terms."""

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from foxo import ocr_models
from foxo.config import config
from foxo.game_pack import GamePack


class NumericTerms(unittest.TestCase):
    def test_order_repeated_slots_fixed_digits_and_reindex(self):
        pack = GamePack('sample', {'terms': {
            '第2章 残り{0}/{1}回': '第二章 共{1}次，剩余{0}次',
            '残り{0}回（{0}）': '剩余{0}次',
        }})
        self.assertEqual(pack.match('第2章 残り3/12回', allow_fuzzy=False), '第二章 共12次，剩余3次')
        self.assertIsNone(pack.match_term('第3章 残り3/12回'))
        self.assertEqual(pack.match_term('残り3回（3）'), '剩余3次')
        self.assertIsNone(pack.match_term('残り3回（4）'))
        pack.add_term('残り{0}秒', '剩余{0}秒')
        self.assertEqual(pack.match_term('残り12.5秒'), '剩余12.5秒')
        pack.remove_term('残り{0}秒')
        self.assertIsNone(pack.match_term('残り12.5秒'))

    def test_no_number_only_ambiguous_or_unbound_substitutions(self):
        pack = GamePack('sample', {'terms': {
            '{0}/{1}': '{1}/{0}', '{0}の{1}': '{1}的{0}',
            '残り{0}回': '剩余{0}次', '残り{1}回': '还有{1}次',
            '獲得{0}枚': '获得{1}张', '残り5回': '还剩五次',
        }})
        for text in ('0/0', '3の4', '残り4回', '獲得8枚'):
            self.assertIsNone(pack.match_term(text))
        self.assertEqual(pack.match_term('残り5回'), '还剩五次')

    def test_literal_entry_precedes_numeric_term(self):
        pack = GamePack('sample', {'terms': {'残り{0}回': '剩余{0}次'},
                                   'entries': [{'src': '残り0回', 'dst': '次数已用尽'}]})
        self.assertEqual(pack.match('残り0回'), '次数已用尽')


class JapaneseRecognizers(unittest.TestCase):
    def test_selection_digest_invalidation_and_language(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(
            config, ocr_jp_ui_model='default', ocr_rapid_jp_model=True, src_lang='ja'
        ), patch.object(ocr_models, '_iter_ocr_model_dirs', return_value=[root]), patch.dict(
            ocr_models.JP_UI_MODELS, {'ja_ui': ('jp.onnx', hashlib.sha256(b'model').hexdigest())}
        ):
            path = Path(root) / 'jp.onnx'
            self.assertIsNone(ocr_models.get_jp_ui_model_path())
            config['ocr_jp_ui_model'] = 'ja_ui'
            self.assertIsNone(ocr_models.get_jp_ui_model_path())
            path.write_bytes(b'model')
            self.assertEqual(ocr_models.get_jp_ui_model_path(), str(path))
            config['src_lang'] = 'en'
            self.assertIsNone(ocr_models.get_jp_ui_model_path())
            config['src_lang'] = 'ja'
            config['ocr_rapid_jp_model'] = False
            self.assertIsNone(ocr_models.get_jp_ui_model_path())
            config['ocr_rapid_jp_model'] = True
            path.write_bytes(b'truncated')
            self.assertIsNone(ocr_models.get_jp_ui_model_path())

    def test_recognizer_switch_and_load_failure_preserve_detector_and_dictionary(self):
        from foxo import worker
        worker.reset_ocr_engine()
        self.addCleanup(worker.reset_ocr_engine)
        with patch.dict(config, use_directml=False, ocr_rapid_jp_model=True), \
             patch.object(worker, 'get_japan_rec_model_paths', return_value=('mobile.onnx', 'mobile.txt')), \
             patch.object(worker, 'get_v5_det_model_path', return_value='det.onnx'), \
             patch.object(worker, 'get_jp_ui_model_path', return_value='medium.onnx') as selected, \
             patch('rapidocr_onnxruntime.RapidOCR', side_effect=[MagicMock(), ValueError(), MagicMock()]) as load:
            first = worker._get_ocr()
            self.assertIs(worker._get_ocr(), first)
            self.assertEqual(load.call_args.kwargs['rec_model_path'], 'medium.onnx')
            self.assertNotIn('rec_keys_path', load.call_args.kwargs)
            selected.return_value = 'server.onnx'
            second = worker._get_ocr()
            self.assertIsNot(first, second)
            self.assertIs(worker._get_ocr(), second)
            self.assertEqual(load.call_count, 3)
            self.assertEqual(load.call_args.kwargs['det_model_path'], 'det.onnx')
            self.assertEqual(load.call_args.kwargs['rec_model_path'], 'mobile.onnx')
            self.assertEqual(load.call_args.kwargs['rec_keys_path'], 'mobile.txt')
