"""Pure school-holiday date logic (no Home Assistant imports, fully testable)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class Period:
    """A single holiday period."""

    start: date
    end: date
    name: str


def _to_date(value) -> date | None:
    """Coerce an ISO 'YYYY-MM-DD' string (or date) into a date."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str) and value:
        try:
            return datetime.strptime(value[:10], "%Y-%m-%d").date()
        except ValueError:
            return None
    return None


def iso_language(language: str | None, fallback: str = "EN") -> str:
    """Reduce an HA language tag (e.g. ``de-CH``, ``en_GB``) to an ISO 639-1 code."""
    lang = (language or "").replace("_", "-").split("-")[0].strip().upper()
    return lang if len(lang) == 2 and lang.isalpha() else fallback


def pick_name(names: list[dict] | None, language: str) -> str:
    """Text of the ``{language, text}`` entry in ``language``, else the first one."""
    names = names or []
    for n in names:
        if str(n.get("language", "")).upper() == language.upper():
            return n.get("text", "") or ""
    return (names[0].get("text", "") or "") if names else ""


def parse_periods(raw: list[dict], language: str = "EN") -> list[Period]:
    """Turn the openholidaysapi JSON list into sorted Period objects.

    Each raw item has ``startDate``, ``endDate`` and ``name`` (a list of
    ``{language, text}``). We pick the requested language, else the first name.
    """
    out: list[Period] = []
    for item in raw or []:
        start = _to_date(item.get("startDate"))
        end = _to_date(item.get("endDate"))
        if start is None or end is None:
            continue
        out.append(Period(start=start, end=end, name=pick_name(item.get("name"), language)))
    out.sort(key=lambda p: p.start)
    return out


def periods_to_store(periods: list[Period]) -> list[dict[str, str]]:
    """JSON-serialisable form of the periods."""
    return [
        {"start": p.start.isoformat(), "end": p.end.isoformat(), "name": p.name} for p in periods
    ]


def periods_from_store(stored: list[dict[str, str]] | None) -> list[Period]:
    """Inverse of ``periods_to_store``; unreadable items are dropped."""
    out: list[Period] = []
    for item in stored or []:
        start, end = _to_date(item.get("start")), _to_date(item.get("end"))
        if start is not None and end is not None:
            out.append(Period(start=start, end=end, name=item.get("name") or ""))
    return out


def reaches(day: date, periods: list[Period]) -> bool:
    """True if any period ends on or after ``day`` (the data is still of use)."""
    return any(p.end >= day for p in periods)


def period_on(day: date, periods: list[Period]) -> Period | None:
    """The holiday period covering ``day`` (inclusive), or None."""
    for p in periods:
        if p.start <= day <= p.end:
            return p
    return None


def is_holiday(day: date, periods: list[Period]) -> bool:
    """True if ``day`` falls within any holiday period."""
    return period_on(day, periods) is not None


def current_or_next(day: date, periods: list[Period]) -> Period | None:
    """The period covering ``day``, else the soonest period starting after it."""
    covering = period_on(day, periods)
    if covering is not None:
        return covering
    upcoming = [p for p in periods if p.start > day]
    return min(upcoming, key=lambda p: p.start) if upcoming else None


def days_until(day: date, period: Period | None) -> int | None:
    """Whole days from ``day`` until the period starts (0 if already running)."""
    if period is None:
        return None
    if period.start <= day <= period.end:
        return 0
    return (period.start - day).days
