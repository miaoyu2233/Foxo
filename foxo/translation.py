"""翻译核心：多翻译源（含 AI 结构化 JSON 批量翻译 + Prompt Cache 固定前缀 + 术语词典注入）"""

import ipaddress
import os
import re
import time
import json
import random
import hashlib
import threading
from collections import OrderedDict
from http.cookiejar import DefaultCookiePolicy
from urllib.parse import urlparse
import requests
from requests.adapters import HTTPAdapter
from concurrent.futures import ThreadPoolExecutor

from foxo.config import config, game_dict, get_general_dict

_LOCAL_NO_PROXY = {'http': None, 'https': None}
_EMBEDDING_MODEL_TOKENS = ('embed', 'bge-', 'rerank', 'e5-', 'gte-')
_RE_THINK_BLOCK = re.compile(r'<think>.*?</think>', re.IGNORECASE | re.DOTALL)
_RE_THINK_OPEN = re.compile(r'<think>.*$', re.IGNORECASE | re.DOTALL)


def strip_think_tags(text: str) -> str:
    """剥离本地推理模型在 content 中输出的 <think>...</think> 思考段（含截断未闭合尾部）"""
    if not text:
        return ''
    s = str(text)
    if '<think' not in s.lower():
        return s.strip()
    s = _RE_THINK_BLOCK.sub('', s)
    s = _RE_THINK_OPEN.sub('', s)
    return s.strip()


def is_local_ai_url(url: str) -> bool:
    """判断接口地址是否为本机回环或私网局域网地址（localhost / ::1 / 127.0.0.0/8 / RFC1918 / 169.254.0.0/16）"""
    raw = str(url or '').strip()
    if not raw:
        return False
    if '://' not in raw:
        raw = 'http://' + raw
    try:
        host = (urlparse(raw).hostname or '').strip().lower()
    except Exception:
        return False
    if not host:
        return False
    if host == 'localhost':
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.is_loopback:
            return True
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        else:
            return False
    # 严格仅允许 IPv4 回环、RFC1918 私网及链路本地段，拒绝公网与 0.0.0.0
    o1, o2 = ip.packed[0], ip.packed[1]
    if o1 == 127:
        return True
    if o1 == 10:
        return True
    if o1 == 172 and 16 <= o2 <= 31:
        return True
    if o1 == 192 and o2 == 168:
        return True
    if o1 == 169 and o2 == 254:
        return True
    return False


def _is_embedding_model_id(mid: str) -> bool:
    """判断模型 ID 是否疑似向量/重排模型，自动选用对话翻译模型时跳过"""
    low = str(mid or '').strip().lower()
    if not low:
        return False
    return any(tok in low for tok in _EMBEDDING_MODEL_TOKENS)


def _get_general_glossary(src_lang=None):
    eff = src_lang if src_lang is not None else config.get('src_lang', 'ja')
    norm = str(eff or '').strip().lower()
    if norm == 'ko':
        return get_general_dict('ko')
    if norm == 'en':
        return get_general_dict('en')
    return game_dict

# ============================================================
# HTTP Session 复用（连接池 + 禁用 Cookie 状态，保证多线程安全）
# ============================================================


class _NoCookiesPolicy(DefaultCookiePolicy):
    def set_ok(self, cookie, request):
        return False

    def return_ok(self, cookie, request):
        return False


_session = requests.Session()
_session.cookies.set_policy(_NoCookiesPolicy())
_adapter = HTTPAdapter(pool_connections=32, pool_maxsize=48, max_retries=0)
_session.mount('http://', _adapter)
_session.mount('https://', _adapter)
_ai_batch_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix='ai-batch')
_warmup_lock = threading.Lock()
_warmed_origins = {}
_active_responses_lock = threading.Lock()
_active_responses = {}
_json_mode_lock = threading.Lock()
_json_mode_unsupported = set()


def _register_active_response(cancel_event, resp):
    if cancel_event is None or resp is None:
        return
    key = id(cancel_event)
    with _active_responses_lock:
        _active_responses.setdefault(key, set()).add(resp)


def _unregister_active_response(cancel_event, resp):
    if cancel_event is None or resp is None:
        return
    key = id(cancel_event)
    with _active_responses_lock:
        bucket = _active_responses.get(key)
        if bucket is not None:
            bucket.discard(resp)
            if not bucket:
                _active_responses.pop(key, None)


def _force_close_response(resp):
    if resp is None:
        return
    try:
        raw = getattr(resp, 'raw', None)
        if raw is not None:
            fp = getattr(raw, '_fp', None)
            sock = getattr(getattr(getattr(fp, 'fp', None), 'raw', None), '_sock', None)
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass
            try:
                raw.close()
            except Exception:
                pass
    except Exception:
        pass
    try:
        resp.close()
    except Exception:
        pass


def abort_cancel_event(cancel_event):
    """置位取消事件并立即强制关闭关联在途 HTTP Socket，缩短切页中断延迟"""
    if cancel_event is None:
        return
    cancel_event.set()
    key = id(cancel_event)
    with _active_responses_lock:
        resps = list(_active_responses.get(key, ()))
    for resp in resps:
        _force_close_response(resp)


def warmup_ai_connection(base_url, api_key=''):
    """后台预热 AI 接口 TLS/Keep-Alive 连接（按源站 60 秒内去重，本地地址跳过）"""
    url = str(base_url or '').strip()
    if not url or is_local_ai_url(url):
        return
    try:
        parsed = urlparse(url)
    except Exception:
        return
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return
    origin = f'{parsed.scheme}://{parsed.netloc}'
    now = time.monotonic()
    with _warmup_lock:
        last_ts = _warmed_origins.get(origin, 0.0)
        if now - last_ts < 60.0:
            return
        _warmed_origins[origin] = now

    def _do_warmup():
        try:
            resp = _session.head(origin + '/', timeout=6)
            try:
                _ = getattr(resp, 'content', None)
            finally:
                close_fn = getattr(resp, 'close', None)
                if callable(close_fn):
                    close_fn()
        except Exception:
            pass

    threading.Thread(target=_do_warmup, daemon=True, name='ai-tls-warmup').start()

_latency_lock = threading.Lock()
_last_ai_latency = {
    'model': '',
    'ttft_ms': None,
    'total_ms': None,
    'tokens_per_sec': None,
    'ts': 0.0,
}


def _record_ai_latency(model, ttft_ms, total_ms, tokens_per_sec=None):
    """线程安全记录最近一次 AI 翻译首字延迟、总耗时与生成速度"""
    with _latency_lock:
        _last_ai_latency['model'] = str(model or '')
        _last_ai_latency['ttft_ms'] = int(ttft_ms) if ttft_ms is not None else None
        _last_ai_latency['total_ms'] = int(total_ms) if total_ms is not None else None
        _last_ai_latency['tokens_per_sec'] = float(tokens_per_sec) if tokens_per_sec is not None else None
        _last_ai_latency['ts'] = time.time()


def get_last_ai_latency():
    """返回最近一次测得的 AI 延迟字典副本（含 model, ttft_ms, total_ms, tokens_per_sec, ts）"""
    with _latency_lock:
        return dict(_last_ai_latency)

# ============================================================
# 语言代码映射
# ============================================================

LANG_MAP = {
    'en': 'en', 'ja': 'ja', 'ko': 'ko', 'zh-CN': 'zh',
    'fr': 'fr', 'de': 'de', 'es': 'es',
}
BAIDU_LANG_MAP = {
    'en': 'en', 'ja': 'jp', 'ko': 'kor', 'zh-CN': 'zh',
    'fr': 'fra', 'de': 'de', 'es': 'spa',
}
DEEPL_LANG_MAP = {
    'en': 'EN', 'ja': 'JA', 'ko': 'KO', 'zh-CN': 'ZH',
    'fr': 'FR', 'de': 'DE', 'es': 'ES',
}
LANG_NAME_MAP = {
    'auto': 'the source language',
    'en': 'English',
    'ja': 'Japanese',
    'ko': 'Korean',
    'zh-CN': 'Simplified Chinese',
    'fr': 'French',
    'de': 'German',
    'es': 'Spanish',
}

# ============================================================
# 游戏术语词典辅助（精确匹配 + 固定前缀 Prompt 注入）
# ============================================================


def _lookup_glossary(text, glossary=None, allow_fuzzy=True, allow_leading_strip=True, src_lang=None):
    """查询游戏词库包（专有名词 + 技能/装备数值模板与可选模糊直替）及通用术语词典"""
    if not text:
        return None

    # 1. 优先查当前激活的游戏专属词库包（含短术语 + 长文本技能/装备描述直替）
    if glossary is None:
        try:
            from foxo.game_pack import pack_manager
            pack_hit = pack_manager.match_active(
                text, allow_fuzzy=allow_fuzzy, allow_leading_strip=allow_leading_strip,
                src_lang=src_lang,
            )
            if pack_hit is not None:
                return pack_hit
        except Exception:
            pass

    # 2. 再查通用游戏术语词典
    g = _get_general_glossary(src_lang) if glossary is None else glossary
    if not g:
        return None
    key = text.strip()
    if key in g:
        return g[key]
    if key.isascii():
        lower = key.lower()
        for k, v in g.items():
            if k.isascii() and k.lower() == lower:
                return v
    if allow_leading_strip:
        try:
            from foxo.game_pack import strip_leading_icon_noise_candidate
            tail = strip_leading_icon_noise_candidate(key)
            if tail and tail in g:
                return g[tail]
        except Exception:
            pass
    return None


def lookup_glossary_exact(text, glossary=None, src_lang=None):
    """查询游戏词库包（专有名词 + 技能/装备数值模板与模糊直替）及通用术语词典

    命中即 0ms 返回官方译文，0 API 消耗。
    """
    return _lookup_glossary(
        text, glossary=glossary, allow_fuzzy=True, allow_leading_strip=True, src_lang=src_lang
    )


