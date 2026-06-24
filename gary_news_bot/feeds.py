from __future__ import annotations

import email.utils
import json
import math
import random
import re
import time
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from html import unescape
from typing import Callable, Iterable, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

import feedparser

from .http import get_bytes
from .models import FeedSource, NewsItem
from .relevance import contains_term, is_chinese_text, selection_weight_hint


SELECTION_PROFILE_DAILY = "daily"
SELECTION_PROFILE_MARKET_RECAP = "market_recap"

IMPORTANT_TERMS = {
    "ai": 9,
    "artificial intelligence": 9,
    "openai": 8,
    "nvidia": 8,
    "gpu": 8,
    "ai chip": 9,
    "ai chips": 9,
    "ai accelerator": 8,
    "chip": 5,
    "semiconductor": 6,
    "hbm": 9,
    "high bandwidth memory": 9,
    "memory chip": 7,
    "dram": 6,
    "optical module": 9,
    "optical transceiver": 9,
    "optical communication": 8,
    "silicon photonics": 8,
    "cpo": 8,
    "co-packaged optics": 8,
    "ai infrastructure": 9,
    "ai data center": 9,
    "cloud capex": 8,
    "ai server": 8,
    "data center": 8,
    "datacenter": 8,
    "digital infrastructure": 7,
    "power grid": 7,
    "grid": 4,
    "power equipment": 8,
    "electrical equipment": 8,
    "transformer": 7,
    "inverter": 6,
    "electricity demand": 6,
    "renewable energy": 6,
    "new energy": 7,
    "solar": 4,
    "photovoltaic": 5,
    "wind power": 6,
    "energy storage": 12,
    "battery storage": 12,
    "grid battery": 11,
    "grid-scale battery": 11,
    "stationary storage": 10,
    "bess": 10,
    "battery": 5,
    "lithium": 5,
    "uranium": 5,
    "nuclear": 5,
    "utilities": 4,
    "electrification": 6,
    "ev": 7,
    "electric vehicle": 7,
    "automotive": 5,
    "auto sales": 6,
    "autonomous driving": 7,
    "smart driving": 7,
    "tesla": 6,
    "byd": 6,
    "taiwan": 7,
    "china": 6,
    "russia": 6,
    "ukraine": 7,
    "israel": 6,
    "iran": 7,
    "tariff": 7,
    "sanction": 7,
    "fed": 7,
    "rate": 4,
    "inflation": 5,
    "oil": 5,
    "treasury": 5,
    "stock": 4,
    "market": 4,
    "election": 5,
    "war": 8,
    "人工智能": 9,
    "大模型": 8,
    "deepseek": 8,
    "英伟达": 8,
    "ai芯片": 9,
    "算力芯片": 9,
    "芯片": 7,
    "半导体": 7,
    "高带宽内存": 9,
    "存储芯片": 8,
    "存储": 5,
    "光模块": 9,
    "光通信": 8,
    "光器件": 8,
    "光芯片": 8,
    "硅光": 8,
    "光电共封装": 8,
    "算力": 8,
    "ai算力": 9,
    "智算中心": 9,
    "ai服务器": 8,
    "数据中心": 8,
    "电力": 5,
    "电力设备": 9,
    "电网": 7,
    "特高压": 8,
    "变压器": 7,
    "逆变器": 7,
    "新能源": 8,
    "光伏": 6,
    "风电": 7,
    "储能": 12,
    "新型储能": 12,
    "独立储能": 12,
    "储能系统": 12,
    "储能电站": 12,
    "电化学储能": 12,
    "工商业储能": 11,
    "储能电池": 11,
    "电池": 5,
    "锂电": 7,
    "锂电池": 7,
    "固态电池": 7,
    "核电": 6,
    "铀": 5,
    "汽车": 6,
    "新能源汽车": 9,
    "新能源车": 9,
    "电动车": 7,
    "智能汽车": 8,
    "智能驾驶": 8,
    "自动驾驶": 8,
    "辅助驾驶": 7,
    "充电桩": 6,
    "乘用车": 6,
    "比亚迪": 7,
    "特斯拉": 7,
    "蔚来": 6,
    "小鹏": 6,
    "理想汽车": 6,
    "宁德时代": 7,
    "机器人": 6,
    "稀土": 6,
    "关税": 7,
    "制裁": 7,
    "出口管制": 7,
    "台海": 7,
    "台湾": 7,
    "俄乌": 7,
    "乌克兰": 7,
    "中东": 7,
    "美联储": 7,
    "降息": 7,
    "加息": 6,
    "利率": 5,
    "通胀": 5,
    "汇率": 5,
    "人民币": 5,
    "a股": 6,
    "港股": 6,
    "美股": 6,
    "债券": 4,
    "黄金": 5,
    "原油": 5,
    "铜": 4,
}

