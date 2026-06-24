from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional


@dataclass(frozen=True)
class FeedSource:
    name: str
    category: str
    url: str
    weight: float = 0.0


@dataclass(frozen=True)
class NewsItem:
    title: str
    link: str
    source: str
    category: str
    published_at: Optional[datetime]
    summary: str = ""
    source_weight: float = 0.0


@dataclass(frozen=True)
class CuratedNewsItem:
    title: str
    category: str
    importance: int
    confidence: str
    verification: str
    why_it_matters: str
    market_impact: str
    related_assets: List[str]
    source_names: List[str]
    source_links: List[str]


@dataclass(frozen=True)
class NewsCuration:
    curated_items: List[CuratedNewsItem]
    discarded_titles: List[str]
    notes: List[str]


@dataclass(frozen=True)
class MarketMove:
    symbol: str
    name: str
    price: float
    previous_close: float
    percent_change: float
    currency: str = ""
    timestamp: Optional[datetime] = None
    region: str = ""
    category: str = "macro"
    theme: str = ""
    volume: Optional[float] = None
    average_volume: Optional[float] = None
    activity_ratio: Optional[float] = None

    @property
    def is_large(self) -> bool:
        return abs(self.percent_change) >= 1.5


@dataclass(frozen=True)
class MarketBriefing:
    us_indices: List[MarketMove]
    china_indices: List[MarketMove]
    large_moves: List[MarketMove]
    validation_notes: List[str] = field(default_factory=list)
