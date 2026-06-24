from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Iterable
from zoneinfo import ZoneInfo


def seconds_until_next_run(*, hhmm: str, timezone_name: str, weekdays: Iterable[int]) -> float:
    target = next_run_at(hhmm=hhmm, timezone_name=timezone_name, weekdays=weekdays)
    return (target - datetime.now(ZoneInfo(timezone_name))).total_seconds()


def next_run_at(*, hhmm: str, timezone_name: str, weekdays: Iterable[int]) -> datetime:
    hour, minute = _parse_hhmm(hhmm)
    tz = ZoneInfo(timezone_name)
    now = datetime.now(tz)
    allowed_weekdays = set(weekdays)

    for offset in range(8):
        candidate = (now + timedelta(days=offset)).replace(
            hour=hour,
            minute=minute,
            second=0,
            microsecond=0,
        )
        if candidate <= now:
            continue
        if candidate.weekday() in allowed_weekdays:
            return candidate

    raise ValueError("No next run could be found. Check NEWS_WEEKDAYS.")


def sleep_until_next_run(*, hhmm: str, timezone_name: str, weekdays: Iterable[int]) -> datetime:
    seconds = seconds_until_next_run(
        hhmm=hhmm,
        timezone_name=timezone_name,
        weekdays=weekdays,
    )
    tz = ZoneInfo(timezone_name)
    wake_at = datetime.now(tz) + timedelta(seconds=seconds)
    while True:
        remaining = (wake_at - datetime.now(tz)).total_seconds()
        if remaining <= 0:
            break
        nap = min(remaining, 300)
        time.sleep(nap)
    return wake_at


def _parse_hhmm(value: str) -> tuple[int, int]:
    parts = value.split(":")
    if len(parts) != 2:
        raise ValueError("NEWS_TIME must be HH:MM, for example 08:00")
    hour = int(parts[0])
    minute = int(parts[1])
    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        raise ValueError("NEWS_TIME must be a valid 24-hour HH:MM time")
    return hour, minute
