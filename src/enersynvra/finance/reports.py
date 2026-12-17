"""Read-side finance: who owes us, whom we owe, cash, and profit, all from posted documents and the ledger."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from .documents import COMPANY, money

BUCKETS = (("not_due", "Not due yet"), ("d1_30", "1–30 days late"), ("d31_60", "31–60 days late"),
           ("d61_90", "61–90 days late"), ("d90", "Over 90 days late"))


def _bucket(days_late: int) -> str:
    if days_late <= 0:
        return "not_due"
    if days_late <= 30:
        return "d1_30"
    if days_late <= 60:
        return "d31_60"
    if days_late <= 90:
        return "d61_90"
    return "d90"


def _s(v: Decimal | int | float | None) -> str:
    return str(money(v or 0))


DOC_SQL = """
SELECT d.id, d.doc_type, d.number, d.doc_date, d.due_date, d.project_code, d.bill_kind, d.description, d.reference,
       d.taxable, d.gst, d.tds, d.total, d.journal_id, d.created_by, d.cgst, d.sgst, d.igst, d.tax_lines,
       d.place_of_supply, d.bill_to, d.ship_to, d.milestone_id, d.tds_nature, d.gst_treatment, d.reason,
       d.against_id, (SELECT x.number FROM finance_documents x WHERE x.id = d.against_id) AS against_number,
       (SELECT m.name FROM project_milestones m WHERE m.id = d.milestone_id) AS milestone_name,
       COALESCE(pa.name, v.name) AS counterparty, COALESCE(d.party_id, d.vendor_id) AS counterparty_id,
       COALESCE((SELECT SUM(a.amount) FROM finance_allocations a WHERE a.target_id = d.id), 0) AS settled,
       COALESCE((SELECT SUM(a.amount) FROM finance_allocations a WHERE a.payment_id = d.id), 0) AS applied,
       p.name AS project_name
