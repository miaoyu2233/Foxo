"""OCR 模型与显卡加速管理：PP-OCRv5 日文增强模型与 DirectML 检测/识别按需下载及解析"""

import hashlib
import os
import threading
import zipfile
from functools import lru_cache
import requests

from foxo import config as _config_mod

PPOCR_V5_DET_ONNX_NAME = 'ch_PP-OCRv5_det_mobile.onnx'
PPOCR_V5_REC_ONNX_NAME = 'ch_PP-OCRv5_rec_mobile.onnx'
PPOCR_V5_REC_FP16_ONNX_NAME = 'ch_PP-OCRv5_rec_mobile_fp16.onnx'
PPOCR_V5_DICT_NAME = 'ppocrv5_dict.txt'

PPOCR_V5_KOREAN_REC_ONNX_NAME = 'korean_PP-OCRv5_rec_mobile.onnx'
PPOCR_V5_KOREAN_REC_FP16_ONNX_NAME = 'korean_PP-OCRv5_rec_mobile_fp16.onnx'
PPOCR_V5_KOREAN_DICT_NAME = 'ppocrv5_korean_dict.txt'
KOREAN_REC_ONNX_SHA256 = 'cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b'
KOREAN_REC_FP16_ONNX_SHA256 = '9515813c32c3e0c8f7b28af3b8a4add06077a071db130a4b8afc9a5787d37229'
KOREAN_DICT_SHA256 = 'a88071c68c01707489baa79ebe0405b7beb5cca229f4fc94cc3ef992328802d7'

JAPAN_REC_ONNX_NAME = 'japan_PP-OCRv4_rec_mobile.onnx'
JAPAN_REC_FP16_ONNX_NAME = 'japan_PP-OCRv4_rec_mobile_fp16.onnx'
DET_FP16_ONNX_NAME = 'ch_PP-OCRv4_det_infer_fp16.onnx'
JAPAN_REC_DICT_NAME = 'japan_dict.txt'
JAPAN_REC_MIN_BYTES = 1_000_000
FP16_MIN_BYTES = 500_000
FP16_DEFAULT_OP_BLOCK_LIST = (
    'Softmax', 'LayerNormalization', 'BatchNormalization',
    'ReduceMean', 'ReduceSum', 'Pow', 'Sqrt', 'Div',
    'Resize', 'TopK', 'NonMaxSuppression',
)

PPOCR_V5_DET_ONNX_URLS = (
    'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/onnx/PP-OCRv5/det/ch_PP-OCRv5_det_mobile.onnx',
    'https://huggingface.co/bluecopa/rapidocr-onnx/resolve/main/PP-OCRv5_det.onnx',
)
PPOCR_V5_REC_ONNX_URLS = (
    'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/onnx/PP-OCRv5/rec/ch_PP-OCRv5_rec_mobile.onnx',
    'https://huggingface.co/bluecopa/rapidocr-onnx/resolve/main/ch_PP-OCRv5_rec_mobile_infer.onnx',
)
PPOCR_V5_DICT_URLS = (
    'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/paddle/PP-OCRv5/rec/ch_PP-OCRv5_rec_mobile/ppocrv5_dict.txt',
    'https://huggingface.co/bluecopa/rapidocr-onnx/resolve/main/ppocrv5_dict.txt',
)
JAPAN_REC_ONNX_URLS = (
    'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/onnx/PP-OCRv4/rec/japan_PP-OCRv4_rec_mobile.onnx',
    'https://huggingface.co/DjB314/RapidOCR/resolve/main/onnx/PP-OCRv4/rec/japan_PP-OCRv4_rec_mobile.onnx',
)
JAPAN_REC_DICT_URLS = (
    'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/paddle/PP-OCRv4/rec/japan_PP-OCRv4_rec_mobile/japan_dict.txt',
    'https://huggingface.co/DjB314/RapidOCR/resolve/main/paddle/PP-OCRv4/rec/japan_PP-OCRv4_rec_mobile/japan_dict.txt',
)
KOREAN_REC_ONNX_URLS = (
    'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/onnx/PP-OCRv5/rec/korean_PP-OCRv5_rec_mobile.onnx',
    'https://huggingface.co/ogkalu/ppocr-v5-onnx/resolve/main/korean_PP-OCRv5_rec_mobile_infer.onnx',
)
KOREAN_DICT_URLS = (
    'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/paddle/PP-OCRv5/rec/korean_PP-OCRv5_rec_mobile/ppocrv5_korean_dict.txt',
    'https://huggingface.co/ogkalu/ppocr-v5-onnx/resolve/main/ppocrv5_korean_dict.txt',
)


