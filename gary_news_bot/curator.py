from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Iterable, List
from urllib.parse import urlparse

from .models import CuratedNewsItem, NewsCuration, NewsItem
from .relevance import selection_weight_hint


REPORT_TYPE_MARKET_RECAP = "market_recap"


DAILY_CURATION_INSTRUCTIONS = """You are the first-pass news verification and structuring layer for Gary's trading briefing.

Your job is not to write the final report. Your job is to audit the supplied RSS items and return a compact JSON object.

Rules:
- Use only the supplied titles, summaries, sources, links, and timestamps.
- Do not invent facts, numbers, sources, links, or market moves.
- Merge duplicates and near-duplicates into one curated item.
- Prefer high-signal items with direct trading or investing relevance.
- Prioritize AI, data centers, semiconductors, power/grid, power equipment, new energy, energy storage/grid batteries, autos/EVs/smart driving, and major market-moving headlines.
- Always preserve high-signal power equipment/new energy, energy storage/grid battery, and auto-chain items when they have identifiable catalysts, even if they are not front-page macro news.
- Prefer concrete sector/company/catalyst news over pure index, ETF, or individual-stock price-move items.
- Use source_authority as a strict tie-breaker: official_primary > major_news > market_news > standard > aggregator > social_or_community.
- Use selection_weight as a secondary tie-breaker. Foreign-language news and AI/artificial-intelligence tagged news each receive a +15% curation weight boost; energy-storage tagged news receives a +20% curation weight boost; items that satisfy multiple boosts carry all boosts.
- Give more attention and higher importance to official sources, regulators, exchanges, government agencies, large news platforms, and authoritative financial news outlets when the headline and summary contain a clear factual catalyst.
- Treat social/community/trending sources as weak confirmation unless corroborated by official_primary, major_news, or market_news sources.
- Give extra attention to Chinese-language authoritative news and China/HK market-relevant items when they have clear investment or industry signal.
- Article excerpts may be supplied as context. Summarize them; do not quote or reproduce long passages.
- Treat validation as source-quality and corroboration analysis, not absolute truth verification.
- Mark confidence as high only when the item is supported by multiple independent credible sources, or one highly authoritative source with a clear factual headline.
- Mark confidence as medium for a single reputable mainstream source.
- Mark confidence as low for thin, promotional, ambiguous, or aggregator-only items.
- Keep source links attached to the curated item.
- Keep every text field to one concise sentence.
- Use at most 8 related_assets and at most 4 sources per curated item.

Return JSON only, with this exact shape:
{
  "curated_items": [
    {
      "title": "short factual title",
      "category": "front_page|geopolitics|markets|ai_technology|data_center|new_energy|storage|autos|macro",
      "importance": 1,
      "confidence": "high|medium|low",
      "verification": "what supports it, or why it is still tentative",
      "why_it_matters": "why Gary should care",
      "market_impact": "likely trading/investment read-through based only on supplied information",
      "related_assets": ["asset, sector, ticker, commodity, rate, or FX symbol"],
      "source_names": ["source"],
      "source_links": ["https://..."]
    }
  ],
  "discarded_titles": ["low-signal title"],
  "notes": ["short caveat"]
}

Do not use Markdown. Do not wrap the JSON in code fences. Every object in an array must be separated by a comma.
"""