DAILY_ONLY_IMPORTANT_TERMS = {
    "gpu",
    "ai chip",
    "ai chips",
    "ai accelerator",
    "hbm",
    "high bandwidth memory",
    "memory chip",
    "dram",
    "optical module",
    "optical transceiver",
    "optical communication",
    "silicon photonics",
    "cpo",
    "co-packaged optics",
    "ai infrastructure",
    "ai data center",
    "cloud capex",
    "ai server",
    "grid battery",
    "grid-scale battery",
    "stationary storage",
    "bess",
    "ai芯片",
    "算力芯片",
    "高带宽内存",
    "存储芯片",
    "存储",
    "光模块",
    "光通信",
    "光器件",
    "光芯片",
    "硅光",
    "光电共封装",
    "ai算力",
    "智算中心",
    "ai服务器",
    "新型储能",
    "独立储能",
    "储能系统",
    "储能电站",
    "电化学储能",
    "工商业储能",
    "储能电池",
}

MARKET_RECAP_IMPORTANT_TERMS = {
    term: weight for term, weight in IMPORTANT_TERMS.items() if term not in DAILY_ONLY_IMPORTANT_TERMS
}
MARKET_RECAP_IMPORTANT_TERMS.update(
    {
        "solar": 6,
        "photovoltaic": 7,
        "energy storage": 8,
        "battery storage": 8,
        "bank stocks": 6,
        "bank shares": 6,
        "banking sector": 6,
        "lenders": 5,
        "insurance stocks": 6,
        "insurance sector": 6,
        "insurers": 5,
        "brokerage stocks": 6,
        "securities firms": 6,
        "financial sector": 5,
        "financials": 5,
        "光伏": 8,
        "储能": 8,
        "银行股": 8,
        "银行板块": 8,
        "银行业": 7,
        "保险股": 8,
        "保险板块": 8,
        "保险业": 7,
        "券商": 8,
        "券商股": 8,
        "券商板块": 8,
        "证券板块": 8,
        "证券公司": 8,
        "证券行业": 7,
        "大金融": 8,
        "非银金融": 8,
    }
)

TRUSTED_SOURCE_TERMS = (
    "bloomberg",
    "wall street journal",
    "wsj",
    "reuters",
    "associated press",
    "ap news",
    "bbc",
    "financial times",
    "new york times",
    "washington post",
    "axios",
    "npr",
    "guardian",
    "mit technology review",
    "the verge",
    "财联社",
    "华尔街见闻",
    "金十",
    "雪球",
    "格隆汇",
    "澎湃",
)

LOW_SIGNAL_SOURCE_TERMS = (
    "aol.com",
    "motley fool",
)

LOW_SIGNAL_TITLE_TERMS = (
    "stock will beat",
    "smart money",
    "more than doubled",
    "can still go higher",
    "biggest winner in ai inference",
)

NEWSNOW_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Cache-Control": "no-cache",
}

ARTICLE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

ARTICLE_BLOCKED_CONTENT_TERMS = (
    "access denied",
    "enable javascript",
    "please enable javascript",
    "checking your browser",
    "are you a robot",
    "verify you are human",
    "captcha",
    "subscribe to continue",
    "sign in to continue",
    "login to continue",
    "访问受限",
    "请登录后继续",
    "验证码",
)


