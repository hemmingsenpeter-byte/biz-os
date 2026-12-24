"""Times in the business's own zone, written the way people say them.

Instants are stored and passed between parts in UTC. Anything a customer or the owner reads
goes through here, so nobody is asked to convert a time.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def business_timezone(manifest: Any) -> str:
    """The composition's local zone, shared with the money limits (`limits.day_timezone`)."""
    limits = (getattr(manifest, "policy", None) or {}).get("limits") or {}
    return str(limits.get("day_timezone") or "UTC")


def zone(name: Any) -> ZoneInfo:
    if not isinstance(name, str) or not name:
        raise ValueError("timezone must name an IANA time zone")
    try:
        return ZoneInfo(name)
    except (ValueError, OSError, ZoneInfoNotFoundError) as exc:
        raise ValueError("timezone must name an IANA time zone") from exc


def zone_name(name: str) -> str:
    """`Pacific/Auckland` reads as "Auckland time"."""
    city = name.rsplit("/", 1)[-1].replace("_", " ")
    return "UTC" if city.upper() in ("UTC", "GMT", "UCT", "ZULU") else f"{city} time"


def _local(at: datetime, name: str) -> datetime:
    if at.utcoffset() is None:
        raise ValueError("a time needs an explicit UTC offset")
    return at.astimezone(zone(name))


def _day(local: datetime) -> str:
    return f"{local:%A} {local.day} {local:%B}"


def _clock(local: datetime) -> str:
    text = f"{local.hour % 12 or 12}:{local:%M} {'am' if local.hour < 12 else 'pm'}"
    # When clocks go back an hour happens twice, and only the offset tells the two apart.
    if local.replace(fold=0).utcoffset() != local.replace(fold=1).utcoffset():
        sign = f"{local:%z}"
        text += f" (UTC{sign[:3]}:{sign[3:5]})"
    return text


def long_time(at: datetime, name: str) -> str:
    """One moment, complete on its own: day, date, year, time and zone."""
    local = _local(at, name)
    return f"{_day(local)} {local.year}, {_clock(local)} ({zone_name(name)})"


def span(start: datetime, end: datetime, name: str) -> str:
    """A start and an end, for a list that states its zone once."""
    first, last = _local(start, name), _local(end, name)
    until = _clock(last)
    if last.date() != first.date():
        until = f"{_day(last)}, {until}"
    return f"{_day(first)}, {_clock(first)} to {until}"
