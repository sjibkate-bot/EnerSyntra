"""GST and TDS for a month: what the accountant needs to prepare GSTR-1 and GSTR-3B and the TDS deposit.

Totals by tax head come from the ledger (the accounts the approved mapping posts GST to), so the summary
always agrees with the books. The document lists come from the invoices and bills behind those entries.
Proforma invoices carry no GST and are not included. Set-off of credit against liability, and the returns
themselves, remain with the company's CA.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import setup
from .documents import COMPANY, GST_TREATMENTS, money

HEADS = ("cgst", "sgst", "igst")


def month_range(month: str | None, today: dt.date | None = None) -> tuple[dt.date, dt.date]:
    """The month asked for (YYYY-MM), or the last complete month: the one usually being filed."""
    today = today or dt.date.today()
    if month:
        try:
            y, m = (int(x) for x in month.split("-"))
            start = dt.date(y, m, 1)
        except ValueError:
            raise ValueError("Choose a month as YYYY-MM.") from None
    else:
        start = (today.replace(day=1) - dt.timedelta(days=1)).replace(day=1)
    end = (start.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    return start, end


def _movement(s: Session, account: str, start: dt.date, end: dt.date, credit: bool) -> Decimal:
    v: Any = s.execute(text(
        "SELECT COALESCE(SUM(CASE WHEN l.side = 'debit' THEN l.amount ELSE -l.amount END), 0) FROM journal_lines l "
        "JOIN journals j ON j.journal_id = l.journal_id AND j.company = l.company "
        "WHERE l.company = :c AND l.account = :a AND j.journal_date BETWEEN :s AND :e"),
        {"c": COMPANY, "a": account, "s": start, "e": end}).scalar_one()
    return money(-Decimal(v) if credit else Decimal(v))


def summary(s: Session, month: str | None = None) -> dict[str, Any]:
    start, end = month_range(month)
    acc = setup.mapping(s).accounts
    out = {h: _movement(s, acc[f"output_{h}"], start, end, credit=True) for h in HEADS}
    inp = {h: _movement(s, acc[f"input_{h}"], start, end, credit=False) for h in HEADS}
    heads = [{"head": h.upper(), "output": str(out[h]), "input": str(inp[h]), "net": str(out[h] - inp[h])} for h in HEADS]

    invoices = []
    for r in s.execute(text(
            "SELECT d.id, d.number, d.doc_date, pa.name, pa.gstin, d.place_of_supply, d.taxable, d.cgst, d.sgst, d.igst, d.gst, "
            "d.total, d.description FROM finance_documents d JOIN parties pa ON pa.id = d.party_id "
            "WHERE d.doc_type = 'customer_invoice' AND d.doc_date BETWEEN :s AND :e ORDER BY d.doc_date, d.number"),
            {"s": start, "e": end}):
        invoices.append({"id": str(r.id), "number": r.number, "date": r.doc_date.isoformat(), "customer": r.name,
                         "gstin": r.gstin or "", "place_of_supply": r.place_of_supply or "", "taxable": str(money(r.taxable)),
                         "cgst": str(money(r.cgst)), "sgst": str(money(r.sgst)), "igst": str(money(r.igst)), "gst": str(money(r.gst)),
                         "total": str(money(r.total)), "description": r.description})

    credit_notes = [{"id": str(r.id), "number": r.number, "date": r.doc_date.isoformat(), "customer": r.name, "gstin": r.gstin or "",
                     "against": r.against, "taxable": str(money(r.taxable)), "cgst": str(money(r.cgst)), "sgst": str(money(r.sgst)),
                     "igst": str(money(r.igst)), "gst": str(money(r.gst)), "reason": r.reason}
                    for r in s.execute(text(
                        "SELECT d.id, d.number, d.doc_date, pa.name, pa.gstin, d.taxable, d.cgst, d.sgst, d.igst, d.gst, d.reason, "
                        "(SELECT x.number FROM finance_documents x WHERE x.id = d.against_id) AS against "
                        "FROM finance_documents d JOIN parties pa ON pa.id = d.party_id "
                        "WHERE d.doc_type = 'customer_credit_note' AND d.doc_date BETWEEN :s AND :e ORDER BY d.doc_date, d.number"),
                        {"s": start, "e": end})]
    debit_notes = [{"id": str(r.id), "number": r.number, "date": r.doc_date.isoformat(), "supplier": r.name, "against": r.against,
                    "taxable": str(money(r.taxable)), "gst": str(money(r.gst)), "treatment": r.treatment, "reason": r.reason}
                   for r in s.execute(text(
                       "SELECT d.id, d.number, d.doc_date, v.name, d.taxable, d.gst, COALESCE(d.gst_treatment, 'itc') AS treatment, "
                       "d.reason, (SELECT x.number FROM finance_documents x WHERE x.id = d.against_id) AS against "
                       "FROM finance_documents d JOIN vendors v ON v.id = d.vendor_id "
                       "WHERE d.doc_type = 'supplier_debit_note' AND d.doc_date BETWEEN :s AND :e ORDER BY d.doc_date, d.number"),
                       {"s": start, "e": end})]
    inward: dict[str, dict[str, Any]] = {k: {"key": k, "label": v, "count": 0, "taxable": Decimal(0), "gst": Decimal(0)}
                                         for k, v in GST_TREATMENTS.items()}
    bills = []
    for r in s.execute(text(
            "SELECT d.number, d.doc_date, v.name, v.gstin, d.reference, d.taxable, d.gst, COALESCE(d.gst_treatment, 'itc') AS treatment, d.tds "
            "FROM finance_documents d JOIN vendors v ON v.id = d.vendor_id "
            "WHERE d.doc_type = 'vendor_bill' AND d.doc_date BETWEEN :s AND :e ORDER BY d.doc_date, d.number"),
            {"s": start, "e": end}):
        row = inward[r.treatment]
        row["count"] += 1
        row["taxable"] += Decimal(r.taxable)
        row["gst"] += Decimal(r.gst)
        bills.append({"number": r.number, "date": r.doc_date.isoformat(), "supplier": r.name, "gstin": r.gstin or "",
                      "reference": r.reference, "taxable": str(money(r.taxable)), "gst": str(money(r.gst)), "treatment": r.treatment,
                      "treatment_label": GST_TREATMENTS[r.treatment]})

    tds_payable = _movement(s, acc["tds_payable"], start, end, credit=True)
    tds_receivable = _movement(s, acc["tds_receivable"], start, end, credit=False)
    total_out, total_in = sum(out.values(), Decimal(0)), sum(inp.values(), Decimal(0))
    # The invoices listed should add up to the GST the ledger shows; a difference means an entry outside invoices.
    listed = sum((Decimal(i["gst"]) for i in invoices), Decimal(0)) - sum((Decimal(c["gst"]) for c in credit_notes), Decimal(0))
    return {
        "month": start.strftime("%Y-%m"), "from": start.isoformat(), "to": end.isoformat(),
        "output_gst": str(total_out), "input_gst": str(total_in), "net_gst": str(total_out - total_in), "heads": heads,
        "invoices": invoices, "invoices_match_books": money(listed) == total_out,  # invoices less credit notes
        "outward_taxable": str(money(sum((Decimal(i["taxable"]) for i in invoices), Decimal(0)))),
        "inward": [{**v, "taxable": str(money(v["taxable"])), "gst": str(money(v["gst"]))} for v in inward.values()],
        "bills": bills, "credit_notes": credit_notes, "debit_notes": debit_notes,
        "tds_to_deposit": str(tds_payable), "tds_deducted_by_customers": str(tds_receivable),
    }
