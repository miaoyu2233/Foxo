"""本地 Ollama / LM Studio 自动探测、回环代理绕过与 ai_mode 配置单元测试（全 Mock，零网络依赖）"""

import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from foxo import clipboard_translate as clip_mod
from foxo import config as config_mod
from foxo import translation as trans_mod


def _mock_resp(status_code=200, json_data=None, headers=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = dict(headers or {'content-type': 'application/json'})
    resp.json.return_value = {} if json_data is None else json_data
    resp.close.return_value = None
    return resp


class TestLocalAiUrlAndConfig(unittest.TestCase):
    def test_is_local_ai_url_detection(self):
        for local_url in (
            'http://localhost:11434/v1',
            'http://127.0.0.1:11434/v1',
            'http://127.0.0.1:1234/v1/chat/completions',
            'http://[::1]:11434/v1',
            'https://LOCALHOST:1234/v1',
            '127.0.0.1:11434',
            'http://192.168.1.10:11434/v1',
            'http://10.0.0.5:1234/v1',
            'http://172.16.0.8:1234/v1',
            'http://169.254.1.2:1234/v1',
        ):
            self.assertTrue(trans_mod.is_local_ai_url(local_url), local_url)

        for remote_url in (
            '',
            'https://api.deepseek.com/v1',
            'https://dashscope.aliyuncs.com/compatible-mode/v1',
            'http://127.0.0.1.evil.com:11434/v1',
            'http://192.168.1.10.evil.com:1234/v1',
            'http://localhost.example.com/v1',
            'http://172.32.0.1:1234/v1',
            'http://8.8.8.8:1234/v1',
            'http://0.0.0.0:11434/v1',
        ):
            self.assertFalse(trans_mod.is_local_ai_url(remote_url), remote_url)

    def test_config_presets_defaults_and_legacy_ai_mode_inference(self):
        preset_map = {name: (url, model) for name, url, model in config_mod.AI_PRESETS}
        self.assertIn('本地 Ollama', preset_map)
        self.assertIn('本地 LM Studio', preset_map)
        self.assertEqual(preset_map['本地 Ollama'][0], 'http://127.0.0.1:11434/v1')
        self.assertEqual(preset_map['本地 LM Studio'][0], 'http://127.0.0.1:1234/v1')
        self.assertEqual(config_mod.LOCAL_AI_BACKENDS['ollama'], 'http://127.0.0.1:11434/v1')
        self.assertEqual(config_mod.LOCAL_AI_BACKENDS['lmstudio'], 'http://127.0.0.1:1234/v1')
        self.assertEqual(
            config_mod.get_local_ai_tutorial_url('ollama'),
            'https://miaoyu2233.github.io/Foxo/?platform=desktop#local-ollama',
        )
        self.assertEqual(
            config_mod.get_local_ai_tutorial_url('lmstudio'),
            'https://miaoyu2233.github.io/Foxo/?platform=desktop#local-lmstudio',
        )
        self.assertEqual(config_mod.get_local_ai_tutorial_url('unknown'), '')
        self.assertEqual(config_mod.get_local_ai_tutorial_url(''), '')
        self.assertEqual(config_mod.DEFAULT_CONFIG['ai_mode'], 'cloud')
        self.assertEqual(config_mod.DEFAULT_CONFIG['ai_cloud_profile'], {})

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            cases = [
                # 旧配置未写 ai_mode，按端口自动推断
                ({'ai': {'base_url': 'http://localhost:11434/v1', 'api_key': '', 'model': 'qwen2.5:7b'}}, 'ollama'),
                ({'ai': {'base_url': 'http://127.0.0.1:1234/v1', 'api_key': '', 'model': 'gemma-3'}}, 'lmstudio'),
                ({'ai': {'base_url': 'https://api.deepseek.com/v1', 'api_key': 'sk-x', 'model': 'deepseek-flash'}}, 'cloud'),
                # 显式合法值保留
                ({'ai_mode': 'lmstudio', 'ai': {'base_url': 'http://127.0.0.1:8080/v1'}}, 'lmstudio'),
                # 非法值回退推断
                ({'ai_mode': 'bad_mode', 'ai': {'base_url': 'http://127.0.0.1:11434/v1'}}, 'ollama'),
            ]
            for payload, expected_mode in cases:
                with open(cfg_path, 'w', encoding='utf-8') as f:
                    json.dump(payload, f)
                with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                    loaded = config_mod.load_config()
                self.assertEqual(loaded['ai_mode'], expected_mode)
                self.assertIsInstance(loaded['ai_cloud_profile'], dict)

            # ai_cloud_profile 脏字段过滤
            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'ai_mode': 'ollama',
                    'ai_cloud_profile': {
                        'base_url': 'https://api.deepseek.com/v1',
                        'api_key': 'sk-test',
                        'model': 'deepseek-flash',
                        'extra': 123,
                    },
                }, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded = config_mod.load_config()
            self.assertEqual(loaded['ai_cloud_profile'], {
                'base_url': 'https://api.deepseek.com/v1',
                'api_key': 'sk-test',
                'model': 'deepseek-flash',
            })