_dml_available_cache = None


def invalidate_ocr_model_cache(clear_digests: bool = True):
    """重新探测 DirectML，并按需清空模型 SHA-256 校验缓存。"""
    global _dml_available_cache
    _dml_available_cache = None
    if clear_digests:
        _model_digest.cache_clear()


def is_directml_available() -> bool:
    """检测当前环境是否支持 DirectML 显卡推理加速"""
    global _dml_available_cache
    if _dml_available_cache is not None:
        return _dml_available_cache
    try:
        from onnxruntime import get_available_providers
        _dml_available_cache = 'DmlExecutionProvider' in (get_available_providers() or ())
    except Exception:
        _dml_available_cache = False
    return _dml_available_cache


def get_ocr_models_dir() -> str:
    """返回可写 OCR 模型存储目录"""
    return getattr(_config_mod, 'OCR_MODELS_DIR', os.path.join(_config_mod.APP_DIR, 'models', 'ocr'))


def _iter_ocr_model_dirs():
    """按用户可写目录优先、内置资源目录回退顺序枚举 OCR 模型目录"""
    candidates = [get_ocr_models_dir()]
    bundle_dir = getattr(_config_mod, 'BUNDLE_DIR', '')
    if bundle_dir:
        bundle_ocr_dir = os.path.join(bundle_dir, 'models', 'ocr')
        if bundle_ocr_dir not in candidates:
            candidates.append(bundle_ocr_dir)
    for folder in candidates:
        if folder and os.path.isdir(folder):
            yield folder


def get_v5_det_model_path():
    """查找本地或内置打包目录中的 PP-OCRv5 Mobile 检测模型，不存在返回 None"""
    for folder in _iter_ocr_model_dirs():
        p = os.path.join(folder, PPOCR_V5_DET_ONNX_NAME)
        try:
            if os.path.isfile(p) and os.path.getsize(p) >= JAPAN_REC_MIN_BYTES:
                return p
        except OSError:
            continue
    return None


# 可选日服 UI 识别模型自带字符表，不使用 Mobile 词典或同目录中未经校验的 FP16 副本。
JP_UI_MODEL_MAX_BYTES = 100 * 1024 * 1024

# 随 PC 端预置的 DirectML 专用 PP-OCRv6 medium FP16 日文 UI 识别模型（CPU 或异常自动回退 PP-OCRv5 mobile）
V6_FP16_MODEL_FILENAME = 'PP-OCRv6_medium_rec_ja_ui_fp16.onnx'
V6_FP16_MODEL_SHA256 = '7108913db946e1a2774cedce42cdae2efa991f8dcbafaf5f9f59b30d458e6e61'

JP_UI_MODELS = {
    'ja_ui': (
        'PP-OCRv6_medium_rec_ja_ui.onnx',
        'abbb15537320a055c2779fda9a71b7ec2def2bc968afbc8957ef77e1023ec61a',
    ),
    'ja_server': (
        'PP-OCRv5_server_rec_ja_ui.onnx',
        '5b8509e33c25553641f416fe94baf6918d0ffe05bc5e73152b5209a8344e11dc',
    ),
}

