"""Finance endpoints: the posting engine running on the PostgreSQL ledger."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..platform.auth import Principal
from ..posting.chart import ChartOfAccounts
from ..posting.engine import PostingEngine
from ..posting.errors import PostingError
from ..posting.models import Account, AccountType, Journal, PostingEvent
from ..posting.pg_ledger import PostgresLedger
from ..posting.simulator import simulate
from ..posting.templates import india_epc
from .deps import require_access, tenant_db

router = APIRouter(prefix="/api/finance", tags=["finance"])
COMPANY = india_epc.COMPANY


def chart_from_db(s: Session, company: str) -> ChartOfAccounts:
    rows = s.execute(text("SELECT code, name, type, active FROM accounts WHERE company = :c ORDER BY code"), {"c": company})
    return ChartOfAccounts(company, [Account(r[0], r[1], AccountType(r[2]), r[3]) for r in rows])


def engine_for(s: Session, user: Principal, company: str = COMPANY) -> PostingEngine:
    # Rules come from the illustrative India EPC template until rule storage lands in Phase 1.
    return PostingEngine(chart_from_db(s, company), india_epc.rule_book(), ledger=PostgresLedger(s, user.tenant_id, company))


def journal_json(j: Journal, names: dict[str, str]) -> dict[str, Any]:
    return {
        "journal_id": j.journal_id,
        "date": j.journal_date.isoformat(),
        "event_type": j.event_type,
        "event_key": j.event_key,
        "source_document": j.source_document,
        "rule": f"{j.rule_id} v{j.rule_version}",
        "posted_by": j.posted_by,
        "reverses": j.reverses,
        "total": str(j.total_debit),
        "lines": [
            {"line": ln.line_no, "account": ln.account, "account_name": names.get(ln.account, ""), "side": ln.side.value,
             "amount": str(ln.amount), "dimensions": dict(ln.dimensions), "memo": ln.memo}
            for ln in j.lines
        ],
    }


class EventIn(BaseModel):
    event_key: str = Field(min_length=1, max_length=120)
    event_type: str
    event_date: date
    source_document: str = ""
    amounts: dict[str, Decimal]
    attributes: dict[str, str] = {}
    dimensions: dict[str, str] = {}

    def to_event(self) -> PostingEvent:
        return PostingEvent.of(self.event_key, COMPANY, self.event_type, self.event_date, self.source_document,
                               self.amounts, self.attributes, self.dimensions)


@router.get("/journals")
def journals(limit: int = 50, user: Principal = Depends(require_access("finance", "view")), s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    eng = engine_for(s, user)
    names = {a.code: a.name for a in eng.chart}
    assert isinstance(eng.ledger, PostgresLedger)
    return [journal_json(j, names) for j in reversed(eng.ledger.journals(limit=min(max(limit, 1), 500)))]


@router.get("/trial-balance")
def trial_balance(user: Principal = Depends(require_access("finance", "view")), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    eng = engine_for(s, user)
    tb = eng.ledger.trial_balance(COMPANY)
    rows = [{"account": a.code, "name": a.name, "type": a.type.value, "balance": str(tb.get(a.code, Decimal("0.00")))}
            for a in eng.chart if a.code in tb]
    return {"company": COMPANY, "rows": rows, "total": str(sum(tb.values(), Decimal("0.00")))}


@router.post("/simulate")
def simulate_event(body: EventIn, user: Principal = Depends(require_access("finance", "view")), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    eng = engine_for(s, user)
    names = {a.code: a.name for a in eng.chart}
    sim = simulate(eng, body.to_event())
    return {
        "ok": sim.ok, "rule": sim.rule_label, "error_code": sim.error_code, "error": sim.error,
        "non_posting": sim.non_posting,
        "lines": [{"account": ln.account, "account_name": names.get(ln.account, ""), "side": ln.side.value,
                   "amount": str(ln.amount)} for ln in sim.lines],
        "total_debit": str(sim.total_debit), "total_credit": str(sim.total_credit),
    }


@router.post("/events")
def post_event(body: EventIn, user: Principal = Depends(require_access("finance", "edit")),
               s: Session = Depends(tenant_db)) -> dict[str, Any]:
    eng = engine_for(s, user)
    try:
        result = eng.post(body.to_event(), by=user.email)
        s.flush()
    except PostingError as err:
        raise HTTPException(422, {"code": err.code, "message": err.message}) from None
    except IntegrityError:
        raise HTTPException(409, {"code": "CONCURRENT_POST", "message": "This event is being posted by another request. Retry to get its result."}) from None
    names = {a.code: a.name for a in eng.chart}
    return {"outcome": result.outcome.value, "journal": journal_json(result.journal, names) if result.journal else None}


# ---- documents: invoices, receipts, advances, bills, supplier payments ---------------------------

import datetime as dt  # noqa: E402
from datetime import timedelta  # noqa: E402

from ..finance import documents as docs  # noqa: E402
from ..finance import reports  # noqa: E402
from ..platform import tenant_config  # noqa: E402

VIEW = require_access("finance", "view")
EDIT = require_access("finance", "edit")


def _poster(s: Session, user: Principal) -> docs.Poster:
    return docs.Poster(engine_for(s, user), user.email)


def _run(fn: Any) -> Any:
    try:
        return fn()
    except docs.FinanceError as err:
        raise HTTPException(err.status, err.message) from None
    except IntegrityError:
        raise HTTPException(409, "Someone else saved a document at the same moment. Try again.") from None


def _doc(s: Session, doc_id: str) -> dict[str, Any]:
    d = reports.document(s, doc_id)
    if d is None:
        raise HTTPException(404, "Document not found.")
    return d


GST_RATES = (Decimal("0"), Decimal("5"), Decimal("12"), Decimal("18"), Decimal("28"))


class GstMixin(BaseModel):
    gst_rate: Decimal = Decimal("18")

    def rate(self) -> Decimal:
        if self.gst_rate not in GST_RATES:
            raise HTTPException(422, "Choose a GST rate from the list.")
        return self.gst_rate


@router.get("/setup")
def setup(_: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    """Lists for the finance forms: projects with their customers, suppliers, GST rates."""
    projects = [{"code": r[0], "name": r[1], "customer": r[2], "contract_value": str(r[3])} for r in s.execute(text(
        "SELECT p.code, p.name, pa.name, p.contract_value FROM projects p JOIN parties pa ON pa.id = p.party_id ORDER BY p.code"))]
    vendors = [{"id": str(r[0]), "name": r[1], "category": r[2], "payment_days": r[3]} for r in s.execute(text(
        "SELECT id, name, category, payment_days FROM vendors ORDER BY name"))]
    return {"projects": projects, "vendors": vendors, "gst_rates": [str(r) for r in GST_RATES],
            "goods_not_billed": str(docs.grni_balance(s))}


@router.get("/overview")
def overview(_: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    rec, pay, c = reports.receivables(s), reports.payables(s), reports.cash(s)
    today = date.today()
    late_invoices = [d for d in reports.documents(s, ("customer_invoice",)) if d["status"] == "overdue"][:5]
    bills_due = sorted([d for d in reports.documents(s, ("vendor_bill",)) if Decimal(d["outstanding"]) > 0],
                       key=lambda d: d["due_date"] or today.isoformat())[:5]
    return {"cash": c, "receivables": {k: rec[k] for k in ("total", "overdue", "open_count", "overdue_count", "advances_unapplied", "buckets")},
            "payables": {k: pay[k] for k in ("total", "overdue", "open_count", "overdue_count", "due_next_7_days", "goods_not_billed", "buckets")},
            "late_invoices": late_invoices, "bills_due": bills_due}


@router.get("/receivables")
def receivables(_: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return {"summary": reports.receivables(s), "invoices": reports.documents(s, ("customer_invoice",)),
            "advances": reports.documents(s, ("customer_advance",)), "receipts": reports.documents(s, ("customer_receipt",))}


@router.get("/payables")
def payables(_: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return {"summary": reports.payables(s), "bills": reports.documents(s, ("vendor_bill",)),
            "payments": reports.documents(s, ("supplier_payment",))}


@router.get("/documents/{doc_id}")
def get_document(doc_id: str, _: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    try:
        return _doc(s, doc_id)
    except Exception as err:  # malformed id
        if isinstance(err, HTTPException):
            raise
        raise HTTPException(404, "Document not found.") from None


class InvoiceIn(GstMixin):
    project: str = Field(min_length=1, max_length=20)
    description: str = Field(min_length=3, max_length=200)
    taxable: Decimal = Field(gt=0, le=Decimal("1000000000"))
    date: dt.date
    due_date: dt.date | None = None


@router.post("/invoices", status_code=201)
def raise_invoice(body: InvoiceIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    doc_id = _run(lambda: docs.raise_invoice(s, _poster(s, user), project=body.project, description=body.description.strip(),
                                             taxable=body.taxable, gst_rate=body.rate(), on=body.date,
                                             due=body.due_date or body.date + timedelta(days=30)))
    return _doc(s, doc_id)


class PaymentIn(BaseModel):
    amount: Decimal = Field(gt=0, le=Decimal("1000000000"))
    date: dt.date
    reference: str = Field(default="", max_length=80)


@router.post("/invoices/{invoice_id}/payments", status_code=201)
def receive_payment(invoice_id: str, body: PaymentIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    _run(lambda: docs.receive_payment(s, _poster(s, user), invoice_id=invoice_id, amount=body.amount, on=body.date,
                                      reference=body.reference.strip()))
    return _doc(s, invoice_id)


class AdvanceIn(BaseModel):
    project: str = Field(min_length=1, max_length=20)
    amount: Decimal = Field(gt=0, le=Decimal("1000000000"))
    date: dt.date
    reference: str = Field(default="", max_length=80)


@router.post("/advances", status_code=201)
def receive_advance(body: AdvanceIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    doc_id = _run(lambda: docs.receive_advance(s, _poster(s, user), project=body.project, amount=body.amount, on=body.date,
                                               reference=body.reference.strip()))
    return _doc(s, doc_id)


class ApplyIn(BaseModel):
    invoice_id: str
    amount: Decimal = Field(gt=0)
    date: dt.date


@router.post("/advances/{advance_id}/apply")
def apply_advance(advance_id: str, body: ApplyIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    _run(lambda: docs.apply_advance(s, _poster(s, user), advance_id=advance_id, invoice_id=body.invoice_id,
                                    amount=body.amount, on=body.date))
    return _doc(s, body.invoice_id)


class BillIn(GstMixin):
    vendor_id: str
    kind: str = Field(pattern="^(goods|service)$")
    project: str | None = None
    description: str = Field(min_length=3, max_length=200)
    reference: str = Field(default="", max_length=60)
    taxable: Decimal = Field(gt=0, le=Decimal("1000000000"))
    tds: Decimal = Field(default=Decimal("0"), ge=0)
    date: dt.date
    due_date: dt.date | None = None


@router.post("/bills", status_code=201)
def record_bill(body: BillIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    doc_id = _run(lambda: docs.record_bill(s, _poster(s, user), vendor_id=body.vendor_id, kind=body.kind,
                                           project=body.project or None, description=body.description.strip(),
                                           taxable=body.taxable, gst_rate=body.rate(), tds=body.tds, on=body.date,
                                           due=body.due_date, reference=body.reference))
    return _doc(s, doc_id)


@router.post("/bills/{bill_id}/payments", status_code=201)
def pay_supplier(bill_id: str, body: PaymentIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    _run(lambda: docs.pay_supplier(s, _poster(s, user), bill_id=bill_id, amount=body.amount, on=body.date,
                                   reference=body.reference.strip()))
    return _doc(s, bill_id)


class VendorIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    gstin: str = Field(default="", max_length=15)
    city: str = Field(default="", max_length=60)
    category: str = Field(default="Materials", max_length=40)
    payment_days: int = Field(default=30, ge=0, le=365)


@router.post("/vendors", status_code=201)
def add_vendor(body: VendorIn, _: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    try:
        with s.begin_nested():
            vid: Any = s.execute(text(
                "INSERT INTO vendors (tenant_id, name, gstin, city, category, payment_days) VALUES "
                "(current_setting('app.tenant_id')::uuid, :n, :g, :c, :cat, :d) RETURNING id"),
                {"n": " ".join(body.name.split()), "g": body.gstin.strip().upper() or None, "c": body.city.strip(),
                 "cat": body.category.strip() or "Materials", "d": body.payment_days}).scalar_one()
    except IntegrityError:
        raise HTTPException(409, "A supplier with this name already exists.") from None
    return {"id": str(vid), "name": " ".join(body.name.split()), "category": body.category, "payment_days": body.payment_days}


@router.get("/cash")
def cash(_: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return reports.cash(s)


MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def financial_year(s: Session, today: date) -> tuple[date, date]:
    start_month = MONTHS.index(tenant_config.get(s, "company.profile", {}).get("financial_year_start", "April")) + 1
    year = today.year if today.month >= start_month else today.year - 1
    start = date(year, start_month, 1)
    end = date(year + 1, start_month, 1) - timedelta(days=1)
    return start, end


@router.get("/profit-and-loss")
def profit_and_loss(from_: date | None = None, to: date | None = None, _: Principal = Depends(VIEW),
                    s: Session = Depends(tenant_db)) -> dict[str, Any]:
    start, end = financial_year(s, date.today())
    return reports.profit_and_loss(s, from_ or start, to or end)
