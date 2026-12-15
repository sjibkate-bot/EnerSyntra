"""Negative and control cases for the posting engine."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from enersynvra.posting import GovernanceError, Outcome, PostingRule, RuleLine, Side, simulate, simulate_rule
from enersynvra.posting.errors import (
    AmbiguousRule,
    EmptyJournal,
    IdempotencyConflict,
    InvalidAccount,
    MissingAmount,
    MissingDimension,
    PeriodClosed,
    ReversalError,
    RuleGap,
    Unbalanced,
)
from enersynvra.posting.models import AccountRef, PostingEvent
from enersynvra.posting.money import MoneyError, to_money
from enersynvra.posting.templates import india_epc as t


@pytest.fixture
def eng():
    return t.engine()


def grn(key="G1", value="1000", day=date(2026, 7, 10), item_class="SOLAR_PANEL", doc_type="PO", dims=None):
    return t.ev(key, "GRN_POSTED", day, "GRN-X", {"value": value},
                {"document_type": doc_type, "item_class": item_class}, dims if dims is not None else t.SITE)


def assert_nothing_posted(eng):
    assert eng.ledger.journals() == []


# ---- money -------------------------------------------------------------------------------

def test_floats_are_refused():
    with pytest.raises(MoneyError):
        to_money(0.1)


def test_rounding_is_half_up_to_paise():
    assert to_money("10.005") == Decimal("10.01")
    assert to_money("-10.005") == Decimal("-10.01")


# ---- idempotency -------------------------------------------------------------------------

def test_retry_returns_original_journal(eng):
    first = eng.post(grn(), by="u")
    again = eng.post(grn(), by="u")
    assert again.outcome is Outcome.DUPLICATE
    assert again.journal.journal_id == first.journal.journal_id
    assert len(eng.ledger.journals()) == 1


def test_key_reused_for_different_event_is_refused(eng):
    eng.post(grn(value="1000"), by="u")
    with pytest.raises(IdempotencyConflict):
        eng.post(grn(value="2000"), by="u")
    assert eng.exceptions.codes() == ["IDEMPOTENCY_CONFLICT"]
    assert len(eng.ledger.journals()) == 1


def test_non_posting_event_is_also_idempotent(eng):
    po = t.ev("P1", "PO_APPROVED", date(2026, 7, 2), "PO-1", {"commitment": "5"}, {"document_type": "PO"})
    assert eng.post(po, by="u").outcome is Outcome.NON_POSTING
    assert eng.post(po, by="u").outcome is Outcome.DUPLICATE


# ---- rule resolution: fail closed ----------------------------------------------------------

def test_rule_gap_goes_to_exception_queue_not_suspense(eng):
    with pytest.raises(RuleGap):
        eng.post(grn(doc_type="STOCK_TRANSFER"), by="u")
    assert eng.exceptions.codes() == ["RULE_GAP"]
    assert_nothing_posted(eng)


def test_general_rule_applies_when_no_specific_one(eng):
    res = eng.post(grn(item_class="CABLE"), by="u")
    assert res.journal.rule_id == "GRN-GENERAL"
    assert res.journal.lines[0].account == "130900"


def _extra_rule(rule_id, priority=0, debit="130900"):
    return PostingRule(rule_id, 1, t.COMPANY, "GRN_POSTED", t.FY_START,
                       (RuleLine(Side.DEBIT, AccountRef(code=debit), "value"),
                        RuleLine(Side.CREDIT, AccountRef(code="210200"), "value")),
                       author="a", selectors={"document_type": "PO", "item_class": "SOLAR_PANEL"}, priority=priority)


def test_equal_rules_are_ambiguous(eng):
    eng.rules.propose(_extra_rule("GRN-DUPLICATE"))
    eng.rules.approve("GRN-DUPLICATE", 1, "b")
    with pytest.raises(AmbiguousRule):
        eng.post(grn(), by="u")
    assert eng.exceptions.codes() == ["RULE_AMBIGUOUS"]
    assert_nothing_posted(eng)


def test_priority_settles_a_tie(eng):
    eng.rules.propose(_extra_rule("GRN-OVERRIDE", priority=10))
    eng.rules.approve("GRN-OVERRIDE", 1, "b")
    assert eng.post(grn(), by="u").journal.rule_id == "GRN-OVERRIDE"


# ---- validation ----------------------------------------------------------------------------

def test_closed_period_refuses_posting(eng):
    eng.periods.close(t.COMPANY, 2026, 7, by="cfo")
    with pytest.raises(PeriodClosed):
        eng.post(grn(), by="u")
    assert eng.exceptions.codes() == ["PERIOD_CLOSED"]


def test_required_dimension_missing(eng):
    with pytest.raises(MissingDimension):
        eng.post(grn(dims={"project": "PRJ-001"}), by="u")  # no warehouse


def test_missing_amount_key(eng):
    bad = t.ev("B1", "VENDOR_BILL_POSTED", date(2026, 7, 12), "BILL", {"goods": "100", "payable": "118"})
    with pytest.raises(MissingAmount):
        eng.post(bad, by="u")


def test_unbalanced_bill_is_refused(eng):
    bad = t.ev("B1", "VENDOR_BILL_POSTED", date(2026, 7, 12), "BILL",
               {"goods": "100", "cgst": "0", "sgst": "0", "igst": "18", "gst_cost_project": "0", "gst_cost_other": "0", "tds": "0", "payable": "117"})
    with pytest.raises(Unbalanced):
        eng.post(bad, by="u")
    assert_nothing_posted(eng)


def test_all_zero_event_is_refused(eng):
    with pytest.raises(EmptyJournal):
        eng.post(grn(value="0"), by="u")


def test_tds_line_posts_when_present(eng):
    bill = t.ev("B1", "VENDOR_BILL_POSTED", date(2026, 7, 12), "BILL",
                {"goods": "100000", "cgst": "9000", "sgst": "9000", "igst": "0", "gst_cost_project": "0", "gst_cost_other": "0", "tds": "2000", "payable": "116000"})
    lines = eng.post(bill, by="u").journal.lines
    assert [(ln.account, ln.side, ln.amount) for ln in lines] == [
        ("210200", Side.DEBIT, Decimal("100000.00")),
        ("140110", Side.DEBIT, Decimal("9000.00")),
        ("140120", Side.DEBIT, Decimal("9000.00")),
        ("240200", Side.CREDIT, Decimal("2000.00")),
        ("210100", Side.CREDIT, Decimal("116000.00")),
    ]


def test_negative_amount_posts_on_the_other_side(eng):
    lines = eng.post(grn(value="-500"), by="u").journal.lines
    assert lines[0].account == "130100" and lines[0].side is Side.CREDIT
    assert lines[1].account == "210200" and lines[1].side is Side.DEBIT


def test_inactive_account_is_refused(eng):
    eng.chart.deactivate("130100")
    with pytest.raises(InvalidAccount):
        eng.post(grn(), by="u")


def test_attribute_account_must_exist(eng):
    pay = t.ev("P1", "SUPPLIER_PAYMENT", date(2026, 7, 20), "PAY", {"amount": "10"}, {"bank_account": "999999"})
    with pytest.raises(InvalidAccount):
        eng.post(pay, by="u")


def test_wrong_company_is_refused(eng):
    other = PostingEvent("X1", "IN02", "GRN_POSTED", date(2026, 7, 10), "GRN", {"value": "1"})
    with pytest.raises(InvalidAccount):
        eng.post(other, by="u")


# ---- reversals ---------------------------------------------------------------------------

def test_reversal_mirrors_original_and_nets_to_zero(eng):
    j = eng.post(grn(value="1000"), by="u").journal
    r = eng.reverse(j.journal_id, date(2026, 7, 15), by="u", reason="wrong quantity")
    assert r.reverses == j.journal_id
    assert [(ln.account, ln.side.flipped(), ln.amount) for ln in r.lines] == [(ln.account, ln.side, ln.amount) for ln in j.lines]
    assert all(v == 0 for v in eng.ledger.trial_balance(t.COMPANY).values())


def test_double_reversal_and_reversing_a_reversal_are_refused(eng):
    j = eng.post(grn(), by="u").journal
    r = eng.reverse(j.journal_id, date(2026, 7, 15), by="u", reason="x")
    with pytest.raises(ReversalError):
        eng.reverse(j.journal_id, date(2026, 7, 16), by="u", reason="again")
    with pytest.raises(ReversalError):
        eng.reverse(r.journal_id, date(2026, 7, 16), by="u", reason="undo")


def test_reversal_needs_reason_open_period_and_valid_date(eng):
    j = eng.post(grn(), by="u").journal
    with pytest.raises(ReversalError):
        eng.reverse(j.journal_id, date(2026, 7, 15), by="u", reason=" ")
    with pytest.raises(ReversalError):
        eng.reverse(j.journal_id, date(2026, 7, 1), by="u", reason="before original")
    eng.periods.close(t.COMPANY, 2026, 8, by="cfo")
    with pytest.raises(PeriodClosed):
        eng.reverse(j.journal_id, date(2026, 8, 3), by="u", reason="closed")


def test_reversal_uses_original_accounts_even_after_rule_change(eng):
    j = eng.post(grn(), by="u").journal
    eng.rules.propose(_v2_panels(effective=date(2026, 7, 1)))  # v2 now sends panels to 130900
    eng.rules.approve("GRN-SOLAR-PANEL", 2, "cfo")
    r = eng.reverse(j.journal_id, date(2026, 7, 15), by="u", reason="x")
    assert r.lines[0].account == "130100"  # mirrors the original, not today's rule


# ---- governance: maker-checker, versions, simulator -------------------------------------

def _v2_panels(effective=date(2026, 9, 1)):
    base = t.rules()[3]  # GRN-SOLAR-PANEL v1 as drafted
    assert base.rule_id == "GRN-SOLAR-PANEL"
    return replace(base, version=2, effective_from=effective,
                   lines=(RuleLine(Side.DEBIT, AccountRef(code="130900"), "value"),
                          RuleLine(Side.CREDIT, AccountRef(code="210200"), "value")))


def test_author_cannot_approve_own_rule(eng):
    eng.rules.propose(_v2_panels())
    with pytest.raises(GovernanceError):
        eng.rules.approve("GRN-SOLAR-PANEL", 2, "finance.controller")


def test_versions_must_be_sequential(eng):
    with pytest.raises(GovernanceError):
        eng.rules.propose(replace(_v2_panels(), version=3))


def test_draft_is_not_used_for_live_posting_but_can_be_simulated(eng):
    eng.rules.propose(_v2_panels())
    event = grn(day=date(2026, 9, 5))
    sim = simulate_rule(eng, "GRN-SOLAR-PANEL", 2, [event])[0]
    assert sim.ok and sim.rule_label == "GRN-SOLAR-PANEL v2" and sim.lines[0].account == "130900"
    assert eng.post(event, by="u").journal.rule_version == 1  # live posting ignores the draft


def test_effective_dating_after_approval(eng):
    eng.rules.propose(_v2_panels(effective=date(2026, 9, 1)))
    eng.rules.approve("GRN-SOLAR-PANEL", 2, "cfo")
    before = eng.post(grn(key="A", day=date(2026, 8, 31)), by="u").journal
    after = eng.post(grn(key="B", day=date(2026, 9, 1)), by="u").journal
    assert (before.rule_version, before.lines[0].account) == (1, "130100")
    assert (after.rule_version, after.lines[0].account) == (2, "130900")


def test_rejected_draft_never_applies(eng):
    eng.rules.propose(_v2_panels(effective=date(2026, 7, 1)))
    eng.rules.reject("GRN-SOLAR-PANEL", 2, "cfo")
    assert eng.post(grn(), by="u").journal.rule_version == 1


def test_simulator_writes_nothing(eng):
    sim = simulate(eng, grn())
    bad = simulate(eng, grn(key="G2", doc_type="NONE"))
    assert sim.ok and sim.total_debit == sim.total_credit == Decimal("1000.00")
    assert bad.error_code == "RULE_GAP"
    assert eng.ledger.journals() == [] and eng.exceptions.items == []