JP_UI_MODEL_META = {
    'ja_ui': {
        'filename': 'PP-OCRv6_medium_rec_ja_ui.onnx',
        'sha256': 'abbb15537320a055c2779fda9a71b7ec2def2bc968afbc8957ef77e1023ec61a',
        'asset_name': 'Foxo-OCR-JA-PP-OCRv6-medium-v1.zip',
        'asset_sha256': '6714c93ccf81a298b3c58157d4623f73ec681f88f68e516f83f90d6679cae70e',
        'asset_size': 67396604,
        'url': 'https://github.com/ExpGiftia/Foxo/releases/download/v0.4.0/Foxo-OCR-JA-PP-OCRv6-medium-v1.zip',
        'label': 'PP-OCRv6 medium',
    },
    'ja_server': {
        'filename': 'PP-OCRv5_server_rec_ja_ui.onnx',
        'sha256': '5b8509e33c25553641f416fe94baf6918d0ffe05bc5e73152b5209a8344e11dc',
        'asset_name': 'Foxo-OCR-JA-PP-OCRv5-server-v1.zip',
        'asset_sha256': 'b9b107f30db9bb2d7f54f338daf84297b516a5c538abb2c6931eb0e143b2f5e0',
        'asset_size': 76239726,
        'url': 'https://github.com/ExpGiftia/Foxo/releases/download/v0.4.0/Foxo-OCR-JA-PP-OCRv5-server-v1.zip',
        'label': 'PP-OCRv5 server',
    },
}


def get_jp_ui_model_urls(model_key: str) -> tuple:
    """返回指定日服 UI 模型压缩包的镜像与 GitHub 官方回退下载 URL 列表"""
    meta = JP_UI_MODEL_META.get(model_key)
    if not meta:
        return ()
    base_url = meta['url']
    mirrors = getattr(_config_mod, 'GITHUB_MIRRORS', ()) or ()
    urls = [f"{m.rstrip('/')}/{base_url}" for m in mirrors if m]
    urls.append(base_url)
    return tuple(urls)


@lru_cache(maxsize=8)
def _model_digest(path, mtime_ns, size):
    # 文件替换后重新校验，避免每帧读取整个模型。
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def get_bundled_v6_fp16_model_path():
    """查找并校验随包预置的 DirectML 专用 PP-OCRv6 medium FP16 日文识别模型"""
    for folder in _iter_ocr_model_dirs():
        path = os.path.join(folder, V6_FP16_MODEL_FILENAME)
        try:
            stat = os.stat(path)
            if (stat.st_size < JP_UI_MODEL_MAX_BYTES
                    and _model_digest(path, stat.st_mtime_ns, stat.st_size) == V6_FP16_MODEL_SHA256):
                return path
        except OSError:
            continue
    return None


def is_v6_fp16_model_ready() -> bool:
    """判断随包预置的 PP-OCRv6 medium FP16 模型是否已就绪且通过 SHA-256 校验"""
    return get_bundled_v6_fp16_model_path() is not None


def find_verified_jp_ui_model(model_key: str):
    """查找并校验指定日服 UI 模型文件（不依赖当前源语言开关），通过返回路径否则返回 None"""
    if not isinstance(model_key, str) or model_key not in JP_UI_MODELS:
        return None
    filename, expected = JP_UI_MODELS[model_key]
    for folder in _iter_ocr_model_dirs():
        path = os.path.join(folder, filename)
        try:
            stat = os.stat(path)
            if (stat.st_size < JP_UI_MODEL_MAX_BYTES
                    and _model_digest(path, stat.st_mtime_ns, stat.st_size) == expected):
                return path
        except OSError:
            continue
    return None


def is_jp_ui_model_downloaded(model_key: str) -> bool:
    """判断指定日服 UI 模型是否已下载至本地并通过 SHA-256 校验"""
    return find_verified_jp_ui_model(model_key) is not None


def get_jp_ui_model_path(use_dml=None):
    """按当前配置解析生效的日服 UI 识别模型路径，未命中或回退 PP-OCRv5 mobile 时返回 None"""
    cfg = _config_mod.config
    if cfg.get('src_lang', 'ja') != 'ja' or not cfg.get('ocr_rapid_jp_model', True):
        return None
    key = cfg.get('ocr_jp_ui_model', 'default')
    if not isinstance(key, str) or key == 'v5_mobile':
        return None
    if key == 'default':
        dml_active = (
            bool(cfg.get('use_directml', True)) and is_directml_available()
            if use_dml is None
            else bool(use_dml)
        )
        return get_bundled_v6_fp16_model_path() if dml_active else None
    if key in JP_UI_MODELS:
        return find_verified_jp_ui_model(key)
    return None


