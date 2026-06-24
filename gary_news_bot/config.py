from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

from dotenv import load_dotenv

from .models import FeedSource


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE_FILE = PROJECT_ROOT / "config" / "sources.json"
DEFAULT_NOTION_PARENT_PAGE_TITLE = ""
DEFAULT_NOTION_API_VERSION = "2026-03-11"


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    telegram_chat_id: str
    telegram_chat_ids: Tuple[str, ...]
    deepseek_api_key: str
    deepseek_model: str
    deepseek_base_url: str
    deepseek_curate_news: bool
    deepseek_curation_max_items: int
    deepseek_timeout_seconds: float
    news_time: str
    market_recap_enabled: bool
    market_recap_time: str
    market_recap_lookback_hours: int
    notion_enabled: bool
    notion_api_key: str
    notion_parent_page_id: str
    notion_parent_page_title: str
    notion_api_version: str
    notion_timeout_seconds: float
    timezone: str
    weekdays: Tuple[int, ...]
    lookback_hours: int
    max_items: int
    fetch_article_text: bool
    article_text_max_items: int
    article_text_max_chars: int
    article_text_min_success_ratio: float
    article_text_max_attempts: int
    language: str
    market_move_threshold_pct: float
    source_file: Path


def load_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env")
    telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    telegram_chat_ids = parse_chat_ids(os.getenv("TELEGRAM_CHAT_IDS", ""), fallback=telegram_chat_id)

    return Settings(
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_chat_id=telegram_chat_id,
        telegram_chat_ids=telegram_chat_ids,
        deepseek_api_key=os.getenv("DEEPSEEK_API_KEY", "").strip(),
        deepseek_model=os.getenv("DEEPSEEK_MODEL", "deepseek-v4-pro").strip(),
        deepseek_base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip(),
        deepseek_curate_news=parse_bool(os.getenv("DEEPSEEK_CURATE_NEWS", "true")),
        deepseek_curation_max_items=int(os.getenv("DEEPSEEK_CURATION_MAX_ITEMS", "80")),
        deepseek_timeout_seconds=float(os.getenv("DEEPSEEK_TIMEOUT_SECONDS", "180")),
        news_time=os.getenv("NEWS_TIME", "08:00").strip(),
        market_recap_enabled=parse_bool(os.getenv("MARKET_RECAP_ENABLED", "true")),
        market_recap_time=os.getenv("MARKET_RECAP_TIME", "16:30").strip(),
        market_recap_lookback_hours=int(os.getenv("MARKET_RECAP_LOOKBACK_HOURS", "8")),
        notion_enabled=parse_bool(os.getenv("NOTION_ENABLED", "false")),
        notion_api_key=os.getenv("NOTION_API_KEY", "").strip(),
        notion_parent_page_id=os.getenv("NOTION_PARENT_PAGE_ID", "").strip(),
        notion_parent_page_title=os.getenv(
            "NOTION_PARENT_PAGE_TITLE",
            DEFAULT_NOTION_PARENT_PAGE_TITLE,
        ).strip(),
        notion_api_version=os.getenv("NOTION_API_VERSION", DEFAULT_NOTION_API_VERSION).strip()
        or DEFAULT_NOTION_API_VERSION,
        notion_timeout_seconds=float(os.getenv("NOTION_TIMEOUT_SECONDS", "30") or "30"),
        timezone=os.getenv("NEWS_TIMEZONE", "Asia/Shanghai").strip(),
        weekdays=parse_weekdays(os.getenv("NEWS_WEEKDAYS", "mon,tue,wed,thu,fri")),
        lookback_hours=int(os.getenv("NEWS_LOOKBACK_HOURS", "36")),
        max_items=int(os.getenv("NEWS_MAX_ITEMS", "240")),
        fetch_article_text=parse_bool(os.getenv("NEWS_FETCH_ARTICLE_TEXT", "true")),
        article_text_max_items=int(os.getenv("NEWS_ARTICLE_TEXT_MAX_ITEMS", "50")),
        article_text_max_chars=int(os.getenv("NEWS_ARTICLE_TEXT_MAX_CHARS", "1600")),
        article_text_min_success_ratio=float(os.getenv("NEWS_ARTICLE_TEXT_MIN_SUCCESS_RATIO", "0.30")),
        article_text_max_attempts=int(os.getenv("NEWS_ARTICLE_TEXT_MAX_ATTEMPTS", "80")),
        language=os.getenv("NEWS_LANGUAGE", "zh-CN").strip(),
        market_move_threshold_pct=float(os.getenv("MARKET_MOVE_THRESHOLD_PCT", "1.5")),
        source_file=Path(os.getenv("NEWS_SOURCE_FILE", str(DEFAULT_SOURCE_FILE))).expanduser(),
    )


def load_sources(source_file: Path) -> List[FeedSource]:
    with source_file.open("r", encoding="utf-8") as file:
        payload = json.load(file)

    feeds = payload.get("feeds", [])
    sources = []
    for item in feeds:
        name = str(item.get("name", "")).strip()
        category = str(item.get("category", "")).strip()
        url = str(item.get("url", "")).strip()
        weight = float(item.get("weight", 0.0))
        if name and category and url:
            sources.append(FeedSource(name=name, category=category, url=url, weight=weight))
    return sources


def parse_chat_ids(value: str, *, fallback: str = "") -> Tuple[str, ...]:
    raw_ids = []
    if value.strip():
        raw_ids.extend(value.split(","))
    elif fallback.strip():
        raw_ids.append(fallback)

    chat_ids = []
    for raw_id in raw_ids:
        chat_id = raw_id.strip()
        if chat_id and chat_id not in chat_ids:
            chat_ids.append(chat_id)
    return tuple(chat_ids)


def parse_weekdays(value: str) -> Tuple[int, ...]:
    day_map = {
        "mon": 0,
        "monday": 0,
        "tue": 1,
        "tuesday": 1,
        "wed": 2,
        "wednesday": 2,
        "thu": 3,
        "thursday": 3,
        "fri": 4,
        "friday": 4,
        "sat": 5,
        "saturday": 5,
        "sun": 6,
        "sunday": 6,
    }
    normalized = value.strip().lower()
    if normalized in {"", "all", "daily", "everyday"}:
        return (0, 1, 2, 3, 4, 5, 6)

    weekdays = []
    for part in normalized.split(","):
        token = part.strip()
        if not token:
            continue
        if token.isdigit():
            day = int(token)
            if 1 <= day <= 7:
                weekdays.append(day - 1)
                continue
        if token not in day_map:
            raise ValueError(
                "NEWS_WEEKDAYS must use day names like mon,tue,wed,thu,fri "
                "or numbers 1-7 where 1 is Monday"
            )
        weekdays.append(day_map[token])

    if not weekdays:
        raise ValueError("NEWS_WEEKDAYS cannot be empty")
    return tuple(sorted(set(weekdays)))


def parse_bool(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    raise ValueError("Boolean values must be true/false, yes/no, on/off, or 1/0")


def require_runtime_settings(settings: Settings, *, telegram: bool = True, deepseek: bool = True) -> None:
    missing = []
    if telegram and not settings.telegram_bot_token:
        missing.append("TELEGRAM_BOT_TOKEN")
    if telegram and not settings.telegram_chat_ids:
        missing.append("TELEGRAM_CHAT_IDS")
    if deepseek and not settings.deepseek_api_key:
        missing.append("DEEPSEEK_API_KEY")
    if missing:
        joined = ", ".join(missing)
        raise RuntimeError(f"Missing required environment variables: {joined}")
