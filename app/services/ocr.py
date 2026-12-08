"""PaddleOCR 懒加载封装。

术语说明：
- PaddleOCR：百度飞桨开源的 OCR 工具包，负责把扫描页图片识别成文字；
- 懒加载：不在模块导入时初始化，等第一次真正识别时才创建实例。
  PaddleOCR 初始化要加载检测、识别两个模型，耗时数秒，提前初始化会拖慢
  Worker 启动；对没有扫描件的正常工作也纯属浪费；
- 检测模型（det）：先在图片上找到文字所在的区域框；
- 识别模型（rec）：再把框里的文字认出来。

未安装或初始化失败时抛 OcrUnavailable，由解析层决定是否降级。
内网无法在线下载模型，模型目录通过 OCR_MODEL_DIR 指定，
不配置则沿用 PaddleOCR 的默认缓存目录。
"""
import importlib.util
import logging
import threading

from ..settings import settings

logger = logging.getLogger("app.services.ocr")

_lock = threading.Lock()
_engine = None
# 初始化失败后不再反复重试，避免每个扫描页都卡一次
_failed = False


class OcrUnavailable(Exception):
    """OCR 依赖缺失或初始化失败。"""


def is_available() -> bool:
    """只探测 paddleocr 包是否安装，不触发模型加载。

    用 find_spec 查模块是否存在，比 import 轻，也不会因为初始化失败而卡住。
    """
    return importlib.util.find_spec("paddleocr") is not None


def recognize(image: bytes) -> str:
    """识别一张图片（PNG 字节）中的文字，按行返回。"""
    engine = _get_engine()
    try:
        # PaddleOCR 2.x 用 ocr()，3.x 用 predict()；两者结果结构不同
        if hasattr(engine, "predict"):
            result = engine.predict(image)
        else:
            result = engine.ocr(image, cls=True)
    except Exception as exc:
        raise OcrUnavailable(f"OCR 识别失败：{exc}") from exc

    lines = _extract_texts(result)
    return "\n".join(lines)


def _get_engine():
    """线程安全的单例初始化；失败结果缓存，避免重复付出初始化代价。

    单例：整个进程只保留一个 OCR 实例，避免每页都重新加载模型；
    双检锁：先无锁快速判断，未初始化时才加锁，减少并发等待。
    """
    global _engine, _failed
    if _engine is not None:
        return _engine
    if _failed:
        raise OcrUnavailable("OCR 初始化失败，请检查 PaddleOCR 安装与模型目录")

    with _lock:
        if _engine is not None:
            return _engine
        if _failed:
            raise OcrUnavailable("OCR 初始化失败，请检查 PaddleOCR 安装与模型目录")

        try:
            from paddleocr import PaddleOCR
        except ImportError as exc:
            _failed = True
            raise OcrUnavailable("未安装 PaddleOCR，无法解析扫描件") from exc

        # lang=ch 表示中英文混合识别；离线部署时把两个模型目录都指向本地
        params: dict = {"lang": settings.ocr_lang}
        if settings.ocr_model_dir:
            params["det_model_dir"] = settings.ocr_model_dir
            params["rec_model_dir"] = settings.ocr_model_dir

        try:
            try:
                # PaddleOCR 2.x 参数
                _engine = PaddleOCR(use_angle_cls=True, show_log=False, **params)
            except (TypeError, ValueError):
                # PaddleOCR 3.x 移除了上述参数，退回最小参数集
                _engine = PaddleOCR(**params)
        except Exception as exc:
            _failed = True
            logger.exception("PaddleOCR 初始化失败")
            raise OcrUnavailable(f"OCR 初始化失败：{exc}") from exc

        return _engine


def _extract_texts(result) -> list[str]:
    """兼容 PaddleOCR 2.x / 3.x 的返回结构，只取识别文本。

    2.x：[[[box, (text, score)], ...], ...]
      - box：文字区域四个角的坐标；
      - text：识别出的文字；
      - score：置信度（0–1），越高越可信，这里不做过滤。
    3.x：predict() 返回 OCRResult 对象，文本在 res["rec_texts"]。
    """
    texts: list[str] = []
    for item in result or []:
        if isinstance(item, dict):
            texts.extend(item.get("rec_texts") or [])
            continue
        # 3.x 的 OCRResult 带 json 属性
        data = getattr(item, "json", None)
        if isinstance(data, dict):
            texts.extend((data.get("res") or {}).get("rec_texts") or [])
            continue
        for line in item or []:
            try:
                text = line[1][0]
            except (IndexError, TypeError):
                continue
            if text:
                texts.append(text)
    return [text.strip() for text in texts if text and text.strip()]