def get_japan_rec_model_paths():
    """查找本地可用的日文增强识别模型（所有目录优先 PP-OCRv5 Mobile，全缺失再回退 PP-OCRv4），返回 (onnx_path, dict_path_or_None)"""
    candidates = (
        (PPOCR_V5_REC_ONNX_NAME, PPOCR_V5_DICT_NAME),
        (JAPAN_REC_ONNX_NAME, JAPAN_REC_DICT_NAME),
    )
    dirs = list(_iter_ocr_model_dirs())
    for rec_name, dict_name in candidates:
        for folder in dirs:
            onnx_path = os.path.join(folder, rec_name)
            if not os.path.isfile(onnx_path):
                continue
            try:
                if os.path.getsize(onnx_path) >= JAPAN_REC_MIN_BYTES:
                    dict_path = os.path.join(folder, dict_name)
                    valid_dict = (
                        dict_path
                        if os.path.isfile(dict_path) and os.path.getsize(dict_path) > 0
                        else None
                    )
                    return onnx_path, valid_dict
            except OSError:
                continue
    return None, None


def get_active_ocr_model_version() -> str:
    """返回当前生效的日文增强模型代际 ('v5' | 'v4' | '')"""
    onnx_path, _ = get_japan_rec_model_paths()
    if not onnx_path:
        return ''
    if os.path.basename(onnx_path) == PPOCR_V5_REC_ONNX_NAME:
        return 'v5'
    return 'v4'


def is_japan_rec_model_ready() -> bool:
    """判断本地日文增强识别模型是否已就绪"""
    return get_japan_rec_model_paths()[0] is not None


def get_korean_rec_model_paths():
    """查找本地或内置打包目录中的韩文 PP-OCRv5 识别模型，优先 FP32（CPU 更快）并回退 Mixed FP16，返回 (onnx_path, dict_path_or_None)"""
    dirs = list(_iter_ocr_model_dirs())
    dict_path = None
    for folder in dirs:
        cand_dict = os.path.join(folder, PPOCR_V5_KOREAN_DICT_NAME)
        try:
            if os.path.isfile(cand_dict) and os.path.getsize(cand_dict) > 0:
                dict_path = cand_dict
                break
        except OSError:
            continue

    for rec_name, min_bytes in (
        (PPOCR_V5_KOREAN_REC_ONNX_NAME, JAPAN_REC_MIN_BYTES),
        (PPOCR_V5_KOREAN_REC_FP16_ONNX_NAME, FP16_MIN_BYTES),
    ):
        for folder in dirs:
            onnx_path = os.path.join(folder, rec_name)
            try:
                if os.path.isfile(onnx_path) and os.path.getsize(onnx_path) >= min_bytes:
                    local_dict = os.path.join(folder, PPOCR_V5_KOREAN_DICT_NAME)
                    valid_dict = (
                        local_dict
                        if os.path.isfile(local_dict) and os.path.getsize(local_dict) > 0
                        else dict_path
                    )
                    return onnx_path, valid_dict
            except OSError:
                continue
    return None, None


def get_korean_rec_fp16_path():
    """查找本地或内置打包目录中的韩文 PP-OCRv5 Mixed FP16 识别模型（DirectML 优先使用）"""
    for folder in _iter_ocr_model_dirs():
        p = os.path.join(folder, PPOCR_V5_KOREAN_REC_FP16_ONNX_NAME)
        try:
            if os.path.isfile(p) and os.path.getsize(p) >= FP16_MIN_BYTES:
                return p
        except OSError:
            continue
    return None


def is_korean_rec_model_ready() -> bool:
    """判断本地韩文 PP-OCRv5 识别模型是否已就绪"""
    return get_korean_rec_model_paths()[0] is not None


def get_fp16_sibling_path(onnx_path: str) -> str:
    """若同目录下存在对应的 *_fp16.onnx 模型文件且体积有效则返回之，否则原样返回原路径"""
    if not onnx_path:
        return onnx_path
    root, ext = os.path.splitext(onnx_path)
    if not root or ext.lower() != '.onnx':
        return onnx_path
    if root.endswith('_fp16'):
        return onnx_path
    fp16_path = f'{root}_fp16{ext}'
    try:
        if os.path.isfile(fp16_path) and os.path.getsize(fp16_path) >= FP16_MIN_BYTES:
            return fp16_path
    except OSError:
        pass
    return onnx_path


