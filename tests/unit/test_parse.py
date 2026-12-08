import pymupdf
import pytest
from docx import Document
from openpyxl import Workbook

from app.services import ocr
from app.services.parse import ParseError, parse_document


def _make_docx(path, paragraphs):
    doc = Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    doc.save(path)
    return path


def _make_pdf(path, page_texts):
    """按页生成 PDF；空串表示没有文字层的扫描页。"""
    doc = pymupdf.open()
    for text in page_texts:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text, fontsize=12)
    doc.save(str(path))
    doc.close()
    return path


def _make_xlsx(path, sheets):
    """sheets: {表名: 二维数据}。"""
    workbook = Workbook()
    for index, (name, rows) in enumerate(sheets.items()):
        sheet = workbook.active if index == 0 else workbook.create_sheet()
        sheet.title = name
        for row in rows:
            sheet.append(row)
    workbook.save(path)
    return path


# ---------------------------------------------------------------- docx

def test_parse_docx_paragraphs(tmp_path):
    path = _make_docx(tmp_path / "sample.docx", ["第一段", "", "第二段"])
    parsed = parse_document(path)
    assert parsed.texts == ["第一段", "第二段"]
    assert parsed.engine == "text"


def test_parse_docx_table_cells(tmp_path):
    path = tmp_path / "table.docx"
    doc = Document()
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "项目"
    table.cell(0, 1).text = "金额"
    doc.save(path)

    assert parse_document(path).texts == ["项目 | 金额"]


def test_empty_docx_rejected(tmp_path):
    path = tmp_path / "empty.docx"
    Document().save(path)
    with pytest.raises(ParseError):
        parse_document(path)


# ---------------------------------------------------------------- pdf

def test_parse_pdf_text_layer_with_page_no(tmp_path):
    path = _make_pdf(tmp_path / "text.pdf", ["Annual budget report", "Second page content"])

    parsed = parse_document(path)

    assert parsed.engine == "text"
    assert parsed.page_count == 2
    assert "Annual budget report" in parsed.texts
    assert "Second page content" in parsed.texts
    # 页码按页写入，便于检索结果定位
    assert {segment.page_no for segment in parsed.segments} == {1, 2}


def test_scanned_pdf_without_ocr_rejected(tmp_path, monkeypatch):
    # 空白页模拟扫描件；未安装 OCR 时应明确失败，而不是静默产出空文档
    monkeypatch.setattr(ocr, "is_available", lambda: False)
    path = _make_pdf(tmp_path / "scan.pdf", [""])

    with pytest.raises(ParseError, match="OCR"):
        parse_document(path)


def test_scanned_pdf_uses_ocr(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "is_available", lambda: True)
    monkeypatch.setattr(ocr, "recognize", lambda image: "扫描件正文")

    parsed = parse_document(_make_pdf(tmp_path / "scan.pdf", [""]))

    assert parsed.engine == "paddleocr"
    assert parsed.texts == ["扫描件正文"]


def test_pdf_few_missing_pages_keeps_text(tmp_path, monkeypatch):
    # 3 页中 1 页空白，未过半：保留其余文字，不判为整份扫描件
    monkeypatch.setattr(ocr, "is_available", lambda: False)
    path = _make_pdf(tmp_path / "mixed.pdf", ["First page", "", "Third page"])

    parsed = parse_document(path)

    assert parsed.engine == "text"
    assert parsed.texts == ["First page", "Third page"]


def test_broken_pdf_rejected(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"not a pdf")

    with pytest.raises(ParseError):
        parse_document(path)


# ---------------------------------------------------------------- xlsx

def test_parse_xlsx_rows_and_sheet_names(tmp_path):
    path = _make_xlsx(
        tmp_path / "sample.xlsx",
        {
            "预算": [["项目", "金额"], ["办公费", 100]],
            "名单": [["姓名"], ["张三"]],
        },
    )

    parsed = parse_document(path)

    assert parsed.engine == "text"
    assert parsed.page_count == 2  # 数据字典：页数/表数
    assert parsed.texts == [
        "【预算】",
        "项目 | 金额",
        "办公费 | 100",
        "【名单】",
        "姓名",
        "张三",
    ]


def test_empty_xlsx_rejected(tmp_path):
    path = _make_xlsx(tmp_path / "empty.xlsx", {"空表": []})

    with pytest.raises(ParseError):
        parse_document(path)


def test_xlsx_title_comes_from_filename(tmp_path):
    # 正文以表名开头，不适合当标题；任务层改用上传时的原始文件名
    path = _make_xlsx(tmp_path / "2026预算.xlsx", {"预算": [["项目", "金额"]]})

    parsed = parse_document(path)

    assert parsed.title_from_filename is True

    docx_path = _make_docx(tmp_path / "a.docx", ["公文标题"])
    assert parse_document(docx_path).title_from_filename is False


# ---------------------------------------------------------------- 其他

def test_unsupported_suffix_rejected(tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("plain text", encoding="utf-8")
    with pytest.raises(ParseError):
        parse_document(path)
