"""RRF（Reciprocal Rank Fusion，倒数排名融合）。

术语说明：
- 向量召回与关键词召回的分数不可直接比较（一个是余弦相似度，一个是 BM25），
  RRF 只看「名次」不看分数，把两路结果融合时更稳健；
- 公式：score = Σ 1 / (k + rank)，k 默认 60，rank 从 1 开始；
- 同一个切片被两路同时召回时分数累加，排名自然靠前。
"""


def rrf_fuse(
    *,
    vector_hits: list[dict],
    keyword_hits: list[dict],
    rrf_k: int = 60,
    top_k: int = 20,
) -> list[dict]:
    """融合两路命中，返回按 RRF 分数降序的列表。

    每个命中至少包含 chunk_id；原始分数不参与融合，只保留元数据。
    """
    scores: dict[str, float] = {}
    meta: dict[str, dict] = {}

    for hits in (vector_hits, keyword_hits):
        for rank, hit in enumerate(hits, start=1):
            chunk_id = str(hit["chunk_id"])
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (rrf_k + rank)
            # 两路都命中时保留先出现的那条元数据（字段一致）
            meta.setdefault(chunk_id, hit)

    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)[:top_k]
    return [
        {**meta[chunk_id], "chunk_id": chunk_id, "score": round(score, 6)}
        for chunk_id, score in ordered
    ]
