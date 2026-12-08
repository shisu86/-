from app.services.chunking import (
    MAX_CHARS,
    chunk_paragraphs,
    chunk_segments,
    estimate_tokens,
)
from app.services.parse import Segment


def test_short_text_single_chunk():
    assert chunk_paragraphs(["第一段", "第二段"]) == ["第一段\n第二段"]


def test_empty_paragraphs_are_skipped():
    assert chunk_paragraphs(["", "  ", "正文"]) == ["正文"]


def test_long_text_is_split_within_limit():
    paragraphs = ["专" * 300 for _ in range(4)]
    chunks = chunk_paragraphs(paragraphs)
    assert len(chunks) >= 2
    # 除尾块并入的容差外，每块都不超过上限
    assert all(len(chunk) <= MAX_CHARS for chunk in chunks)


def test_long_paragraph_split_at_sentence_end():
    text = "这是第一句话。" * 300  # 约 2100 字，足够切成 3 块
    chunks = chunk_paragraphs([text])
    assert len(chunks) >= 2
    assert all(len(chunk) <= MAX_CHARS for chunk in chunks)
    # 句子不会被从中间截断：除尾块外都以句号收尾
    assert all(chunk.endswith("。") for chunk in chunks[:-1])


def test_tail_chunk_merged_into_previous():
    # 第一段接近上限，第二段很短：尾块应并入前一块，而不是单独成块
    long_part = "甲" * (MAX_CHARS - 20)
    chunks = chunk_paragraphs([long_part, "短尾"])
    assert len(chunks) == 1
    assert chunks[0].endswith("短尾")


def test_estimate_tokens_positive():
    assert estimate_tokens("专项资金") > 0


# ---------------------------------------------------------------- 页码保留

def test_merged_chunk_keeps_start_page():
    segments = [Segment("第一页内容", 1), Segment("第二页内容", 2)]
    chunks = chunk_segments(segments)

    assert len(chunks) == 1
    assert chunks[0].page_no == 1
    assert "第二页内容" in chunks[0].text


def test_chunks_split_across_pages_keep_their_page():
    segments = [Segment("甲" * 500, 1), Segment("乙" * 500, 2)]

    chunks = chunk_segments(segments)

    assert [chunk.page_no for chunk in chunks] == [1, 2]


def test_long_segment_split_keeps_page_no():
    text = "这是第一句话。" * 300
    chunks = chunk_segments([Segment(text, 3)])

    assert len(chunks) >= 2
    assert all(chunk.page_no == 3 for chunk in chunks)
