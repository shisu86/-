"""文档解析。

支持 docx / pdf / xlsx：
- docx 用 python-docx，保留段落与表格单元格；
- pdf 用 PyMuPDF，逐页判断文字层，扫描页渲染成图交给 PaddleOCR；
- xlsx 用 openpyxl，逐行拼成文本，并保留工作表名作为出处。

术语说明：
- 文字层：PDF 里本身就存的文本数据，可以直接复制、搜索；
- 扫描件：整页是图片、没有文字层的 PDF，必须用 OCR 识别；
- OCR（Optical Character Recognition，光学字符识别）：把图片里的文字
  识别成可编辑文本，本项目用 PaddleOCR 实现。

解析结果统一为带页码的段落列表（Segment），由切片模块决定如何分块。
OCR 是可选能力：未安装 PaddleOCR 时文字版 PDF 照常解析，
整份扫描件会抛 ParseError，由任务层转死信并给出明确提示。
"""
import logging
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document

from ..settings import settings
from . import ocr

logger = logging.getLogger("app.services.parse")

# 当前支持的扩展名。新增格式时在这里登记，并补对应解析函数。
SUPPORTED_SUFFIXES = {".docx", ".pdf", ".xlsx"}


class ParseError(Exception):
    """解析失败：文件损坏、无文本、格式不支持。由接口层转成 4xx。"""


@dataclass(frozen=True)
class Segment:
    """一个文本段落。

    page_no：所在页码，从 1 开始。PDF 能给出真实页码，
    docx / xlsx 没有固定分页概念，统一为 None。
    """

    text: str
    page_no: int | None = None


@dataclass
class ParsedDocument:
    """一份文件的解析结果。

    engine：实际解析方式，取值与 docs/06 数据字典一致：
    - text：直接抽取文字层；
    - paddleocr：扫描页经过了 OCR 识别。
    page_count：PDF 为页数，xlsx 为工作表数量（数据字典约定「页数/表数」）。
    """

    segments: list[Segment] = field(default_factory=list)
    engine: str = "text"
    page_count: int | None = None
    # xlsx 正文以表名开头，不适合当标题，改由任务层用原始文件名作标题
    title_from_filename: bool = False

    @property
    def texts(self) -> list[str]:
        """纯文本视图，便于测试与提取标题。"""
        return [segment.text for segment in self.segments]


def parse_document(path: Path) -> ParsedDocument:
    """按扩展名分发解析。"""
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return ParsedDocument(_segments(_parse_docx(path)), engine="text")
    if suffix == ".pdf":
        return _parse_pdf(path)
    if suffix == ".xlsx":
        return _parse_xlsx(path)
    raise ParseError(f"暂不支持的文件类型：{suffix or '未知'}")


# ---------------------------------------------------------------- docx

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


# ---------------------------------------------------------------- pdf

def _parse_pdf(path: Path) -> ParsedDocument:
    """逐页抽取文字；文字过少的页按扫描页处理，渲染成图片后走 OCR。

    逐页处理而不是整份判断，是为了支持「前几页文字、后几页扫描」的混合文档。
    """
    try:
        import pymupdf
    except ImportError as exc:
        raise ParseError("未安装 PDF 解析依赖 PyMuPDF") from exc

    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:  # 损坏、加密、非 PDF
        raise ParseError("PDF 无法打开，可能已损坏或加密") from exc

    segments: list[Segment] = []
    used_ocr = False
    missing_pages: list[int] = []

    try:
        page_count = doc.page_count
        for page_no, page in enumerate(doc, start=1):
            # get_text("text") 只读文字层，不会触发 OCR，速度快
            text = _normalize(page.get_text("text"))
            # 有效字符少于阈值：多半是扫描页（图片），尝试 OCR；
            # OCR 不可用时保留原有文字，避免整页丢失
            if _char_count(text) < settings.pdf_min_text_chars_per_page:
                ocr_text = _ocr_scanned_page(page)
                if ocr_text:
                    text = ocr_text
                    used_ocr = True
            # 一行一个段落，空行丢弃
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            if lines:
                segments.extend(Segment(line, page_no) for line in lines)
            else:
                missing_pages.append(page_no)
    finally:
        doc.close()

    if not segments:
        raise ParseError("PDF 没有可提取的文本；扫描件需要安装 OCR 依赖")

    # 过半页面无文字：大概率整份是扫描件，OCR 不可用时应明确失败，避免静默丢内容
    if len(missing_pages) * 2 > page_count and not used_ocr:
        raise ParseError(
            f"PDF 共 {page_count} 页，其中 {len(missing_pages)} 页无可提取文字，"
            "扫描件需要安装 OCR 依赖"
        )

    if missing_pages:
        logger.warning("PDF 部分页面无可提取文字: %s", missing_pages)

    return ParsedDocument(
        segments=segments,
        engine="paddleocr" if used_ocr else "text",
        page_count=page_count,
    )