def lookup_glossary_fast(text, glossary=None, allow_leading_strip=True, src_lang=None):
    """仅查 O(1) 精确术语与数值模板，跳过 2-gram 模糊扫描（供前置清洗与过滤使用）"""
    return _lookup_glossary(
        text, glossary=glossary, allow_fuzzy=False, allow_leading_strip=allow_leading_strip,
        src_lang=src_lang,
    )


def _get_merged_glossary(glossary=None, max_items=200, src_lang=None):
    """合并当前激活游戏包的专有名词（高优先级）+ 通用词典，返回排序后的条目列表"""
    if glossary is not None:
        return sorted(glossary.items(), key=lambda kv: kv[0])[:max_items]
    active_terms = {}
    try:
        from foxo.game_pack import pack_manager
        active_terms = dict(pack_manager.get_active_terms(src_lang=src_lang))
    except Exception:
        pass
    general_dict = _get_general_glossary(src_lang)
    # 按词库包声明顺序优先保留靠前的核心词条，再用通用词典补齐，最后按字典序固定排序以命中 Prompt Cache
    selected = dict(list(active_terms.items())[:max_items])
    if len(selected) < max_items:
        for k, v in sorted(general_dict.items(), key=lambda kv: kv[0]):
            if k not in selected:
                selected[k] = v
                if len(selected) >= max_items:
                    break
    return sorted(selected.items(), key=lambda kv: kv[0])


_ASCII_GLOSSARY_RE_LOCK = threading.Lock()
_ASCII_GLOSSARY_RE_CACHE = OrderedDict()
_ASCII_GLOSSARY_RE_MAX = 16


def _get_ascii_glossary_regex(ascii_keys_tuple):
    """缓存按最长优先排序的 ASCII 词边界合集正则，避免逐词 re.search 开销"""
    if not ascii_keys_tuple:
        return None
    with _ASCII_GLOSSARY_RE_LOCK:
        compiled = _ASCII_GLOSSARY_RE_CACHE.get(ascii_keys_tuple)
        if compiled is not None:
            _ASCII_GLOSSARY_RE_CACHE.move_to_end(ascii_keys_tuple)
            return compiled
    pattern = (
        r'(?<![a-z0-9_])(?:'
        + '|'.join(re.escape(k) for k in ascii_keys_tuple)
        + r')(?![a-z0-9_])'
    )
    compiled = re.compile(pattern)
    with _ASCII_GLOSSARY_RE_LOCK:
        _ASCII_GLOSSARY_RE_CACHE[ascii_keys_tuple] = compiled
        _ASCII_GLOSSARY_RE_CACHE.move_to_end(ascii_keys_tuple)
        while len(_ASCII_GLOSSARY_RE_CACHE) > _ASCII_GLOSSARY_RE_MAX:
            _ASCII_GLOSSARY_RE_CACHE.popitem(last=False)
    return compiled


_RE_KANA_IN_KEY = re.compile(r'[\u3040-\u309F\u30A0-\u30FF\uFF65-\uFF9F]')
_JA_GLOSSARY_LOOKALIKE_TRANS = str.maketrans({
    '二': 'ニ', '一': 'ー', '力': 'カ', '口': 'ロ',
    '工': 'エ', '夕': 'タ', '卜': 'ト', '三': 'ミ',
})


def _normalize_ja_glossary_scan(text: str) -> str:
    """将日文文本假名去浊音并折叠常见 OCR 形近字，仅用于术语表模糊召回对比"""
    if not text:
        return ''
    import unicodedata
    decomposed = unicodedata.normalize('NFD', str(text))
    no_dakuten = ''.join(ch for ch in decomposed if ch not in ('\u3099', '\u309A'))
    nfc = unicodedata.normalize('NFC', no_dakuten)
    return nfc.translate(_JA_GLOSSARY_LOOKALIKE_TRANS)


def _get_relevant_glossary(source_texts, glossary=None, max_items=40, src_lang=None):
    """仅筛选当前画面文本中实际命中到的术语条目，避免无关词表拖慢首字延迟"""
    if not source_texts:
        return []
    if glossary is not None:
        pool = dict(glossary)
    else:
        pool = {}
        try:
            from foxo.game_pack import pack_manager
            pool.update(pack_manager.get_active_terms(src_lang=src_lang))
        except Exception:
            pass
        for k, v in _get_general_glossary(src_lang).items():
            if k not in pool:
                pool[k] = v

    haystack = '\n'.join(str(t or '') for t in source_texts if t)
    if not haystack:
        return []
    haystack_low = haystack.lower()
    norm_haystack = None

    matched = []
    ascii_map = {}
    for k, v in pool.items():
        if not k or not v:
            continue
        k_s = str(k)
        if k_s.isascii():
            k_low = k_s.lower()
            if k_low and k_low not in ascii_map:
                ascii_map[k_low] = (k_s, str(v))
        elif k_s in haystack:
            matched.append((k_s, str(v)))
        elif (len(k_s) >= 3 and _RE_KANA_IN_KEY.search(k_s)) or (
            len(k_s) >= 2 and all('\u30A0' <= ch <= '\u30FF' for ch in k_s)
        ):
            if norm_haystack is None:
                norm_haystack = _normalize_ja_glossary_scan(haystack)
            norm_k = _normalize_ja_glossary_scan(k_s)
            if norm_k and norm_k in norm_haystack:
                matched.append((k_s, str(v)))

    if ascii_map:
        keys_tuple = tuple(sorted(ascii_map.keys(), key=lambda s: (-len(s), s)))
        ascii_re = _get_ascii_glossary_regex(keys_tuple)
        if ascii_re is not None:
            seen_ascii = set()
            for m in ascii_re.finditer(haystack_low):
                mk = m.group(0)
                if mk not in seen_ascii:
                    seen_ascii.add(mk)
                    matched.append(ascii_map[mk])

    if len(matched) > max_items:
        # 命中过多时优先保留更长的精确词组，再统一按字典序排序保持确定性
        matched.sort(key=lambda kv: (-len(kv[0]), kv[0]))
        matched = matched[:max_items]
    matched.sort(key=lambda kv: kv[0])
    return matched


def _ai_ocr_rule_line(src):
    norm = str(src or '').strip().lower()
    if norm == 'ko':
        return (
            '2. Preserve real game numbers, symbols (+, -, %, /), and abbreviations (HP, MP, Lv, ATK); '
            'strip obvious leading OCR icon noise (isolated 0/9, stray punctuation, or a single unrelated symbol '
            'misread from a UI icon before a label/sentence, and 000000 garbage), and tolerate minor Korean OCR '
            'spacing or Hangul lookalike typos using Glossary terms.'
        )
    if norm == 'en':
        return (
            '2. Preserve real game numbers, symbols (+, -, %, /), and standard abbreviations (HP, MP, Lv, DPS); '
            'strip obvious leading OCR icon noise (isolated 0/9, stray punctuation, or a single unrelated symbol '
            'misread from a UI icon before a label/sentence, and 000000 garbage), and tolerate minor English OCR '
            'spacing or letter lookalike typos (e.g. l/I/1, O/0) using Glossary terms.'
        )
    return (
        '2. Preserve real game numbers, symbols (+, -, %, /), and abbreviations (HP, MP, Lv, ATK); '
        'strip obvious leading OCR icon noise (isolated 0/9, stray punctuation, or a single semantically '
        'unrelated kanji/kana misread from a UI icon before a label/sentence such as "省イベント", "当イベント", '
        'or "紳レベルが上がると", and 000000 garbage), and tolerate minor OCR kana dakuten or lookalike typos '
        '(e.g. キポ -> キボ, ア二マ -> アニマ) using Glossary terms.'
    )


def build_ai_static_system_prompt(src='ja', dest='zh-CN', is_batch=True):
    """构造跨屏 100% 不变的纯静态 System Prompt（最大化服务端 Prompt Cache 跨屏前缀命中率）"""
    src_name = LANG_NAME_MAP.get(src, src)
    dest_name = LANG_NAME_MAP.get(dest, dest)
    lines = [
        f'You are a video game localizer translating {src_name} into natural {dest_name}.',
        'Rules:',
        '1. Keep UI labels/buttons/stats concise to fit UI slots; preserve tone and mechanics in dialogue/descriptions.',
        _ai_ocr_rule_line(src),
    ]
    if is_batch:
        lines.append(
            '3. Input is a JSON object {id: text}. Return ONLY a valid JSON object '
            'with identical keys and translated values, no markdown fences or notes.'
        )
    else:
        lines.append('3. Output ONLY the translated text without quotes or notes.')
    return '\n'.join(lines)


def build_ai_system_prompt(src='ja', dest='zh-CN', is_batch=False, glossary=None, source_texts=None):
    """构造固定、确定性的 System Prompt 前缀（利于 DeepSeek / Qwen 触发上下文缓存）"""
    src_name = LANG_NAME_MAP.get(src, src)
    dest_name = LANG_NAME_MAP.get(dest, dest)

    lines = [
        f'You are a video game localizer translating {src_name} into natural {dest_name}.',
        'Rules:',
        '1. Keep UI labels/buttons/stats concise to fit UI slots; preserve tone and mechanics in dialogue/descriptions.',
        _ai_ocr_rule_line(src),
    ]
    if is_batch:
        lines.append(
            '3. Input is a JSON object {id: text}. Return ONLY a valid JSON object '
            'with identical keys and translated values, no markdown fences or notes.'
        )
    else:
        lines.append('3. Output ONLY the translated text without quotes or notes.')

    use_glossary = config.get('ai_use_glossary', True)
    if use_glossary:
        if source_texts is not None:
            items = _get_relevant_glossary(source_texts, glossary=glossary, max_items=40, src_lang=src)
        else:
            items = _get_merged_glossary(glossary, max_items=200, src_lang=src)
    else:
        items = []
    if items:
        glossary_lines = [f'- {k} => {v}' for k, v in items if k and v]
        if glossary_lines:
            lines.append('')
            lines.append('Glossary:')
            lines.extend(glossary_lines)

    return '\n'.join(lines)


