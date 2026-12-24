"""Composition-level config for booking, bound at runtime."""

from __future__ import annotations

from typing import Any

from biz_kernel.localtime import business_timezone

_manifest: Any = None


def bind(manifest: Any) -> None:
    global _manifest
    _manifest = manifest


def timezone() -> str:
    """The zone meeting times are offered and confirmed in (`limits.day_timezone`)."""
    return business_timezone(_manifest)
