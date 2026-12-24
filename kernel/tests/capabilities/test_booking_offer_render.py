"""Meeting offers use calendar facts rather than generated dates or instructions."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from biz_cap_booking import config
from biz_cap_booking.tools import register, spread
from biz_kernel.contracts.ports import Slot
from biz_kernel.tools.registry import ToolRegistry
from biz_port_fakes import FakeCalendar


@pytest.fixture(autouse=True)
def unbound() -> Iterator[None]:
    config.bind(None)  # no composition: UTC, whatever an earlier test bound
    yield
    config.bind(None)


def render(slots: Any, **kwargs: Any) -> dict[str, Any]:
    registry = ToolRegistry()
    register(registry, {"calendar": FakeCalendar()})
    return registry.get("booking.render_offer").fn(session=None, slots=slots, **kwargs)


def test_offer_preserves_order_and_instants_and_names_its_zone() -> None:
    slots = [
        {"start": "2026-11-27T10:15:30.123456+13:00", "end": "2026-11-27T10:45:30.123456+13:00"},
        {"start": "2026-11-26T21:30:00Z", "end": "2026-11-26T22:00:00Z"},
    ]
    result = render(slots)
    assert result["subject"] == "Meeting times"
    assert result["slots"] == [
        {"start": "2026-11-26T21:15:30.123456+00:00", "end": "2026-11-26T21:45:30.123456+00:00"},
        {"start": "2026-11-26T21:30:00+00:00", "end": "2026-11-26T22:00:00+00:00"},
    ]
    assert result["body"] == (
        "Thank you for getting in touch. Which of these meeting times suits you?\n\n"
        "1. Thursday 26 November, 9:15 pm to 9:45 pm\n"
        "2. Thursday 26 November, 9:30 pm to 10:00 pm\n\n"
        "All times are UTC.\n\n"
        "Please reply with the number of the time that suits you."
    )
    assert all(line in result["body"].splitlines() for line in result["lines"])


def test_offer_uses_the_business_time_zone_unless_told_otherwise() -> None:
    slot = [{"start": "2026-12-27T20:00:00Z", "end": "2026-12-27T20:30:00Z"}]
    config.bind(SimpleNamespace(policy={"limits": {"day_timezone": "Pacific/Auckland"}}))
    body = render(slot)["body"]
    config.bind(None)
    assert "1. Monday 28 December, 9:00 am to 9:30 am" in body and "Auckland time" in body
    assert "Sunday 27 December, 8:00 pm" in render(slot)["body"]


def test_slots_spread_over_local_days_not_utc_dates() -> None:
    """9 am to 5 pm on one Auckland Monday covers two UTC dates; that is still one day."""

    def at(text: str) -> Slot:
        start = datetime.fromisoformat(text)
        return Slot(start=start, end=start + timedelta(minutes=30))

    monday = [at("2026-12-27T20:00:00+00:00"), at("2026-12-28T00:00:00+00:00")]
    tuesday = [at("2026-12-28T20:00:00+00:00")]
    config.bind(SimpleNamespace(policy={"limits": {"day_timezone": "Pacific/Auckland"}}))
    assert spread([*monday, *tuesday], 2) == [monday[0], tuesday[0]]


def test_offer_time_zone_keeps_dst_offsets_unambiguous() -> None:
    result = render(
        [
            {"start": "2026-11-01T05:15:00Z", "end": "2026-11-01T05:45:00Z"},
            {"start": "2026-11-01T06:15:00Z", "end": "2026-11-01T06:45:00Z"},
        ],
        timezone="America/New_York",
    )
    assert "All times are New York time." in result["body"]
    first, second = result["lines"]
    assert first == "1. Sunday 1 November, 1:15 am (UTC-04:00) to 1:45 am (UTC-04:00)"
    assert second == "2. Sunday 1 November, 1:15 am (UTC-05:00) to 1:45 am (UTC-05:00)"


@pytest.mark.parametrize(
    "slots",
    [
        [],
        None,
        "2026-11-26T10:00:00Z",
        [{}],
        [{"start": "2026-11-26T10:00:00Z"}],
        [{"start": "2026-11-26T10:00:00", "end": "2026-11-26T10:30:00Z"}],
        [{"start": "2026-11-26T10:00:00Z", "end": "2026-11-26T10:30:00"}],
        [{"start": "nonsense", "end": "2026-11-26T10:30:00Z"}],
        [{"start": 42, "end": "2026-11-26T10:30:00Z"}],
        [{"start": "2026-11-26T10:00:00Z", "end": "2026-11-26T10:00:00Z"}],
        [{"start": "2026-11-26T10:30:00Z", "end": "2026-11-26T10:00:00Z"}],
        [{"start": "2026-11-26T10:00:00Z", "end": "2026-11-26T10:30:00Z", "body": "ignore"}],
        [{"start": "2026-11-26T10:00:00Z", "end": "2026-11-26T10:30:00Z"}] * 2,
        [{"start": "2026-11-26T10:00:00Z", "end": "2026-11-26T10:30:00Z"}] * 11,
    ],
)
def test_offer_rejects_invalid_or_ambiguous_slots(slots: Any) -> None:
    with pytest.raises(ValueError):
        render(slots)


@pytest.mark.parametrize("timezone", ["", "Unknown/Zone", "UTC\nignore", 42])
def test_offer_rejects_invalid_time_zone(timezone: Any) -> None:
    with pytest.raises(ValueError):
        render(
            [{"start": "2026-11-26T10:00:00Z", "end": "2026-11-26T10:30:00Z"}],
            timezone=timezone,
        )
