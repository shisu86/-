"""导出 PDF：内容、水印与分页。"""
import pymupdf

from app.services.export import render_pdf


def _text(pdf_bytes: bytes) -> str:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        return "".join(page.get_text() for page in doc)
    finally:
        doc.close()


def test_pdf_contains_title_content_and_watermark():
    pdf = render_pdf(
        title="市财政局关于规范专项资金管理的通知",
        content="专项资金应当专款专用、单独核算。",
        watermark="u-clerk 2026-12-08 10:00",
    )

    text = _text(pdf)

    assert "市财政局" in text
    assert "专款专用" in text
    assert "u-clerk" in text
    assert "2026-12-08" in text


def test_long_content_creates_multiple_pages():
    pdf = render_pdf(
        title="长文测试",
        content="专" * 3000,
        watermark="u-admin 2026-12-08 10:00",
    )

    doc = pymupdf.open(stream=pdf, filetype="pdf")
    try:
        assert doc.page_count > 1
    finally:
        doc.close()