MARKET_RECAP_CURATION_INSTRUCTIONS = """You are the first-pass news verification and structuring layer for Gary's A-share and Hong Kong post-market review.

Your job is not to write the final report. Your job is to audit the supplied RSS items and return a compact JSON object.

Rules:
- Use only the supplied titles, summaries, sources, links, and timestamps.
- Do not invent facts, numbers, sources, links, or market moves.
- Merge duplicates and near-duplicates into one curated item.
- Prefer high-signal items with direct trading or investing relevance to A-share and Hong Kong equities.
- Prioritize A-share and Hong Kong market relevance, AI, data centers, semiconductors, power/grid, power equipment, new energy, energy storage/grid batteries, autos/EVs/smart driving, financials/banks/insurance/securities/brokerages, and major market-moving headlines.
- De-prioritize US-equity-only stories unless they directly transmit to A-share or Hong Kong risk appetite, sectors, supply chains, rates/FX, or policy expectations.
- Always preserve high-signal power equipment/new energy, energy storage/grid battery, auto-chain, and financial-sector rotation items when they have identifiable catalysts, even if they are not front-page macro news.
- Prefer concrete sector/company/catalyst news over pure index, ETF, or individual-stock price-move items.
- Use source_authority as a strict tie-breaker: official_primary > major_news > market_news > standard > aggregator > social_or_community.
- Use selection_weight as a secondary tie-breaker. Foreign-language news carries a -15% curation weight penalty, while AI/artificial-intelligence tagged news receives a +15% curation weight boost.
- Give more attention and higher importance to official sources, regulators, exchanges, government agencies, large news platforms, and authoritative financial news outlets when the headline and summary contain a clear factual catalyst.
- Treat social/community/trending sources as weak confirmation unless corroborated by official_primary, major_news, or market_news sources.
- Give extra attention to Chinese-language authoritative news and China/HK market-relevant items when they have clear investment or industry signal.
- Article excerpts may be supplied as context. Summarize them; do not quote or reproduce long passages.
- Treat validation as source-quality and corroboration analysis, not absolute truth verification.
- Mark confidence as high only when the item is supported by multiple independent credible sources, or one highly authoritative source with a clear factual headline.
- Mark confidence as medium for a single reputable mainstream source.
- Mark confidence as low for thin, promotional, ambiguous, or aggregator-only items.
- Keep source links attached to the curated item.
- Keep every text field to one concise sentence.
- Use at most 8 related_assets and at most 4 sources per curated item.

Return JSON only, with this exact shape:
{
  "curated_items": [
    {
      "title": "short factual title",
      "category": "front_page|geopolitics|markets|ai_technology|data_center|new_energy|storage|autos|macro",
      "importance": 1,
      "confidence": "high|medium|low",
      "verification": "what supports it, or why it is still tentative",
      "why_it_matters": "why Gary should care",
      "market_impact": "likely trading/investment read-through based only on supplied information",
      "related_assets": ["asset, sector, ticker, commodity, rate, or FX symbol"],
      "source_names": ["source"],
      "source_links": ["https://..."]
    }
  ],
  "discarded_titles": ["low-signal title"],
  "notes": ["short caveat"]
}

Do not use Markdown. Do not wrap the JSON in code fences. Every object in an array must be separated by a comma.
"""


CURATION_INSTRUCTIONS = DAILY_CURATION_INSTRUCTIONS

JSON_FIELD_NAMES = (
    "curated_items",
    "discarded_titles",
    "notes",
    "title",
    "category",
    "importance",
    "confidence",
    "verification",
    "why_it_matters",
    "market_impact",
    "related_assets",
    "source_names",
    "source_links",
)
JSON_FIELD_PATTERN = "|".join(JSON_FIELD_NAMES)

OFFICIAL_SOURCE_TERMS = (
    "official",
    "federal reserve",
    "us treasury",
    "treasury department",
    "securities and exchange commission",
    "department of energy",
    "department of commerce",
    "white house",
    "csrc",
    "pbc",
    "国家统计局",
    "中国人民银行",
    "央行",
    "证监会",
    "上交所",
    "深交所",
    "港交所",
    "国家发改委",
    "发改委",
    "工信部",
    "国家能源局",
    "乘联会",
    "中国汽车工业协会",
)

OFFICIAL_DOMAINS = (
    "sec.gov",
    "federalreserve.gov",
    "treasury.gov",
    "energy.gov",
    "commerce.gov",
    "whitehouse.gov",
    "csrc.gov.cn",
    "pbc.gov.cn",
    "sse.com.cn",
    "szse.cn",
    "hkex.com.hk",
    "stats.gov.cn",
    "ndrc.gov.cn",
    "miit.gov.cn",
    "nea.gov.cn",
    "gov.cn",
)

MAJOR_NEWS_SOURCE_TERMS = (
    "reuters",
    "bloomberg",
    "wall street journal",
    "wsj",
    "financial times",
    "associated press",
    "ap news",
    "bbc",
    "nikkei",
    "new york times",
    "washington post",
    "axios",
    "cnbc",
    "xinhua",
    "新华社",
    "央视",
    "cctv",
    "人民日报",
    "经济日报",
    "财新",
    "第一财经",
    "21世纪经济报道",
    "证券时报",
    "中国证券报",
    "上海证券报",
    "证券日报",
    "澎湃",
)