def _apply_ai_speed_options(payload, base_url, model):
    """针对主流模型关闭慢速深度思考，保证实时游戏翻译低延迟"""
    if not config.get('ai_disable_thinking', True):
        return payload
    if is_local_ai_url(base_url):
        return payload
    url_l = (base_url or '').lower()
    model_l = (model or '').lower()
    # 阿里云百炼 OpenAI 兼容接口（qwen-flash / qwen3 等）原生支持顶层 enable_thinking=False
    if 'dashscope.aliyuncs.com' in url_l and ('qwen' in model_l and 'mt' not in model_l):
        payload['enable_thinking'] = False
    elif 'openrouter.ai' in url_l:
        if 'reasoning' not in payload:
            payload['reasoning'] = {'enabled': False}
    elif 'open-design.ai' in url_l:
        if 'reasoning_effort' not in payload:
            payload['reasoning_effort'] = 'none'
    elif 'ark.cn-beijing.volces.com' in url_l:
        if 'thinking' not in payload:
            payload['thinking'] = {'type': 'disabled'}
    elif 'api.deepseek.com' in url_l and 'reasoner' not in model_l:
        if 'thinking' not in payload:
            payload['thinking'] = {'type': 'disabled'}
    elif 'generativelanguage.googleapis.com' in url_l and 'gemini-2.5' in model_l:
        if 'reasoning_effort' not in payload:
            payload['reasoning_effort'] = 'none'
    return payload


def _extract_http_error(resp):
    """从 HTTP 响应中提取简明错误信息（截断至 160 字符）"""
    detail = ''
    try:
        err_data = resp.json()
        if isinstance(err_data, dict):
            err_obj = err_data.get('error')
            if isinstance(err_obj, dict):
                detail = str(err_obj.get('message') or '').strip()
            elif err_obj:
                detail = str(err_obj).strip()
    except Exception:
        pass
    msg = f'HTTP {resp.status_code}' + (f': {detail}' if detail else '')
    return msg[:160]


def _extract_json_object(content):
    """从大模型输出中健壮提取 JSON 对象（兼容 <think> 思考段、```json 包裹或少量前后缀）"""
    if not content:
        return None
    text = strip_think_tags(content)
    if not text:
        return None
    # 去除 markdown 代码块
    fence_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()
    else:
        first = text.find('{')
        last = text.rfind('}')
        if first != -1 and last > first:
            text = text[first:last + 1]
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        return None
    return None


def estimate_token_count(text):
    """估算输出文本的 Token 数（用于接口未返回 usage 时的兜底测速）"""
    if not text or not str(text).strip():
        return 0
    cjk = 0
    other = 0
    for ch in str(text):
        code = ord(ch)
        if (
            0x3000 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF
            or 0xFF00 <= code <= 0xFFEF
            or 0xAC00 <= code <= 0xD7AF
        ):
            cjk += 1
        else:
            other += 1
    return max(1, int(round(cjk + other * 0.25)))


def compute_token_speed(output_tokens, ttft_ms, total_ms, is_stream=True):
    """计算输出 Token 速度（tok/s）：流式优先扣除首字延迟，非流式或单包瞬时返回按总耗时计算"""
    if not output_tokens or output_tokens <= 0 or not total_ms or total_ms <= 0:
        return 0.0
    if is_stream and ttft_ms is not None and int(output_tokens) > 1:
        decode_ms = int(total_ms) - int(ttft_ms)
        if decode_ms >= 20:
            return round((int(output_tokens) - 1) / (decode_ms / 1000.0), 1)
    return round(int(output_tokens) / (max(int(total_ms), 1) / 1000.0), 1)


# ============================================================
# 翻译源
# ============================================================


def translate_baidu(text, src='en', dest='zh-CN', appid='', secret=''):
    """百度翻译"""
    if not appid or not secret:
        return None
    salt = str(random.randint(32768, 65536))
    sign_str = appid + text + salt + secret
    sign = hashlib.md5(sign_str.encode('utf-8')).hexdigest()
    url = 'https://fanyi-api.baidu.com/api/trans/vip/translate'
    params = {
        'q': text,
        'from': 'auto' if src == 'auto' else BAIDU_LANG_MAP.get(src, 'auto'),
        'to': BAIDU_LANG_MAP.get(dest, 'zh'),
        'appid': appid,
        'salt': salt,
        'sign': sign,
    }
    try:
        resp = _session.get(url, params=params, timeout=15)
        result = resp.json()
        if not result.get('error_code') or result.get('error_code') == '0':
            trans = result.get('trans_result', [])
            if trans:
                return ''.join(item.get('dst', '') for item in trans)
    except Exception as e:
        print(f'[translate_baidu] 失败: {e}')
    return None


def translate_deepl(text, src='en', dest='zh-CN', api_key=''):
    """DeepL 翻译"""
    if not api_key:
        return None
    url = 'https://api-free.deepl.com/v2/translate'
    params = {
        'text': text,
        'target_lang': DEEPL_LANG_MAP.get(dest, 'ZH'),
        'auth_key': api_key,
    }
    if src != 'auto' and src in DEEPL_LANG_MAP:
        params['source_lang'] = DEEPL_LANG_MAP[src]
    try:
        resp = _session.post(url, data=params, timeout=15)
        result = resp.json()
        if 'translations' in result:
            return result['translations'][0]['text']
    except Exception as e:
        print(f'[translate_deepl] 失败: {e}')
    return None


def translate_youdao(text, src='en', dest='zh-CN', appid='', secret=''):
    """有道翻译（免费额度：48 万字符/月，国内速度快、稳定）"""
    if not appid or not secret:
        return None
    import time as _t
    import uuid as _uuid

    youdao_lang_map = {
        'auto': 'auto', 'en': 'en', 'ja': 'ja', 'ko': 'ko', 'zh-CN': 'zh-CHS',
        'fr': 'fr', 'de': 'de', 'es': 'es',
    }
    from_lang = youdao_lang_map.get(src, 'auto')
    to_lang = youdao_lang_map.get(dest, 'zh-CHS')

    salt = _uuid.uuid4().hex
    curtime = str(int(_t.time()))
    sign_str = appid + text + salt + curtime + secret
    sign = hashlib.sha1(sign_str.encode('utf-8')).hexdigest()

    url = 'https://openapi.youdao.com/api'
    params = {
        'q': text,
        'from': from_lang,
        'to': to_lang,
        'appKey': appid,
        'salt': salt,
        'sign': sign,
        'signType': 'v1',
        'curtime': curtime,
    }
    try:
        resp = _session.post(url, data=params, timeout=15)
        result = resp.json()
        if result.get('errorCode') == '0':
            return ''.join(result.get('translation', []))
        else:
            print(f'[translate_youdao] 错误码: {result.get("errorCode")}')
    except Exception as e:
        print(f'[translate_youdao] 失败: {e}')
    return None


def _build_models_endpoint(base_url):
    """根据 OpenAI 兼容 base_url 推导 /models 接口地址"""
    url = (base_url or '').strip().rstrip('/')
    if not url:
        return ''
    if url.endswith('/chat/completions'):
        url = url[:-len('/chat/completions')].rstrip('/')
    if url.endswith('/models'):
        return url
    return url + '/models'


def _normalize_local_origin(raw_url: str, default_port: int) -> str:
    """将用户地址或 OLLAMA_HOST 规范化为 scheme://host:port 源站地址"""
    raw = str(raw_url or '').strip()
    if not raw:
        return ''
    if '://' not in raw:
        raw = 'http://' + raw
    try:
        parsed = urlparse(raw)
    except Exception:
        return ''
    scheme = parsed.scheme.lower() if parsed.scheme in ('http', 'https') else 'http'
    host = (parsed.hostname or '').strip()
    if not host:
        return ''
    if host in ('0.0.0.0', '::'):
        host = '127.0.0.1'
    try:
        port = parsed.port
    except ValueError:
        return ''
    if port is None:
        port = int(default_port)
    if ':' in host and not host.startswith('['):
        host = f'[{host}]'
    return f'{scheme}://{host}:{port}'


def _local_probe_get_json(url: str, timeout: float):
    """请求本地探测端点（回环地址显式绕过系统代理），返回 (status_code, json_data)"""
    kwargs = {'headers': {'Accept': 'application/json'}, 'timeout': timeout}
    if is_local_ai_url(url):
        kwargs['proxies'] = dict(_LOCAL_NO_PROXY)
    resp = None
    try:
        resp = _session.get(url, **kwargs)
        code = int(getattr(resp, 'status_code', 0) or 0)
        if code >= 400:
            return code, None
        try:
            return code, resp.json()
        except Exception:
            return code, None
    except Exception:
        return None, None
    finally:
        if resp is not None:
            try:
                resp.close()
            except Exception:
                pass


def _order_detected_models(all_models, loaded_models, embedding_ids=None):
    """按 已加载非嵌入 -> 未加载非嵌入 -> 其余模型 去重排序，返回 (ordered_models, recommended_model)"""
    embed_set = set(embedding_ids or ())
    loaded_set = set(loaded_models or ())

    loaded_non_embed = []
    other_non_embed = []
    remaining = []
    seen = set()

    def _is_embed(mid):
        return (mid in embed_set) or _is_embedding_model_id(mid)

    for mid in (loaded_models or ()):
        m = str(mid or '').strip()
        if not m or m in seen:
            continue
        seen.add(m)
        if _is_embed(m):
            remaining.append(m)
        else:
            loaded_non_embed.append(m)

    for mid in (all_models or ()):
        m = str(mid or '').strip()
        if not m or m in seen:
            continue
        seen.add(m)
        if _is_embed(m):
            remaining.append(m)
        elif m in loaded_set:
            loaded_non_embed.append(m)
        else:
            other_non_embed.append(m)

    ordered = loaded_non_embed + other_non_embed + remaining
    if loaded_non_embed:
        recommended = loaded_non_embed[0]
    elif other_non_embed:
        recommended = other_non_embed[0]
    elif ordered:
        recommended = ordered[0]
    else:
        recommended = ''
    return ordered, recommended


