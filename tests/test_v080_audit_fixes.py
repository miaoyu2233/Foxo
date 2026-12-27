"""v0.8.0 PC Core & Packaging 审计 P0/P1/P2 修复回归测试"""

import json
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from foxo import __version__
from foxo import clipboard_translate as clip_mod
from foxo import game_pack as gp_mod
from foxo import ocr_layout as layout_mod
from foxo import ocr_models as om_mod
from foxo import pack_builder as pb_mod
from foxo import translation as trans_mod
from foxo import worker as worker_mod


class TestReleaseV080AuditFixes(unittest.TestCase):
    def test_version_bumped_to_0_8_0(self):
        self.assertEqual(__version__, '0.8.0')

    def test_reset_ocr_engine_non_blocking_during_warmup_and_aborts_buckets(self):
        """P0 #1: reset_ocr_engine 绝不阻塞在 _ocr_lock 上，且触发 warmup 提前终止"""
        bucket_entered = threading.Event()
        release_bucket = threading.Event()
        bucket_calls = []

        class _FakeRecSess:
            active_provider = 'DmlExecutionProvider'

            def __call__(self, arr):
                bucket_calls.append(arr.shape)
                if len(bucket_calls) == 1:
                    bucket_entered.set()
                    release_bucket.wait(timeout=3.0)
                return [np.zeros((arr.shape[0], 4, 4), dtype=np.float32)]

        class _FakeOcr:
            _foxo_is_v6_fp16 = False

            def __init__(self):
                self.text_rec = MagicMock()
                self.text_rec.session = _FakeRecSess()

            def __call__(self, *_a, **_kw):
                return [], 0.0

        fake_ocr = _FakeOcr()
        warmup_result = []

        def _run_warmup():
            with (
                patch.object(worker_mod, '_should_use_winrt', return_value=False),
                patch.object(worker_mod, 'is_directml_available', return_value=True),
                patch.object(worker_mod, '_get_ocr', return_value=fake_ocr),
            ):
                warmup_result.append(worker_mod.warmup_ocr_engine())

        t = threading.Thread(target=_run_warmup, daemon=True)
        t.start()
        self.assertTrue(bucket_entered.wait(timeout=3.0))

        # 在第 1 个分桶持有 _ocr_lock 期间调用 reset_ocr_engine 必须立刻返回（非阻塞）
        t0 = time.perf_counter()
        worker_mod.reset_ocr_engine()
        dt = time.perf_counter() - t0
        self.assertLess(dt, 0.5, f'reset_ocr_engine blocked for {dt:.2f}s')

        release_bucket.set()
        t.join(timeout=3.0)
        self.assertFalse(t.is_alive())
        self.assertEqual(warmup_result, [False])
        # 第 1 个桶结束后检测到 generation 变化，未继续编译剩余 5 个桶
        self.assertEqual(len(bucket_calls), 1)

    def test_expand_rapidocr_boxes_with_split_reraises_v6_fp16_non_finite(self):
        """P0 #2: _expand_rapidocr_boxes_with_split 二次重识别遇到 _V6Fp16NonFiniteError 必须向上抛出"""
        fake_model = MagicMock()
        fake_model.get_crop_img_list.return_value = [np.zeros((24, 120, 3), dtype=np.uint8)]
        fake_model.cal_rec_boxes.return_value = [
            ('A', 0.9, [[[0, 0], [10, 0], [10, 20], [0, 20]]], ['A'], [0.9])
        ]
        fake_model.text_rec.side_effect = worker_mod._V6Fp16NonFiniteError('nan in rerec')

        box = np.array([[0, 0], [200, 0], [200, 24], [0, 24]], dtype=np.float32)
        seg_box = [[0, 0], [80, 0], [80, 24], [0, 24]]
        crop_box = [[0, 0], [90, 0], [90, 24], [0, 24]]
        img = np.zeros((48, 240, 3), dtype=np.uint8)

        with patch.object(
            worker_mod,
            '_split_dense_horizontal_box',
            return_value=[(seg_box, 'イベント', 0.95, True, crop_box)],
        ):
            with self.assertRaises(worker_mod._V6Fp16NonFiniteError):
                worker_mod._expand_rapidocr_boxes_with_split(
                    fake_model, img, [box], [('イベント漫遊', 0.95, True)], 0.45, src_lang='ja'
                )

    def test_local_llm_strategy_forces_single_concurrency_and_rfc1918(self):
        """P0 #3 + P2 #10: 本地/局域网 URL 强制单路并发 + 大分片，并严格区分 RFC1918 与伪造域名"""
        for local_url in (
            'http://127.0.0.1:1234/v1',
            'http://localhost:11434/v1',
            'http://192.168.1.50:1234/v1',
            'http://10.0.0.8:11434/v1',
            'http://172.16.5.9:1234/v1',
        ):
            self.assertTrue(trans_mod.is_local_ai_url(local_url))
            turbo, chunk_sz, long_len, max_conc = trans_mod.resolve_ai_chunk_strategy(
                local_url, 'local-model', turbo_mode=True, batch_limit=12, turbo_chunk_size=6, max_concurrency=8
            )
            self.assertTrue(turbo)
            self.assertEqual(max_conc, 1)
            self.assertGreaterEqual(chunk_sz, 18)
            self.assertGreaterEqual(long_len, 120)

        self.assertFalse(trans_mod.is_local_ai_url('http://192.168.1.50.evil.com:1234/v1'))
        self.assertFalse(trans_mod.is_local_ai_url('https://api.deepseek.com/v1'))

    def test_detect_local_ai_service_rejects_http_404_500_listeners(self):
        """P1 #5: 端口返回 HTTP 404/500 时不得误判为正在运行的 LM Studio / Ollama"""
        resp_404 = MagicMock()
        resp_404.status_code = 404
        resp_404.json.return_value = {'error': 'not found'}
        resp_404.close.return_value = None

        with patch.object(trans_mod._session, 'get', return_value=resp_404):
            res_lms = trans_mod.detect_local_ai_service('lmstudio', timeout=0.5)
            res_oll = trans_mod.detect_local_ai_service('ollama', timeout=0.5)
        self.assertFalse(res_lms['running'])
        self.assertFalse(res_lms['ok'])
        self.assertFalse(res_oll['running'])
        self.assertFalse(res_oll['ok'])

    def test_strip_think_tags_in_sse_extractor_json_and_clipboard(self):
        """P1 #6: 流式 SSE 提取器、JSON 解析与 F10 剪贴板翻译均剥离 <think>...</think>"""
        self.assertEqual(
            trans_mod.strip_think_tags('<think>思考中 {"0": "错"}</think>\n{"0": "开始"}'),
            '{"0": "开始"}',
        )
        self.assertEqual(
            trans_mod.strip_think_tags('有效译文<think>截断未闭合思考'),
            '有效译文',
        )

        # 跨分片截断 <think> 标签时，思考段内的伪 JSON 不得被提前发射
        ext = trans_mod._IncrementalJsonPairExtractor()
        emitted = []
        for piece in ('<thi', 'nk>草稿 {"0": "错误草稿"} </th', 'ink>\n{"0": "正确译文"}'):
            emitted.extend(ext.feed(piece))
        self.assertEqual(emitted, [('0', '正确译文')])

        parsed = trans_mod._parse_batch_response('<think>{"0": "假"}</think>\n{"0": "真"}', 1)
        self.assertEqual(parsed, ['真'])

        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {
            'choices': [{'message': {'content': '<think>internal reasoning</think>\nちょっと待って！'}}]
        }
        fake_resp.close.return_value = None
        cfg = {
            'translation_mode': 'online',
            'translation_source': 'ai',
            'src_lang': 'ja',
            'clipboard_tone': 'casual',
            'clipboard_src_lang': 'zh-CN',
            'ai_use_glossary': False,
            'ai': {'base_url': 'http://127.0.0.1:1234/v1', 'api_key': '', 'model': 'qwen3-local'},
        }
        clip_mod.clear_clipboard_echo()
        with patch.object(clip_mod._session, 'post', return_value=fake_resp) as mock_post:
            res = clip_mod.translate_clipboard_text('等一下！', cfg=cfg)
        self.assertTrue(res['ok'])
        self.assertEqual(res['translated'], 'ちょっと待って！')
        self.assertEqual(mock_post.call_args.kwargs['timeout'], (8, 45))

    def test_english_short_two_word_ui_labels_merge_same_row(self):
        """P1 #7: 英文 2~4 字母常见双词标签在正常词距下应合并为同一行"""
        boxes = [
            ([[10.0, 20.0], [54.0, 20.0], [54.0, 44.0], [10.0, 44.0]], 'Play'),
            ([[65.0, 20.0], [105.0, 20.0], [105.0, 44.0], [65.0, 44.0]], 'Now'),
        ]
        merged = layout_mod._merge_same_row_fragments(boxes, src_lang='en')
        self.assertEqual([t for _, t in merged], ['Play Now'])

    def test_pack_builder_uses_stream_true_for_cancellable_requests(self):
        """P0 #4: pack_builder._call_builder_api 传入 stream=True 以便取消时立即中断连接"""
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {
            'choices': [{'message': {'content': '{"ok": true}'}}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15},
        }
        fake_resp.close.return_value = None
        prov = {'provider': 'deepseek', 'base_url': 'https://api.deepseek.com/v1', 'api_key': 'sk-test', 'model': 'deepseek-flash'}
        with patch.object(pb_mod._session, 'post', return_value=fake_resp) as mock_post:
            parsed, _usage = pb_mod._call_builder_api(prov, 'sys', 'user', enable_search=False)
        self.assertEqual(parsed, {'ok': True})
        self.assertTrue(mock_post.call_args.kwargs.get('stream'))

    def test_game_pack_atomic_save_and_case_insensitive_src_lang(self):
        """P2 #11: GamePack.save 原子写盘且 src_lang 匹配大小写不敏感"""
        with tempfile.TemporaryDirectory() as tmpdir:
            fpath = os.path.join(tmpdir, 'demo_en.json')
            pack = gp_mod.GamePack(
                'demo_en',
                {'meta': {'id': 'demo_en', 'name': 'Demo EN', 'src_lang': 'EN'}, 'terms': {'Play': '开始'}, 'entries': []},
                file_path=fpath,
            )
            self.assertEqual(pack.src_lang, 'en')
            pack.save()
            self.assertTrue(os.path.isfile(fpath))
            leftovers = [f for f in os.listdir(tmpdir) if '.tmp.' in f]
            self.assertEqual(leftovers, [])
            with open(fpath, 'r', encoding='utf-8') as f:
                saved = json.load(f)
            self.assertEqual(saved['terms']['Play'], '开始')

    def test_invalidate_ocr_model_cache_can_preserve_digest_lru(self):
        """P2 #9: clear_digests=False 时保留 _model_digest LRU 避免重复哈希大权重"""
        with tempfile.TemporaryDirectory() as tmpdir:
            dummy = os.path.join(tmpdir, 'dummy.onnx')
            with open(dummy, 'wb') as f:
                f.write(b'hello-onnx')
            st = os.stat(dummy)
            om_mod.invalidate_ocr_model_cache(clear_digests=True)
            _ = om_mod._model_digest(dummy, st.st_mtime_ns, st.st_size)
            self.assertGreaterEqual(om_mod._model_digest.cache_info().currsize, 1)

            om_mod.invalidate_ocr_model_cache(clear_digests=False)
            self.assertGreaterEqual(om_mod._model_digest.cache_info().currsize, 1)

            om_mod.invalidate_ocr_model_cache(clear_digests=True)
            self.assertEqual(om_mod._model_digest.cache_info().currsize, 0)

    def test_foxo_spec_uses_explicit_seed_whitelist_and_v5_fp16_guard(self):
        """P1 #8: foxo.spec 显式白名单打包数据种子与 8 个预置 OCR 模型，防止开发期词库或缓存混入"""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        spec_text = open(os.path.join(root, 'foxo.spec'), 'r', encoding='utf-8').read()
        self.assertIn('_BUNDLED_DATA_SEED_WHITELIST', spec_text)
        self.assertIn("'azur_promilia.json'", spec_text)
        self.assertNotIn('azur_promilia_kr.json', spec_text)
        self.assertIn('_required_jp_fp16_onnx', spec_text)

        installer_text = open(os.path.join(root, 'installer', 'build_installer.py'), 'r', encoding='utf-8').read()
        for banned in ('pp-ocrv6_medium_rec_ja_ui.onnx', 'pp-ocrv5_server_rec_ja_ui.onnx', 'agents.md', 'memory.md', '.pack_store', 'azur_promilia_kr.json'):
            self.assertIn(banned, installer_text)


if __name__ == '__main__':
    unittest.main()
