import pytest

from app.clients import embeddings
from app.settings import settings


def _vectors(count: int) -> list[list[float]]:
    """生成指定数量的合法维度向量。"""
    return [[0.0] * settings.embedding_dim for _ in range(count)]


def test_empty_input_returns_empty():
    assert embeddings.embed_texts([]) == []


def test_batches_respect_batch_size(monkeypatch):
    calls: list[list[str]] = []

    def fake_embed(batch: list[str]) -> list[list[float]]:
        calls.append(list(batch))
        return _vectors(len(batch))

    monkeypatch.setattr(embeddings, "_embed_batch", fake_embed)
    monkeypatch.setattr(settings, "embedding_batch_size", 2)

    result = embeddings.embed_texts(["a", "b", "c"])

    # 3 条文本按 2 条一批，顺序不变
    assert calls == [["a", "b"], ["c"]]
    assert len(result) == 3


def test_wrong_dimension_rejected(monkeypatch):
    monkeypatch.setattr(
        embeddings, "_embed_batch", lambda batch: [[0.0] * 3 for _ in batch]
    )

    with pytest.raises(embeddings.EmbeddingError, match="维度"):
        embeddings.embed_texts(["a"])


def test_wrong_count_rejected(monkeypatch):
    monkeypatch.setattr(embeddings, "_embed_batch", lambda batch: [])

    with pytest.raises(embeddings.EmbeddingError, match="数量"):
        embeddings.embed_texts(["a"])


def test_unknown_provider_rejected(monkeypatch):
    monkeypatch.setattr(settings, "embedding_provider", "bogus")

    with pytest.raises(embeddings.EmbeddingError, match="EMBEDDING_PROVIDER"):
        embeddings.embed_texts(["a"])


def test_http_restores_order_by_index(monkeypatch):
    captured: dict = {}

    class FakeResponse:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            # 故意乱序返回，客户端应按 index 还原
            return {
                "data": [
                    {"index": 1, "embedding": [0.2] * settings.embedding_dim},
                    {"index": 0, "embedding": [0.1] * settings.embedding_dim},
                ]
            }

    def fake_post(url, json, timeout):
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(embeddings.httpx, "post", fake_post)
    monkeypatch.setattr(settings, "embedding_provider", "http")
    monkeypatch.setattr(settings, "embedding_base_url", "http://vllm:8001/v1")

    result = embeddings.embed_texts(["a", "b"])

    assert captured["url"] == "http://vllm:8001/v1/embeddings"
    assert captured["json"] == {"model": settings.embedding_model, "input": ["a", "b"]}
    assert result[0][0] == pytest.approx(0.1)
    assert result[1][0] == pytest.approx(0.2)


def test_http_requires_base_url(monkeypatch):
    monkeypatch.setattr(settings, "embedding_provider", "http")
    monkeypatch.setattr(settings, "embedding_base_url", "")

    with pytest.raises(embeddings.EmbeddingError, match="EMBEDDING_BASE_URL"):
        embeddings.embed_texts(["a"])


def test_outbox_payload_has_model_and_dim():
    from app.tasks.embed import _build_payload

    payload = _build_payload([0.1, 0.2, 0.3])

    assert payload["dim"] == 3
    assert payload["model"] == settings.embedding_model
    assert payload["embedding"] == [0.1, 0.2, 0.3]
