"""Regression tests for optional Japanese UI models, built-in downloads, and short numeric terms."""

import hashlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import zipfile

from foxo import ocr_models
from foxo.config import config
from foxo.game_pack import GamePack


def _make_zip_bytes(entries: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


class _FakeResponse:
    def __init__(self, payload: bytes, status_code: int = 200, content_length=None):
        self._payload = payload
        self.status_code = status_code
        cl = len(payload) if content_length is None else content_length
        self.headers = {'content-length': str(cl)} if cl is not None else {}

    def iter_content(self, chunk_size=65536):
        for i in range(0, len(self._payload), chunk_size):
            yield self._payload[i:i + chunk_size]

    def close(self):
        pass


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
    def test_explicit_reset_rechecks_replaced_model_with_same_metadata(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(
            config, ocr_jp_ui_model='ja_ui', ocr_rapid_jp_model=True, src_lang='ja'
        ), patch.object(ocr_models, '_iter_ocr_model_dirs', return_value=[root]), patch.dict(
            ocr_models.JP_UI_MODELS, {'ja_ui': ('jp.onnx', hashlib.sha256(b'model').hexdigest())}
        ):
            self.addCleanup(ocr_models.invalidate_ocr_model_cache)
            path = Path(root) / 'jp.onnx'
            path.write_bytes(b'model')
            old = path.stat()
            self.assertEqual(ocr_models.get_jp_ui_model_path(), str(path))
            path.write_bytes(b'other')
            os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))
            ocr_models.invalidate_ocr_model_cache()
            self.assertIsNone(ocr_models.get_jp_ui_model_path())

    def test_selection_digest_invalidation_and_language(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(
            config, ocr_jp_ui_model='default', ocr_rapid_jp_model=True, src_lang='ja'
        ), patch.object(ocr_models, '_iter_ocr_model_dirs', return_value=[root]), patch.dict(
            ocr_models.JP_UI_MODELS, {'ja_ui': ('jp.onnx', hashlib.sha256(b'model').hexdigest())}
        ):
            self.addCleanup(ocr_models.invalidate_ocr_model_cache)
            path = Path(root) / 'jp.onnx'
            self.assertIsNone(ocr_models.get_jp_ui_model_path())
            self.assertFalse(ocr_models.is_jp_ui_model_downloaded('ja_ui'))
            config['ocr_jp_ui_model'] = 'ja_ui'
            self.assertIsNone(ocr_models.get_jp_ui_model_path())
            path.write_bytes(b'model')
            self.assertEqual(ocr_models.get_jp_ui_model_path(), str(path))
            self.assertTrue(ocr_models.is_jp_ui_model_downloaded('ja_ui'))
            config['src_lang'] = 'en'
            self.assertIsNone(ocr_models.get_jp_ui_model_path())
            # Independent of src_lang so UI can still show verified download status
            self.assertTrue(ocr_models.is_jp_ui_model_downloaded('ja_ui'))
            config['src_lang'] = 'ja'
            config['ocr_rapid_jp_model'] = False
            self.assertIsNone(ocr_models.get_jp_ui_model_path())
            config['ocr_rapid_jp_model'] = True
            path.write_bytes(b'truncated')
            self.assertIsNone(ocr_models.get_jp_ui_model_path())
            self.assertFalse(ocr_models.is_jp_ui_model_downloaded('ja_ui'))

    def test_download_jp_ui_model_verifies_zip_and_inner_onnx_sha256(self):
        onnx_bytes = b'fake-onnx-model-weights-v6-medium'
        onnx_sha = hashlib.sha256(onnx_bytes).hexdigest()
        zip_bytes = _make_zip_bytes({'jp_test.onnx': onnx_bytes, 'NOTICE.txt': b'Apache-2.0'})
        zip_sha = hashlib.sha256(zip_bytes).hexdigest()
        bad_zip_bytes = _make_zip_bytes({'jp_test.onnx': b'tampered'})

        meta_override = {
            'ja_ui': {
                'filename': 'jp_test.onnx',
                'sha256': onnx_sha,
                'asset_name': 'jp_test.zip',
                'asset_sha256': zip_sha,
                'asset_size': len(zip_bytes),
                'url': 'https://example.invalid/jp_test.zip',
                'label': 'PP-OCRv6 medium',
            }
        }
        progress_calls = []

        with tempfile.TemporaryDirectory() as root, \
             patch.object(ocr_models, '_iter_ocr_model_dirs', return_value=[root]), \
             patch.dict(ocr_models.JP_UI_MODELS, {'ja_ui': ('jp_test.onnx', onnx_sha)}), \
             patch.dict(ocr_models.JP_UI_MODEL_META, meta_override), \
             patch.object(ocr_models, 'get_jp_ui_model_urls',
                          return_value=('https://mirror.invalid/a.zip', 'https://direct.invalid/a.zip')), \
             patch('foxo.ocr_models.requests.get',
                   side_effect=[_FakeResponse(bad_zip_bytes), _FakeResponse(zip_bytes)]) as mock_get:
            self.addCleanup(ocr_models.invalidate_ocr_model_cache)
            out_path = ocr_models.download_jp_ui_model(
                'ja_ui',
                dest_dir=root,
                progress_cb=lambda cur, tot: progress_calls.append((cur, tot)),
            )
            self.assertEqual(mock_get.call_count, 2)
            self.assertEqual(out_path, os.path.join(root, 'jp_test.onnx'))
            self.assertEqual(Path(out_path).read_bytes(), onnx_bytes)
            self.assertTrue(ocr_models.is_jp_ui_model_downloaded('ja_ui'))
            self.assertTrue(progress_calls)
            # Only final ONNX exists; no NOTICE.txt or temp files left behind
            self.assertEqual(os.listdir(root), ['jp_test.onnx'])

    def test_download_jp_ui_model_cleans_up_on_inner_sha_mismatch(self):
        wrong_onnx_bytes = b'wrong-inner-onnx-content'
        expected_onnx_sha = hashlib.sha256(b'expected-inner-onnx-content').hexdigest()
        zip_bytes = _make_zip_bytes({'jp_test.onnx': wrong_onnx_bytes})
        zip_sha = hashlib.sha256(zip_bytes).hexdigest()

        meta_override = {
            'ja_ui': {
                'filename': 'jp_test.onnx',
                'sha256': expected_onnx_sha,
                'asset_name': 'jp_test.zip',
                'asset_sha256': zip_sha,
                'asset_size': len(zip_bytes),
                'url': 'https://example.invalid/jp_test.zip',
                'label': 'PP-OCRv6 medium',
            }
        }
        with tempfile.TemporaryDirectory() as root, \
             patch.dict(ocr_models.JP_UI_MODELS, {'ja_ui': ('jp_test.onnx', expected_onnx_sha)}), \
             patch.dict(ocr_models.JP_UI_MODEL_META, meta_override), \
             patch.object(ocr_models, 'get_jp_ui_model_urls', return_value=('https://direct.invalid/a.zip',)), \
             patch('foxo.ocr_models.requests.get', return_value=_FakeResponse(zip_bytes)):
            self.addCleanup(ocr_models.invalidate_ocr_model_cache)
            with self.assertRaises(RuntimeError):
                ocr_models.download_jp_ui_model('ja_ui', dest_dir=root)
            self.assertEqual(os.listdir(root), [])

    def test_download_jp_ui_model_rejects_oversize_and_cleans_temp(self):
        oversize = b'0' * 128
        meta_override = {
            'ja_ui': {
                'filename': 'jp_test.onnx',
                'sha256': hashlib.sha256(oversize).hexdigest(),
                'asset_name': 'jp_test.zip',
                'asset_sha256': hashlib.sha256(oversize).hexdigest(),
                'asset_size': len(oversize),
                'url': 'https://example.invalid/jp_test.zip',
                'label': 'PP-OCRv6 medium',
            }
        }
        with tempfile.TemporaryDirectory() as root, \
             patch.object(ocr_models, 'JP_UI_MODEL_MAX_BYTES', 64), \
             patch.dict(ocr_models.JP_UI_MODELS, {'ja_ui': ('jp_test.onnx', meta_override['ja_ui']['sha256'])}), \
             patch.dict(ocr_models.JP_UI_MODEL_META, meta_override), \
             patch.object(ocr_models, 'get_jp_ui_model_urls', return_value=('https://direct.invalid/a.zip',)), \
             patch('foxo.ocr_models.requests.get', return_value=_FakeResponse(oversize, content_length=0)):
            with self.assertRaises(RuntimeError):
                ocr_models.download_jp_ui_model('ja_ui', dest_dir=root)
            self.assertEqual(os.listdir(root), [])

    def test_recognizer_switch_and_load_failure_preserve_detector_and_dictionary(self):
        from foxo import worker
        worker.reset_ocr_engine()
        self.addCleanup(worker.reset_ocr_engine)
        with patch.dict(config, src_lang='ja', use_directml=False, ocr_rapid_jp_model=True), \
             patch.object(worker, 'get_japan_rec_model_paths', return_value=('mobile.onnx', 'mobile.txt')) as probe, \
             patch.object(worker, 'get_v5_det_model_path', return_value='det.onnx'), \
             patch.object(worker, 'get_jp_ui_model_path', return_value='medium.onnx') as selected, \
             patch('rapidocr_onnxruntime.RapidOCR', side_effect=[MagicMock(), ValueError(), MagicMock()]) as load:
            first = worker._get_ocr()
            self.assertIs(worker._get_ocr(), first)
            probe.assert_called_once_with()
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

    def test_default_selects_bundled_v6_fp16_only_on_dml_ja_and_v5_mobile_always_none(self):
        fake_bytes = b'bundled-v6-fp16-model'
        fake_sha = hashlib.sha256(fake_bytes).hexdigest()
        with tempfile.TemporaryDirectory() as root, \
             patch.dict(config, ocr_jp_ui_model='default', ocr_rapid_jp_model=True, src_lang='ja', use_directml=True), \
             patch.object(ocr_models, '_iter_ocr_model_dirs', return_value=[root]), \
             patch.object(ocr_models, 'V6_FP16_MODEL_SHA256', fake_sha), \
             patch.object(ocr_models, 'is_directml_available', return_value=True):
            self.addCleanup(ocr_models.invalidate_ocr_model_cache)
            v6_path = Path(root) / ocr_models.V6_FP16_MODEL_FILENAME
            # Missing file -> returns None cleanly (falls back to v5 mobile)
            self.assertFalse(ocr_models.is_v6_fp16_model_ready())
            self.assertIsNone(ocr_models.get_jp_ui_model_path())

            # Valid file + DirectML + ja -> returns bundled V6 FP16 path
            v6_path.write_bytes(fake_bytes)
            self.assertTrue(ocr_models.is_v6_fp16_model_ready())
            self.assertEqual(ocr_models.get_jp_ui_model_path(use_dml=True), str(v6_path))
            self.assertEqual(ocr_models.get_jp_ui_model_path(), str(v6_path))

            # CPU mode (use_dml=False or use_directml=False) -> always None (falls back to v5 mobile)
            self.assertIsNone(ocr_models.get_jp_ui_model_path(use_dml=False))
            config['use_directml'] = False
            self.assertIsNone(ocr_models.get_jp_ui_model_path())
            config['use_directml'] = True

            # Non-Japanese -> None
            config['src_lang'] = 'en'
            self.assertIsNone(ocr_models.get_jp_ui_model_path(use_dml=True))
            config['src_lang'] = 'ja'

            # Explicit v5_mobile -> always None even on DirectML
            config['ocr_jp_ui_model'] = 'v5_mobile'
            self.assertIsNone(ocr_models.get_jp_ui_model_path(use_dml=True))
            config['ocr_jp_ui_model'] = 'default'

            # Corrupt file -> None
            v6_path.write_bytes(b'corrupted-bytes')
            ocr_models.invalidate_ocr_model_cache()
            self.assertFalse(ocr_models.is_v6_fp16_model_ready())
            self.assertIsNone(ocr_models.get_jp_ui_model_path(use_dml=True))

    def test_v6_fp16_non_finite_circuit_breaker_falls_back_and_retries_on_v5_mobile(self):
        import numpy as np
        from foxo import worker

        worker.reset_ocr_engine()
        self.addCleanup(worker.reset_ocr_engine)

        class _FakeDecode:
            character = [' ', 'a']
            def __call__(self, preds, return_word_box=False, **kwargs):
                return [('画面設定', 0.99)]

        v6_model = MagicMock()
        v6_model.text_rec = MagicMock()
        v6_model.text_rec.postprocess_op = _FakeDecode()
        v6_model.auto_text_det = None  # force direct ocr_model(...) call

        def _v6_call(_img, **_kw):
            nan_preds = np.full((1, 4, 2), np.nan, dtype=np.float32)
            v6_model.text_rec.postprocess_op(nan_preds)
            return [], 0.0

        v6_model.side_effect = _v6_call

        v5_model = MagicMock()
        v5_model.text_rec = MagicMock()
        v5_model.text_rec.postprocess_op = _FakeDecode()
        v5_model.auto_text_det = None
        v5_model.return_value = ([([[10, 10], [80, 10], [80, 30], [10, 30]], '画面設定', 0.98)], 0.01)

        img = np.zeros((120, 200, 3), dtype=np.uint8)
        v6_path = f'/fake/{ocr_models.V6_FP16_MODEL_FILENAME}'
        with patch.dict(config, use_directml=True, ocr_rapid_jp_model=True, ocr_jp_ui_model='default', src_lang='ja'), \
             patch.object(worker, '_should_use_winrt', return_value=False), \
             patch.object(worker, 'is_directml_available', return_value=True), \
             patch.object(worker, 'get_japan_rec_model_paths', return_value=('mobile.onnx', 'mobile.txt')), \
             patch.object(worker, 'get_v5_det_model_path', return_value='det.onnx'), \
             patch.object(worker, 'get_jp_ui_model_path', return_value=v6_path), \
             patch('rapidocr_onnxruntime.RapidOCR', side_effect=[v6_model, v5_model]) as load:
            res, _scale = worker._run_ocr_on_image(img, 'ja', 'fullscreen')
            self.assertEqual(len(res), 1)
            self.assertEqual(res[0][1], '画面設定')
            self.assertTrue(worker.is_v6_fp16_runtime_fallback_active())
            self.assertEqual(worker.get_active_jp_rec_kind(), 'v5_mobile')
            self.assertEqual(load.call_count, 2)
            self.assertEqual(load.call_args_list[0].kwargs['rec_model_path'], v6_path)
            self.assertEqual(load.call_args_list[1].kwargs['rec_model_path'], 'mobile.onnx')

    def test_warmup_ocr_engine_emits_monotonic_progress_callbacks(self):
        import numpy as np
        from foxo import worker

        worker.reset_ocr_engine()
        self.addCleanup(worker.reset_ocr_engine)

        fake_sess = MagicMock()
        fake_sess.active_provider = 'DmlExecutionProvider'
        fake_sess.return_value = [np.zeros((1, 4, 2), dtype=np.float32)]
        fake_ocr = MagicMock()
        fake_ocr._foxo_is_v6_fp16 = True
        fake_ocr.text_rec = MagicMock()
        fake_ocr.text_rec.session = fake_sess

        events = []
        with patch.dict(config, use_directml=True, src_lang='ja'), \
             patch.object(worker, '_should_use_winrt', return_value=False), \
             patch.object(worker, 'is_directml_available', return_value=True), \
             patch.object(worker, '_get_ocr', return_value=fake_ocr):
            ok = worker.warmup_ocr_engine(progress_cb=lambda s, t, st: events.append((s, t, st)))
            self.assertTrue(ok)

        self.assertEqual(events[0], (0, 7, 'load'))
        self.assertEqual(events[-1], (7, 7, 'done'))
        steps = [s for s, _t, _st in events]
        self.assertEqual(steps, [0, 1, 2, 3, 4, 5, 6, 7])
        self.assertTrue(all(t == 7 for _s, t, _st in events))
        self.assertEqual(fake_sess.call_count, 6)