def detect_local_ai_service(backend: str, custom_base_url: str = '', timeout: float = 2.5) -> dict:
    """自动探测本机运行的 Ollama 或 LM Studio 服务及其已安装/已加载模型列表"""
    b = str(backend or '').strip().lower()
    if b not in ('ollama', 'lmstudio'):
        return {
            'ok': False,
            'running': False,
            'backend': b,
            'base_url': '',
            'models': [],
            'loaded_models': [],
            'recommended_model': '',
            'error': f'不支持的本地 AI 后端: {backend}',
        }

    default_port = 11434 if b == 'ollama' else 1234
    origins = []

    def _add_origin(val: str, require_local: bool = False):
        norm = _normalize_local_origin(val, default_port)
        if not norm:
            return
        if require_local and not is_local_ai_url(norm):
            return
        if norm not in origins:
            origins.append(norm)

    if custom_base_url:
        _add_origin(custom_base_url, require_local=False)
    if b == 'ollama':
        env_host = os.environ.get('OLLAMA_HOST', '').strip()
        if env_host:
            _add_origin(env_host, require_local=True)
        _add_origin('http://127.0.0.1:11434', require_local=True)
        _add_origin('http://localhost:11434', require_local=True)
    else:
        _add_origin('http://127.0.0.1:1234', require_local=True)
        _add_origin('http://localhost:1234', require_local=True)

    probe_timeout = max(0.3, float(timeout or 2.5))

    if b == 'ollama':
        for origin in origins:
            reachable = False
            loaded = []
            installed = []

            code_ps, ps_data = _local_probe_get_json(f'{origin}/api/ps', probe_timeout)
            if code_ps is not None and 200 <= code_ps < 300 and isinstance(ps_data, dict):
                if isinstance(ps_data.get('models'), list):
                    reachable = True
                    for item in ps_data['models']:
                        if isinstance(item, dict):
                            mid = str(item.get('name') or item.get('model') or '').strip()
                            if mid and mid not in loaded:
                                loaded.append(mid)

            code_tags, tags_data = _local_probe_get_json(f'{origin}/api/tags', probe_timeout)
            if code_tags is not None and 200 <= code_tags < 300 and isinstance(tags_data, dict):
                if isinstance(tags_data.get('models'), list):
                    reachable = True
                    for item in tags_data['models']:
                        if isinstance(item, dict):
                            mid = str(item.get('name') or item.get('model') or '').strip()
                            if mid and mid not in installed:
                                installed.append(mid)

            if not installed:
                code_v1, v1_data = _local_probe_get_json(f'{origin}/v1/models', probe_timeout)
                if code_v1 is not None and 200 <= code_v1 < 300 and isinstance(v1_data, dict):
                    raw_list = v1_data.get('data') if isinstance(v1_data.get('data'), list) else (
                        v1_data.get('models') if isinstance(v1_data.get('models'), list) else None
                    )
                    if raw_list is not None:
                        reachable = True
                        for item in raw_list:
                            if isinstance(item, dict):
                                mid = str(item.get('id') or item.get('name') or '').strip()
                                if mid and mid not in installed:
                                    installed.append(mid)

            if reachable:
                ordered, recommended = _order_detected_models(installed, loaded)
                base_url = f'{origin}/v1'
                if ordered:
                    return {
                        'ok': True,
                        'running': True,
                        'backend': 'ollama',
                        'base_url': base_url,
                        'models': ordered,
                        'loaded_models': loaded,
                        'recommended_model': recommended,
                        'error': '',
                    }
                return {
                    'ok': False,
                    'running': True,
                    'backend': 'ollama',
                    'base_url': base_url,
                    'models': [],
                    'loaded_models': [],
                    'recommended_model': '',
                    'error': '已检测到 Ollama 服务，但尚未下载任何模型（请先执行 ollama pull）',
                }

        return {
            'ok': False,
            'running': False,
            'backend': 'ollama',
            'base_url': 'http://127.0.0.1:11434/v1',
            'models': [],
            'loaded_models': [],
            'recommended_model': '',
            'error': '未检测到本地 Ollama 服务（默认端口 11434），请先启动 Ollama',
        }

    # LM Studio
    for origin in origins:
        reachable = False
        loaded = []
        all_models = []
        embed_ids = set()
        got_v0 = False

        code_v0, v0_data = _local_probe_get_json(f'{origin}/api/v0/models', probe_timeout)
        if code_v0 is not None and 200 <= code_v0 < 300:
            items = None
            if isinstance(v0_data, dict) and isinstance(v0_data.get('data'), list):
                items = v0_data['data']
            elif isinstance(v0_data, list):
                items = v0_data
            if items is not None:
                reachable = True
                got_v0 = True
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    mid = str(item.get('id') or item.get('name') or '').strip()
                    if not mid:
                        continue
                    if mid not in all_models:
                        all_models.append(mid)
                    mtype = str(item.get('type') or '').strip().lower()
                    if mtype == 'embeddings' or _is_embedding_model_id(mid):
                        embed_ids.add(mid)
                    state = str(item.get('state') or '').strip().lower()
                    if state == 'loaded' and mid not in loaded:
                        loaded.append(mid)

        code_v1, v1_data = _local_probe_get_json(f'{origin}/v1/models', probe_timeout)
        if code_v1 is not None and 200 <= code_v1 < 300 and isinstance(v1_data, dict) and isinstance(v1_data.get('data'), list):
            reachable = True
            raw_v1 = v1_data['data']
            for item in raw_v1:
                if not isinstance(item, dict):
                    continue
                mid = str(item.get('id') or item.get('name') or '').strip()
                if not mid:
                    continue
                if mid not in all_models:
                    all_models.append(mid)
                if not got_v0 and mid not in loaded:
                    loaded.append(mid)

        if reachable:
            ordered, recommended = _order_detected_models(all_models, loaded, embedding_ids=embed_ids)
            base_url = f'{origin}/v1'
            if ordered:
                return {
                    'ok': True,
                    'running': True,
                    'backend': 'lmstudio',
                    'base_url': base_url,
                    'models': ordered,
                    'loaded_models': loaded,
                    'recommended_model': recommended,
                    'error': '',
                }
            return {
                'ok': False,
                'running': True,
                'backend': 'lmstudio',
                'base_url': base_url,
                'models': [],
                'loaded_models': [],
                'recommended_model': '',
                'error': '已检测到 LM Studio 服务，但尚未加载模型（请在 LM Studio 中加载模型并开启本地服务器）',
            }

    return {
        'ok': False,
        'running': False,
        'backend': 'lmstudio',
        'base_url': 'http://127.0.0.1:1234/v1',
        'models': [],
        'loaded_models': [],
        'recommended_model': '',
        'error': '未检测到本地 LM Studio 服务（默认端口 1234），请先启动 LM Studio 并开启本地服务器',
    }


def fetch_ai_models(base_url, api_key='', timeout=10):
    """从 OpenAI 兼容接口拉取官方模型列表，返回 (models, error_msg)"""
    endpoint = _build_models_endpoint(base_url)
    if not endpoint:
        return [], '请先填写接口地址'

    headers = {'Accept': 'application/json'}
    key = (api_key or '').strip()
    if key:
        headers['Authorization'] = f'Bearer {key}'

    req_kwargs = {'headers': headers, 'timeout': timeout}
    if is_local_ai_url(endpoint):
        req_kwargs['proxies'] = dict(_LOCAL_NO_PROXY)

    try:
        resp = _session.get(endpoint, **req_kwargs)
    except Exception as e:
        return [], f'网络请求失败: {e}'

    if resp.status_code in (401, 403):
        return [], '认证失败，请检查 API Key 是否正确'
    if resp.status_code >= 400:
        detail = ''
        try:
            err_data = resp.json()
            if isinstance(err_data, dict):
                err_obj = err_data.get('error')
                if isinstance(err_obj, dict):
                    detail = str(err_obj.get('message') or '').strip()
                elif err_obj:
                    detail = str(err_obj).strip()
        except Exception:
            pass
        msg = f'HTTP {resp.status_code}' + (f': {detail}' if detail else '')
        return [], msg

    try:
        data = resp.json()
    except Exception as e:
        return [], f'响应解析失败: {e}'

    raw_items = []
    if isinstance(data, dict):
        if isinstance(data.get('data'), list):
            raw_items = data['data']
        elif isinstance(data.get('models'), list):
            raw_items = data['models']
    elif isinstance(data, list):
        raw_items = data

    # Google Gemini OpenAI 兼容端点返回的 id 常带 models/ 前缀
    is_gemini_compat = 'generativelanguage.googleapis.com' in endpoint.lower()
    seen = set()
    models = []
    for item in raw_items:
        mid = ''
        if isinstance(item, str):
            mid = item.strip()
        elif isinstance(item, dict):
            mid = str(item.get('id') or item.get('name') or '').strip()
        if not mid:
            continue
        if is_gemini_compat and mid.startswith('models/'):
            mid = mid[len('models/'):]
        if mid not in seen:
            seen.add(mid)
            models.append(mid)

    models.sort(key=str.lower)
    if not models:
        return [], '接口未返回可用模型'
    return models, ''