MARKET_NEWS_SOURCE_TERMS = (
    "yahoo finance",
    "marketwatch",
    "barron's",
    "seeking alpha",
    "财联社",
    "华尔街见闻",
    "金十",
    "格隆汇",
)

SOCIAL_OR_COMMUNITY_SOURCE_TERMS = (
    "zhihu",
    "知乎",
    "weibo",
    "微博",
    "baidu hot",
    "百度",
    "toutiao",
    "今日头条",
    "xueqiu",
    "雪球",
    "autohome",
    "汽车之家",
)

def curate_news_with_deepseek(
    *,
    client: Any,
    model: str,
    news_items: List[NewsItem],
    report_date: datetime,
    language: str,
    max_curated_items: int,
    report_type: str = "daily",
) -> NewsCuration:
    if not news_items:
        return NewsCuration(curated_items=[], discarded_titles=[], notes=["No news items supplied."])

    prompt = _build_curation_prompt(
        news_items,
        report_date=report_date,
        language=language,
        max_curated_items=max_curated_items,
        report_type=report_type,
    )
    content = _create_curation_completion(
        client=client,
        model=model,
        prompt=prompt,
        max_tokens=_curation_token_budget(max_curated_items),
        instructions=_curation_instructions_for_report(report_type),
    )
    try:
        payload = _load_json_payload(content)
    except ValueError as first_exc:
        repaired_content = _create_json_repair_completion(
            client=client,
            model=model,
            invalid_content=content,
            max_tokens=_curation_token_budget(max_curated_items),
        )
        try:
            payload = _load_json_payload(repaired_content)
        except ValueError as repaired_exc:
            raise ValueError(f"{first_exc}; JSON repair also failed: {repaired_exc}") from repaired_exc
    return _parse_curation(payload, max_curated_items=max_curated_items)


def _create_curation_completion(
    *,
    client: Any,
    model: str,
    prompt: str,
    max_tokens: int,
    instructions: str = CURATION_INSTRUCTIONS,
) -> str:
    request = {
        "model": model,
        "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.0,
        "max_tokens": max_tokens,
        "extra_body": {"thinking": {"type": "disabled"}},
    }
    try:
        response = client.chat.completions.create(
            **request,
            response_format={"type": "json_object"},
        )
    except Exception as exc:
        if "response_format" not in str(exc):
            raise
        response = client.chat.completions.create(**request)
    return response.choices[0].message.content or ""


def _create_json_repair_completion(*, client: Any, model: str, invalid_content: str, max_tokens: int) -> str:
    prompt = f"""Repair the following invalid JSON response.

Return exactly one valid JSON object and nothing else.
Preserve as many completed curated_items as possible.
If one item is incomplete or malformed, drop that item instead of inventing missing facts.
Use this exact top-level shape:
{{
  "curated_items": [],
  "discarded_titles": [],
  "notes": []
}}

Invalid response:
{_truncate(invalid_content, 20000)}
"""
    request = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You repair malformed JSON. Return JSON only."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.0,
        "max_tokens": min(18000, max(8000, max_tokens)),
        "extra_body": {"thinking": {"type": "disabled"}},
    }
    try:
        response = client.chat.completions.create(
            **request,
            response_format={"type": "json_object"},
        )
    except Exception as exc:
        if "response_format" not in str(exc):
            raise
        response = client.chat.completions.create(**request)
    return response.choices[0].message.content or ""


def _curation_token_budget(max_curated_items: int) -> int:
    return min(18000, max(8000, max_curated_items * 500))


