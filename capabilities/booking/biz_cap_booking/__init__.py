"""booking: offer free slots and book meetings through the calendar port."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from biz_cap_booking import config
from biz_cap_booking.models import Meeting
from biz_cap_booking.tools import register

__all__ = ["Meeting", "pollers", "register"]


def pollers(rt: Any) -> list[Callable[[], int]]:
    """Hook: binds composition config (the local time zone). Nothing to poll."""
    config.bind(rt.manifest)
    return []
