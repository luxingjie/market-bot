from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass


NOTION_API_BASE_URL = "https://api.notion.com/v1"

ANCHOR_PATTERN = re.compile(r"<a\s+href=[\"']([^\"']+)[\"']>(.*?)</a>", re.IGNORECASE | re.DOTALL)
BOLD_PATTERN = re.compile(r"<b>(.*?)</b>", re.IGNORECASE | re.DOTALL)
CODE_PATTERN = re.compile(r"<code>(.*?)</code>", re.IGNORECASE | re.DOTALL)
TAG_PATTERN = re.compile(r"</?[^>]+>")
UUID_PATTERN = re.compile(
    r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9a-fA-F]{32})"
)


@dataclass(frozen=True)
class NotionPageResult:
    page_id: str
    url: str
    title: str


def publish_report(
    *,
    api_key: str,
    title: str,
    report_text: str,
    parent_page_id: str = "",
    parent_page_title: str = "",
    api_version: str = "2026-03-11",
    timeout_seconds: float = 30,
) -> NotionPageResult:
    if not api_key:
        raise RuntimeError("NOTION_API_KEY is required when NOTION_ENABLED=true")

    parent_id = _normalize_notion_id(parent_page_id)
    if not parent_id:
        parent_id = _find_parent_page_id(
            api_key=api_key,
            title=parent_page_title,
            api_version=api_version,
            timeout_seconds=timeout_seconds,
        )

    payload = {
        "parent": {"page_id": parent_id},
        "properties": {"title": {"title": [{"text": {"content": title}}]}},
        "markdown": telegram_html_to_markdown(report_text),
    }
    response = _post_json(
        "/pages",
        api_key=api_key,
        api_version=api_version,
        payload=payload,
        timeout_seconds=timeout_seconds,
    )
    return NotionPageResult(
        page_id=str(response.get("id") or ""),
        url=str(response.get("url") or ""),
        title=title,
    )


def telegram_html_to_markdown(report_text: str) -> str:
    text = report_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    text = ANCHOR_PATTERN.sub(lambda match: _markdown_link(match.group(1), match.group(2)), text)
    text = BOLD_PATTERN.sub(lambda match: f"**{_clean_inline(match.group(1))}**", text)
    text = CODE_PATTERN.sub(lambda match: f"`{_clean_inline(match.group(1))}`", text)
    text = TAG_PATTERN.sub("", text)
    return html.unescape(text).strip()


def _markdown_link(url: str, label: str) -> str:
    clean_label = _clean_inline(label) or html.unescape(url).strip()
    clean_url = html.unescape(url).strip()
    return f"[{clean_label}]({clean_url})"


def _clean_inline(value: str) -> str:
    return html.unescape(TAG_PATTERN.sub("", value)).strip()


def _find_parent_page_id(
    *,
    api_key: str,
    title: str,
    api_version: str,
    timeout_seconds: float,
) -> str:
    if not title:
        raise RuntimeError("Set NOTION_PARENT_PAGE_ID or NOTION_PARENT_PAGE_TITLE")

    response = _post_json(
        "/search",
        api_key=api_key,
        api_version=api_version,
        payload={
            "query": title,
            "filter": {"property": "object", "value": "page"},
            "sort": {"direction": "descending", "timestamp": "last_edited_time"},
            "page_size": 10,
        },
        timeout_seconds=timeout_seconds,
    )
    pages = [
        page
        for page in response.get("results", [])
        if page.get("object") == "page" and not page.get("in_trash") and not page.get("is_archived")
    ]
    target = title.strip().casefold()
    for page in pages:
        page_title = _extract_page_title(page)
        if page_title.strip().casefold() == target:
            return str(page["id"])
    for page in pages:
        page_title = _extract_page_title(page)
        if target in page_title.strip().casefold():
            return str(page["id"])

    raise RuntimeError(
        f"Could not find a shared Notion page titled {title!r}; "
        "share that page with the integration or set NOTION_PARENT_PAGE_ID."
    )


def _extract_page_title(page: dict) -> str:
    properties = page.get("properties") or {}
    for value in properties.values():
        if isinstance(value, dict) and value.get("type") == "title":
            return _plain_text(value.get("title") or [])
    title_property = properties.get("title")
    if isinstance(title_property, dict):
        return _plain_text(title_property.get("title") or [])
    return ""


def _plain_text(rich_text: list) -> str:
    parts = []
    for item in rich_text:
        if not isinstance(item, dict):
            continue
        parts.append(str(item.get("plain_text") or (item.get("text") or {}).get("content") or ""))
    return "".join(parts)


def _normalize_notion_id(value: str) -> str:
    raw = value.strip()
    if not raw:
        return ""
    match = UUID_PATTERN.search(raw)
    if not match:
        return raw
    notion_id = match.group(1).replace("-", "").lower()
    return (
        f"{notion_id[:8]}-{notion_id[8:12]}-{notion_id[12:16]}-"
        f"{notion_id[16:20]}-{notion_id[20:]}"
    )


def _post_json(
    path: str,
    *,
    api_key: str,
    api_version: str,
    payload: dict,
    timeout_seconds: float,
) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{NOTION_API_BASE_URL}{path}",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Notion-Version": api_version,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "GaryNewsBot/0.1 (+https://example.local)",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Notion HTTP {exc.code}: {_shorten_error_body(body_text)}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach Notion API: {exc.reason}") from exc

    return json.loads(raw or "{}")


def _shorten_error_body(value: str, *, max_chars: int = 500) -> str:
    text = value.strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."
