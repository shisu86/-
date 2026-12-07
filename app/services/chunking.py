"""切片。

规则（docs/13）：
- 以段落为最小单位，不把一句话从中间截断；
- 单块上限约 800 字，段落超长时按句号/分号再切；
- 只有尾块过短时并入上一块，避免产生零碎切片。

token_count 用字符数近似：中文约 1 字 1 token，属于上界估算，
后续接入 BGE-M3 tokenizer 后再替换为精确值。
"""
import re

MAX_CHARS = 800
MIN_TAIL_CHARS = 120

# 句末标点：优先在这些位置断开长段落
_SENTENCE_END = re.compile(r"(?<=[。！？；!?;])")


def chunk_paragraphs(paragraphs: list[str]) -> list[str]:
    """把段落列表聚合成切片列表。"""
    pieces: list[str] = []
    for paragraph in paragraphs:
        text = paragraph.strip()
        if not text:
            continue
        pieces.extend(_split_long(text))

    chunks: list[str] = []
    buffer = ""
    for piece in pieces:
        if not buffer:
            buffer = piece
            continue
        # 加换行后仍在上限内就合并，否则先落一块
        if len(buffer) + len(piece) + 1 <= MAX_CHARS:
            buffer = f"{buffer}\n{piece}"
        else:
            chunks.append(buffer)
            buffer = piece
    if buffer:
        chunks.append(buffer)

    # 尾块太短：并入上一块，避免检索命中一个只有几个字的片段
    if len(chunks) >= 2 and len(chunks[-1]) < MIN_TAIL_CHARS:
        chunks[-2] = f"{chunks[-2]}\n{chunks[-1]}"
        chunks.pop()

    return chunks


def _split_long(text: str) -> list[str]:
    """超过上限的段落按句子切开，单句仍超长则硬切。"""
    if len(text) <= MAX_CHARS:
        return [text]

    result: list[str] = []
    buffer = ""
    for sentence in _SENTENCE_END.split(text):
        if not sentence:
            continue
        if len(sentence) > MAX_CHARS:
            # 极端情况（无标点长文本）：按长度硬切
            if buffer:
                result.append(buffer)
                buffer = ""
            result.extend(sentence[i : i + MAX_CHARS] for i in range(0, len(sentence), MAX_CHARS))
            continue
        if len(buffer) + len(sentence) <= MAX_CHARS:
            buffer += sentence
        else:
            result.append(buffer)
            buffer = sentence
    if buffer:
        result.append(buffer)
    return result


def estimate_tokens(text: str) -> int:
    """粗略 token 数：按字符数计，宁大勿小。"""
    return len(text)
