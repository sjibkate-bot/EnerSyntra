from decimal import Decimal as D

import pytest

from enersynvra.commercial import pricing as p


def line(cost: str, price: str, qty: str = "1", cat: str = "module", name: str = "Module") -> p.Line:
    return p.Line("X", name, cat, "nos", D(qty), D(cost), D(price))


def test_price_for_margin_is_on_selling_price():
    assert p.price_for_margin(D("82"), D("18")) == D("100")
    assert p.price_for_margin(D("13900"), D("18")) == D("16951")      # 13,900 / 0.82, rounded to the rupee
    with pytest.raises(p.PricingError):
        p.price_for_margin(D("100"), D("100"))


def test_totals_margin_gst_and_floor():
    t = p.totals([line("80", "100", qty="10"), line("50", "50", cat="service", name="Install")], D("18"), D("12"))
    assert (t.cost, t.price, t.margin) == (D("850.00"), D("1050.00"), D("200.00"))
    assert t.margin_pct == D("19.0") and not t.below_floor
    assert t.gst == D("189.00") and t.total == D("1239.00")
    low = p.totals([line("95", "100")], D("18"), D("12"))
    assert low.margin_pct == D("5.0") and low.below_floor


def test_floor_is_compared_on_the_rounded_percentage_shown():
    t = p.totals([line("88", "100")], D("18"), D("12"))
    assert t.margin_pct == D("12.0") and not t.below_floor       # exactly at the floor passes


def test_loss_lines_are_flagged():
    t = p.totals([line("100", "90", name="Inverter"), line("10", "50")], D("18"), D("12"))
    assert t.loss_lines == ["Inverter"]


def test_gst_rate_must_be_from_the_list():
    with pytest.raises(p.PricingError):
        p.totals([line("1", "2")], D("13"), D("12"))


def test_payment_terms_must_add_up_to_100():
    ok = p.check_terms([{"label": "Advance", "percent": "10"}, {"label": "Supply", "percent": "90"}])
    assert [t["percent"] for t in ok] == ["10", "90"]
    with pytest.raises(p.PricingError, match="add up to 95%"):
        p.check_terms([{"label": "Advance", "percent": "10"}, {"label": "Supply", "percent": "85"}])
    with pytest.raises(p.PricingError):
        p.check_terms([{"label": "", "percent": "100"}])


def test_lines_are_validated():
    with pytest.raises(p.PricingError):
        p.check_lines([])
    with pytest.raises(p.PricingError, match="quantity"):
        p.check_lines([line("1", "2", qty="0")])


def test_proposal_groups_hide_cost_and_merge_cables_with_bos():
    g = p.proposal_groups([line("1", "100"), line("1", "30", cat="cable", name="Cable"), line("1", "20", cat="bos", name="ACDB")])
    assert g == [{"label": "Solar modules", "amount": "100.00"}, {"label": "Cables and balance of system", "amount": "50.00"}]


def test_savings_and_payback():
    s = p.savings(D("500000"), D("8.5"), D("8500000"))
    assert s == {"first_year": "4250000", "payback_years": "2.0"}


def test_floats_are_refused():
    with pytest.raises(p.PricingError):
        p.d(1.5)


def test_included_freight_counts_as_cost_but_is_not_a_loss_line_or_a_proposal_group():
    freight = p.Line("FREIGHT", "Delivery and freight to site", "freight", "lot", D("1"), D("50000"), D("0"), "freight")
    t = p.totals([line("80", "100", qty="1000"), freight], D("18"), D("12"))
    assert t.cost == D("130000.00") and t.margin_pct == D("-30.0")
    assert t.loss_lines == []
    assert [g["label"] for g in p.proposal_groups([line("80", "100"), freight])] == ["Solar modules"]
    charged = p.Line("FREIGHT", "Delivery and freight to site", "freight", "lot", D("1"), D("50000"), D("55000"), "freight")
    assert p.proposal_groups([charged])[0]["label"] == "Delivery and freight to site"
