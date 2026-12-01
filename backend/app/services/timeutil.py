from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from app.core.config import settings


def dubai_tz() -> ZoneInfo:
    return ZoneInfo(settings.dubai_tz)


def to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=dubai_tz())
    return dt.astimezone(UTC)


def dubai_local(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(dubai_tz())


def dubai_month(dt: datetime) -> str:
    return dubai_local(dt).strftime("%Y-%m")


def dubai_date(dt: datetime) -> date:
    return dubai_local(dt).date()


def month_bounds(month: str) -> tuple[datetime, datetime]:
    year, mon = (int(p) for p in month.split("-"))
    start = datetime(year, mon, 1, tzinfo=dubai_tz())
    if mon == 12:
        nxt = datetime(year + 1, 1, 1, tzinfo=dubai_tz())
    else:
        nxt = datetime(year, mon + 1, 1, tzinfo=dubai_tz())
    return to_utc(start), to_utc(nxt)


def deadline_dt(month: str, day: int | None = None) -> datetime:
    """Invoice deadline: `day` calendar day of the month following the earnings month (Dubai)."""
    year, mon = (int(p) for p in month.split("-"))
    day_n = day if day is not None else settings.invoice_cutoff_day
    if mon == 12:
        d = datetime(year + 1, 1, day_n, 23, 59, 59, tzinfo=dubai_tz())
    else:
        d = datetime(year, mon + 1, day_n, 23, 59, 59, tzinfo=dubai_tz())
    return to_utc(d)
