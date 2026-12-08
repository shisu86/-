"""公文格式校验：硬规则 + 修改建议。

术语说明：
- 硬规则（hard_issues）：能明确判定的格式问题，如缺标题、缺日期；
- 建议（suggestions）：不一定是错误，但不符合公文规范用语，如「必须」应改「应当」；
- 只输出问题清单，不修改原文（FR-5.2）。

规则清单由文书部门提供（docs/01 §9），当前实现通用规则；
后续接入 LLM 语义建议时，在 suggestions 里追加即可，接口结构不变。
"""
import re
from dataclasses import dataclass

# 成文日期：2026年12月8日 / 2026-12-08
_DATE_RE = re.compile(r"\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日|\d{4}-\d{1,2}-\d{1,2}")
# 发文字号：〔2026〕12号
_DOC_NO_RE = re.compile(r"[〔\[]\d{4}[〕\]]\s*\d+\s*号")
# 发文机关常见后缀
_AGENCY_SUFFIX = ("局", "委", "办", "厅", "部", "政府", "中心", "公司", "院", "校", "处", "科")

# 非规范表述 → 建议表述。政务公文要求用语规范统一
_NONSTANDARD_WORDS = {
    "必须": "应当",
    "尽快": "及时",
    "务必": "应当",
    "严禁": "禁止",
    "马上": "立即",
}


@dataclass(frozen=True)
class Issue:
    """一条校验问题。location 用于告诉用户问题在哪个要素/段落。"""

    level: str  # error / warn / info
    location: str
    message: str
    rule_id: str | None = None

    def as_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "level": self.level,
            "location": self.location,
            "message": self.message,
        }


def check_format(content: str) -> tuple[list[Issue], list[Issue]]:
    """校验公文全文，返回 (硬性问题, 修改建议)。"""
    text = content.strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    hard_issues: list[Issue] = []
    suggestions: list[Issue] = []

    if not lines:
        hard_issues.append(Issue("error", "全文", "内容为空", "FMT-000"))
        return hard_issues, suggestions

    title = lines[0]
    body = "\n".join(lines[1:])

    # ---- 标题
    if len(title) > 100:
        hard_issues.append(
            Issue("error", "标题", f"标题过长（{len(title)} 字），建议不超过 100 字", "FMT-001")
        )
    if not any(title.endswith(suffix) or suffix in title for suffix in _AGENCY_SUFFIX):
        hard_issues.append(
            Issue("warn", "标题", "标题未识别到发文机关，请确认是否缺少机关名称", "FMT-002")
        )

    # ---- 正文
    body_chars = len(re.sub(r"\s", "", body))
    if body_chars < 50:
        hard_issues.append(
            Issue("warn", "正文", f"正文过短（{body_chars} 字），请确认内容是否完整", "FMT-003")
        )

    # ---- 发文字号
    if "号" in text and not _DOC_NO_RE.search(text):
        hard_issues.append(
            Issue("warn", "文号", "疑似缺少规范的文号，格式如〔2026〕12号", "FMT-004")
        )

    # ---- 成文日期（看最后几行，落款通常在此）
    tail = "\n".join(lines[-3:])
    if not _DATE_RE.search(tail):
        hard_issues.append(
            Issue("warn", "落款", "未识别到成文日期，格式如 2026年12月8日", "FMT-005")
        )

    # ---- 非规范用语
    for word, replacement in _NONSTANDARD_WORDS.items():
        count = text.count(word)
        if count:
            suggestions.append(
                Issue(
                    "warn",
                    "全文",
                    f"出现「{word}」{count} 次，公文建议用「{replacement}」",
                    "SEM-001",
                )
            )

    # ---- 连续空格（排版不规范）
    if re.search(r"[ 　]{2,}", text):
        suggestions.append(
            Issue("info", "全文", "存在连续空格，请检查排版", "SEM-002")
        )

    return hard_issues, suggestions
