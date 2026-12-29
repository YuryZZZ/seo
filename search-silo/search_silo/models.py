from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class SerpItem:
    position: int
    title: str
    url: str
    snippet: str = ""


@dataclass
class SerpResponse:
    engine: str            # whose results these are: google, bing, duckduckgo, brave...
    provider: str          # who fetched them: serper, serpapi, brave
    query: str
    status: str = "ok"     # ok | not_configured | not_supported | error
    items: list[SerpItem] = field(default_factory=list)
    extras: dict[str, Any] = field(default_factory=dict)   # PAA, related searches...
    detail: str = ""
    fetched_at: str = field(default_factory=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MetricRow:
    """One row of owned-site performance data (Search Console, Bing Webmaster)."""
    keys: dict[str, str]
    clicks: float = 0.0
    impressions: float = 0.0
    ctr: float = 0.0
    position: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProviderStatus:
    name: str
    kind: str
    configured: bool
    missing: list[str]
    capabilities: list[str]
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
