import pytest
from docx import Document

from app.services.parse import ParseError, parse_document


def _make_docx(path, paragraphs):
    doc = Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    doc.save(path)
    return path


def test_parse_docx_paragraphs(tmp_path):
    path = _make_docx(tmp_path / "sample.docx", ["第一段", "", "第二段"])
    assert parse_document(path) == ["第一段", "第二段"]


def test_parse_docx_table_cells(tmp_path):
    path = tmp_path / "table.docx"
    doc = Document()
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "项目"
    table.cell(0, 1).text = "金额"
    doc.save(path)

    assert parse_document(path) == ["项目 | 金额"]


def test_unsupported_suffix_rejected(tmp_path):
    path = tmp_path / "a.pdf"
    path.write_bytes(b"%PDF-1.4")
    with pytest.raises(ParseError):
        parse_document(path)


def test_empty_docx_rejected(tmp_path):
    path = tmp_path / "empty.docx"
    Document().save(path)
    with pytest.raises(ParseError):
        parse_document(path)