FROM finance_documents d
LEFT JOIN parties pa ON pa.id = d.party_id
LEFT JOIN vendors v ON v.id = d.vendor_id
LEFT JOIN projects p ON p.code = d.project_code
"""


def doc_json(r: Any, today: date) -> dict[str, Any]:
    open_amt = money(r.total - r.settled) if r.doc_type in ("customer_invoice", "vendor_bill") else money(r.total - r.applied)
    days_late = (today - r.due_date).days if r.due_date else 0
    if r.doc_type in ("customer_invoice", "vendor_bill"):
        if open_amt <= 0:
            status, label = "paid", "Paid"
        elif days_late > 0:
            status, label = "overdue", f"{days_late} {'day' if days_late == 1 else 'days'} late"
        else:
            status = "part_paid" if r.settled > 0 else "open"
            label = ("Part paid · " if r.settled > 0 else "") + ("due today" if days_late == 0 else f"due in {-days_late} days")
    else:
        status, label = ("unapplied", "Not yet applied") if r.doc_type == "customer_advance" and open_amt > 0 else ("done", "Recorded")
        if r.against_number:
            label = f"Applied to {r.against_number}"
    return {
        "id": str(r.id), "type": r.doc_type, "number": r.number, "date": r.doc_date.isoformat(),
        "due_date": r.due_date.isoformat() if r.due_date else None, "project": r.project_code, "project_name": r.project_name,
        "bill_kind": r.bill_kind, "description": r.description, "reference": r.reference,
        "taxable": _s(r.taxable), "gst": _s(r.gst), "tds": _s(r.tds), "total": _s(r.total),
        "settled": _s(r.settled), "outstanding": _s(open_amt), "days_late": max(days_late, 0) if open_amt > 0 else 0,
        "status": status, "status_label": label, "journal_id": r.journal_id, "created_by": r.created_by,
        "counterparty": r.counterparty, "counterparty_id": str(r.counterparty_id),
        "cgst": _s(r.cgst), "sgst": _s(r.sgst), "igst": _s(r.igst), "tax_lines": r.tax_lines or [],
        "place_of_supply": r.place_of_supply, "bill_to": r.bill_to, "ship_to": r.ship_to,
        "milestone_id": str(r.milestone_id) if r.milestone_id else None, "milestone_name": r.milestone_name,
        "tds_nature": r.tds_nature, "gst_treatment": r.gst_treatment, "reason": r.reason,
        "against_id": str(r.against_id) if r.against_id else None, "against_number": r.against_number,
    }


def documents(s: Session, types: tuple[str, ...], today: date | None = None) -> list[dict[str, Any]]:
    today = today or date.today()
    rows = s.execute(text(DOC_SQL + " WHERE d.doc_type = ANY(:t) ORDER BY d.doc_date DESC, d.number DESC"), {"t": list(types)})
    return [doc_json(r, today) for r in rows]


def document(s: Session, doc_id: Any, today: date | None = None) -> dict[str, Any] | None:
    r = s.execute(text(DOC_SQL + " WHERE d.id = :i"), {"i": doc_id}).first()
    if not r:
        return None
    out = doc_json(r, today or date.today())
    if out["type"] == "customer_invoice":
        from .documents import credit_note_deadline, gst_year
        by, why = credit_note_deadline(s, date.fromisoformat(out["date"]))
        out["credit_note_by"], out["credit_note_why"], out["gst_year"] = by.isoformat(), why, gst_year(date.fromisoformat(out["date"]))
    out["allocations"] = [
        {"number": a[0], "type": a[1], "date": a[2].isoformat(), "amount": _s(a[3]), "journal_id": a[4] or a[5]}
        for a in s.execute(text(
            "SELECT p.number, p.doc_type, COALESCE(j.journal_date, p.doc_date), a.amount, a.journal_id, p.journal_id "
            "FROM finance_allocations a JOIN finance_documents p ON p.id = a.payment_id "
            "LEFT JOIN journals j ON j.journal_id = a.journal_id AND j.company = :c "
            "WHERE a.target_id = :i ORDER BY 3"), {"i": doc_id, "c": COMPANY})
    ]
    return out


def ledger_balance(s: Session, account: str, credit_positive: bool = False) -> Decimal:
    v: Any = s.execute(text("SELECT COALESCE(SUM(CASE WHEN side = 'debit' THEN amount ELSE -amount END), 0) FROM journal_lines "
                       "WHERE company = :c AND account = :a"), {"c": COMPANY, "a": account}).scalar_one()
    return money(-v if credit_positive else v)


def _ageing(docs: list[dict[str, Any]]) -> dict[str, Any]:
    open_docs = [d for d in docs if Decimal(d["outstanding"]) > 0]
    buckets = {k: Decimal(0) for k, _ in BUCKETS}
    counts = {k: 0 for k, _ in BUCKETS}
    for d in open_docs:
        k = _bucket(d["days_late"] if d["status"] == "overdue" else 0)
        buckets[k] += Decimal(d["outstanding"])
        counts[k] += 1
    total = sum(buckets.values(), Decimal(0))
    overdue = total - buckets["not_due"]
    return {
        "total": _s(total), "overdue": _s(overdue), "open_count": len(open_docs),
        "overdue_count": sum(1 for d in open_docs if d["status"] == "overdue"),
        "buckets": [{"key": k, "label": label, "amount": _s(buckets[k]), "count": counts[k]} for k, label in BUCKETS],
    }


def _by_counterparty(docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for d in docs:
        o = Decimal(d["outstanding"])
        if o <= 0:
            continue
        e = out.setdefault(d["counterparty_id"], {"name": d["counterparty"], "outstanding": Decimal(0), "overdue": Decimal(0),
                                                    "oldest_days_late": 0, "documents": 0})
        e["outstanding"] += o
        e["documents"] += 1
        if d["status"] == "overdue":
            e["overdue"] += o
            e["oldest_days_late"] = max(e["oldest_days_late"], d["days_late"])
    rows = sorted(out.values(), key=lambda x: x["outstanding"], reverse=True)
    return [{**r, "outstanding": _s(r["outstanding"]), "overdue": _s(r["overdue"])} for r in rows]


def receivables(s: Session, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    invoices = documents(s, ("customer_invoice",), today)
    advances = [d for d in documents(s, ("customer_advance",), today)]
    unapplied = sum((Decimal(a["outstanding"]) for a in advances), Decimal(0))
    return {**_ageing(invoices), "by_customer": _by_counterparty(invoices),
            "advances_unapplied": _s(unapplied), "ledger_receivables": _s(ledger_balance(s, "120100")),
            "ledger_advances": _s(ledger_balance(s, "230100", credit_positive=True))}


def payables(s: Session, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    bills = documents(s, ("vendor_bill",), today)
    soon = sum((Decimal(b["outstanding"]) for b in bills if b["status"] in ("open", "part_paid") and b["due_date"]
                and (date.fromisoformat(b["due_date"]) - today).days <= 7), Decimal(0))
    return {**_ageing(bills), "by_vendor": _by_counterparty(bills), "due_next_7_days": _s(soon),
            "goods_not_billed": _s(ledger_balance(s, "210200", credit_positive=True)),
            "tds_payable": _s(ledger_balance(s, "240200", credit_positive=True)),
            "ledger_payables": _s(ledger_balance(s, "210100", credit_positive=True))}


MOVEMENT_LABELS = {"CUSTOMER_RECEIPT": "Customer payment", "CUSTOMER_ADVANCE_RECEIVED": "Customer advance",
                   "SUPPLIER_PAYMENT": "Supplier payment"}


def bank_accounts(s: Session) -> list[str]:
    """Every bank account: the accounts in the Bank and cash group, plus the one the mapping posts receipts to."""
    from .documents import bank
    codes = {r[0] for r in s.execute(text("SELECT code FROM accounts WHERE company = :c AND account_group = 'Bank and cash'"),
                                     {"c": COMPANY})}
    codes.add(bank(s)["bank_account"])
    return sorted(codes)


def bank_balance(s: Session) -> Decimal:
    v: Any = s.execute(text("SELECT COALESCE(SUM(CASE WHEN side = 'debit' THEN amount ELSE -amount END), 0) FROM journal_lines "
                            "WHERE company = :c AND account = ANY(:a)"), {"c": COMPANY, "a": bank_accounts(s)}).scalar_one()
    return money(v)


def cash(s: Session, months: int = 6, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    banks = bank_accounts(s)
    start = date(today.year, today.month, 1)
    for _ in range(months - 1):
        start = date(start.year - 1, 12, 1) if start.month == 1 else date(start.year, start.month - 1, 1)
    rows = s.execute(text(
        "SELECT date_trunc('month', j.journal_date)::date AS m, "
        "SUM(CASE WHEN l.side = 'debit' THEN l.amount ELSE 0 END), SUM(CASE WHEN l.side = 'credit' THEN l.amount ELSE 0 END) "
        "FROM journal_lines l JOIN journals j ON j.journal_id = l.journal_id AND j.company = l.company "
        "WHERE l.company = :c AND l.account = ANY(:a) AND j.journal_date >= :s GROUP BY 1 ORDER BY 1"),
        {"c": COMPANY, "s": start, "a": banks}).all()
    by_month = {r[0]: (money(r[1]), money(r[2])) for r in rows}
    series, m = [], start
    while m <= today:
        i, o = by_month.get(m, (Decimal(0), Decimal(0)))
        series.append({"month": m.isoformat(), "in": _s(i), "out": _s(o), "net": _s(i - o)})
        m = date(m.year + 1, 1, 1) if m.month == 12 else date(m.year, m.month + 1, 1)
    recent = s.execute(text(
        "SELECT j.journal_date, j.event_type, j.source_document, l.side, l.amount, d.description, COALESCE(pa.name, v.name) "
        "FROM journal_lines l JOIN journals j ON j.journal_id = l.journal_id AND j.company = l.company "
        "LEFT JOIN finance_documents d ON d.journal_id = j.journal_id "
        "LEFT JOIN parties pa ON pa.id = d.party_id LEFT JOIN vendors v ON v.id = d.vendor_id "
        "WHERE l.company = :c AND l.account = ANY(:a) ORDER BY j.journal_date DESC, j.journal_id DESC LIMIT 12"),
        {"c": COMPANY, "a": banks}).all()
    this_month = series[-1] if series else {"in": "0.00", "out": "0.00"}
    return {
        "bank_balance": _s(bank_balance(s)), "months": series,
        "this_month_in": this_month["in"], "this_month_out": this_month["out"],
        "recent": [{"date": r[0].isoformat(), "what": MOVEMENT_LABELS.get(r[1], r[1].replace("_", " ").capitalize()),
                    "document": r[2], "counterparty": r[6], "description": r[5],
                    "direction": "in" if r[3] == "debit" else "out", "amount": _s(r[4])} for r in recent],
    }


def cash_movements(s: Session, start: date, end: date) -> list[dict[str, Any]]:
    """Every receipt into and payment out of the company's bank accounts between two dates, newest first."""
    rows = s.execute(text(
        "SELECT j.journal_date, j.event_type, j.source_document, l.side, l.amount, d.description, COALESCE(pa.name, v.name), "
        "d.id, d.project_code, l.account, a.name "
        "FROM journal_lines l JOIN journals j ON j.journal_id = l.journal_id AND j.company = l.company "
        "JOIN accounts a ON a.code = l.account AND a.company = l.company "
        "LEFT JOIN finance_documents d ON d.journal_id = j.journal_id "
        "LEFT JOIN parties pa ON pa.id = d.party_id LEFT JOIN vendors v ON v.id = d.vendor_id "
        "WHERE l.company = :c AND l.account = ANY(:a) AND j.journal_date BETWEEN :s AND :e "
        "ORDER BY j.journal_date DESC, j.journal_id DESC"),
        {"c": COMPANY, "a": bank_accounts(s), "s": start, "e": end}).all()
    return [{"date": r[0].isoformat(), "what": MOVEMENT_LABELS.get(r[1], r[1].replace("_", " ").capitalize()),
             "document": r[2], "document_id": str(r[7]) if r[7] else None, "project": r[8], "counterparty": r[6],
             "description": r[5], "bank": r[10], "direction": "in" if r[3] == "debit" else "out", "amount": _s(r[4])}
            for r in rows]