@dataclass(frozen=True)
class ArticleFetchResult:
    text: str = ""
    reason: str = "success"


def collect_news(
    sources: Iterable[FeedSource],
    *,
    lookback_hours: int,
    max_items: int,
    fetch_article_text: bool = False,
    article_text_max_items: int = 0,
    article_text_max_chars: int = 1200,
    article_text_min_success_ratio: float = 0.0,
    article_text_max_attempts: int = 0,
    foreign_language_policy: str = "boost",
    selection_profile: str = SELECTION_PROFILE_DAILY,
    rescore_after_article_text: bool = True,
    status_callback: Callable[[str], None] | None = None,
) -> List[NewsItem]:
    sources = list(sources)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
    items: List[NewsItem] = []
    failed_sources = []

    _report_status(status_callback, f"状态 | 新闻源抓取中：开始逐个读取 {len(sources)} 个新闻源。")
    for index, source in enumerate(sources, start=1):
        try:
            fetched = _fetch_source(source, cutoff=cutoff)
            items.extend(fetched)
        except Exception as exc:
            failed_sources.append(f"{source.name}: {exc}")
            print(f"[warn] skipped feed {source.name}: {exc}")
        if _should_report_feed_progress(index, len(sources)):
            _report_status(
                status_callback,
                "状态 | 新闻源抓取中："
                f"已处理 {index}/{len(sources)} 个，累计 {len(items)} 条，失败 {len(failed_sources)} 个。",
            )

    if sources and len(failed_sources) == len(sources):
        sample = "; ".join(failed_sources[:5])
        raise RuntimeError(f"All {len(sources)} news sources failed. First errors: {sample}")

    deduped = _dedupe(items)
    scored = sorted(
        deduped,
        key=lambda item: _score_item(
            item,
            foreign_language_policy=foreign_language_policy,
            selection_profile=selection_profile,
        ),
        reverse=True,
    )
    should_enrich_articles = fetch_article_text and article_text_max_items > 0 and article_text_max_chars > 0
    article_attempt_limit = max(
        article_text_max_items,
        article_text_max_attempts if article_text_max_attempts > 0 else article_text_max_items,
    )
    candidate_limit = max(max_items, article_attempt_limit if should_enrich_articles else 0)
    candidates = scored[:candidate_limit]
    _report_status(
        status_callback,
        f"状态 | 新闻源读取完成：去重后 {len(deduped)} 条，本地初筛候选 {len(candidates)} 条。",
    )
    if should_enrich_articles:
        candidates = _enrich_with_article_text(
            candidates,
            max_items=article_text_max_items,
            max_chars=article_text_max_chars,
            min_success_ratio=article_text_min_success_ratio,
            max_attempts=article_attempt_limit,
            status_callback=status_callback,
        )
        if rescore_after_article_text:
            candidates = sorted(
                candidates,
                key=lambda item: _score_item(
                    item,
                    foreign_language_policy=foreign_language_policy,
                    selection_profile=selection_profile,
                ),
                reverse=True,
            )
            _report_status(
                status_callback,
                f"状态 | 新闻筛选完成：正文补全后重新评分，最终入选 {min(len(candidates), max_items)} 条。",
            )
        else:
            _report_status(
                status_callback,
                f"状态 | 新闻筛选完成：正文只做内容补充，不改变当前报告候选排序；最终入选 {min(len(candidates), max_items)} 条。",
            )
    selected = candidates[:max_items]
    if not should_enrich_articles:
        _report_status(status_callback, f"状态 | 新闻筛选完成：最终入选 {len(selected)} 条。")
    return selected


def _should_report_feed_progress(index: int, total: int) -> bool:
    return index == total or index % 5 == 0


