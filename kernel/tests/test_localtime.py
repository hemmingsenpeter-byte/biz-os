"""Times are written the way a person at the business would say them."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from biz_kernel import localtime


def at(text: str) -> datetime:
    return datetime.fromisoformat(text)


def test_a_time_is_the_business_s_local_day_and_hour() -> None:
    # 20:00 on Sunday in UTC is 9 am on Monday in Auckland.
    start = at("2026-12-27T20:00:00Z")
    assert localtime.long_time(start, "Pacific/Auckland") == (
        "Monday 28 December 2026, 9:00 am (Auckland time)"
    )
    assert localtime.long_time(start, "UTC") == "Sunday 27 December 2026, 8:00 pm (UTC)"


def test_a_span_names_the_day_once() -> None:
    span = localtime.span
    assert span(at("2026-12-27T20:00:00Z"), at("2026-12-27T20:30:00Z"), "Pacific/Auckland") == (
        "Monday 28 December, 9:00 am to 9:30 am"
    )
    assert span(at("2026-12-27T23:45:00Z"), at("2026-12-28T00:15:00Z"), "UTC") == (
        "Sunday 27 December, 11:45 pm to Monday 28 December, 12:15 am"
    )


def test_an_hour_that_happens_twice_carries_its_offset() -> None:
    zone = "America/New_York"
    first = localtime.span(at("2026-11-01T05:15:00Z"), at("2026-11-01T05:45:00Z"), zone)
    second = localtime.span(at("2026-11-01T06:15:00Z"), at("2026-11-01T06:45:00Z"), zone)
    assert first == "Sunday 1 November, 1:15 am (UTC-04:00) to 1:45 am (UTC-04:00)"
    assert second == "Sunday 1 November, 1:15 am (UTC-05:00) to 1:45 am (UTC-05:00)"


@pytest.mark.parametrize(
    ("zone", "name"),
    [
        ("Pacific/Auckland", "Auckland time"),
        ("America/Argentina/Buenos_Aires", "Buenos Aires time"),
        ("UTC", "UTC"),
        ("Etc/UTC", "UTC"),
    ],
)
def test_zone_names_are_plain_words(zone: str, name: str) -> None:
    assert localtime.zone_name(zone) == name


def test_the_business_time_zone_comes_from_its_policy() -> None:
    manifest = SimpleNamespace(policy={"limits": {"day_timezone": "Pacific/Auckland"}})
    assert localtime.business_timezone(manifest) == "Pacific/Auckland"
    for unset in (None, SimpleNamespace(policy=None), SimpleNamespace(policy={"limits": {}})):
        assert localtime.business_timezone(unset) == "UTC"


@pytest.mark.parametrize("zone", ["", "Unknown/Zone", "UTC\nignore", None, "../etc/passwd"])
def test_an_unknown_zone_is_refused(zone: str) -> None:
    with pytest.raises(ValueError):
        localtime.zone(zone)


def test_naive_times_are_refused() -> None:
    with pytest.raises(ValueError):
        localtime.long_time(datetime(2026, 12, 28, 9, 0), "UTC")
    assert localtime.long_time(datetime(2026, 12, 28, 12, 0, tzinfo=UTC), "UTC").endswith(
        "12:00 pm (UTC)"
    )
