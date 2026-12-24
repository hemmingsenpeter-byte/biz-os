"""One person, one number: an opt-out typed the local way stops an international-format text."""

from pathlib import Path

from biz_cap_intake import config, service
from biz_kernel.loader import load_composition

ROOT = Path(__file__).parents[1]


def test_local_and_international_numbers_match() -> None:
    config.bind(load_composition(ROOT / "apps/hive", ROOT))
    try:
        typed = {service.normalize_address(n) for n in ("021 555 0199", "+64 21 555 0199")}
    finally:
        config.bind(None)
    assert typed == {"+64215550199"}
