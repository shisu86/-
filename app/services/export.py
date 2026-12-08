"""导出：把文档原文排版成 PDF，并叠加水印。

术语说明：
- 水印：叠加在页面上的半透明文字（用户名 + 导出时间），用于追溯泄露来源；
- 公文排版：A4、页边距约 2cm、正文小四号、每行约 38 字。

用 PyMuPDF 内置中文字体 china-s 输出，不需要额外字体文件；
一期只支持 PDF（docs/05 3.11）。
"""
import pymupdf

# A4 尺寸（磅，1 磅 ≈ 1/72 英寸）
PAGE_WIDTH = 595
PAGE_HEIGHT = 842
MARGIN = 56
LINE_HEIGHT = 20
CHARS_PER_LINE = 38


class _Writer:
    """逐行写入并在超出页面时自动分页。"""

    def __init__(self, doc: pymupdf.Document) -> None:
        self.doc = doc
        self.page = doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        self.y = MARGIN

    def write(self, text: str, *, fontsize: int = 12) -> None:
        for line in _wrap(text, CHARS_PER_LINE):
            if self.y + LINE_HEIGHT > PAGE_HEIGHT - MARGIN:
                self.page = self.doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
                self.y = MARGIN
            self.page.insert_text(
                (MARGIN, self.y),
                line,
                fontsize=fontsize,
                fontname="china-s",
            )
            self.y += LINE_HEIGHT

    def gap(self, height: int = LINE_HEIGHT) -> None:
        self.y += height


def _wrap(text: str, max_chars: int) -> list[str]:
    """按字数硬切；空行保留为空白行。"""
    if not text:
        return [""]
    return [text[index : index + max_chars] for index in range(0, len(text), max_chars)]


def render_pdf(*, title: str, content: str, watermark: str) -> bytes:
    """生成带水印的 PDF 字节流。"""
    doc = pymupdf.open()
    writer = _Writer(doc)

    # 标题居中感：单独一段、字号更大
    writer.write(title, fontsize=16)
    writer.gap(LINE_HEIGHT)

    for paragraph in content.splitlines():
        if paragraph.strip():
            writer.write(paragraph.strip())
        else:
            writer.gap()

    # 每页都加水印，避免只覆盖首页
    for page in doc:
        page.insert_text(
            (110, PAGE_HEIGHT - 120),
            watermark,
            fontsize=20,
            fontname="china-s",
            color=(0.7, 0.7, 0.7),
            fill_opacity=0.35,
        )

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes
