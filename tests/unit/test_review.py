"""格式校验：硬规则命中与规范用语建议。"""
from app.services.review import check_format

VALID_DOC = """市财政局关于规范专项资金管理的通知

各科室：
为进一步规范专项资金管理，现就有关事项通知如下：专项资金应当专款专用、单独核算，任何单位不得挤占挪用。
特此通知。

市财政局
2026年12月8日"""


def _rule_ids(issues) -> set[str]:
    return {issue.rule_id for issue in issues}


def test_valid_document_has_no_errors():
    hard_issues, _ = check_format(VALID_DOC)

    assert [issue for issue in hard_issues if issue.level == "error"] == []


def test_missing_date_detected():
    content = VALID_DOC.replace("2026年12月8日", "")

    hard_issues, _ = check_format(content)

    assert "FMT-005" in _rule_ids(hard_issues)


def test_missing_agency_in_title_detected():
    content = VALID_DOC.replace("市财政局关于规范", "关于规范")

    hard_issues, _ = check_format(content)

    assert "FMT-002" in _rule_ids(hard_issues)


def test_long_title_detected():
    content = "关" * 120 + "\n正文内容足够长，" + "专" * 60

    hard_issues, _ = check_format(content)

    assert "FMT-001" in _rule_ids(hard_issues)


def test_nonstandard_word_suggested():
    content = VALID_DOC.replace("应当", "必须")

    _, suggestions = check_format(content)

    assert any(
        suggestion.rule_id == "SEM-001" and "必须" in suggestion.message
        for suggestion in suggestions
    )


def test_empty_content_rejected():
    hard_issues, _ = check_format("   ")

    assert hard_issues and hard_issues[0].level == "error"