def get_det_fp16_model_path():
    """查找本地或内置打包目录中的 DirectML FP16 检测模型，不存在返回 None"""
    for folder in _iter_ocr_model_dirs():
        p = os.path.join(folder, DET_FP16_ONNX_NAME)
        try:
            if os.path.isfile(p) and os.path.getsize(p) >= FP16_MIN_BYTES:
                return p
        except OSError:
            continue
    return None


def convert_onnx_to_fp16(src_path: str, dst_path: str, op_block_list=None) -> str:
    """离线将 FP32 ONNX 模型转为 FP16（保留输入输出 FP32 接口与自定义 metadata，原子写盘）"""
    import onnx
    from onnxconverter_common.float16 import convert_float_to_float16

    model = onnx.load(src_path)
    orig_props = {p.key: p.value for p in model.metadata_props}
    block = list(FP16_DEFAULT_OP_BLOCK_LIST if op_block_list is None else op_block_list)
    try:
        fp16_model = convert_float_to_float16(
            model,
            keep_io_types=True,
            op_block_list=block,
        )
    except ValueError:
        if op_block_list is not None or 'Softmax' not in block:
            raise
        # PP-OCRv5 识别模型末尾含 Softmax，需移出 block_list 以避免 remove_unnecessary_cast_node 报错
        fp16_model = convert_float_to_float16(
            model,
            keep_io_types=True,
            op_block_list=[op for op in block if op != 'Softmax'],
        )
    existing_keys = {p.key for p in fp16_model.metadata_props}
    for k, v in orig_props.items():
        if k not in existing_keys:
            entry = fp16_model.metadata_props.add()
            entry.key = k
            entry.value = v

    os.makedirs(os.path.dirname(os.path.abspath(dst_path)), exist_ok=True)
    tmp_path = dst_path + '.tmp'
    try:
        onnx.save(fp16_model, tmp_path)
        os.replace(tmp_path, dst_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    return dst_path


def _onnx_has_character_meta(onnx_path: str) -> bool:
    """检查 ONNX 模型元数据是否已内嵌 character 字典"""
    try:
        from onnxruntime import InferenceSession, SessionOptions
        opts = SessionOptions()
        opts.log_severity_level = 4
        sess = InferenceSession(onnx_path, sess_options=opts, providers=['CPUExecutionProvider'])
        meta = sess.get_modelmeta().custom_metadata_map or {}
        return bool(meta.get('character'))
    except Exception:
        return False


def _download_with_mirrors(
    urls,
    target_path,
    min_bytes=1,
    progress_cb=None,
    cancel_event=None,
    timeout=45,
    max_bytes=None,
    expected_sha256=None,
):
    """按镜像列表顺序流式下载到临时文件，校验体积与可选 SHA-256 后原子替换"""
    from foxo.translation import _register_active_response, _unregister_active_response

    tmp_path = f'{target_path}.tmp.{os.getpid()}.{threading.get_ident()}'
    last_err = None
    expected_hex = expected_sha256.lower() if expected_sha256 else None
    for url in urls:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError('下载已取消')
        resp = None
        try:
            resp = requests.get(url, stream=True, timeout=timeout, allow_redirects=True)
            _register_active_response(cancel_event, resp)
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError('下载已取消')
            if resp.status_code >= 400:
                last_err = f'HTTP {resp.status_code} ({url})'
                continue
            total = int(resp.headers.get('content-length') or 0)
            if max_bytes is not None and total > max_bytes:
                last_err = f'文件大小超出限制 ({total} bytes > {max_bytes})'
                continue
            downloaded = 0
            last_cb = 0
            hasher = hashlib.sha256() if expected_hex else None
            exceeded = False
            with open(tmp_path, 'wb') as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if cancel_event is not None and cancel_event.is_set():
                        raise RuntimeError('下载已取消')
                    if not chunk:
                        continue
                    downloaded += len(chunk)
                    if max_bytes is not None and downloaded > max_bytes:
                        exceeded = True
                        break
                    f.write(chunk)
                    if hasher is not None:
                        hasher.update(chunk)
                    if progress_cb is not None and (downloaded - last_cb >= 65536 or (total > 0 and downloaded >= total)):
                        last_cb = downloaded
                        try:
                            progress_cb(downloaded, total)
                        except Exception:
                            pass
            if exceeded:
                last_err = f'文件大小超出限制 (>{max_bytes} bytes)'
                continue
            if downloaded < min_bytes:
                last_err = f'文件大小异常 ({downloaded} bytes < {min_bytes})'
                continue
            if hasher is not None and hasher.hexdigest().lower() != expected_hex:
                last_err = f'SHA-256 校验失败 ({url})'
                continue
            if progress_cb is not None:
                try:
                    progress_cb(downloaded, total or downloaded)
                except Exception:
                    pass
            os.replace(tmp_path, target_path)
            return target_path
        except Exception as e:
            last_err = str(e)
            if cancel_event is not None and cancel_event.is_set():
                raise
        finally:
            if resp is not None:
                _unregister_active_response(cancel_event, resp)
                try:
                    resp.close()
                except Exception:
                    pass
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
    raise RuntimeError(last_err or '模型下载失败')


def download_jp_ui_model(
    model_key: str,
    dest_dir=None,
    progress_cb=None,
    cancel_event=None,
    timeout=60,
):
    """内置下载、解压并校验指定日服 UI 识别模型（先校验外层 ZIP 与内层 ONNX SHA-256，再原子落盘）"""
    if not isinstance(model_key, str) or model_key not in JP_UI_MODEL_META:
        raise ValueError(f'未知的日服 UI 模型: {model_key!r}')

    meta = JP_UI_MODEL_META[model_key]
    filename, expected_onnx_sha256 = JP_UI_MODELS.get(
        model_key, (meta['filename'], meta['sha256'])
    )
    if not filename or '/' in filename or '\\' in filename or '..' in filename:
        raise ValueError(f'非法的模型文件名: {filename!r}')

    target_dir = dest_dir or get_ocr_models_dir()
    os.makedirs(target_dir, exist_ok=True)
    target_path = os.path.join(target_dir, filename)

    # 若目标目录已有且通过 SHA-256 校验，直接复用
    try:
        st = os.stat(target_path)
        if (st.st_size < JP_UI_MODEL_MAX_BYTES
                and _model_digest(target_path, st.st_mtime_ns, st.st_size) == expected_onnx_sha256):
            return target_path
    except OSError:
        pass

    urls = get_jp_ui_model_urls(model_key)
    if not urls:
        raise RuntimeError(f'未配置模型下载地址: {model_key}')

    suffix = f'.{os.getpid()}.{threading.get_ident()}'
    zip_tmp = f'{target_path}.zip.tmp{suffix}'
    onnx_tmp = f'{target_path}.onnx.tmp{suffix}'
    asset_sha256 = meta.get('asset_sha256') or None

    try:
        _download_with_mirrors(
            urls,
            zip_tmp,
            min_bytes=1 if asset_sha256 else 1024,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
            timeout=timeout,
            max_bytes=JP_UI_MODEL_MAX_BYTES,
            expected_sha256=asset_sha256,
        )

        # 解压前再次确保外层 ZIP 通过 SHA-256 校验（防止外部 mock 跳过）
        if asset_sha256:
            z_digest = hashlib.sha256()
            with open(zip_tmp, 'rb') as zf_raw:
                for block in iter(lambda: zf_raw.read(1024 * 1024), b''):
                    z_digest.update(block)
            if z_digest.hexdigest().lower() != asset_sha256.lower():
                raise RuntimeError('模型压缩包 SHA-256 校验失败')

        try:
            with zipfile.ZipFile(zip_tmp, 'r') as archive:
                try:
                    info = archive.getinfo(filename)
                except KeyError as exc:
                    raise RuntimeError(f'压缩包缺少模型文件: {filename}') from exc
                if info.is_dir():
                    raise RuntimeError(f'压缩包目标不是有效文件: {filename}')
                if info.file_size >= JP_UI_MODEL_MAX_BYTES:
                    raise RuntimeError(f'模型文件体积超出安全限制: {info.file_size} bytes')

                onnx_digest = hashlib.sha256()
                extracted = 0
                with archive.open(info, 'r') as src_stream, open(onnx_tmp, 'wb') as dst_stream:
                    while True:
                        if cancel_event is not None and cancel_event.is_set():
                            raise RuntimeError('下载已取消')
                        block = src_stream.read(1024 * 1024)
                        if not block:
                            break
                        extracted += len(block)
                        if extracted >= JP_UI_MODEL_MAX_BYTES:
                            raise RuntimeError('模型解压体积超出安全限制')
                        dst_stream.write(block)
                        onnx_digest.update(block)
        except zipfile.BadZipFile as exc:
            raise RuntimeError('模型压缩包已损坏') from exc

        if onnx_digest.hexdigest().lower() != expected_onnx_sha256.lower():
            raise RuntimeError('模型文件 SHA-256 校验失败')

        os.replace(onnx_tmp, target_path)
        invalidate_ocr_model_cache()
        # 在后台线程预热校验缓存，避免 UI 线程首次刷新耗时哈希
        try:
            st_final = os.stat(target_path)
            _model_digest(target_path, st_final.st_mtime_ns, st_final.st_size)
        except OSError:
            pass
        return target_path
    finally:
        for tmp_file in (zip_tmp, onnx_tmp):
            if os.path.exists(tmp_file):
                try:
                    os.remove(tmp_file)
                except OSError:
                    pass


def download_japan_rec_model(dest_dir=None, progress_cb=None, cancel_event=None, timeout=45, require_det=False):
    """下载 PP-OCRv5 日文增强识别与检测模型到指定目录，返回 (rec_onnx_path, dict_path_or_None)"""
    target_dir = dest_dir or get_ocr_models_dir()
    os.makedirs(target_dir, exist_ok=True)

    onnx_path = os.path.join(target_dir, PPOCR_V5_REC_ONNX_NAME)
    dict_path = os.path.join(target_dir, PPOCR_V5_DICT_NAME)
    det_path = os.path.join(target_dir, PPOCR_V5_DET_ONNX_NAME)

    if not (os.path.isfile(onnx_path) and os.path.getsize(onnx_path) >= JAPAN_REC_MIN_BYTES):
        _download_with_mirrors(
            PPOCR_V5_REC_ONNX_URLS,
            onnx_path,
            min_bytes=JAPAN_REC_MIN_BYTES,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
            timeout=timeout,
        )

    final_dict_path = dict_path if (os.path.isfile(dict_path) and os.path.getsize(dict_path) > 0) else None
    if final_dict_path is None:
        try:
            _download_with_mirrors(
                PPOCR_V5_DICT_URLS,
                dict_path,
                min_bytes=100,
                progress_cb=None,
                cancel_event=cancel_event,
                timeout=timeout,
            )
            final_dict_path = dict_path
        except Exception as e:
            if cancel_event is not None and cancel_event.is_set():
                raise
            if not _onnx_has_character_meta(onnx_path):
                raise RuntimeError(f'日文词典下载失败且模型未内嵌字符集: {e}') from e

    if not (os.path.isfile(det_path) and os.path.getsize(det_path) >= JAPAN_REC_MIN_BYTES):
        try:
            _download_with_mirrors(
                PPOCR_V5_DET_ONNX_URLS,
                det_path,
                min_bytes=JAPAN_REC_MIN_BYTES,
                progress_cb=None,
                cancel_event=cancel_event,
                timeout=timeout,
            )
        except Exception as e:
            if cancel_event is not None and cancel_event.is_set():
                raise
            if require_det:
                raise RuntimeError(f'PP-OCRv5 检测模型下载失败: {e}') from e
            print(f'[OCR] PP-OCRv5 检测模型下载失败，将使用内置检测模型: {e}')

    invalidate_ocr_model_cache()
    return onnx_path, final_dict_path