class TestDetectLocalAiService(unittest.TestCase):
    def test_detect_ollama_prioritizes_loaded_skips_embeddings_and_bypasses_proxy(self):
        seen_calls = []

        def fake_get(url, **kwargs):
            seen_calls.append((url, kwargs))
            if url.endswith('/api/ps'):
                return _mock_resp(200, {
                    'models': [
                        {'name': 'nomic-embed-text:latest'},
                        {'name': 'qwen2.5:14b'},
                    ]
                })
            if url.endswith('/api/tags'):
                return _mock_resp(200, {
                    'models': [
                        {'name': 'bge-m3:latest'},
                        {'name': 'llama3.1:8b'},
                        {'name': 'qwen2.5:14b'},
                        {'name': 'nomic-embed-text:latest'},
                    ]
                })
            raise ConnectionError('unexpected url')

        with patch.dict(os.environ, {'OLLAMA_HOST': ''}, clear=False), \
             patch.object(trans_mod._session, 'get', side_effect=fake_get):
            res = trans_mod.detect_local_ai_service('ollama')

        self.assertTrue(res['ok'])
        self.assertTrue(res['running'])
        self.assertEqual(res['backend'], 'ollama')
        self.assertEqual(res['base_url'], 'http://127.0.0.1:11434/v1')
        self.assertEqual(res['recommended_model'], 'qwen2.5:14b')
        self.assertEqual(res['models'][:2], ['qwen2.5:14b', 'llama3.1:8b'])
        self.assertIn('qwen2.5:14b', res['loaded_models'])
        self.assertTrue(all(kw.get('proxies') == {'http': None, 'https': None} for _, kw in seen_calls))

    def test_detect_ollama_uses_env_host_and_handles_zero_models_and_down(self):
        def fake_get_env(url, **kwargs):
            if url.startswith('http://127.0.0.1:11435'):
                if url.endswith('/api/ps'):
                    return _mock_resp(200, {'models': []})
                if url.endswith('/api/tags'):
                    return _mock_resp(200, {'models': [{'name': 'qwen3:8b'}]})
            raise ConnectionError('refused')

        with patch.dict(os.environ, {'OLLAMA_HOST': '0.0.0.0:11435'}, clear=False), \
             patch.object(trans_mod._session, 'get', side_effect=fake_get_env):
            res = trans_mod.detect_local_ai_service('ollama')
        self.assertTrue(res['ok'])
        self.assertEqual(res['base_url'], 'http://127.0.0.1:11435/v1')
        self.assertEqual(res['recommended_model'], 'qwen3:8b')

        # 服务可达但 0 模型
        def fake_get_empty(url, **kwargs):
            if url.endswith('/api/ps') or url.endswith('/api/tags'):
                return _mock_resp(200, {'models': []})
            if url.endswith('/v1/models'):
                return _mock_resp(200, {'data': []})
            raise ConnectionError('refused')

        with patch.dict(os.environ, {'OLLAMA_HOST': ''}, clear=False), \
             patch.object(trans_mod._session, 'get', side_effect=fake_get_empty):
            res_empty = trans_mod.detect_local_ai_service('ollama')
        self.assertFalse(res_empty['ok'])
        self.assertTrue(res_empty['running'])
        self.assertEqual(res_empty['models'], [])
        self.assertIn('ollama pull', res_empty['error'])

        # 服务未启动
        with patch.dict(os.environ, {'OLLAMA_HOST': ''}, clear=False), \
             patch.object(trans_mod._session, 'get', side_effect=ConnectionError('refused')):
            res_down = trans_mod.detect_local_ai_service('ollama')
        self.assertFalse(res_down['ok'])
        self.assertFalse(res_down['running'])
        self.assertIn('11434', res_down['error'])

    def test_detect_lmstudio_v0_and_v1_fallback_and_states(self):
        seen_calls = []

        def fake_get_v0(url, **kwargs):
            seen_calls.append((url, kwargs))
            if url.endswith('/api/v0/models'):
                return _mock_resp(200, {
                    'data': [
                        {'id': 'text-embedding-nomic-v1.5', 'type': 'embeddings', 'state': 'loaded'},
                        {'id': 'qwen2.5-7b-instruct', 'type': 'llm', 'state': 'not-loaded'},
                        {'id': 'gemma-3-12b-it', 'type': 'llm', 'state': 'loaded'},
                    ]
                })
            if url.endswith('/v1/models'):
                return _mock_resp(200, {'data': [{'id': 'gemma-3-12b-it'}]})
            raise ConnectionError('unexpected')

        with patch.object(trans_mod._session, 'get', side_effect=fake_get_v0):
            res = trans_mod.detect_local_ai_service('lmstudio')
        self.assertTrue(res['ok'])
        self.assertTrue(res['running'])
        self.assertEqual(res['base_url'], 'http://127.0.0.1:1234/v1')
        self.assertEqual(res['recommended_model'], 'gemma-3-12b-it')
        self.assertEqual(res['models'][:2], ['gemma-3-12b-it', 'qwen2.5-7b-instruct'])
        self.assertIn('gemma-3-12b-it', res['loaded_models'])
        self.assertTrue(all(kw.get('proxies') == {'http': None, 'https': None} for _, kw in seen_calls))

        # /api/v0/models 404 时回退 /v1/models
        def fake_get_v1_only(url, **kwargs):
            if url.endswith('/api/v0/models'):
                return _mock_resp(404, {})
            if url.endswith('/v1/models'):
                return _mock_resp(200, {'data': [{'id': 'deepseek-r1-distill-qwen-7b'}]})
            raise ConnectionError('refused')

        with patch.object(trans_mod._session, 'get', side_effect=fake_get_v1_only):
            res_v1 = trans_mod.detect_local_ai_service('lmstudio')
        self.assertTrue(res_v1['ok'])
        self.assertEqual(res_v1['recommended_model'], 'deepseek-r1-distill-qwen-7b')
        self.assertEqual(res_v1['loaded_models'], ['deepseek-r1-distill-qwen-7b'])

        # 服务可达但未加载模型
        def fake_get_no_models(url, **kwargs):
            return _mock_resp(200, {'data': []})

        with patch.object(trans_mod._session, 'get', side_effect=fake_get_no_models):
            res_empty = trans_mod.detect_local_ai_service('lmstudio')
        self.assertFalse(res_empty['ok'])
        self.assertTrue(res_empty['running'])
        self.assertIn('LM Studio', res_empty['error'])

        # 服务未启动
        with patch.object(trans_mod._session, 'get', side_effect=ConnectionError('refused')):
            res_down = trans_mod.detect_local_ai_service('lmstudio')
        self.assertFalse(res_down['ok'])
        self.assertFalse(res_down['running'])
        self.assertIn('1234', res_down['error'])

        # 非法 backend
        res_bad = trans_mod.detect_local_ai_service('unknown')
        self.assertFalse(res_bad['ok'])
        self.assertFalse(res_bad['running'])