def _build_curation_prompt(
    news_items: Iterable[NewsItem],
    *,
    report_date: datetime,
    language: str,
    max_curated_items: int,
    report_type: str = "daily",
) -> str:
    lines = [
        f"Report date: {report_date:%Y-%m-%d}",
        f"report_type: {report_type}",
        f"Output language for natural-language fields: {language}",
        f"Return at most {max_curated_items} curated_items.",
        "When enough relevant factual candidates exist, target the full quota before discarding still-useful sector or market news. Do not invent or include low-signal filler.",
        _curation_scope_line(report_type),
        "",
        "Input news items:",
    ]
    for idx, item in enumerate(news_items, start=1):
        published = item.published_at.isoformat() if item.published_at else "unknown"
        summary = _truncate(item.summary, 1100)
        selection_weight, selection_reasons = _selection_weight_hint(item, report_type=report_type)
        lines.append(
            f"{idx}. category={item.category} | source_authority={_source_authority_hint(item)} | "
            f"selection_weight={selection_weight:.2f}x | selection_boosts={selection_reasons} | "
            f"source={item.source} | "
            f"published={published} | title={item.title} | link={item.link} | summary={summary}"
        )
    return "\n".join(lines)


def _selection_weight_hint(item: NewsItem, *, report_type: str = "daily") -> tuple[float, str]:
    return selection_weight_hint(
        category=item.category,
        title=item.title,
        summary=item.summary,
        source=item.source,
        foreign_language_policy=_foreign_language_policy_for_report(report_type),
        boost_storage=report_type != REPORT_TYPE_MARKET_RECAP,
    )


def _curation_instructions_for_report(report_type: str) -> str:
    if report_type == REPORT_TYPE_MARKET_RECAP:
        return MARKET_RECAP_CURATION_INSTRUCTIONS
    return DAILY_CURATION_INSTRUCTIONS


def _curation_scope_line(report_type: str) -> str:
    if report_type == REPORT_TYPE_MARKET_RECAP:
        return (
            "When present, keep enough material for A-share/Hong Kong sector rotation, "
            "especially 电力设备新能源、储能/电池、汽车/智能车链 and the combined 银行/保险/证券 sector."
        )
    return "When present, keep enough material for dedicated final-report sections on 电力设备新能源、储能/电池 and 汽车/智能车链."


def _foreign_language_policy_for_report(report_type: str) -> str:
    if report_type == REPORT_TYPE_MARKET_RECAP:
        return "penalize"
    return "boost"


def _source_authority_hint(item: NewsItem) -> str:
    source_text = f"{item.source} {item.link}".lower()
    host = urlparse(item.link).netloc.lower()

    if _domain_matches(host, OFFICIAL_DOMAINS) or _contains_any(source_text, OFFICIAL_SOURCE_TERMS):
        return "official_primary"
    if _contains_any(source_text, MAJOR_NEWS_SOURCE_TERMS):
        return "major_news"
    if _contains_any(source_text, MARKET_NEWS_SOURCE_TERMS):
        return "market_news"
    if _contains_any(source_text, SOCIAL_OR_COMMUNITY_SOURCE_TERMS):
        return "social_or_community"
    if "newsnow" in source_text or "news.google.com" in source_text:
        return "aggregator"
    return "standard"


def _domain_matches(host: str, domains: Iterable[str]) -> bool:
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def _contains_any(text: str, terms: Iterable[str]) -> bool:
    return any(term.lower() in text for term in terms)


def _extract_json_object(content: str) -> str:
    stripped = content.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped)

    start = stripped.find("{")
    if start == -1:
        raise ValueError("DeepSeek curation did not return a JSON object")
    return _read_json_object(stripped, start)


def _load_json_payload(content: str) -> dict:
    json_text = _extract_json_object(content)
    errors = []
    for candidate in _json_candidates(json_text):
        try:
            payload = json.loads(candidate)
            break
        except json.JSONDecodeError as exc:
            errors.append(str(exc))
    else:
        detail = errors[-1] if errors else "unknown JSON parse error"
        raise ValueError(f"DeepSeek curation returned invalid JSON: {detail}")
    if not isinstance(payload, dict):
        raise ValueError("DeepSeek curation JSON must be an object")
    return payload


def _json_candidates(json_text: str) -> Iterable[str]:
    yield json_text
    repaired = _repair_common_json_issues(json_text)
    if repaired != json_text:
        yield repaired