def translate_ai(text, src='ja', dest='zh-CN', api_key='', base_url='', model=''):
    """AI 单条翻译（OpenAI 兼容接口：阿里云百炼 / DeepSeek / OpenAI / 豆包 / 本地 Ollama / LM Studio）"""
    if not model:
        return None
    url_norm = (base_url or 'https://api.openai.com/v1').rstrip('/')
    # 本地 Ollama / LM Studio 允许空 api_key
    is_local = is_local_ai_url(url_norm)
    if not api_key and not is_local:
        return None

    exact = lookup_glossary_exact(text, src_lang=src)
    if exact is not None:
        return exact

    endpoint = url_norm if url_norm.endswith('/chat/completions') else url_norm + '/chat/completions'
    sys_prompt = build_ai_system_prompt(src, dest, is_batch=False)

    headers = {'Content-Type': 'application/json'}
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'

    payload = {
        'model': model,
        'messages': [
            {'role': 'system', 'content': sys_prompt},
            {'role': 'user', 'content': text},
        ],
        'temperature': 0.1,
        'max_tokens': 1024,
    }
    _apply_ai_speed_options(payload, url_norm, model)

    post_kwargs = {'json': payload, 'headers': headers, 'timeout': 15}
    if is_local:
        post_kwargs['proxies'] = dict(_LOCAL_NO_PROXY)

    try:
        post_kwargs['timeout'] = (10, 60) if is_local else 15
        resp = _session.post(endpoint, **post_kwargs)
        result = resp.json()
        if 'choices' in result and result['choices']:
            msg = result['choices'][0].get('message') or {}
            content = strip_think_tags(msg.get('content') or '')
            if content:
                return content
        elif 'error' in result:
            print(f'[translate_ai] API错误: {result["error"]}')
    except Exception as e:
        print(f'[translate_ai] 失败: {e}')
    return None


def split_ai_batches(texts, max_items=12, max_chars=1600):
    """将待翻译文本拆分为较小批次，便于并发请求并即时流式上屏"""
    batches = []
    cur_batch = []
    cur_chars = 0
    for i, t in enumerate(texts):
        if (len(cur_batch) >= max_items or cur_chars + len(t) > max_chars) and cur_batch:
            batches.append(cur_batch)
            cur_batch = []
            cur_chars = 0
        cur_batch.append((i, t))
        cur_chars += len(t) + 12
    if cur_batch:
        batches.append(cur_batch)
    return batches


def plan_ai_chunks(texts, turbo_mode=True, max_items=12, turbo_chunk_size=2,
                   long_text_len=45, max_chars=1600):
    """规划 AI 并发分片：极速模式对长句单独 1 条快车道优先并发，短词按细粒度小分片并发"""
    if not texts:
        return []
    if not turbo_mode:
        if len(texts) >= 8:
            eff_items = min(max_items, 6)
            eff_chars = min(max_chars, 900)
        else:
            eff_items = max_items
            eff_chars = max_chars
        return split_ai_batches(texts, max_items=eff_items, max_chars=eff_chars)

    c_size = max(1, min(24, int(turbo_chunk_size)))
    eff_char_limit = max(int(max_chars), 2400) if c_size >= 16 else int(max_chars)
    short_char_limit = min(eff_char_limit, max(420, c_size * 120))
    long_chunks = []
    short_items = []
    for orig_idx, t in enumerate(texts):
        s = str(t or '')
        if len(s) >= long_text_len:
            long_chunks.append([(orig_idx, t)])
        else:
            short_items.append((orig_idx, t))

    long_chunks.sort(key=lambda ch: len(str(ch[0][1] or '')), reverse=True)

    short_chunks = []
    cur_batch = []
    cur_chars = 0
    for orig_idx, t in short_items:
        s_len = len(str(t or ''))
        if (len(cur_batch) >= c_size or cur_chars + s_len > short_char_limit) and cur_batch:
            short_chunks.append(cur_batch)
            cur_batch = []
            cur_chars = 0
        cur_batch.append((orig_idx, t))
        cur_chars += s_len + 12
    if cur_batch:
        short_chunks.append(cur_batch)

    return long_chunks + short_chunks


_HIGH_TTFT_PROXY_HOSTS = ('open-design.ai', 'openrouter.ai')


def resolve_ai_chunk_strategy(base_url, model, turbo_mode=True, batch_limit=12,
                              turbo_chunk_size=6, max_concurrency=8, last_ttft_ms=None):
    """结合接口网关首字延迟特征与历史实测 TTFT，自适应决定并发分片策略"""
    if is_local_ai_url(base_url):
        # 本地/局域网单卡推理并发请求会造成严重 KV 竞争与排队超时，合并为单路 SSE 流式批处理最快出字
        eff_chunk_size = max(18, min(24, max(int(batch_limit), int(turbo_chunk_size), 18)))
        return True, eff_chunk_size, 120, 1
    url_l = str(base_url or '').lower()
    is_high_ttft = any(h in url_l for h in _HIGH_TTFT_PROXY_HOSTS) or (
        last_ttft_ms is not None and int(last_ttft_ms) >= 1200
    )
    if not turbo_mode:
        return False, int(batch_limit), 45, max(2, min(int(max_concurrency), 4))
    if is_high_ttft:
        # 高首字延迟网关在多路并发下会明显排队抬升尾延迟，合并短词为单批 SSE 流式整批可最快出字
        eff_chunk_size = max(16, min(24, max(int(batch_limit), int(turbo_chunk_size), 24)))
        eff_max_conc = max(2, min(int(max_concurrency), 2))
        return True, eff_chunk_size, 90, eff_max_conc
    return True, max(1, min(12, int(turbo_chunk_size))), 45, max(2, min(32, int(max_concurrency)))


class _IncrementalJsonPairExtractor:
    """增量提取顶层 JSON 对象中的字符串键值对（用于 SSE 流式逐条上屏，自动忽略 <think>...</think> 思考段）"""

    _OPEN_TAG = '<think>'
    _CLOSE_TAG = '</think>'

    def __init__(self):
        self._started = False
        self._state = 'seek'  # seek -> expect_key -> expect_colon -> expect_val -> expect_comma -> done
        self._in_str = False
        self._str_escape = False
        self._str_target = None  # 'key' | 'val'
        self._str_buf = []
        self._cur_key = None
        self._skip_depth = 0
        self._skip_in_str = False
        self._skip_escape = False
        self._in_think = False
        self._think_buf = ''

    def _filter_think_stream(self, text: str) -> str:
        """流式过滤 <think>...</think> 标签内容（支持标签跨 SSE 分片截断）"""
        if not text:
            return ''
        buf = self._think_buf + text
        self._think_buf = ''
        out = []
        while buf:
            low = buf.lower()
            if self._in_think:
                end_idx = low.find(self._CLOSE_TAG)
                if end_idx != -1:
                    buf = buf[end_idx + len(self._CLOSE_TAG):]
                    self._in_think = False
                else:
                    # 仅保留末尾可能构成闭合标签前缀的至多 7 个字符
                    keep = len(self._CLOSE_TAG) - 1
                    self._think_buf = buf[-keep:] if len(buf) > keep else buf
                    break
            else:
                start_idx = low.find(self._OPEN_TAG)
                if start_idx != -1:
                    if start_idx > 0:
                        out.append(buf[:start_idx])
                    buf = buf[start_idx + len(self._OPEN_TAG):]
                    self._in_think = True
                else:
                    # 检查末尾是否恰好以 '<think>' 的真前缀结尾（且不在已开始的字符串内）
                    hold = 0
                    if not self._in_str:
                        max_check = min(len(buf), len(self._OPEN_TAG) - 1)
                        for k in range(max_check, 0, -1):
                            if self._OPEN_TAG.startswith(low[-k:]):
                                hold = k
                                break
                    if hold:
                        if len(buf) > hold:
                            out.append(buf[:-hold])
                        self._think_buf = buf[-hold:]
                    else:
                        out.append(buf)
                    break
        return ''.join(out)

    def feed(self, text):
        if not text or self._state == 'done':
            return []
        text = self._filter_think_stream(text)
        if not text:
            return []
        pairs = []
        for ch in text:
            if not self._started:
                if ch == '{':
                    self._started = True
                    self._state = 'expect_key'
                continue

            if self._state == 'done':
                break

            if self._in_str:
                self._str_buf.append(ch)
                if self._str_escape:
                    self._str_escape = False
                elif ch == '\\':
                    self._str_escape = True
                elif ch == '"':
                    self._in_str = False
                    raw_lit = ''.join(self._str_buf)
                    self._str_buf.clear()
                    try:
                        val = json.loads(raw_lit, strict=False)
                    except Exception:
                        val = raw_lit[1:-1]
                    if self._str_target == 'key':
                        self._cur_key = str(val)
                        self._state = 'expect_colon'
                    else:
                        if self._cur_key is not None:
                            pairs.append((self._cur_key, str(val)))
                        self._cur_key = None
                        self._state = 'expect_comma'
                continue

            if self._state == 'skip_nested':
                if self._skip_in_str:
                    if self._skip_escape:
                        self._skip_escape = False
                    elif ch == '\\':
                        self._skip_escape = True
                    elif ch == '"':
                        self._skip_in_str = False
                else:
                    if ch == '"':
                        self._skip_in_str = True
                        self._skip_escape = False
                    elif ch in '{[':
                        self._skip_depth += 1
                    elif ch in '}]':
                        self._skip_depth -= 1
                        if self._skip_depth <= 0:
                            self._cur_key = None
                            self._state = 'expect_comma'
                continue

            if self._state == 'skip_scalar':
                if ch == ',':
                    self._cur_key = None
                    self._state = 'expect_key'
                elif ch == '}':
                    self._cur_key = None
                    self._state = 'done'
                continue

            if ch.isspace():
                continue

            if self._state == 'expect_key':
                if ch == '"':
                    self._in_str = True
                    self._str_escape = False
                    self._str_target = 'key'
                    self._str_buf = ['"']
                elif ch == ',':
                    continue
                elif ch == '}':
                    self._state = 'done'
                elif ch in '{[':
                    self._skip_depth = 1
                    self._skip_in_str = False
                    self._skip_escape = False
                    self._state = 'skip_nested'
            elif self._state == 'expect_colon':
                if ch == ':':
                    self._state = 'expect_val'
                elif ch == '}':
                    self._cur_key = None
                    self._state = 'done'
                elif ch == ',':
                    self._cur_key = None
                    self._state = 'expect_key'
            elif self._state == 'expect_val':
                if ch == '"':
                    self._in_str = True
                    self._str_escape = False
                    self._str_target = 'val'
                    self._str_buf = ['"']
                elif ch in '{[':
                    self._skip_depth = 1
                    self._skip_in_str = False
                    self._skip_escape = False
                    self._state = 'skip_nested'
                elif ch == '}':
                    self._cur_key = None
                    self._state = 'done'
                elif ch == ',':
                    self._cur_key = None
                    self._state = 'expect_key'
                else:
                    self._state = 'skip_scalar'
            elif self._state == 'expect_comma':
                if ch == ',':
                    self._state = 'expect_key'
                elif ch == '}':
                    self._state = 'done'
                elif ch == '"':
                    self._in_str = True
                    self._str_escape = False
                    self._str_target = 'key'
                    self._str_buf = ['"']
        return pairs


