"""Unit tests for lead sizing, pipeline stage rules and size tiers."""

from decimal import Decimal

import pytest

from enersyntra.crm import pipeline, segments, sizing


def test_estimate_takes_the_tightest_limit():
    # ₹11.5 lakh/month at HT tariff ≈ 16.2 lakh kWh/yr → ~1,005 kWp by use; 450 kVA load; 3,800 m² roof → 380 kWp.
    e = sizing.estimate(Decimal("1150000"), Decimal("450"), Decimal("3800"), "HT")
    assert e.limited_by == "roof_area"
    assert e.kwp == Decimal("380.00")
    assert e.by_sanctioned_load == Decimal("450.00")
    assert e.by_consumption is not None and e.by_consumption > Decimal("900")
    assert e.indicative_value_inr == Decimal("380") * sizing.INDICATIVE_COST_INR_PER_KWP


def test_estimate_rounds_to_five_kwp_and_handles_missing_inputs():
    assert sizing.estimate(None, None, None).kwp is None
    only_load = sizing.estimate(None, Decimal("133"), None)
    assert only_load.kwp == Decimal("135.00") and only_load.limited_by == "sanctioned_load"


def test_open_opportunity_can_move_back_and_forward():
    pipeline.check_move("proposal", "survey", None)
    pipeline.check_move("lead", "negotiation", None)


@pytest.mark.parametrize("current,target,reason,message", [
    ("won", "proposal", None, "already won"),
    ("lost", "lead", None, "already lost"),
    ("design", "design", None, "already in Design"),
    ("design", "lost", "  ", "Give a reason"),
    ("design", "archived", None, "Unknown stage"),
])
def test_invalid_moves_are_refused(current, target, reason, message):
    with pytest.raises(pipeline.StageError, match=message):
        pipeline.check_move(current, target, reason)


def test_size_tiers():
    assert segments.size_tier(Decimal("249.99")) == "small"
    assert segments.size_tier(Decimal("250")) == "mid"
    assert segments.size_tier(Decimal("1000")) == "large"
    assert segments.size_tier(None) is None


def test_small_systems_round_to_half_kwp():
    home = sizing.estimate(Decimal("4200"), Decimal("5"), Decimal("60"), "LT")
    assert home.kwp == Decimal("3.50") and home.limited_by == "consumption"
