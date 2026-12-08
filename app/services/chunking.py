"""切片。

规则（docs/13）：
- 以段落为最小单位，不把一句话从中间截断；
- 单块上限约 800 字，段落超长时按句号/分号再切；
- 只有尾块过短时并入上一块，避免产生零碎切片；
- 保留切片起始页码，供检索结果展示与人工定位。

token_count 用字符数近似：中文约 1 字 1 token，属于上界估算，
后续接入 BGE-M3 tokenizer 后再替换为精确值。
"""
import re
from dataclasses import dataclass

from .parse import Segment

# 单块字数上限：检索时一个块要能完整表达一个语义单元，又不至于过长稀释相关性
MAX_CHARS = 800
# 尾块最小字数：太短单独成块会变成「零碎切片」，检索命中后参考价值低
MIN_TAIL_CHARS = 120

# 句末标点：优先在这些位置断开长段落
_SENTENCE_END = re.compile(r"(?<=[。！？；!?;])")


@dataclass(frozen=True)
class Chunk:
    """一个切片（检索与引用的最小单位）。

    page_no：切片起始段落所在页；一个切片跨页时只记起始页，
    用于检索结果展示「第几页」和历史切片回溯。
    """

    text: str
    page_no: int | None = None


def chunk_segments(segments: list[Segment]) -> list[Chunk]:
    """把带页码的段落聚合成切片。

    做法：逐段往缓冲区里拼，超过上限就落块；
    切块只在段落边界发生，保证句子不被从中间截断。
    """
    chunks: list[Chunk] = []
    buffer = ""
    buffer_page: int | None = None

    for segment in segments:
        for piece in _split_long(segment.text.strip()):
            if not piece:
                continue
            if not buffer:
                buffer, buffer_page = piece, segment.page_no
                continue
            # 加换行后仍在上限内就合并，否则先落一块
            if len(buffer) + len(piece) + 1 <= MAX_CHARS:
                buffer = f"{buffer}\n{piece}"
            else:
                chunks.append(Chunk(buffer, buffer_page))
                buffer, buffer_page = piece, segment.page_no
    if buffer:
        chunks.append(Chunk(buffer, buffer_page))

    # 尾块太短：并入上一块，避免检索命中一个只有几个字的片段
    if len(chunks) >= 2 and len(chunks[-1].text) < MIN_TAIL_CHARS:
        tail = chunks.pop()
        last = chunks[-1]
        chunks[-1] = Chunk(f"{last.text}\n{tail.text}", last.page_no)

    return chunks


def chunk_paragraphs(paragraphs: list[str]) -> list[str]:
    """无页码场景的兼容接口，返回纯文本切片。

    docx 等没有页码的格式、以及旧代码仍可直接用；内部复用 chunk_segments，
    保证两种入口的切块规则完全一致。
    """
    return [chunk.text for chunk in chunk_segments([Segment(text) for text in paragraphs])]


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