def _parse_sse_stream(resp, t0, on_pair=None, cancel_event=None,
                      on_first_token=None, on_delta=None, stream_stats=None):
    """按 UTF-8 解析 OpenAI 兼容 SSE 流式响应，返回 (content, ttft_ms, api_error)"""
    content_parts = []
    reasoning_parts = []
    chunk_count = 0
    usage_completion_tokens = None
    ttft_ms = None
    finish_reason = None
    api_err = ''
    pair_extractor = _IncrementalJsonPairExtractor() if on_pair is not None else None
    for raw_line in resp.iter_lines(decode_unicode=False):
        if cancel_event is not None and cancel_event.is_set():
            break
        if not raw_line:
            continue
        if isinstance(raw_line, bytes):
            line = raw_line.decode('utf-8', errors='replace').strip()
        else:
            line = str(raw_line).strip()
        if not line.startswith('data:'):
            continue
        payload_str = line[5:].strip()
        if not payload_str or payload_str == '[DONE]':
            continue
        try:
            ev = json.loads(payload_str)
        except Exception:
            continue
        if not isinstance(ev, dict):
            continue
        if 'error' in ev and ev['error']:
            err_obj = ev['error']
            detail = err_obj.get('message') if isinstance(err_obj, dict) else str(err_obj)
            api_err = f'API 错误: {str(detail)[:140]}'
            break
        usage = ev.get('usage')
        if isinstance(usage, dict):
            ct = usage.get('completion_tokens')
            if isinstance(ct, int) and not isinstance(ct, bool) and ct > 0:
                usage_completion_tokens = int(ct)
        choices = ev.get('choices') or []
        if not choices:
            continue
        choice0 = choices[0]
        if isinstance(choice0, dict) and choice0.get('finish_reason'):
            finish_reason = str(choice0['finish_reason'])
        delta = (choice0.get('delta') if isinstance(choice0, dict) else None) or {}
        d_text = delta.get('content')
        d_reason = delta.get('reasoning_content')
        if ttft_ms is None and (d_text or d_reason):
            ttft_ms = int(round((time.perf_counter() - t0) * 1000))
            if on_first_token is not None:
                try:
                    on_first_token(ttft_ms)
                except Exception:
                    pass
        if d_reason:
            reasoning_parts.append(str(d_reason))
            chunk_count += 1
        if d_text:
            text_chunk = str(d_text)
            content_parts.append(text_chunk)
            chunk_count += 1
            if on_delta is not None:
                try:
                    on_delta(text_chunk)
                except Exception:
                    pass
            if pair_extractor is not None and on_pair is not None:
                for k_str, val_str in pair_extractor.feed(text_chunk):
                    if cancel_event is not None and cancel_event.is_set():
                        break
                    on_pair(k_str, val_str)
                    if cancel_event is not None and cancel_event.is_set():
                        break
        if cancel_event is not None and cancel_event.is_set():
            break
    if isinstance(stream_stats, dict):
        stream_stats['usage_completion_tokens'] = usage_completion_tokens
        stream_stats['chunk_count'] = chunk_count
        stream_stats['raw_output_text'] = ''.join(content_parts) + ''.join(reasoning_parts)
        stream_stats['finish_reason'] = finish_reason
        stream_stats['has_reasoning'] = bool(reasoning_parts)
    return ''.join(content_parts).strip(), ttft_ms, api_err


