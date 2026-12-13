"""Illustrative chart of accounts and posting rules for an Indian C&I solar EPC.

Account codes are examples, not a prescribed chart. GST is shown as single
input/output accounts (IGST-style) for the proof of concept; CGST/SGST/IGST
splitting and place-of-supply logic belong to the tax module (Phase 1).
Tax treatment must be confirmed by a CA before any customer use.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from ..chart import ChartOfAccounts
from ..engine import PostingEngine
from ..models import Account, AccountRef, AccountType, PostingEvent, PostingRule, RuleLine, Side
from ..rules import RuleBook

COMPANY = "IN01"
FY_START = date(2026, 4, 1)
AUTHOR = "finance.controller"
APPROVER = "cfo"

A, L, I, E = AccountType.ASSET, AccountType.LIABILITY, AccountType.INCOME, AccountType.EXPENSE

ACCOUNTS = [
    Account("110100", "Bank - current account", A),
    Account("120100", "Trade receivables", A),
    Account("130100", "Inventory - solar panels", A),
    Account("130900", "Inventory - other materials", A),
    Account("131000", "Project work in progress", A),
    Account("140100", "Input GST", A),
    Account("210100", "Trade payables", L),
    Account("210200", "Goods received not invoiced", L),
    Account("220100", "Output GST", L),
    Account("230100", "Customer advances", L),
    Account("240100", "Accrued expenses", L),
    Account("240200", "TDS payable", L),
    Account("410100", "Project revenue", I),
    Account("510100", "Project cost of sales", E),
]


def chart() -> ChartOfAccounts:
    return ChartOfAccounts(COMPANY, list(ACCOUNTS))


def account_names() -> dict[str, str]:
    return {a.code: a.name for a in ACCOUNTS}


def _fixed(code: str) -> AccountRef:
    return AccountRef(code=code)


BANK = AccountRef(from_attribute="bank_account")
DR, CR = Side.DEBIT, Side.CREDIT


def _rule(rule_id: str, event_type: str, lines: list[RuleLine], **kw: object) -> PostingRule:
    return PostingRule(
        rule_id=rule_id,
        version=1,
        company=COMPANY,
        event_type=event_type,
        effective_from=FY_START,
        lines=tuple(lines),
        author=AUTHOR,
        **kw,  # type: ignore[arg-type]
    )


def rules() -> list[PostingRule]:
    return [
        _rule("AR-ADVANCE", "CUSTOMER_ADVANCE_RECEIVED", [
            RuleLine(DR, BANK, "amount", "Advance received"),
            RuleLine(CR, _fixed("230100"), "amount", "Customer advance"),
        ], description="Customer advance: liability until earned"),
        _rule("PO-APPROVED", "PO_APPROVED", [], non_posting=True,
              description="Purchase order approval is a commitment, not a GL entry"),
        _rule("GRN-GENERAL", "GRN_POSTED", [
            RuleLine(DR, _fixed("130900"), "value", "Stock received"),
            RuleLine(CR, _fixed("210200"), "value", "GRNI"),
        ], selectors={"document_type": "PO"}, required_dimensions=frozenset({"warehouse"}),
            description="Goods receipt against PO, any item class"),
        _rule("GRN-SOLAR-PANEL", "GRN_POSTED", [
            RuleLine(DR, _fixed("130100"), "value", "Panels received"),
            RuleLine(CR, _fixed("210200"), "value", "GRNI"),
        ], selectors={"document_type": "PO", "item_class": "SOLAR_PANEL"},
            required_dimensions=frozenset({"warehouse"}),
            description="Blueprint example: GRN + PO + SOLAR_PANEL -> inventory / GRNI"),
        _rule("AP-BILL", "VENDOR_BILL_POSTED", [
            RuleLine(DR, _fixed("210200"), "goods", "Clear GRNI"),
            RuleLine(DR, _fixed("140100"), "input_gst", "Input GST"),
            RuleLine(CR, _fixed("240200"), "tds", "TDS deducted"),
            RuleLine(CR, _fixed("210100"), "payable", "Vendor payable"),
        ], description="Vendor bill matched to receipt; TDS line drops out when zero"),
        _rule("AP-BILL-SERVICE", "VENDOR_BILL_POSTED", [
            RuleLine(DR, _fixed("131000"), "goods", "Subcontract work to project"),
            RuleLine(DR, _fixed("140100"), "input_gst", "Input GST"),
            RuleLine(CR, _fixed("240200"), "tds", "TDS deducted"),
            RuleLine(CR, _fixed("210100"), "payable", "Vendor payable"),
        ], selectors={"bill_type": "SERVICE"}, required_dimensions=frozenset({"project"}),
            description="Subcontractor or service bill charged straight to the project"),
        _rule("AP-PAYMENT", "SUPPLIER_PAYMENT", [
            RuleLine(DR, _fixed("210100"), "amount", "Settle payable"),
            RuleLine(CR, BANK, "amount", "Paid"),
        ]),
        _rule("INV-ISSUE-GENERAL", "MATERIAL_ISSUED", [
            RuleLine(DR, _fixed("131000"), "cost", "Material to project"),
            RuleLine(CR, _fixed("130900"), "cost", "Stock issued"),
        ], required_dimensions=frozenset({"project", "warehouse"})),
        _rule("INV-ISSUE-SOLAR-PANEL", "MATERIAL_ISSUED", [
            RuleLine(DR, _fixed("131000"), "cost", "Panels to project"),
            RuleLine(CR, _fixed("130100"), "cost", "Panels issued"),
        ], selectors={"item_class": "SOLAR_PANEL"}, required_dimensions=frozenset({"project", "warehouse"})),
        _rule("PRJ-ACCRUAL", "PROJECT_COST_ACCRUED", [
            RuleLine(DR, _fixed("131000"), "amount", "Labour / subcontract"),
            RuleLine(CR, _fixed("240100"), "amount", "Accrued"),
        ], required_dimensions=frozenset({"project"})),
        _rule("PRJ-RECOGNISE", "PROJECT_COST_RECOGNISED", [
            RuleLine(DR, _fixed("510100"), "amount", "Cost of sales"),
            RuleLine(CR, _fixed("131000"), "amount", "Release WIP"),
        ], required_dimensions=frozenset({"project"})),
        _rule("AR-INVOICE", "CUSTOMER_INVOICE_POSTED", [
            RuleLine(DR, _fixed("120100"), "receivable", "Invoice"),
            RuleLine(CR, _fixed("410100"), "revenue", "Revenue"),
            RuleLine(CR, _fixed("220100"), "output_gst", "Output GST"),
        ], required_dimensions=frozenset({"project"})),
        _rule("AR-ADVANCE-APPLY", "CUSTOMER_ADVANCE_APPLIED", [
            RuleLine(DR, _fixed("230100"), "amount", "Apply advance"),
            RuleLine(CR, _fixed("120100"), "amount", "Settle invoice"),
        ]),
        _rule("AR-RECEIPT", "CUSTOMER_RECEIPT", [
            RuleLine(DR, BANK, "amount", "Received"),
            RuleLine(CR, _fixed("120100"), "amount", "Settle invoice"),
        ]),
    ]


def rule_book() -> RuleBook:
    book = RuleBook()
    for r in rules():
        book.propose(r)
        book.approve(r.rule_id, r.version, APPROVER)
    return book


def fixed_clock() -> datetime:
    return datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)


def engine() -> PostingEngine:
    return PostingEngine(chart(), rule_book(), clock=fixed_clock)


PROJECT = {"project": "PRJ-001"}
SITE = {"project": "PRJ-001", "warehouse": "WH-01"}
BANK_ATTR = {"bank_account": "110100"}


def ev(key: str, event_type: str, day: date, doc: str, amounts: dict[str, str],
       attributes: dict[str, str] | None = None, dimensions: dict[str, str] | None = None) -> PostingEvent:
    return PostingEvent.of(key, COMPANY, event_type, day, doc, amounts, attributes, dimensions)


def golden_scenario() -> list[PostingEvent]:
    """The blueprint's section 12 scenario: one project from advance to final receipt (INR, ex GST unless stated)."""
    return [
        ev("E01", "CUSTOMER_ADVANCE_RECEIVED", date(2026, 7, 1), "RCPT-0001", {"amount": "100000"}, BANK_ATTR, PROJECT),
        ev("E02", "PO_APPROVED", date(2026, 7, 2), "PO-0001", {"commitment": "200000"}, {"document_type": "PO"}, PROJECT),
        ev("E03", "GRN_POSTED", date(2026, 7, 10), "GRN-0001", {"value": "200000"},
           {"document_type": "PO", "item_class": "SOLAR_PANEL"}, SITE),
        ev("E04", "VENDOR_BILL_POSTED", date(2026, 7, 12), "BILL-0001",
           {"goods": "200000", "input_gst": "36000", "tds": "0", "payable": "236000"}),
        ev("E05", "SUPPLIER_PAYMENT", date(2026, 7, 20), "PAY-0001", {"amount": "236000"}, BANK_ATTR),
        ev("E06", "MATERIAL_ISSUED", date(2026, 7, 22), "ISS-0001", {"cost": "150000"}, {"item_class": "SOLAR_PANEL"}, SITE),
        ev("E07", "PROJECT_COST_ACCRUED", date(2026, 7, 31), "SUBCON-0001", {"amount": "50000"}, {}, PROJECT),
        ev("E08", "PROJECT_COST_RECOGNISED", date(2026, 8, 5), "REC-0001", {"amount": "200000"}, {}, PROJECT),
        ev("E09", "CUSTOMER_INVOICE_POSTED", date(2026, 8, 5), "INV-0001",
           {"receivable": "354000", "revenue": "300000", "output_gst": "54000"}, {}, PROJECT),
        ev("E10", "CUSTOMER_ADVANCE_APPLIED", date(2026, 8, 5), "ADJ-0001", {"amount": "100000"}, {}, PROJECT),
        ev("E11", "CUSTOMER_RECEIPT", date(2026, 8, 20), "RCPT-0002", {"amount": "254000"}, BANK_ATTR, PROJECT),
    ]


# Expected balances after the scenario, debit positive (blueprint "control totals").
GOLDEN_CONTROL_TOTALS = {
    "110100": "118000.00",   # bank: +1,00,000 - 2,36,000 + 2,54,000
    "120100": "0.00",        # AR settled
    "130100": "50000.00",    # inventory remaining
    "131000": "0.00",        # WIP released
    "140100": "36000.00",    # input GST
    "210100": "0.00",        # AP settled
    "210200": "0.00",        # GRNI cleared
    "220100": "-54000.00",   # output GST (credit)
    "230100": "0.00",        # advance applied
    "240100": "-50000.00",   # accrued expense still outstanding
    "410100": "-300000.00",  # revenue (credit)
    "510100": "200000.00",   # cost of sales
}
