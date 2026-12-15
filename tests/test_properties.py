"""Property-based ledger invariants: whatever sequence of valid events and reversals
arrives, every journal balances, the trial balance sums to zero, and reversing
everything returns every account to zero."""

from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from enersynvra.posting import Outcome
from enersynvra.posting.money import to_money
from enersynvra.posting.templates import india_epc as t

amounts = st.decimals(min_value=Decimal("0.01"), max_value=Decimal("999999999.99"), places=2)
days = st.integers(min_value=0, max_value=300).map(lambda n: t.FY_START + timedelta(days=n))


@st.composite
def event_specs(draw):
    kind = draw(st.sampled_from(["advance", "grn", "bill", "pay", "issue", "accrue", "invoice", "receipt"]))
    a, b = draw(amounts), draw(amounts)
    item = draw(st.sampled_from(["SOLAR_PANEL", "CABLE", "INVERTER"]))
    tds = draw(st.sampled_from([Decimal("0"), (a / 100).quantize(Decimal("0.01"))]))
    if kind == "advance":
        return "CUSTOMER_ADVANCE_RECEIVED", {"amount": a}, t.BANK_ATTR, t.PROJECT
    if kind == "grn":
        return "GRN_POSTED", {"value": a}, {"document_type": "PO", "item_class": item}, t.SITE
    if kind == "bill":
        return "VENDOR_BILL_POSTED", {"goods": a, "cgst": 0, "sgst": 0, "igst": b, "gst_cost_project": 0, "gst_cost_other": 0, "tds": tds, "payable": a + b - tds}, {}, {}
    if kind == "pay":
        return "SUPPLIER_PAYMENT", {"amount": a}, t.BANK_ATTR, {}
    if kind == "issue":
        return "MATERIAL_ISSUED", {"cost": a}, {"item_class": item}, t.SITE
    if kind == "accrue":
        return "PROJECT_COST_ACCRUED", {"amount": a}, {}, t.PROJECT
    if kind == "invoice":
        return "CUSTOMER_INVOICE_POSTED", {"receivable": a + b, "revenue": a, "cgst": 0, "sgst": 0, "igst": b}, {}, t.PROJECT
    return "CUSTOMER_RECEIPT", {"amount": a, "tds": 0, "settled": a}, t.BANK_ATTR, t.PROJECT


@settings(max_examples=150, deadline=None)
@given(st.lists(st.tuples(event_specs(), days, st.booleans(), st.booleans()), min_size=1, max_size=30))
def test_ledger_invariants(specs):
    eng = t.engine()
    posted = []
    for i, ((etype, amts, attrs, dims), day, retry, reverse) in enumerate(specs):
        event = t.ev(f"K{i}", etype, day, f"DOC-{i}", {k: str(v) for k, v in amts.items()}, attrs, dims)
        res = eng.post(event, by="prop")
        assert res.outcome is Outcome.POSTED
        posted.append(res.journal)
        if retry:  # retries never double-post
            assert eng.post(event, by="prop").outcome is Outcome.DUPLICATE
        if reverse:
            eng.reverse(res.journal.journal_id, day, by="prop", reason="test")

    assert all(j.is_balanced for j in eng.ledger.journals())
    assert eng.trial_balance_total(t.COMPANY) == Decimal("0.00")
    assert len(eng.ledger.journals()) == len(posted) + sum(1 for s in specs if s[3])

    for j in posted:
        if not eng.ledger.reversed_by(j.journal_id):
            eng.reverse(j.journal_id, j.journal_date, by="prop", reason="unwind")
    assert all(v == 0 for v in eng.ledger.trial_balance(t.COMPANY).values())


@given(st.decimals(allow_nan=False, allow_infinity=False, places=4, min_value=-10**12, max_value=10**12))
def test_money_rounding_is_stable(value):
    once = to_money(value)
    assert to_money(once) == once
    assert abs(once - value) <= Decimal("0.005")