def _fetch_source(source: FeedSource, *, cutoff: datetime) -> List[NewsItem]:
    if _is_newsnow_source(source.url):
        return _fetch_newsnow_source(source, cutoff=cutoff)

    raw = get_bytes(source.url)
    parsed = feedparser.parse(raw)
    news: List[NewsItem] = []

    for entry in parsed.entries:
        title = _clean_text(getattr(entry, "title", ""))
        if not title:
            continue

        link = _canonical_link(getattr(entry, "link", ""))
        publisher = _entry_source_name(entry) or source.name
        is_aggregator = urlparse(source.url).netloc == "news.google.com"
        title = _strip_source_suffix(title, publisher, is_aggregator=is_aggregator)
        published_at = _entry_datetime(entry)
        if published_at and published_at < cutoff:
            continue

        summary = _clean_text(
            getattr(entry, "summary", "")
            or getattr(entry, "description", "")
            or getattr(entry, "subtitle", "")
        )
        news.append(
            NewsItem(
                title=title,
                link=link,
                source=publisher,
                category=source.category,
                published_at=published_at,
                summary=summary,
                source_weight=source.weight,
            )
        )

    return news


def _is_newsnow_source(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.netloc == "newsnow.busiyi.world" and parsed.path.rstrip("/") == "/api/s"


def _fetch_newsnow_source(source: FeedSource, *, cutoff: datetime) -> List[NewsItem]:
    raw = _get_newsnow_bytes(source.url)
    payload = json.loads(raw.decode("utf-8"))

    status = str(payload.get("status") or "").lower()
    if status and status not in {"success", "cache"}:
        raise RuntimeError(f"NewsNow API returned status {status}")

    raw_items = payload.get("items", [])
    if not isinstance(raw_items, list):
        raise RuntimeError("NewsNow API returned invalid items payload")

    news: List[NewsItem] = []
    now = datetime.now(timezone.utc)
    for rank, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict):
            continue

        title = _clean_text(str(item.get("title") or ""))
        if not title:
            continue

        published_at = _newsnow_datetime(item) or now
        if published_at < cutoff:
            continue

        news.append(
            NewsItem(
                title=title,
                link=_newsnow_link(item),
                source=source.name,
                category=source.category,
                published_at=published_at,
                summary=_newsnow_summary(item, rank=rank),
                source_weight=source.weight,
            )
        )
    return news


def _get_newsnow_bytes(url: str, *, max_retries: int = 2) -> bytes:
    last_error = None
    for attempt in range(max_retries + 1):
        try:
            return get_bytes(url, timeout=10, headers=NEWSNOW_HEADERS)
        except Exception as exc:
            last_error = exc
            if attempt >= max_retries:
                break
            time.sleep(random.uniform(1.0, 2.5) + attempt)
    raise RuntimeError(last_error)


def _enrich_with_article_text(
    items: List[NewsItem],
    *,
    max_items: int,
    max_chars: int,
    min_success_ratio: float = 0.0,
    max_attempts: int = 0,
    status_callback: Callable[[str], None] | None = None,
) -> List[NewsItem]:
    enriched = []
    enriched_count = 0
    target_count = min(len(items), max_items)
    attempt_limit = min(len(items), max(max_items, max_attempts if max_attempts > 0 else max_items))
    min_success_ratio = max(0.0, min(1.0, min_success_ratio))
    min_success_count = math.ceil(target_count * min_success_ratio)
    failure_counts = _empty_article_failure_counts()
    attempt_indexes = _article_attempt_indexes(items, attempt_limit=attempt_limit)
    attempted = 0
    if target_count <= 0:
        return items
    _report_status(
        status_callback,
        "状态 | 正文摘录中："
        f"从本地初筛候选中优先补全目标 {target_count} 条可直连公开网页正文；"
        f"最低要求成功 {min_success_count} 条，最多尝试 {attempt_limit} 条。",
    )
    for idx, item in enumerate(items):
        if idx not in attempt_indexes or (
            attempted >= target_count and (min_success_count <= 0 or enriched_count >= min_success_count)
        ):
            enriched.append(item)
            continue

        result = _fetch_article_excerpt_result(item.link, max_chars=max_chars)
        attempted += 1
        if result.text:
            enriched_count += 1
            summary_parts = [item.summary] if item.summary else []
            summary_parts.append(f"Article excerpt: {result.text}")
            enriched.append(replace(item, summary=_clean_text(" ".join(summary_parts))))
        else:
            failure_counts[result.reason] = failure_counts.get(result.reason, 0) + 1
            enriched.append(item)
        if _should_report_article_progress(attempted, attempt_limit) or attempted == target_count:
            _report_status(
                status_callback,
                "状态 | 正文摘录中："
                f"已尝试 {attempted}/{attempt_limit} 条，成功 {enriched_count} 条，"
                f"{_format_article_failure_counts(failure_counts)}。",
            )

    print(f"[info] enriched {enriched_count} news items with article text excerpts")
    success_ratio = enriched_count / target_count if target_count else 0.0
    _report_status(
        status_callback,
        "状态 | 正文摘录完成："
        f"尝试 {attempted} 条，成功 {enriched_count} 条，{_format_article_failure_counts(failure_counts)}；"
        f"成功率 {success_ratio:.0%}，最低要求 {min_success_ratio:.0%}。",
    )
    if min_success_count > 0 and enriched_count < min_success_count:
        _report_status(
            status_callback,
            "状态 | 正文摘录提醒："
            f"成功 {enriched_count} 条，低于最低要求 {min_success_count} 条；"
            "继续生成报告，但正文样本不足会降低新闻验证质量。",
        )
    return enriched


