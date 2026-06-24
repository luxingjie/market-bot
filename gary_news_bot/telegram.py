from __future__ import annotations

import json
import re
from typing import List
from urllib.parse import urlencode

from .http import get_bytes


TELEGRAM_LIMIT = 4096
SAFE_CHUNK_SIZE = 3800
MIN_CHUNK_SIZE = 1000
HTML_TAG_PATTERN = re.compile(r"</?([a-zA-Z]+)(?:\s+[^>]*)?>")
TELEGRAM_HTML_TAGS = {"b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "code", "pre", "a"}


def send_message(*, bot_token: str, chat_id: str, text: str, parse_mode: str | None = "HTML") -> None:
    for chunk in split_message(text):
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        try:
            _post_form(url, _message_body(chat_id=chat_id, text=chunk, parse_mode=parse_mode))
        except RuntimeError:
            if parse_mode != "HTML":
                raise
            _post_form(url, _message_body(chat_id=chat_id, text=chunk, parse_mode=None))


def _message_body(*, chat_id: str, text: str, parse_mode: str | None) -> bytes:
    payload = {
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode
    return urlencode(payload).encode("utf-8")


def get_updates(
    *,
    bot_token: str,
    offset: int | None = None,
    timeout: int = 0,
    limit: int = 20,
) -> List[dict]:
    params = {"timeout": str(timeout), "limit": str(limit)}
    if offset is not None:
        params["offset"] = str(offset)
    url = f"https://api.telegram.org/bot{bot_token}/getUpdates?{urlencode(params)}"
    payload = json.loads(
        get_bytes(
            url,
            timeout=_http_timeout_for_get_updates(timeout),
            headers={"Accept": "application/json"},
        ).decode("utf-8")
    )
    if not payload.get("ok"):
        description = payload.get("description") or payload
        raise RuntimeError(f"Telegram getUpdates returned not ok: {description}")
    return payload.get("result", [])


def _http_timeout_for_get_updates(telegram_timeout: int) -> int:
    return max(20, telegram_timeout + 10)


def split_message(text: str) -> List[str]:
    if len(text) <= TELEGRAM_LIMIT:
        return [text]

    chunks = []
    remaining = text.strip()
    while remaining:
        if len(remaining) <= SAFE_CHUNK_SIZE:
            chunks.append(remaining)
            break

        split_at = _find_safe_split(remaining, SAFE_CHUNK_SIZE)
        chunks.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()
    return chunks


def _find_safe_split(text: str, limit: int) -> int:
    for separator in ("\n\n", "\n", " "):
        search_to = limit
        while search_to > MIN_CHUNK_SIZE:
            split_at = text.rfind(separator, 0, search_to)
            if split_at < MIN_CHUNK_SIZE:
                break
            if _is_safe_html_boundary(text, split_at) and _html_is_balanced(text[:split_at]):
                return split_at
            search_to = split_at

    for split_at in range(limit, MIN_CHUNK_SIZE, -1):
        if not text[split_at - 1].isspace():
            continue
        if _is_safe_html_boundary(text, split_at) and _html_is_balanced(text[:split_at]):
            return split_at

    split_at = _last_position_outside_html_tag(text, limit)
    return split_at if split_at > 0 else limit


def _is_safe_html_boundary(text: str, index: int) -> bool:
    last_lt = text.rfind("<", 0, index)
    last_gt = text.rfind(">", 0, index)
    if last_lt > last_gt:
        return False

    last_amp = text.rfind("&", 0, index)
    last_semicolon = text.rfind(";", 0, index)
    if last_amp > last_semicolon and index - last_amp <= 10:
        return False
    return True


def _html_is_balanced(fragment: str) -> bool:
    stack = []
    for match in HTML_TAG_PATTERN.finditer(fragment):
        raw_tag = match.group(0)
        name = match.group(1).lower()
        if name not in TELEGRAM_HTML_TAGS:
            continue
        if raw_tag.startswith("</"):
            if not stack or stack[-1] != name:
                return False
            stack.pop()
        elif not raw_tag.endswith("/>"):
            stack.append(name)
    return not stack


def _last_position_outside_html_tag(text: str, limit: int) -> int:
    for index in range(limit, MIN_CHUNK_SIZE, -1):
        if _is_safe_html_boundary(text, index):
            return index
    return 0


def _post_form(url: str, body: bytes) -> None:
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "User-Agent": "GaryNewsBot/0.1 (+https://example.local)",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read().decode("utf-8")
            payload = json.loads(raw)
            if not payload.get("ok"):
                raise RuntimeError(f"Telegram API returned not ok: {payload}")
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Telegram HTTP {exc.code}: {body_text}") from exc
