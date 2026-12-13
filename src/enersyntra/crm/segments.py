"""Customer segmentation by industry and system size."""

from __future__ import annotations

from decimal import Decimal

SIZE_TIERS = (
    ("small", "Under 250 kWp", Decimal("0"), Decimal("250")),
    ("mid", "250 kWp to 1 MW", Decimal("250"), Decimal("1000")),
    ("large", "1 MW and above", Decimal("1000"), None),
)


def size_tier(kwp: Decimal | None) -> str | None:
    if kwp is None:
        return None
    for key, _label, low, high in SIZE_TIERS:
        if kwp >= low and (high is None or kwp < high):
            return key
    return None