def _should_report_article_progress(index: int, total: int) -> bool:
    return index == total or index % 10 == 0


def _article_attempt_indexes(items: List[NewsItem], *, attempt_limit: int) -> set[int]:
    if attempt_limit <= 0:
        return set()
    ranked_indexes = sorted(
        range(len(items)),
        key=lambda index: (_article_link_attempt_priority(items[index].link), index),
    )
    return set(ranked_indexes[:attempt_limit])


def _article_link_attempt_priority(link: str) -> int:
    parsed = urlparse(link or "")
    host = parsed.netloc.lower()
    if not link or parsed.scheme not in {"http", "https"}:
        return 3
    if host == "news.google.com" or host.endswith(".google.com") or host.endswith(".baidu.com"):
        return 2
    return 0


def _empty_article_failure_counts() -> dict[str, int]:
    return {
        "timeout": 0,
        "blocked": 0,
        "empty": 0,
        "invalid_link": 0,
        "fetch_error": 0,
        "parse_error": 0,
    }


def _format_article_failure_counts(counts: dict[str, int]) -> str:
    other = sum(
        count
        for reason, count in counts.items()
        if reason not in {"timeout", "blocked", "empty"}
    )
    return (
        f"超时 {counts.get('timeout', 0)}、"
        f"被拦截 {counts.get('blocked', 0)}、"
        f"正文为空 {counts.get('empty', 0)}、"
        f"其他失败 {other}"
    )


def _report_status(status_callback: Callable[[str], None] | None, text: str) -> None:
    if status_callback:
        status_callback(text)


def _fetch_article_excerpt(link: str, *, max_chars: int) -> str:
    return _fetch_article_excerpt_result(link, max_chars=max_chars).text


def _fetch_article_excerpt_result(link: str, *, max_chars: int) -> ArticleFetchResult:
    if not link or link.startswith("mailto:"):
        return ArticleFetchResult(reason="invalid_link")

    parsed = urlparse(link)
    if parsed.scheme not in {"http", "https"}:
        return ArticleFetchResult(reason="invalid_link")

    try:
        raw = get_bytes(link, timeout=8, headers=ARTICLE_HEADERS)
    except Exception as exc:
        return ArticleFetchResult(reason=_classify_article_fetch_error(exc))

    content = raw[:350_000].decode("utf-8", errors="replace")
    if _looks_blocked_article(content):
        return ArticleFetchResult(reason="blocked")

    parser = _ArticleTextParser()
    try:
        parser.feed(content)
    except Exception:
        return ArticleFetchResult(reason="parse_error")

    excerpt = _clean_article_text(parser.text())
    if not excerpt:
        return ArticleFetchResult(reason="empty")
    return ArticleFetchResult(text=_truncate_text(excerpt, max_chars))