def translate_ai_chunk(batch, sys_prompt, src='ja', dest='zh-CN', api_key='', base_url='', model='',
                       metrics_out=None, on_item=None, cancel_event=None,
                       include_usage=False, on_first_token=None, on_delta=None):
    """翻译单个 AI 分片并测量真实首字延迟（TTFT）与生成速度，返回 (dict[orig_idx, translated], error_msg)"""
    if not batch:
        return {}, ''
    if cancel_event is not None and cancel_event.is_set():
        return {}, ''
    if not model:
        return {}, '未配置 AI 模型'

    url_norm = (base_url or 'https://api.openai.com/v1').rstrip('/')
    is_local = is_local_ai_url(url_norm)
    if not api_key and not is_local:
        return {}, '未配置 AI API Key'

    endpoint = url_norm if url_norm.endswith('/chat/completions') else url_norm + '/chat/completions'
    headers = {'Content-Type': 'application/json'}
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'

    payload_dict = {str(j): t for j, (_, t) in enumerate(batch)}
    json_payload = json.dumps(payload_dict, ensure_ascii=False)
    user_content = json_payload
    if (sys_prompt and '\nGlossary:' not in sys_prompt
            and len(sys_prompt) >= 60
            and config.get('ai_use_glossary', True)):
        rel_terms = _get_relevant_glossary([t for _, t in batch], max_items=40, src_lang=src)
        if rel_terms:
            glossary_block = '\n'.join(f'- {k} => {v}' for k, v in rel_terms)
            user_content = f'Glossary:\n{glossary_block}\n\n{json_payload}'

    max_tok_cap = 4096 if len(batch) >= 12 else 2048
    payload = {
        'model': model,
        'messages': [
            {'role': 'system', 'content': sys_prompt},
            {'role': 'user', 'content': user_content},
        ],
        'temperature': 0.1,
        'max_tokens': min(max_tok_cap, max(256, len(json_payload) * 3)),
        'stream': True,
    }
    if include_usage:
        payload['stream_options'] = {'include_usage': True}
    if sys_prompt and 'json' in sys_prompt.lower():
        with _json_mode_lock:
            json_mode_ok = endpoint not in _json_mode_unsupported
        if json_mode_ok:
            payload['response_format'] = {'type': 'json_object'}
    _apply_ai_speed_options(payload, url_norm, model)

    streamed_out = {}
    first_key_seen = [None]
    zero_based_confirmed = [len(batch) == 1]

    def _on_pair(k_str, val_str):
        if cancel_event is not None and cancel_event.is_set():
            return
        k_clean = str(k_str or '').strip()
        if not k_clean.isdigit():
            return
        j = int(k_clean)
        if first_key_seen[0] is None:
            first_key_seen[0] = j
            if j == 0:
                zero_based_confirmed[0] = True
        if not zero_based_confirmed[0]:
            return
        if j < 0 or j >= len(batch):
            return
        orig_idx = batch[j][0]
        val_clean = str(val_str or '').strip()
        if not val_clean or orig_idx in streamed_out:
            return
        streamed_out[orig_idx] = val_clean
        if on_item is not None:
            try:
                on_item(orig_idx, val_clean)
            except Exception:
                pass

    _speed_opt_keys = ('thinking', 'reasoning', 'reasoning_effort', 'enable_thinking')
    resp = None
    empty_retry_done = False

    def _close_active_resp():
        nonlocal resp
        _unregister_active_response(cancel_event, resp)
        if resp is not None:
            try:
                resp.close()
            except Exception:
                pass
            resp = None

    def _try_empty_retry(has_reasoning, finish_reason):
        nonlocal payload, empty_retry_done
        if not empty_retry_done and (cancel_event is None or not cancel_event.is_set()):
            if has_reasoning and finish_reason == 'length':
                empty_retry_done = True
                payload = dict(payload)
                payload['max_tokens'] = min(8192, max(int(payload.get('max_tokens', 256)) * 4, 2048))
                _close_active_resp()
                return True, ''
            if 'response_format' in payload:
                empty_retry_done = True
                payload = dict(payload)
                payload.pop('response_format', None)
                _close_active_resp()
                return True, ''
        err_label = 'AI 思考耗时超限，未输出译文' if (has_reasoning and finish_reason == 'length') else 'AI 返回为空'
        return False, err_label

    def _chunk_post(req_payload, stream=True):
        kwargs = {
            'json': req_payload,
            'headers': headers,
            'timeout': (10, 60) if is_local else (10, 25),
        }
        if stream:
            kwargs['stream'] = True
        if is_local:
            kwargs['proxies'] = dict(_LOCAL_NO_PROXY)
        return _session.post(endpoint, **kwargs)

    try:
        while True:
            streamed_out.clear()
            first_key_seen[0] = None
            zero_based_confirmed[0] = (len(batch) == 1)

            if cancel_event is not None and cancel_event.is_set():
                return {}, ''
            t0 = time.perf_counter()
            resp = _chunk_post(payload, stream=True)
            _register_active_response(cancel_event, resp)
            if cancel_event is not None and cancel_event.is_set():
                return {}, ''
            if resp.status_code == 429:
                _close_active_resp()
                delay = random.uniform(0.35, 0.70)
                if cancel_event is not None:
                    if cancel_event.wait(delay):
                        return {}, ''
                else:
                    time.sleep(delay)
                if cancel_event is not None and cancel_event.is_set():
                    return {}, ''
                t0 = time.perf_counter()
                resp = _chunk_post(payload, stream=True)
                _register_active_response(cancel_event, resp)
                if cancel_event is not None and cancel_event.is_set():
                    return {}, ''
            if resp.status_code in (400, 422) and (
                'stream_options' in payload
                or 'response_format' in payload
                or any(k in payload for k in _speed_opt_keys)
            ):
                err_msg_400 = _extract_http_error(resp)
                err_low = err_msg_400.lower()
                drop_stream_opt = (
                    'stream_options' in payload
                    and any(tok in err_low for tok in ('stream_options', 'usage', 'unknown', 'extra', 'invalid', 'unsupported'))
                )
                drop_resp_fmt = (
                    'response_format' in payload
                    and any(tok in err_low for tok in ('response_format', 'json_object', 'json_schema', 'extra', 'unsupported'))
                )
                drop_speed_opts = (
                    [k for k in _speed_opt_keys if k in payload]
                    if any(tok in err_low for tok in ('thinking', 'reasoning', 'enable_thinking'))
                    else []
                )
                if drop_stream_opt or drop_resp_fmt or drop_speed_opts:
                    _close_active_resp()
                    if cancel_event is not None and cancel_event.is_set():
                        return {}, ''
                    payload = dict(payload)
                    if drop_stream_opt:
                        payload.pop('stream_options', None)
                    if drop_resp_fmt:
                        payload.pop('response_format', None)
                        with _json_mode_lock:
                            _json_mode_unsupported.add(endpoint)
                    for sk in drop_speed_opts:
                        payload.pop(sk, None)
                    t0 = time.perf_counter()
                    resp = _chunk_post(payload, stream=True)
                    _register_active_response(cancel_event, resp)
                    if cancel_event is not None and cancel_event.is_set():
                        return {}, ''
            if resp.status_code in (400, 422) and payload.get('stream'):
                err_msg_400 = _extract_http_error(resp)
                if 'stream' in err_msg_400.lower():
                    _close_active_resp()
                    if cancel_event is not None and cancel_event.is_set():
                        return {}, ''
                    fallback_payload = dict(payload)
                    fallback_payload.pop('stream', None)
                    fallback_payload.pop('stream_options', None)
                    t0 = time.perf_counter()
                    resp = _chunk_post(fallback_payload, stream=False)
                    _register_active_response(cancel_event, resp)
                    if cancel_event is not None and cancel_event.is_set():
                        return {}, ''

            if resp.status_code >= 400:
                err_msg = _extract_http_error(resp)
                print(f'[translate_ai_chunk] {err_msg}')
                return {}, err_msg

            ctype = str((getattr(resp, 'headers', None) or {}).get('content-type') or '').lower()
            if 'text/event-stream' in ctype:
                stream_stats = {}
                content, ttft_ms, api_err = _parse_sse_stream(
                    resp,
                    t0,
                    on_pair=_on_pair if on_item else None,
                    cancel_event=cancel_event,
                    on_first_token=on_first_token,
                    on_delta=on_delta,
                    stream_stats=stream_stats,
                )
                if cancel_event is not None and cancel_event.is_set():
                    return {}, ''
                total_ms = int(round((time.perf_counter() - t0) * 1000))
                if ttft_ms is None:
                    ttft_ms = total_ms
                if api_err:
                    print(f'[translate_ai_chunk] {api_err}')
                    return {}, api_err
                if content:
                    clean_content = strip_think_tags(content)
                    if not clean_content:
                        should_retry, empty_err = _try_empty_retry(
                            True,
                            stream_stats.get('finish_reason'),
                        )
                        if should_retry:
                            continue
                        return {}, empty_err
                    out = dict(streamed_out)
                    parsed = _parse_batch_response(clean_content, len(batch))
                    for j, (orig_idx, _) in enumerate(batch):
                        if j < len(parsed) and parsed[j] and orig_idx not in out:
                            out[orig_idx] = parsed[j]
                    usage_ct = stream_stats.get('usage_completion_tokens')
                    if usage_ct is not None:
                        output_tokens = int(usage_ct)
                        tokens_estimated = False
                    else:
                        output_tokens = estimate_token_count(stream_stats.get('raw_output_text') or content)
                        tokens_estimated = True
                    tokens_per_sec = compute_token_speed(output_tokens, ttft_ms, total_ms, is_stream=True)
                    _record_ai_latency(model, ttft_ms, total_ms, tokens_per_sec=tokens_per_sec)
                    if isinstance(metrics_out, dict):
                        metrics_out.update({
                            'model': model,
                            'ttft_ms': ttft_ms,
                            'total_ms': total_ms,
                            'output_tokens': output_tokens,
                            'tokens_per_sec': tokens_per_sec,
                            'tokens_estimated': tokens_estimated,
                            'is_stream': True,
                        })
                    return out, ''
                should_retry, empty_err = _try_empty_retry(
                    bool(stream_stats.get('has_reasoning')),
                    stream_stats.get('finish_reason'),
                )
                if should_retry:
                    continue
                return {}, empty_err

            data = resp.json()
            if cancel_event is not None and cancel_event.is_set():
                return {}, ''
            total_ms = int(round((time.perf_counter() - t0) * 1000))
            ttft_ms = total_ms
            if 'choices' in data and data['choices']:
                choice0 = data['choices'][0]
                msg0 = (choice0.get('message') if isinstance(choice0, dict) else None) or {}
                raw_content = (msg0.get('content') or '').strip()
                content = strip_think_tags(raw_content)
                if not content:
                    should_retry, empty_err = _try_empty_retry(
                        bool(msg0.get('reasoning_content')) or ('<think' in raw_content.lower()),
                        choice0.get('finish_reason') if isinstance(choice0, dict) else None,
                    )
                    if should_retry:
                        continue
                    return {}, empty_err
                parsed = _parse_batch_response(content, len(batch))
                out = {}
                for j, (orig_idx, _) in enumerate(batch):
                    if j < len(parsed) and parsed[j]:
                        out[orig_idx] = parsed[j]
                usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
                ct = usage.get('completion_tokens')
                if isinstance(ct, int) and not isinstance(ct, bool) and ct > 0:
                    output_tokens = int(ct)
                    tokens_estimated = False
                else:
                    output_tokens = estimate_token_count(content)
                    tokens_estimated = True
                tokens_per_sec = compute_token_speed(output_tokens, ttft_ms, total_ms, is_stream=False)
                _record_ai_latency(model, ttft_ms, total_ms, tokens_per_sec=tokens_per_sec)
                if isinstance(metrics_out, dict):
                    metrics_out.update({
                        'model': model,
                        'ttft_ms': ttft_ms,
                        'total_ms': total_ms,
                        'output_tokens': output_tokens,
                        'tokens_per_sec': tokens_per_sec,
                        'tokens_estimated': tokens_estimated,
                        'is_stream': False,
                    })
                return out, ''
            if 'error' in data:
                err_obj = data['error']
                detail = err_obj.get('message') if isinstance(err_obj, dict) else str(err_obj)
                err_msg = f'API 错误: {str(detail)[:140]}'
                print(f'[translate_ai_chunk] {err_msg}')
                return {}, err_msg
            return {}, 'AI 返回为空'
    except Exception as e:
        if cancel_event is not None and cancel_event.is_set():
            return {}, ''
        err_msg = str(e)[:160]
        print(f'[translate_ai_chunk] 分片失败: {err_msg}')
        return {}, err_msg
    finally:
        _close_active_resp()


def translate_ai_batch(texts, src='ja', dest='zh-CN', api_key='', base_url='', model=''):
    """AI 结构化 JSON 批量翻译（固定 System Prompt 吃满 Prompt Cache，多分片并发）"""
    if not texts:
        return []
    if not model:
        return None

    url_norm = (base_url or 'https://api.openai.com/v1').rstrip('/')
    is_local = is_local_ai_url(url_norm)
    if not api_key and not is_local:
        return None

    sys_prompt = build_ai_system_prompt(src, dest, is_batch=True)
    batches = split_ai_batches(texts, max_items=12, max_chars=1600)
    result = list(texts)

    if len(batches) == 1:
        chunk_map, _ = translate_ai_chunk(
            batches[0], sys_prompt, src=src, dest=dest,
            api_key=api_key, base_url=base_url, model=model,
        )
        for orig_idx, val in chunk_map.items():
            result[orig_idx] = val
        return result

    futs = [
        _ai_batch_pool.submit(
            translate_ai_chunk, batch, sys_prompt, src, dest, api_key, base_url, model
        )
        for batch in batches
    ]
    for fut in futs:
        try:
            chunk_map, _ = fut.result(timeout=26)
            for orig_idx, val in chunk_map.items():
                result[orig_idx] = val
        except Exception as e:
            print(f'[translate_ai_batch] 并发批次失败: {e}')

    return result


def _parse_batch_response(content, expected_count):
    """解析 AI 批量翻译返回：优先 JSON 字典精确按键映射，回退到行号解析"""
    content = strip_think_tags(content)
    if not content:
        return [''] * expected_count
    obj = _extract_json_object(content)
    if obj is not None:
        out = []
        for j in range(expected_count):
            val = obj.get(str(j))
            if val is None:
                val = obj.get(str(j + 1))
            out.append(str(val).strip() if val is not None else '')
        if any(out):
            return out

    # 回退：按行号或纯行解析
    translated = []
    for line in content.split('\n'):
        line = line.strip()
        if not line:
            continue
        m = re.match(r'^\s*(\d+)[.)\]:\s-]\s*(.*)', line)
        if m:
            translated.append(m.group(2).strip())
        elif not line.startswith(('```', 'Translation', '翻译', '{', '}')):
            translated.append(line)

    while len(translated) < expected_count:
        translated.append('')
    return translated[:expected_count]


PROVIDERS = {
    'ai': {
        'name': 'AI 翻译', 'func': translate_ai, 'needs_key': True,
        'desc': '推荐：支持百炼 / DeepSeek / 豆包 / OpenAI / OpenRouter / OpenCode / Gemini / Grok / Ollama，懂游戏语境与术语词典',
    },
    'baidu': {
        'name': '百度翻译', 'func': translate_baidu, 'needs_key': True,
        'desc': '国内速度快，需注册 AppID/密钥，免费额度 1万字符/月',
    },
    'youdao': {
        'name': '有道翻译', 'func': translate_youdao, 'needs_key': True,
        'desc': '国内稳定，免费额度 48万字符/月，需注册 AppID/密钥',
    },
    'deepl': {
        'name': 'DeepL', 'func': translate_deepl, 'needs_key': True,
        'desc': '翻译质量高，需注册 API Key，免费 50万字符/月',
    },
}


