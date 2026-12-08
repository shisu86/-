from app.services.rrf import rrf_fuse


def test_single_route_keeps_rank_order():
    fused = rrf_fuse(
        vector_hits=[{"chunk_id": "a"}, {"chunk_id": "b"}],
        keyword_hits=[],
        top_k=10,
    )

    assert [hit["chunk_id"] for hit in fused] == ["a", "b"]


def test_chunk_hit_by_both_routes_ranks_first():
    fused = rrf_fuse(
        vector_hits=[{"chunk_id": "a"}, {"chunk_id": "b"}],
        keyword_hits=[{"chunk_id": "b"}, {"chunk_id": "c"}],
        top_k=10,
    )

    # b 在向量路第 2、关键词路第 1，两路分数累加后应排第一
    assert fused[0]["chunk_id"] == "b"
    assert fused[0]["score"] > fused[1]["score"]


def test_top_k_limits_result():
    fused = rrf_fuse(
        vector_hits=[{"chunk_id": f"c{index}"} for index in range(10)],
        keyword_hits=[],
        top_k=3,
    )

    assert len(fused) == 3


def test_empty_routes_return_empty():
    assert rrf_fuse(vector_hits=[], keyword_hits=[], top_k=10) == []


def test_duplicate_in_same_route_not_double_counted_twice():
    # 同一路里的重复 ID 理论上不会出现；出现时按名次累加即可，不应报错
    fused = rrf_fuse(
        vector_hits=[{"chunk_id": "a"}, {"chunk_id": "a"}],
        keyword_hits=[],
        top_k=10,
    )
    assert len(fused) == 1
    assert fused[0]["chunk_id"] == "a"