def _classify_article_fetch_error(exc: Exception) -> str:
    message = str(exc).lower()
    if "timeout" in message or "timed out" in message:
        return "timeout"
    if any(token in message for token in ("http 401", "http 403", "http 429", "http 451")):
        return "blocked"
    if any(token in message for token in ("forbidden", "captcha", "access denied")):
        return "blocked"
    return "fetch_error"


def _looks_blocked_article(content: str) -> bool:
    lowered = content[:80_000].lower()
    return any(term in lowered for term in ARTICLE_BLOCKED_CONTENT_TERMS)


class _ArticleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: List[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg", "canvas", "nav", "header", "footer", "form"}:
            self._skip_depth += 1
        elif tag.lower() in {"p", "br", "div", "section", "article", "li", "h1", "h2", "h3"}:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg", "canvas", "nav", "header", "footer", "form"}:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag.lower() in {"p", "div", "section", "article", "li"}:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        text = data.strip()
        if text:
            self._parts.append(text)

    def text(self) -> str:
        return " ".join(self._parts)


def _clean_article_text(value: str) -> str:
    value = _clean_text(value)
    if not value:
        return ""

    boilerplate_terms = (
        "cookie",
        "subscribe",
        "sign in",
        "log in",
        "all rights reserved",
        "privacy policy",
        "广告",
        "登录",
        "注册",
        "版权所有",
    )
    chunks = re.split(r"(?<=[。！？.!?])\s+", value)
    kept = []
    for chunk in chunks:
        clean = chunk.strip()
        if len(clean) < 20:
            continue
        lowered = clean.lower()
        if any(term in lowered for term in boilerplate_terms):
            continue
        kept.append(clean)
    return " ".join(kept).strip()


def _truncate_text(value: str, max_chars: int) -> str:
    value = value.strip()
    if len(value) <= max_chars:
        return value
    return value[: max_chars - 3].rstrip() + "..."


def _newsnow_link(item: dict) -> str:
    for key in ("url", "mobileUrl", "link"):
        value = str(item.get(key) or "").strip()
        if value:
            return value
    return ""


def _newsnow_summary(item: dict, *, rank: int) -> str:
    parts = [f"NewsNow hot list rank #{rank}"]
    for key in ("desc", "description", "summary", "hot", "hotValue"):
        value = item.get(key)
        if value is None:
            continue
        text = _clean_text(str(value))
        if text:
            parts.append(f"{key}: {text}")

    extra = item.get("extra")
    if isinstance(extra, dict):
        for key, value in extra.items():
            text = _clean_text(str(value))
            if text:
                parts.append(f"{key}: {text}")
    elif extra:
        text = _clean_text(str(extra))
        if text:
            parts.append(f"extra: {text}")

    return "; ".join(parts[:8])


def _newsnow_datetime(item: dict) -> Optional[datetime]:
    for key in ("pubDate", "publishedAt", "published_at", "time", "datetime", "createdAt", "updatedAt"):
        value = item.get(key)
        parsed = _parse_datetime_value(value)
        if parsed:
            return parsed
    return None


def _parse_datetime_value(value: object) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        timestamp = float(value)
        if timestamp > 1_000_000_000_000:
            timestamp /= 1000
        if timestamp > 0:
            return datetime.fromtimestamp(timestamp, tz=timezone.utc)

    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return _parse_datetime_value(int(text))

    try:
        parsed = email.utils.parsedate_to_datetime(text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        pass

    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _entry_datetime(entry: object) -> Optional[datetime]:
    for attr in ("published_parsed", "updated_parsed"):
        parsed_time = getattr(entry, attr, None)
        if parsed_time:
            return datetime(*parsed_time[:6], tzinfo=timezone.utc)

    for attr in ("published", "updated"):
        value = getattr(entry, attr, "")
        if not value:
            continue
        try:
            parsed = email.utils.parsedate_to_datetime(value)
        except (TypeError, ValueError):
            continue
        if parsed:
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def _entry_source_name(entry: object) -> str:
    source = getattr(entry, "source", None)
    if isinstance(source, dict):
        title = source.get("title") or source.get("href") or ""
        return str(title).strip()
    return ""


def _canonical_link(link: str) -> str:
    if not link:
        return ""

    parsed = urlparse(link)
    if parsed.netloc == "news.google.com":
        query = parse_qs(parsed.query)
        for key in ("url", "q"):
            if query.get(key):
                return unquote(query[key][0])
    return link


def _clean_text(value: str) -> str:
    value = unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def _strip_source_suffix(title: str, publisher: str, *, is_aggregator: bool) -> str:
    if publisher and title.endswith(f" - {publisher}"):
        return title[: -(len(publisher) + 3)].strip()
    if is_aggregator:
        return re.sub(r"\s+-\s+[^-]{2,80}$", "", title).strip()
    return title


def _dedupe(items: Iterable[NewsItem]) -> List[NewsItem]:
    seen = set()
    result = []
    for item in items:
        key = _dedupe_key(item)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _dedupe_key(item: NewsItem) -> str:
    title = re.sub(r"\s+-\s+[^-]{2,80}$", "", item.title.lower()).strip()
    normalized = re.sub(r"[^\w]+", " ", title, flags=re.UNICODE).strip()
    normalized = re.sub(r"\b(the|a|an|to|of|and|in|on|for|with)\b", "", normalized)
    normalized = re.sub(r"\s+", " ", normalized)
    return (normalized or item.link.lower())[:140]


def _score_item(
    item: NewsItem,
    *,
    foreign_language_policy: str = "boost",
    selection_profile: str = SELECTION_PROFILE_DAILY,
) -> float:
    text = f"{item.title} {item.summary}".lower()
    score = 0.0

    for term, weight in _important_terms_for_profile(selection_profile).items():
        if term == "ai" and "artificial intelligence" in text:
            continue
        if contains_term(text, term):
            score += weight

    score += item.source_weight
    if foreign_language_policy == "penalize":
        for term, weight in {
            "a股": 4,
            "港股": 4,
            "沪深": 7,
            "恒生": 7,
            "板块轮动": 8,
            "北向资金": 7,
            "南向资金": 7,
        }.items():
            if contains_term(text, term):
                score += weight
        if contains_term(text, "美股"):
            score -= 5

    if item.category == "front_page":
        score += 8
    elif item.category == "geopolitics":
        score += 7
    elif item.category == "markets":
        score += 7
    elif item.category == "ai_technology":
        score += 7

    if item.published_at:
        age_hours = max(0.0, (datetime.now(timezone.utc) - item.published_at).total_seconds() / 3600)
        score += max(0.0, 12.0 - age_hours / 2)

    source = item.source.lower()
    title = item.title.lower()
    if any(name in source for name in TRUSTED_SOURCE_TERMS):
        score += 6
    if _is_chinese_item(item):
        score += 10
    if source.startswith("newsnow "):
        score += 6
    if any(name in source for name in LOW_SIGNAL_SOURCE_TERMS):
        score -= 10
    if any(term in title for term in LOW_SIGNAL_TITLE_TERMS):
        score -= 10

    if score > 0:
        score *= _selection_weight_multiplier(
            item,
            foreign_language_policy=foreign_language_policy,
            selection_profile=selection_profile,
        )
    return score


def _important_terms_for_profile(selection_profile: str) -> dict[str, int]:
    if selection_profile == SELECTION_PROFILE_MARKET_RECAP:
        return MARKET_RECAP_IMPORTANT_TERMS
    return IMPORTANT_TERMS


def _selection_weight_multiplier(
    item: NewsItem,
    *,
    foreign_language_policy: str = "boost",
    selection_profile: str = SELECTION_PROFILE_DAILY,
) -> float:
    multiplier, _ = selection_weight_hint(
        category=item.category,
        title=item.title,
        summary=item.summary,
        source=item.source,
        foreign_language_policy=foreign_language_policy,
        boost_storage=selection_profile != SELECTION_PROFILE_MARKET_RECAP,
    )
    return multiplier


def _is_chinese_item(item: NewsItem) -> bool:
    return is_chinese_text(f"{item.title} {item.summary} {item.source}")