def _repair_common_json_issues(json_text: str) -> str:
    repaired = _escape_raw_newlines_in_strings(json_text)
    repaired = re.sub(r",(\s*[\]}])", r"\1", repaired)
    repaired = re.sub(r"}(\s*)(?={)", r"},\1", repaired)
    repaired = re.sub(rf"([}}\]\"])(\s+)(?=\"(?:{JSON_FIELD_PATTERN})\"\s*:)", r"\1,\2", repaired)
    repaired = re.sub(r'("(?:\\.|[^"\\])*")(\s+)(?="(?:\\.|[^"\\])*"\s*[\],])', r"\1,\2", repaired)
    return repaired


def _read_json_object(text: str, start: int) -> str:
    stack = []
    in_string = False
    escape = False

    for pos in range(start, len(text)):
        char = text[pos]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
        elif char in "{[":
            stack.append(char)
        elif char in "}]":
            if not stack:
                break
            opener = stack[-1]
            if (opener, char) not in {("{", "}"), ("[", "]")}:
                break
            stack.pop()
            if not stack:
                return text[start : pos + 1]

    if not stack:
        raise ValueError("DeepSeek curation did not return a JSON object")
    return _complete_truncated_json(text[start:], stack=stack, in_string=in_string, escape=escape)


def _complete_truncated_json(fragment: str, *, stack: List[str], in_string: bool, escape: bool) -> str:
    repaired = fragment.rstrip()
    if in_string:
        if escape:
            repaired += "\\"
        repaired += '"'
    repaired = re.sub(r",\s*$", "", repaired)
    if re.search(r":\s*$", repaired):
        repaired += "null"
    for opener in reversed(stack):
        repaired += "}" if opener == "{" else "]"
    return repaired


def _escape_raw_newlines_in_strings(json_text: str) -> str:
    output = []
    in_string = False
    escape = False
    for char in json_text:
        if in_string:
            if escape:
                output.append(char)
                escape = False
            elif char == "\\":
                output.append(char)
                escape = True
            elif char == '"':
                output.append(char)
                in_string = False
            elif char == "\n":
                output.append("\\n")
            elif char == "\r":
                output.append("\\r")
            else:
                output.append(char)
            continue

        output.append(char)
        if char == '"':
            in_string = True
    return "".join(output)


def _parse_curation(payload: dict, *, max_curated_items: int) -> NewsCuration:
    raw_items = payload.get("curated_items", [])
    curated_items = []
    if isinstance(raw_items, list):
        for raw in raw_items[:max_curated_items]:
            if isinstance(raw, dict):
                item = _parse_curated_item(raw)
                if item:
                    curated_items.append(item)

    discarded_titles = _string_list(payload.get("discarded_titles"))[:30]
    notes = _string_list(payload.get("notes"))[:10]
    return NewsCuration(
        curated_items=curated_items,
        discarded_titles=discarded_titles,
        notes=notes,
    )


def _parse_curated_item(raw: dict) -> CuratedNewsItem | None:
    title = str(raw.get("title") or "").strip()
    if not title:
        return None

    category = str(raw.get("category") or "front_page").strip()
    if category not in {
        "front_page",
        "geopolitics",
        "markets",
        "ai_technology",
        "data_center",
        "new_energy",
        "storage",
        "autos",
        "macro",
    }:
        category = "front_page"

    importance = _clamp_int(raw.get("importance"), minimum=1, maximum=10, default=5)
    confidence = str(raw.get("confidence") or "medium").strip().lower()
    if confidence not in {"high", "medium", "low"}:
        confidence = "medium"

    return CuratedNewsItem(
        title=title,
        category=category,
        importance=importance,
        confidence=confidence,
        verification=str(raw.get("verification") or "").strip(),
        why_it_matters=str(raw.get("why_it_matters") or "").strip(),
        market_impact=str(raw.get("market_impact") or "").strip(),
        related_assets=_string_list(raw.get("related_assets"))[:12],
        source_names=_string_list(raw.get("source_names"))[:8],
        source_links=_string_list(raw.get("source_links"))[:8],
    )


def _string_list(value: object) -> List[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _clamp_int(value: object, *, minimum: int, maximum: int, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(minimum, min(maximum, number))


def _truncate(value: str, max_length: int) -> str:
    clean = re.sub(r"\s+", " ", value or "").strip()
    if len(clean) <= max_length:
        return clean
    return clean[: max_length - 3].rstrip() + "..."
