"""Golden ledger: the blueprint's section 12 scenario must reproduce its control totals exactly."""

from decimal import Decimal

from enersynvra.posting import Outcome
from enersynvra.posting.templates import india_epc as t


def run_golden():
    eng = t.engine()
    results = [eng.post(e, by="tester") for e in t.golden_scenario()]
    return eng, results


def test_control_totals_match_blueprint():
    eng, _ = run_golden()
    tb = eng.ledger.trial_balance(t.COMPANY)
    for code, expected in t.GOLDEN_CONTROL_TOTALS.items():
        assert tb.get(code, Decimal("0.00")) == Decimal(expected), code


def test_trial_balance_sums_to_zero_and_every_journal_balances():
    eng, _ = run_golden()
    assert eng.trial_balance_total(t.COMPANY) == Decimal("0.00")
    assert all(j.is_balanced for j in eng.ledger.journals())


def test_gross_profit_and_net_gst():
    eng, _ = run_golden()
    tb = eng.ledger.trial_balance(t.COMPANY)
    assert -tb["410100"] - tb["510100"] == Decimal("100000.00")
    assert -tb["220110"] - tb["220120"] - tb["140100"] == Decimal("18000.00")   # CGST + SGST out, IGST in


def test_po_approval_is_commitment_only():
    _, results = run_golden()
    po = results[1]
    assert po.outcome is Outcome.NON_POSTING and po.journal is None
    assert sum(r.outcome is Outcome.POSTED for r in results) == 10


def test_most_specific_rule_wins_for_solar_panels():
    _, results = run_golden()
    grn, issue = results[2], results[5]
    assert grn.journal.rule_id == "GRN-SOLAR-PANEL"
    assert issue.journal.rule_id == "INV-ISSUE-SOLAR-PANEL"


def test_zero_tds_line_is_omitted():
    _, results = run_golden()
    bill = results[3].journal
    assert [ln.account for ln in bill.lines] == ["210200", "140100", "210100"]


def test_project_dimension_carries_through():
    eng, _ = run_golden()
    prj = {"project": "PRJ-001"}
    assert eng.ledger.balance(t.COMPANY, "131000", prj) == Decimal("0.00")
    assert eng.ledger.balance(t.COMPANY, "510100", prj) == Decimal("200000.00")
    assert eng.ledger.balance(t.COMPANY, "410100", prj) == Decimal("-300000.00")


def test_every_journal_traces_to_event_rule_and_user():
    eng, _ = run_golden()
    for j in eng.ledger.journals():
        assert j.event_key and j.source_document and j.rule_id and j.rule_version == 1 and j.posted_by == "tester"