# ============================================================
# 翻译核心
# ============================================================

_translate_cache = OrderedDict()
_mem_cache_lock = threading.Lock()
translate_pool = ThreadPoolExecutor(max_workers=32)
_MAX_CACHE_SIZE = 2000


def get_translate_pool():
    """获取共享翻译线程池；若曾被关闭则透明重建"""
    global translate_pool
    if getattr(translate_pool, '_shutdown', False):
        translate_pool = ThreadPoolExecutor(max_workers=32)
    return translate_pool


def is_target_language(text, lang):
    patterns = {
        'en': [r'[a-zA-Z]'],
        # 日文包含平假名、片假名、半角片假名以及汉字
        'ja': [r'[\u3040-\u309F\u30A0-\u30FF\u31F0-\u31FF\uFF65-\uFF9F\u4E00-\u9FFF\u3400-\u4DBF]'],
        'ko': [r'[\uAC00-\uD7AF\u1100-\u11FF]'],
        'zh-CN': [r'[\u4E00-\u9FFF]'],
        'fr': [r'[a-zA-Z]'],
        'de': [r'[a-zA-Z]'],
        'es': [r'[a-zA-Z]'],
    }.get(lang, [])
    if not patterns:
        return True
    return bool(re.search('|'.join(patterns), text))


def _normalize_text(text):
    if not text:
        return ''
    t = text.strip()
    t = re.sub(r'\s+', ' ', t)
    return t


def _cache_key(text, src, dest):
    pack_key = str(config.get('active_game_pack', 'none') or 'none').strip() or 'none'
    return f"{pack_key}|{src}|{dest}|{_normalize_text(text)}"


def split_sentences(text, max_len=480):
    """长文本按句末标点拆分，支持中/日/英混排"""
    if not text or len(text) <= max_len:
        return [text] if text else []

    parts = re.split(r'(?<=[.!?。！？；;])\s+', text)
    parts = [p for p in parts if p.strip()]
    result = []
    for p in parts:
        if len(p) <= max_len:
            result.append(p)
        else:
            if ' ' in p:
                words = p.split()
                cur = ''
                for w in words:
                    if len(cur) + len(w) + 1 <= max_len:
                        cur = (cur + ' ' + w).strip()
                    else:
                        if cur:
                            result.append(cur)
                        cur = w
                if cur:
                    result.append(cur)
            else:
                i = 0
                while i < len(p):
                    end = min(i + max_len, len(p))
                    if end < len(p):
                        for j in range(end, max(i + max_len // 2, i + 1), -1):
                            if j < len(p) and p[j - 1] in '。！？；.!?;':
                                end = j
                                break
                    result.append(p[i:end])
                    i = end
    return [r for r in result if r]


def translate_one(text, src='ja', dest='zh-CN', provider=None):
    """翻译单条文本，带术语精确命中、内存缓存和长句拆分"""
    if not text or not text.strip():
        return text

    exact = lookup_glossary_exact(text, src_lang=src)
    if exact is not None:
        return exact

    key = _cache_key(text, src, dest)
    with _mem_cache_lock:
        if key in _translate_cache:
            _translate_cache.move_to_end(key)
            return _translate_cache[key]

    sentences = split_sentences(text, max_len=480)
    if not sentences:
        return text

    provider_key = provider or config.get('translation_source', 'ai')

    if provider_key == 'ai':
        ai_cfg = config.get('ai', {})
        api_key = ai_cfg.get('api_key', '')
        base_url = ai_cfg.get('base_url', '')
        model = ai_cfg.get('model', '')
        is_local = is_local_ai_url(base_url)
        if model and (api_key or is_local):
            translated_parts = []
            for s in sentences:
                r = translate_ai(s, src, dest, api_key=api_key, base_url=base_url, model=model)
                translated_parts.append(r or s)
        else:
            translated_parts = list(sentences)

    elif provider_key in ('baidu', 'youdao', 'deepl'):
        translated_parts = [_translate_single_sentence(s, src, dest, provider_key) for s in sentences]

    else:
        from concurrent.futures import ThreadPoolExecutor as _TPE
        _sent_pool = _TPE(max_workers=min(2, len(sentences)))
        try:
            futs = [
                (i, s, _sent_pool.submit(_translate_single_sentence, s, src, dest, provider_key))
                for i, s in enumerate(sentences)
            ]
            translated_parts = [None] * len(sentences)
            for i, s, fut in futs:
                try:
                    translated_parts[i] = fut.result(timeout=15)
                except Exception:
                    translated_parts[i] = s
        finally:
            _sent_pool.shutdown(wait=False)

    sep = '' if dest == 'zh-CN' else ' '
    final = sep.join(translated_parts) if len(translated_parts) > 1 else translated_parts[0]

    with _mem_cache_lock:
        _translate_cache[key] = final
        _translate_cache.move_to_end(key)
        while len(_translate_cache) > _MAX_CACHE_SIZE:
            _translate_cache.popitem(last=False)
    return final


def _translate_deepl_batch(texts, src='ja', dest='zh-CN', api_key=''):
    """调用 DeepL 原生多文本数组接口批量翻译"""
    if not api_key or not texts:
        return None
    url = 'https://api-free.deepl.com/v2/translate'
    data = [
        ('auth_key', api_key),
        ('target_lang', DEEPL_LANG_MAP.get(dest, 'ZH')),
    ]
    if src != 'auto' and src in DEEPL_LANG_MAP:
        data.append(('source_lang', DEEPL_LANG_MAP[src]))
    for t in texts:
        data.append(('text', t))
    try:
        resp = _session.post(url, data=data, timeout=15)
        result = resp.json()
        items = result.get('translations')
        if isinstance(items, list) and len(items) == len(texts):
            return [str(it.get('text') or '') for it in items]
    except Exception as e:
        print(f'[translate_deepl_batch] 失败: {e}')
    return None


def translate_batch_non_ai(texts, src='ja', dest='zh-CN', provider=None):
    """非 AI 翻译源批量合并请求（降低 HTTP 往返次数），按行数校验失败自动回退逐条翻译"""
    if not texts:
        return []
    provider_key = provider or config.get('translation_source', 'ai')
    out = [None] * len(texts)

    # 先命中精确词典与线程安全 LRU 内存缓存
    batch_candidates = []
    for idx, t in enumerate(texts):
        if not t or not str(t).strip():
            out[idx] = t
            continue
        exact = lookup_glossary_exact(t, src_lang=src)
        if exact is not None:
            out[idx] = exact
            continue
        ckey = _cache_key(t, src, dest)
        with _mem_cache_lock:
            if ckey in _translate_cache:
                _translate_cache.move_to_end(ckey)
                out[idx] = _translate_cache[ckey]
                continue
        if provider_key in ('baidu', 'youdao', 'deepl') and '\n' not in t and len(t) <= 400:
            batch_candidates.append((idx, t))
        else:
            out[idx] = translate_one(t, src, dest, provider=provider_key)

    if not batch_candidates:
        return out

    # 切分为每批 <= 20 条、<= 1200 字符的合批请求
    chunks = []
    cur = []
    cur_chars = 0
    for idx, t in batch_candidates:
        if cur and (len(cur) >= 20 or cur_chars + len(t) + 1 > 1200):
            chunks.append(cur)
            cur = []
            cur_chars = 0
        cur.append((idx, t))
        cur_chars += len(t) + 1
    if cur:
        chunks.append(cur)

    for chunk in chunks:
        c_texts = [t for _, t in chunk]
        translated_chunk = None
        if len(c_texts) >= 2:
            if provider_key == 'deepl':
                api_key = config.get('deepl', {}).get('api_key', '')
                translated_chunk = _translate_deepl_batch(c_texts, src=src, dest=dest, api_key=api_key)
            else:
                joined = '\n'.join(c_texts)
                joined_res = _translate_single_sentence(joined, src, dest, provider_key)
                if joined_res and joined_res != joined:
                    lines = joined_res.split('\n')
                    if len(lines) == len(c_texts) and all(ln.strip() for ln in lines):
                        translated_chunk = [ln.strip() for ln in lines]

        if translated_chunk is not None:
            for (orig_idx, orig_t), tr_val in zip(chunk, translated_chunk):
                val = tr_val or orig_t
                out[orig_idx] = val
                ckey = _cache_key(orig_t, src, dest)
                with _mem_cache_lock:
                    _translate_cache[ckey] = val
                    _translate_cache.move_to_end(ckey)
                    while len(_translate_cache) > _MAX_CACHE_SIZE:
                        _translate_cache.popitem(last=False)
        else:
            for orig_idx, orig_t in chunk:
                out[orig_idx] = translate_one(orig_t, src, dest, provider=provider_key)

    return out


def _translate_single_sentence(sentence, src, dest, provider_key):
    """翻译单个句子"""
    prov = PROVIDERS.get(provider_key)
    if not prov:
        return sentence
    func = prov['func']

    if provider_key == 'baidu':
        appid = config.get('baidu', {}).get('appid', '')
        secret = config.get('baidu', {}).get('secret', '')
        r = func(sentence, src, dest, appid=appid, secret=secret) if (appid and secret) else None
    elif provider_key == 'youdao':
        youdao_cfg = config.get('youdao', {})
        appid = youdao_cfg.get('appid', '')
        secret = youdao_cfg.get('secret', '')
        r = func(sentence, src, dest, appid=appid, secret=secret) if (appid and secret) else None
    elif provider_key == 'deepl':
        api_key = config.get('deepl', {}).get('api_key', '')
        r = func(sentence, src, dest, api_key=api_key) if api_key else None
    else:
        r = func(sentence, src, dest)

    if not r:
        r = sentence
    return r
