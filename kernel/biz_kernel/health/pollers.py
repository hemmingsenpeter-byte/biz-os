"""A recurring pull from an outside system, named in words the owner understands."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Poller:
    """`label` finishes the sentence "<label> has failed ...": "Collecting new email"."""

    label: str
    pull: Callable[[], int]

    def __call__(self) -> int:
        return self.pull()


def label_of(poller: Callable[[], int]) -> str:
    return getattr(poller, "label", None) or getattr(poller, "__qualname__", None) or repr(poller)