def _ocr_scanned_page(page) -> str:
    """把一页 PDF 渲染成图片后 OCR。失败返回空串，不中断整份文档。

    DPI（每英寸点数）越高图片越清晰、识别越准，但耗时和内存也越大；
    默认 200 是清晰度与速度的折中。
    """
    if not settings.ocr_enabled or not ocr.is_available():
        return ""
    try:
        image = page.get_pixmap(dpi=settings.ocr_render_dpi).tobytes("png")
        return ocr.recognize(image).strip()
    except ocr.OcrUnavailable:
        # 依赖装了但模型/运行库不可用：保留文字层，让任务继续
        return ""
    except Exception:
        logger.warning("扫描页 OCR 失败，保留文字层", exc_info=True)
        return ""


# ---------------------------------------------------------------- xlsx

def _parse_xlsx(path: Path) -> ParsedDocument:
    """每个工作表（sheet）先输出表名，再逐行拼接非空单元格。

    read_only：只读模式，不把整个表格载入内存，适合大文件；
    data_only：单元格存公式时取计算后的值，而不是 "=SUM(...)" 公式文本。
    """
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ParseError("未安装 Excel 解析依赖 openpyxl") from exc

    try:
        workbook = load_workbook(str(path), read_only=True, data_only=True)
    except Exception as exc:  # 损坏、非 xlsx
        raise ParseError("表格无法解析，可能已损坏") from exc

    paragraphs: list[str] = []
    try:
        sheet_count = len(workbook.worksheets)
        for sheet in workbook.worksheets:
            lines = []
            for row in sheet.iter_rows(values_only=True):
                cells = _cell_texts(row)
                if cells:
                    lines.append(" | ".join(cells))
            if lines:
                # 表名单独成段，避免多表内容混在一起后丢失出处
                paragraphs.append(f"【{sheet.title}】")
                paragraphs.extend(lines)
    finally:
        workbook.close()

    if not paragraphs:
        raise ParseError("表格没有可提取的内容")

    return ParsedDocument(
        segments=_segments(paragraphs),
        engine="text",
        page_count=sheet_count,
        title_from_filename=True,
    )


def _cell_texts(row) -> list[str]:
    """过滤空单元格，统一转成去空白字符串。"""
    cells: list[str] = []
    for value in row:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            cells.append(text)
    return cells


# ---------------------------------------------------------------- 公共辅助

def _segments(paragraphs: list[str], page_no: int | None = None) -> list[Segment]:
    return [Segment(text.strip(), page_no) for text in paragraphs if text.strip()]


def _normalize(text: str) -> str:
    return text.replace("\u00a0", " ").strip()


def _char_count(text: str) -> int:
    """有效字符数：不计空白。"""
    return sum(1 for char in text if not char.isspace())


def guess_title(segments: list[Segment], fallback: str) -> str:
    """取标题：优先第一段（公文标题通常在第一段），过长则回退文件名。"""
    first = segments[0].text.strip() if segments else ""
    if 0 < len(first) <= 120:
        return first
    return fallback