class TestLocalhostProxyBypassAcrossCallers(unittest.TestCase):
    def setUp(self):
        clip_mod.clear_clipboard_echo()

    def tearDown(self):
        clip_mod.clear_clipboard_echo()

    def test_fetch_translate_chunk_and_clipboard_bypass_proxy_for_localhost(self):
        # 1. fetch_ai_models
        get_kwargs = []

        def fake_get(url, **kwargs):
            get_kwargs.append((url, kwargs))
            return _mock_resp(200, {'data': [{'id': 'qwen2.5:7b'}]})

        with patch.object(trans_mod._session, 'get', side_effect=fake_get):
            models, err = trans_mod.fetch_ai_models('http://127.0.0.1:11434/v1', api_key='')
        self.assertEqual(err, '')
        self.assertEqual(models, ['qwen2.5:7b'])
        self.assertEqual(get_kwargs[0][1].get('proxies'), {'http': None, 'https': None})

        # 2. translate_ai（空 api_key 允许且绕过代理，不带云端思考参数）
        post_calls = []

        def fake_post_single(url, **kwargs):
            post_calls.append((url, kwargs))
            return _mock_resp(200, {'choices': [{'message': {'content': '你好'}}]})

        with patch.object(trans_mod._session, 'post', side_effect=fake_post_single):
            out = trans_mod.translate_ai(
                'こんにちは', src='ja', dest='zh-CN',
                api_key='', base_url='http://127.0.0.1:1234/v1', model='gemma-3',
            )
        self.assertEqual(out, '你好')
        self.assertEqual(post_calls[0][1].get('proxies'), {'http': None, 'https': None})
        sent_body = post_calls[0][1]['json']
        for cloud_key in ('thinking', 'enable_thinking', 'reasoning', 'reasoning_effort'):
            self.assertNotIn(cloud_key, sent_body)

        # 3. translate_ai_chunk（空 api_key 允许且绕过代理）
        chunk_calls = []

        def fake_post_chunk(url, **kwargs):
            chunk_calls.append((url, kwargs))
            return _mock_resp(200, {'choices': [{'message': {'content': '{"0": "开始游戏"}'}}]})

        with patch.object(trans_mod._session, 'post', side_effect=fake_post_chunk):
            res_map, err = trans_mod.translate_ai_chunk(
                [(0, 'ゲーム開始')],
                trans_mod.build_ai_static_system_prompt('ja', 'zh-CN', is_batch=True),
                src='ja', dest='zh-CN',
                api_key='', base_url='http://[::1]:11434/v1', model='qwen2.5:7b',
            )
        self.assertEqual(err, '')
        self.assertEqual(res_map, {0: '开始游戏'})
        self.assertEqual(chunk_calls[0][1].get('proxies'), {'http': None, 'https': None})

        # 4. clipboard_translate（空 api_key 允许且绕过代理）
        clip_calls = []

        def fake_post_clip(url, **kwargs):
            clip_calls.append((url, kwargs))
            return _mock_resp(200, {'choices': [{'message': {'content': 'ちょっと待って〜'}, 'finish_reason': 'stop'}]})

        cfg = {
            'src_lang': 'ja',
            'translation_mode': 'online',
            'translation_source': 'ai',
            'ai_use_glossary': False,
            'clipboard_tone': 'casual',
            'clipboard_src_lang': 'zh-CN',
            'clipboard_dest_lang': 'ja',
            'ai': {'base_url': 'http://127.0.0.1:1234/v1', 'api_key': '', 'model': 'gemma-3'},
        }
        with patch.object(clip_mod._session, 'post', side_effect=fake_post_clip):
            cres = clip_mod.translate_clipboard_text('等我一下', cfg=cfg, reverse_glossary={})
        self.assertTrue(cres['ok'])
        self.assertEqual(cres['translated'], 'ちょっと待って〜')
        self.assertEqual(clip_calls[0][1].get('proxies'), {'http': None, 'https': None})


if __name__ == '__main__':
    unittest.main()
