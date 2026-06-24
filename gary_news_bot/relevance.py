from __future__ import annotations

import re


AI_TAG_TERMS = (
    "ai",
    "artificial intelligence",
    "人工智能",
    "大模型",
    "openai",
    "deepseek",
    "nvidia",
    "英伟达",
    "算力",
)

STORAGE_TAG_TERMS = (
    "energy storage",
    "battery storage",
    "grid battery",
    "grid-scale battery",
    "stationary storage",
    "bess",
    "储能",
    "新型储能",
    "独立储能",
    "储能系统",
    "储能电站",
    "电化学储能",
    "工商业储能",
)


def selection_weight_hint(
    *,
    category: str,
    title: str,
    summary: str,
    source: str,
    foreign_language_policy: str = "boost",
    boost_storage: bool = True,
) -> tuple[float, str]:
    multiplier = 1.0
    reasons = []
    if is_foreign_language(title=title, summary=summary, source=source):
        if foreign_language_policy == "penalize":
            multiplier *= 0.85
            reasons.append("foreign_news:-15%")
        else:
            multiplier *= 1.15
            reasons.append("foreign_news:+15%")
    if is_ai_tagged(category=category, title=title, summary=summary):
        multiplier *= 1.15
        reasons.append("ai_tag:+15%")
    if boost_storage and is_storage_tagged(title=title, summary=summary):
        multiplier *= 1.2
        reasons.append("storage_tag:+20%")
    return multiplier, ",".join(reasons) if reasons else "none"


def is_foreign_language(*, title: str, summary: str, source: str) -> bool:
    return not is_chinese_text(f"{title} {summary} {source}")


def is_chinese_text(text: str) -> bool:
    return re.search(r"[\u4e00-\u9fff]", text) is not None


def is_ai_tagged(*, category: str, title: str, summary: str) -> bool:
    if category == "ai_technology":
        return True
    text = f"{title} {summary}".lower()
    return any(contains_term(text, term) for term in AI_TAG_TERMS)


def is_storage_tagged(*, title: str, summary: str) -> bool:
    text = f"{title} {summary}".lower()
    return any(contains_term(text, term) for term in STORAGE_TAG_TERMS)


def contains_term(text: str, term: str) -> bool:
    escaped = re.escape(term.lower())
    if re.match(r"^[a-z0-9 ]+$", term.lower()):
        pattern = rf"(?<![a-z0-9]){escaped}(?![a-z0-9])"
        return re.search(pattern, text) is not None
    return term.lower() in text
