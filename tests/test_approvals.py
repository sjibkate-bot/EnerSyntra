import datetime as dt
from decimal import Decimal as D

import pytest

from enersynvra.platform import approvals as ap

TODAY = dt.date(2026, 12, 14)
RULES = ap.parse_rules(ap.DEFAULT_RULES)
H = {
    "purchase_head": ap.Holder("meera@x", "Meera"),
    "finance_head": ap.Holder("amit@x", "Amit"),
    "ceo": ap.Holder("suresh@x", "Suresh"),
}


def test_rules_match_and_steps_run_in_fixed_order():
    hit, steps = ap.match(RULES, D("11"), D("1000000"), False)
    assert [r.name for r in hit] == ["Under the floor"] and steps == ["finance_head"]
    hit, steps = ap.match(RULES, D("10.5"), D("20429139"), False)            # large deal under the floor
    assert steps == ["purchase_head", "finance_head", "ceo"]
    assert ap.match(RULES, D("18"), D("90000000"), False)[1] == []           # big but healthy: no approval
    assert ap.match(RULES, D("15"), D("1"), True)[1] == ["ceo"]              # a loss line always reaches the CEO


def test_floor_is_the_highest_margin_threshold():
    assert ap.floor(RULES) == D("12")


def test_rules_are_validated():
    with pytest.raises(ap.ApprovalError, match="condition"):
        ap.parse_rules([{"name": "x", "steps": ["ceo"]}])
    with pytest.raises(ap.ApprovalError, match="who must approve"):
        ap.parse_rules([{"name": "x", "below_margin_pct": "5", "steps": []}])
    with pytest.raises(ap.ApprovalError, match="same name"):
        ap.parse_rules([{"name": "x", "below_cost": True, "steps": ["ceo"]}, {"name": "X", "below_cost": True, "steps": ["ceo"]}])
    r = ap.parse_rules([{"name": "x", "below_cost": True, "steps": ["ceo", "purchase_head"]}])
    assert r[0].steps == ("purchase_head", "ceo")                            # stored in the fixed order


def test_missing_duty_falls_to_the_ceo():
    only_ceo = {"ceo": H["ceo"]}
    assert ap.plan(["purchase_head", "finance_head", "ceo"], only_ceo, "ananya@x", TODAY) == ["ceo"]
    with pytest.raises(ap.ApprovalError, match="no CEO"):
        ap.plan(["finance_head"], {}, "ananya@x", TODAY)


def test_chain_needs_distinct_people_other_than_the_submitter():
    assert ap.plan(["purchase_head", "finance_head", "ceo"], H, "ananya@x", TODAY) == ["purchase_head", "finance_head", "ceo"]
    # The Finance head submits: their own step cannot be covered without a delegate.
    with pytest.raises(ap.ApprovalError, match="different person"):
        ap.plan(["finance_head"], H, "amit@x", TODAY)
    covered = dict(H, finance_head=ap.Holder("amit@x", "Amit", "priya@x", "Priya", TODAY))
    assert ap.plan(["finance_head"], covered, "amit@x", TODAY) == ["finance_head"]
    # One person holding two duties cannot approve both.
    same = dict(H, finance_head=ap.Holder("suresh@x", "Suresh"))
    with pytest.raises(ap.ApprovalError):
        ap.plan(["finance_head", "ceo"], same, "ananya@x", TODAY)


def test_delegates_act_only_until_their_end_date():
    h = {"ceo": ap.Holder("suresh@x", "Suresh", "rahul@x", "Rahul", TODAY)}
    assert ap.acting_as("ceo", h, "rahul@x", TODAY) == "delegate"
    assert ap.acting_as("ceo", h, "rahul@x", TODAY + dt.timedelta(days=1)) is None
    assert ap.acting_as("ceo", h, "suresh@x", TODAY) == "holder"
    assert ap.acting_as("finance_head", h, "suresh@x", TODAY) is None


def test_rules_describe_amounts_in_crore_and_lakh():
    assert RULES[2].describe() == "margin under 12% and price above ₹2 Cr"
    r = ap.parse_rules([{"name": "x", "above_value_inr": "5000000", "steps": ["ceo"]}])
    assert r[0].describe() == "price above ₹50 L"
