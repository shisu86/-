"""文本向量化客户端。

两种运行方式，用 EMBEDDING_PROVIDER 切换：
- local：本机用 sentence-transformers 加载 BGE-M3（开发联调）；
- http：调用内网 vLLM 的 OpenAI 兼容接口 /v1/embeddings（生产）。

术语说明：
- Embedding（向量化）：把一段文字变成固定长度的数字数组（本项目 1024 维），
  语义相近的文字，向量在空间里的方向也相近，检索时用向量距离衡量相似度；
- BGE-M3：智源开源的中文向量模型，支持长文本与多语言；
- 归一化：把向量长度缩放到 1，之后「内积」就等于「余弦相似度」，
  Milvus 用 COSINE 度量时两边结果一致。

两种方式输出一致：1024 维、已归一化。失败统一抛 EmbeddingError，
由任务层决定重试还是转死信。
"""
import logging
import threading
from pathlib import Path

import httpx

from ..settings import settings

logger = logging.getLogger("app.clients.embeddings")


class EmbeddingError(Exception):
    """向量化失败：模型不可用、接口报错、维度或数量不符。"""


# 本地模型只加载一次；CPU 加载 BGE-M3 需要十几秒，不能每批都重载
_local_model = None
_local_lock = threading.Lock()


def embed_texts(texts: list[str]) -> list[list[float]]:
    """把一批文本转成向量，返回顺序与入参一致。

    内部按 EMBEDDING_BATCH_SIZE 分批，避免一次把几百条文本塞给模型占满内存。
    """
    if not texts:
        return []

    vectors: list[list[float]] = []
    batch_size = max(1, settings.embedding_batch_size)
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        vectors.extend(_embed_batch(batch))

    _validate(vectors, len(texts))
    return vectors


def _embed_batch(texts: list[str]) -> list[list[float]]:
    """按配置选择本地模型或 HTTP 接口。"""
    provider = settings.embedding_provider.lower()
    if provider == "local":
        return _embed_local(texts)
    if provider == "http":
        return _embed_http(texts)
    raise EmbeddingError(f"未知的 EMBEDDING_PROVIDER：{settings.embedding_provider}（可选 local / http）")


# ---------------------------------------------------------------- 本地模型

def _embed_local(texts: list[str]) -> list[list[float]]:
    model = _get_local_model()
    try:
        vectors = model.encode(
            texts,
            batch_size=settings.embedding_batch_size,
            # 归一化后内积即余弦相似度，与 Milvus 的 COSINE 度量对齐
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
    except Exception as exc:
        raise EmbeddingError(f"本地模型推理失败：{exc}") from exc
    return vectors.tolist()


def _get_local_model():
    """懒加载本地模型，整个进程只加载一次。

    双检锁：先无锁快速判断，未加载时才加锁，避免并发任务重复加载。
    """
    global _local_model
    if _local_model is not None:
        return _local_model

    with _local_lock:
        if _local_model is not None:
            return _local_model

        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise EmbeddingError(
                "未安装 sentence-transformers，无法使用本地向量模型"
            ) from exc

        model_path = settings.embedding_model_path
        if not model_path or not Path(model_path).exists():
            raise EmbeddingError(f"Embedding 模型目录不存在：{model_path or '(未配置)'}")

        try:
            logger.info(
                "加载本地 Embedding 模型: %s (device=%s)",
                model_path,
                settings.embedding_device,
            )
            _local_model = SentenceTransformer(
                model_path,
                device=settings.embedding_device,
            )
        except Exception as exc:
            raise EmbeddingError(f"加载 Embedding 模型失败：{exc}") from exc

        return _local_model


# ---------------------------------------------------------------- HTTP 接口

def _embed_http(texts: list[str]) -> list[list[float]]:
    """调用 OpenAI 兼容的 /v1/embeddings。"""
    base_url = (settings.embedding_base_url or "").rstrip("/")
    if not base_url:
        raise EmbeddingError(
            "EMBEDDING_PROVIDER=http 时必须配置 EMBEDDING_BASE_URL"
        )

    try:
        response = httpx.post(
            f"{base_url}/embeddings",
            json={"model": settings.embedding_model, "input": texts},
            timeout=settings.embedding_timeout,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        # 超时、连接失败、5xx 都视为临时错误，交给任务层重试
        raise EmbeddingError(f"Embedding 接口调用失败：{exc}") from exc

    try:
        data = response.json()["data"]
        # 接口不保证按入参顺序返回，按 index 还原
        data.sort(key=lambda item: item.get("index", 0))
        return [item["embedding"] for item in data]
    except (KeyError, TypeError, ValueError) as exc:
        raise EmbeddingError(f"Embedding 接口返回格式不正确：{exc}") from exc


# ---------------------------------------------------------------- 校验

def _validate(vectors: list[list[float]], expected_count: int) -> None:
    """数量与维度都必须匹配，否则语料与向量会错位。"""
    if len(vectors) != expected_count:
        raise EmbeddingError(
            f"向量数量不符：返回 {len(vectors)} 条，期望 {expected_count} 条"
        )
    for index, vector in enumerate(vectors, start=1):
        if len(vector) != settings.embedding_dim:
            raise EmbeddingError(
                f"向量维度不符：第 {index} 条为 {len(vector)} 维，"
                f"期望 {settings.embedding_dim} 维"
            )
