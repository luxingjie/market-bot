from __future__ import annotations

import urllib.error
import urllib.request
import re
from typing import Dict, Optional


DEFAULT_HEADERS = {
    "User-Agent": "GaryNewsBot/0.1 (+https://example.local)",
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
}


def get_bytes(url: str, *, timeout: int = 20, headers: Optional[Dict[str, str]] = None) -> bytes:
    merged_headers = {**DEFAULT_HEADERS, **(headers or {})}
    request = urllib.request.Request(url, headers=merged_headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} while fetching {_redact_sensitive_url(url)}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not fetch {_redact_sensitive_url(url)}: {exc.reason}") from exc


def _redact_sensitive_url(url: str) -> str:
    return re.sub(r"(api\.telegram\.org/bot)[^/]+", r"\1<redacted>", url)
