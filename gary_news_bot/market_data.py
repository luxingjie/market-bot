from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, List, Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

from .http import get_bytes
from .models import MarketBriefing, MarketMove


@dataclass(frozen=True)
class MarketInstrument:
    symbol: str
    name: str
    region: str
    category: str
    theme: str = ""


US_INDICES = (
    MarketInstrument("^GSPC", "S&P 500", "US", "index", "Large Cap"),
    MarketInstrument("^IXIC", "Nasdaq Composite", "US", "index", "Growth/Tech"),
    MarketInstrument("^DJI", "Dow Jones", "US", "index", "Blue Chips"),
    MarketInstrument("^RUT", "Russell 2000", "US", "index", "Small Caps"),
    MarketInstrument("^VIX", "VIX", "US", "macro", "Volatility"),
)

CHINA_INDICES = (
    MarketInstrument("000001.SS", "Shanghai Composite", "China", "index", "A-share Broad"),
    MarketInstrument("399001.SZ", "Shenzhen Component", "China", "index", "A-share Growth"),
    MarketInstrument("399006.SZ", "ChiNext", "China", "index", "Growth/Innovation"),
    MarketInstrument("000300.SS", "CSI 300", "China", "index", "Large Cap A-share"),
    MarketInstrument("000905.SS", "CSI 500", "China", "index", "Mid Cap A-share"),
    MarketInstrument("^HSI", "Hang Seng", "China/HK", "index", "Hong Kong"),
    MarketInstrument("^HSCE", "Hang Seng China Enterprises", "China/HK", "index", "H-shares"),
)


def fetch_market_briefing(
    *,
    threshold_pct: float,
    as_of: datetime | None = None,
    include_us: bool = True,
) -> MarketBriefing:
    market_status = _market_status(as_of=as_of, include_us=include_us)
    us_indices = _fetch_group(US_INDICES) if include_us else []
    china_indices = _fetch_group(CHINA_INDICES)

    all_quotes = []
    if not market_status.china_a_shares_closed:
        all_quotes.extend(quote for quote in china_indices if quote.region == "China")
    if not market_status.hk_equities_closed:
        all_quotes.extend(quote for quote in china_indices if quote.region == "China/HK")
    if include_us and not market_status.us_equities_closed:
        all_quotes.extend(us_indices)

    large_moves = sorted(
        [quote for quote in all_quotes if abs(quote.percent_change) >= threshold_pct],
        key=lambda quote: abs(quote.percent_change),
        reverse=True,
    )

    return MarketBriefing(
        us_indices=us_indices,
        china_indices=china_indices,
        large_moves=large_moves[:15],
        validation_notes=market_status.validation_notes,
    )


def fetch_market_moves(*, threshold_pct: float) -> List[MarketMove]:
    return fetch_market_briefing(threshold_pct=threshold_pct).large_moves


def _fetch_group(instruments: Iterable[MarketInstrument]) -> List[MarketMove]:
    quotes = []
    for instrument in instruments:
        try:
            quote = _fetch_symbol(instrument)
        except Exception as exc:
            print(f"[warn] skipped market data {instrument.symbol}: {exc}")
            continue
        if quote:
            quotes.append(quote)
    return quotes


