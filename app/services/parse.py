"""文档解析。

第一阶段只支持 docx；pdf / xlsx / 扫描件 OCR 在阶段 B2 接入。
解析结果统一为「段落列表」，由切片模块决定如何分块。
"""
from pathlib import Path

from docx import Document

# 当前支持的扩展名。B2 扩容时在这里加，并补对应解析函数。
SUPPORTED_SUFFIXES = {".docx"}


class ParseError(Exception):
    """解析失败：文件损坏、无文本、格式不支持。由接口层转成 4xx。"""


def parse_document(path: Path) -> list[str]:
    """按扩展名分发解析，返回非空段落。"""
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ParseError(f"暂不支持的文件类型：{suffix or '未知'}")
    if suffix == ".docx":
        return _parse_docx(path)
    raise ParseError(f"暂不支持的文件类型：{suffix}")


def _parse_docx(path: Path) -> list[str]:
    """提取 docx 正文段落与表格单元格文本。

    python-docx 按文档顺序读段落；表格单独遍历，追加在正文之后。
    政务公文里表格常承载预算、名单等关键信息，不能丢。
    """
    try:
        doc = Document(str(path))
    except Exception as exc:  # 损坏文件、非 zip 等
        raise ParseError("文档无法解析，可能已损坏") from exc

    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]

    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()]
            if cells:
                paragraphs.append(" | ".join(cells))

    if not paragraphs:
        raise ParseError("文档没有可提取的文本")
    return paragraphs


def guess_title(paragraphs: list[str], fallback: str) -> str:
    """取标题：优先第一段（公文标题通常在第一段），过长则回退文件名。"""
    first = paragraphs[0].strip() if paragraphs else ""
    if 0 < len(first) <= 120:
        return first
    return fallback