def profit_and_loss(s: Session, start: date, end: date) -> dict[str, Any]:
    """Revenue and cost of sales booked in the period, by project, from the ledger."""
    rows = s.execute(text(
        "SELECT COALESCE(l.dimensions ->> 'project', '') AS project, a.type, l.account, a.name, "
        "SUM(CASE WHEN l.side = 'debit' THEN l.amount ELSE -l.amount END) "
        "FROM journal_lines l JOIN journals j ON j.journal_id = l.journal_id AND j.company = l.company "
        "JOIN accounts a ON a.code = l.account AND a.company = l.company "
        "WHERE l.company = :c AND a.type IN ('income', 'expense') AND j.journal_date BETWEEN :s AND :e "
        "GROUP BY 1, 2, 3, 4"), {"c": COMPANY, "s": start, "e": end}).all()
    names: dict[str, tuple[str, str]] = {r[0]: (r[1], r[2]) for r in s.execute(text(
        "SELECT p.code, pa.name, p.name FROM projects p JOIN parties pa ON pa.id = p.party_id"))}
    projects: dict[str, dict[str, Decimal]] = {}
    lines: dict[tuple[str, str, str], Decimal] = {}
    for project, typ, acct, aname, bal in rows:
        p = projects.setdefault(project, {"revenue": Decimal(0), "cost": Decimal(0)})
        if typ == "income":
            p["revenue"] += -bal
        else:
            p["cost"] += bal
        lines[(typ, acct, aname)] = lines.get((typ, acct, aname), Decimal(0)) + (-bal if typ == "income" else bal)
    revenue = sum((p["revenue"] for p in projects.values()), Decimal(0))
    cost = sum((p["cost"] for p in projects.values()), Decimal(0))

    def pct(a: Decimal, b: Decimal) -> str | None:
        return str((a / b * 100).quantize(Decimal("0.1"))) if b else None

    return {
        "from": start.isoformat(), "to": end.isoformat(),
        "revenue": _s(revenue), "cost_of_sales": _s(cost), "gross_profit": _s(revenue - cost),
        "gross_margin_pct": pct(revenue - cost, revenue),
        "accounts": [{"type": k[0], "account": k[1], "name": k[2], "amount": _s(v)} for k, v in sorted(lines.items())],
        "projects": sorted([{"project": k or None, "name": names.get(k, ("Not linked to a project", ""))[0],
                             "project_name": names.get(k, ("", ""))[1],
                             "revenue": _s(v["revenue"]), "cost_of_sales": _s(v["cost"]),
                             "gross_profit": _s(v["revenue"] - v["cost"]), "gross_margin_pct": pct(v["revenue"] - v["cost"], v["revenue"])}
                            for k, v in projects.items()], key=lambda x: Decimal(x["revenue"]), reverse=True),
        "wip": _s(ledger_balance(s, "131000")),
    }