def _fetch_symbol(instrument: MarketInstrument) -> Optional[MarketMove]:
    encoded = quote(instrument.symbol, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?range=1mo&interval=1d"
    payload = json.loads(get_bytes(url, headers={"Accept": "application/json"}).decode("utf-8"))
    result = payload.get("chart", {}).get("result", [])
    if not result:
        return None

    data = result[0]
    meta = data.get("meta", {})
    quote_data = data.get("indicators", {}).get("quote", [{}])[0]
    closes = [_number(value) for value in quote_data.get("close", [])]
    closes = [value for value in closes if value is not None]
    volumes = [_number(value) for value in quote_data.get("volume", [])]
    volumes = [value for value in volumes if value is not None and value > 0]

    price = _number(meta.get("regularMarketPrice"))
    previous_close = _number(meta.get("previousClose"))
    currency = str(meta.get("currency") or "")

    if price is None and closes:
        price = closes[-1]
    if previous_close is None or previous_close == 0:
        if len(closes) >= 2:
            previous_close = closes[-2]
        else:
            previous_close = _number(meta.get("chartPreviousClose"))
    if price is None or previous_close is None or previous_close == 0:
        return None

    volume = None
    average_volume = None
    activity_ratio = None
    if instrument.category in {"sector", "theme"}:
        volume = _number(meta.get("regularMarketVolume"))
        if volume is None and volumes:
            volume = volumes[-1]

        previous_volumes = volumes[-11:-1] if len(volumes) >= 2 else []
        average_volume = _average(previous_volumes)
        if volume and average_volume and average_volume > 0:
            activity_ratio = volume / average_volume

    timestamp = None
    if meta.get("regularMarketTime"):
        timestamp = datetime.fromtimestamp(meta["regularMarketTime"], tz=timezone.utc)

    percent_change = ((price - previous_close) / previous_close) * 100
    return MarketMove(
        symbol=instrument.symbol,
        name=instrument.name,
        price=price,
        previous_close=previous_close,
        percent_change=percent_change,
        currency=currency,
        timestamp=timestamp,
        region=instrument.region,
        category=instrument.category,
        theme=instrument.theme,
        volume=volume,
        average_volume=average_volume,
        activity_ratio=activity_ratio,
    )


def _average(values: Iterable[float]) -> Optional[float]:
    values = list(values)
    if not values:
        return None
    return sum(values) / len(values)


def _number(value: object) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class MarketStatus:
    us_equities_closed: bool
    china_a_shares_closed: bool
    hk_equities_closed: bool
    validation_notes: List[str]


def _market_status(*, as_of: datetime | None = None, include_us: bool = True) -> MarketStatus:
    now = as_of or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    validation_notes = []

    us_equities_closed = True
    if include_us:
        eastern_date = now.astimezone(ZoneInfo("America/New_York")).date()
        us_holiday = _us_equity_market_holiday(eastern_date)
        us_equities_closed = bool(us_holiday) or eastern_date.weekday() >= 5
        if us_holiday:
            validation_notes.append(
                f"US equities are closed on {eastern_date.isoformat()} for {us_holiday}; US index quotes should be treated as the prior trading session close, not today's live session."
            )
        elif eastern_date.weekday() >= 5:
            validation_notes.append(
                f"US equities are closed on {eastern_date.isoformat()} because it is a weekend; US index quotes should be treated as the prior trading session close, not today's live session."
            )

    shanghai_date = now.astimezone(ZoneInfo("Asia/Shanghai")).date()
    china_holiday = _china_a_share_market_holiday(shanghai_date)
    china_a_shares_closed = bool(china_holiday) or shanghai_date.weekday() >= 5
    if china_holiday:
        validation_notes.append(
            f"China A-share markets are closed on {shanghai_date.isoformat()} for {china_holiday}; A-share index quotes should be treated as the prior trading session close, not today's live session."
        )
    elif shanghai_date.weekday() >= 5:
        validation_notes.append(
            f"China A-share markets are closed on {shanghai_date.isoformat()} because it is a weekend; A-share index quotes should be treated as the prior trading session close, not today's live session."
        )

    hong_kong_date = now.astimezone(ZoneInfo("Asia/Hong_Kong")).date()
    hk_holiday = _hk_equity_market_holiday(hong_kong_date)
    hk_equities_closed = bool(hk_holiday) or hong_kong_date.weekday() >= 5
    if hk_holiday:
        validation_notes.append(
            f"Hong Kong equities are closed on {hong_kong_date.isoformat()} for {hk_holiday}; Hong Kong index quotes should be treated as the prior trading session close, not today's live session."
        )
    elif hong_kong_date.weekday() >= 5:
        validation_notes.append(
            f"Hong Kong equities are closed on {hong_kong_date.isoformat()} because it is a weekend; Hong Kong index quotes should be treated as the prior trading session close, not today's live session."
        )

    return MarketStatus(
        us_equities_closed=us_equities_closed,
        china_a_shares_closed=china_a_shares_closed,
        hk_equities_closed=hk_equities_closed,
        validation_notes=validation_notes,
    )


def _us_equity_market_holiday(day: date) -> str | None:
    return _nyse_holidays(day.year).get(day)


def _china_a_share_market_holiday(day: date) -> str | None:
    return _china_a_share_holidays(day.year).get(day)


def _hk_equity_market_holiday(day: date) -> str | None:
    return _hkex_holidays(day.year).get(day)


def _china_a_share_holidays(year: int) -> dict[date, str]:
    if year != 2026:
        return {}
    return _holiday_ranges(
        (
            (date(2026, 1, 1), date(2026, 1, 3), "New Year's Day"),
            (date(2026, 2, 15), date(2026, 2, 23), "Spring Festival"),
            (date(2026, 4, 4), date(2026, 4, 6), "Qingming Festival"),
            (date(2026, 5, 1), date(2026, 5, 5), "Labor Day"),
            (date(2026, 6, 19), date(2026, 6, 21), "Dragon Boat Festival"),
            (date(2026, 9, 25), date(2026, 9, 27), "Mid-Autumn Festival"),
            (date(2026, 10, 1), date(2026, 10, 7), "National Day"),
        )
    )


def _hkex_holidays(year: int) -> dict[date, str]:
    if year != 2026:
        return {}
    return {
        date(2026, 1, 1): "New Year's Day",
        date(2026, 2, 17): "Lunar New Year's Day",
        date(2026, 2, 18): "The second day of Lunar New Year",
        date(2026, 2, 19): "The third day of Lunar New Year",
        date(2026, 4, 3): "Good Friday",
        date(2026, 4, 6): "The day following Ching Ming Festival",
        date(2026, 4, 7): "The day following Easter Monday",
        date(2026, 5, 1): "Labour Day",
        date(2026, 5, 25): "The day following the Birthday of the Buddha",
        date(2026, 6, 19): "Tuen Ng Festival",
        date(2026, 7, 1): "Hong Kong Special Administrative Region Establishment Day",
        date(2026, 10, 1): "National Day",
        date(2026, 10, 19): "The day following Chung Yeung Festival",
        date(2026, 12, 25): "Christmas Day",
    }


def _holiday_ranges(ranges: Iterable[tuple[date, date, str]]) -> dict[date, str]:
    holidays = {}
    for start, end, name in ranges:
        current = start
        while current <= end:
            holidays[current] = name
            current += timedelta(days=1)
    return holidays


def _nyse_holidays(year: int) -> dict[date, str]:
    holidays = {
        _observed_fixed_holiday(year, 1, 1): "New Year's Day",
        _nth_weekday(year, 1, 0, 3): "Martin Luther King Jr. Day",
        _nth_weekday(year, 2, 0, 3): "Washington's Birthday",
        _good_friday(year): "Good Friday",
        _last_weekday(year, 5, 0): "Memorial Day",
        _observed_fixed_holiday(year, 6, 19): "Juneteenth National Independence Day",
        _observed_fixed_holiday(year, 7, 4): "Independence Day",
        _nth_weekday(year, 9, 0, 1): "Labor Day",
        _nth_weekday(year, 11, 3, 4): "Thanksgiving Day",
        _observed_fixed_holiday(year, 12, 25): "Christmas Day",
    }
    return {holiday_date: name for holiday_date, name in holidays.items() if holiday_date.year == year}


def _observed_fixed_holiday(year: int, month: int, day: int) -> date:
    holiday = date(year, month, day)
    if holiday.weekday() == 5:
        return holiday - timedelta(days=1)
    if holiday.weekday() == 6:
        return holiday + timedelta(days=1)
    return holiday


def _nth_weekday(year: int, month: int, weekday: int, nth: int) -> date:
    current = date(year, month, 1)
    days_until_weekday = (weekday - current.weekday()) % 7
    return current + timedelta(days=days_until_weekday + 7 * (nth - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    if month == 12:
        current = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        current = date(year, month + 1, 1) - timedelta(days=1)
    return current - timedelta(days=(current.weekday() - weekday) % 7)


def _good_friday(year: int) -> date:
    return _easter_sunday(year) - timedelta(days=2)


def _easter_sunday(year: int) -> date:
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)
