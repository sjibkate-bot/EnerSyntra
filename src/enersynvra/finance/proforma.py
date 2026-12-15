"""Proforma invoices: what the customer is asked to pay before the tax invoice, without GST.

A proforma is not a tax invoice: it carries no GST and posts nothing to the books. It is raised for a
milestone (its amount comes from the plan) or for other work, and ends in one of two ways:
* converted: the tax invoice for it has been raised (with GST), which then posts to the books;
* cancelled: with a reason.
A milestone can have one open proforma at a time, and none once it has been invoiced.
"""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import setup
from .documents import FinanceError, money, next_number

PREFIX = "PI"

SQL = """
SELECT f.*, m.name AS milestone_name, p.name AS project_name, pa.name AS customer, d.number AS invoice_number
FROM proforma_invoices f
JOIN projects p ON p.code = f.project_code
JOIN parties pa ON pa.id = p.party_id
LEFT JOIN project_milestones m ON m.id = f.milestone_id
LEFT JOIN finance_documents d ON d.id = f.invoice_id
"""


def as_json(r: Any) -> dict[str, Any]:
    today = dt.date.today()
    if r.status == "issued":
        label = "Expired" if r.valid_until < today else f"Valid until {r.valid_until:%d %b %Y}"
    elif r.status == "converted":
        label = f"Invoiced {r.invoice_number}"
    else:
        label = "Cancelled"
    return {"id": str(r.id), "number": r.number, "project": r.project_code, "project_name": r.project_name,
            "customer": r.customer, "milestone_id": str(r.milestone_id) if r.milestone_id else None,
            "milestone_name": r.milestone_name, "description": r.description, "amount": str(money(r.amount)),
            "date": r.doc_date.isoformat(), "valid_until": r.valid_until.isoformat(), "note": r.note,
            "bill_to": r.bill_to, "ship_to": r.ship_to, "status": r.status, "status_label": label,
            "expired": r.status == "issued" and r.valid_until < today,
            "invoice_id": str(r.invoice_id) if r.invoice_id else None, "invoice_number": r.invoice_number,
            "cancel_reason": r.cancel_reason, "created_by": r.created_by,
            "amount_in_words": setup.rupees_in_words(Decimal(r.amount))}


def get(s: Session, pid: Any) -> dict[str, Any]:
    try:
        r = s.execute(text(SQL + " WHERE f.id = :i"), {"i": str(pid)}).first()
    except Exception:
        r = None
    if not r:
        raise FinanceError("Proforma invoice not found.", 404)
    return as_json(r)


def list_for(s: Session, project: str | None = None) -> list[dict[str, Any]]:
    where, args = ("WHERE f.project_code = :p", {"p": project}) if project else ("", {})
    return [as_json(r) for r in s.execute(text(SQL + f" {where} ORDER BY f.doc_date DESC, f.number DESC"), args)]


def issue(s: Session, *, project: str, milestone_id: str | None, description: str, amount: Decimal | None,
          on: dt.date, valid_days: int, note: str, by: str) -> str:
    if on > dt.date.today():
        raise FinanceError("The proforma date cannot be in the future.")
    if not 1 <= valid_days <= 180:
        raise FinanceError("A proforma is valid for 1 to 180 days.")
    parties = setup.invoice_parties(s, project)
    if milestone_id:
        s.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"finance-doc:milestone:{milestone_id}"})
        m = s.execute(text("SELECT id, project_code, name, amount FROM project_milestones WHERE id = :i"), {"i": milestone_id}).first()
        if not m or m.project_code != project:
            raise FinanceError("Choose a milestone of this project.")
        done = s.execute(text("SELECT number FROM finance_documents WHERE milestone_id = :i"), {"i": m.id}).scalar_one_or_none()
        if done:
            raise FinanceError(f"{m.name} has already been invoiced on {done}.", 409)
        open_pi = s.execute(text("SELECT number FROM proforma_invoices WHERE milestone_id = :i AND status = 'issued'"),
                            {"i": m.id}).scalar_one_or_none()
        if open_pi:
            raise FinanceError(f"{open_pi} is already open for {m.name}. Cancel it first to issue a new one.", 409)
        amount, description = money(m.amount), description.strip() or m.name
    if amount is None or money(amount) <= 0:
        raise FinanceError("Enter the amount, or choose a milestone.")
    if len(description.strip()) < 3:
        raise FinanceError("Say what this proforma is for.")
    pid: Any = s.execute(text("SELECT gen_random_uuid()")).scalar_one()
    number = next_number(s, PREFIX)
    s.execute(text(
        "INSERT INTO proforma_invoices (id, tenant_id, number, project_code, milestone_id, description, amount, doc_date, "
        "valid_until, note, bill_to, ship_to, created_by) VALUES (:id, current_setting('app.tenant_id')::uuid, :n, :p, :m, :d, :a, "
        ":on, :until, :note, CAST(:bt AS jsonb), CAST(:st AS jsonb), :by)"),
        {"id": pid, "n": number, "p": project, "m": milestone_id, "d": description.strip(), "a": money(amount), "on": on,
         "until": on + dt.timedelta(days=valid_days), "note": note.strip(), "bt": json.dumps(parties["bill_to"]),
         "st": json.dumps(parties["ship_to"]), "by": by})
    return str(pid)


def cancel(s: Session, pid: Any, reason: str, by: str) -> dict[str, Any]:
    p = get(s, pid)
    if p["status"] != "issued":
        raise FinanceError(f"{p['number']} is already {p['status']}.", 409)
    if len(reason.strip()) < 3:
        raise FinanceError("Say why the proforma is cancelled.")
    s.execute(text("UPDATE proforma_invoices SET status = 'cancelled', cancel_reason = :r, decided_by = :by, decided_at = now() "
                   "WHERE id = :i"), {"i": pid, "r": reason.strip(), "by": by})
    return get(s, pid)


def for_invoice(s: Session, pid: Any, project: str) -> dict[str, Any]:
    """The open proforma an invoice is being raised for; it must be for the same project."""
    p = get(s, pid)
    if p["status"] != "issued":
        raise FinanceError(f"{p['number']} is {p['status']}; raise the invoice without it.", 409)
    if p["project"] != project:
        raise FinanceError(f"{p['number']} is for another project.")
    return p


def mark_converted(s: Session, invoice_id: str, by: str, pid: Any = None, milestone_id: Any = None) -> None:
    """Close the proforma the invoice was raised for: the one named, or the open one for the same milestone."""
    if pid:
        where, args = "id = :k", {"k": str(pid)}
    elif milestone_id:
        where, args = "milestone_id = :k", {"k": str(milestone_id)}
    else:
        return
    s.execute(text(f"UPDATE proforma_invoices SET status = 'converted', invoice_id = :inv, decided_by = :by, decided_at = now() "
                   f"WHERE {where} AND status = 'issued'"), {**args, "inv": invoice_id, "by": by})
