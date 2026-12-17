"""Finance endpoints: the posting engine running on the PostgreSQL ledger."""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..platform.auth import Principal
from ..posting.chart import ChartOfAccounts, PeriodCalendar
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


class LockDate(PeriodCalendar):
    """Postings on or before the company's lock date are refused, whichever screen they come from."""

    def __init__(self, lock: date | None) -> None:
        super().__init__()
        self.lock = lock

    def is_open(self, company: str, on: date) -> bool:
        return self.lock is None or on > self.lock


def engine_for(s: Session, user: Principal, company: str = COMPANY) -> PostingEngine:
    """The posting engine with the company's chart, its approved account mapping and its lock date."""
    from ..finance import setup as fs

    m = fs.mapping(s)
    book = india_epc.rule_book(m.accounts, m.version, m.approved_by)
    return PostingEngine(chart_from_db(s, company), book, ledger=PostgresLedger(s, user.tenant_id, company),
                         periods=LockDate(fs.lock_date(s)))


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
from ..finance import setup as fs  # noqa: E402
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


class GstMixin(BaseModel):
    gst_rate: Decimal = Decimal("18")

    def rate(self, s: Session) -> Decimal:
        if fs.plain(self.gst_rate) not in fs.tax(s)["gst_rates"]:
            raise HTTPException(422, "Choose a GST rate from the list.")
        return self.gst_rate


@router.get("/setup")
def setup(_: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    """Lists for the finance forms: projects with their customers, suppliers, GST and TDS, the lock date."""
    projects = [{"code": r[0], "name": r[1], "customer": r[2], "contract_value": str(r[3]), "supply_type": None} for r in s.execute(text(
        "SELECT p.code, p.name, pa.name, p.contract_value FROM projects p JOIN parties pa ON pa.id = p.party_id ORDER BY p.code"))]
    for p in projects:
        p["supply_type"] = fs.invoice_parties(s, p["code"])["supply_type"]
    vendors = [{"id": str(r[0]), "name": r[1], "category": r[2], "payment_days": r[3]} for r in s.execute(text(
        "SELECT id, name, category, payment_days FROM vendors ORDER BY name"))]
    cfg = fs.tax(s)
    lock = fs.lock_date(s)
    return {"projects": projects, "vendors": vendors, "gst_rates": cfg["gst_rates"], "tax": cfg,
            "gst_treatments": [{"key": k, "label": v} for k, v in docs.GST_TREATMENTS.items()],
            "lock_date": lock.isoformat() if lock else None, "goods_not_billed": str(docs.grni_balance(s))}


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


class InvoiceIn(BaseModel):
    project: str = Field(min_length=1, max_length=20)
    milestone_id: str | None = None
    proforma_id: str | None = None
    description: str = Field(default="", max_length=200)
    taxable: Decimal | None = Field(default=None, gt=0, le=Decimal("1000000000"))
    treatment: str | None = Field(default=None, pattern="^(split|single)$")
    gst_rate: Decimal | None = None
    date: dt.date
    due_date: dt.date | None = None


@router.post("/invoices", status_code=201)
def raise_invoice(body: InvoiceIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    if not body.milestone_id and not body.proforma_id and body.taxable is None:
        raise HTTPException(422, "Enter the amount before GST, or choose a milestone.")
    doc_id = _run(lambda: docs.raise_invoice(s, _poster(s, user), project=body.project, milestone_id=body.milestone_id,
                                             proforma_id=body.proforma_id,
                                             description=body.description.strip(), taxable=body.taxable or Decimal(0),
                                             treatment=body.treatment, gst_rate=body.gst_rate, on=body.date,
                                             due=body.due_date or body.date + timedelta(days=30)))
    return _doc(s, doc_id)


class PreviewIn(BaseModel):
    project: str
    milestone_id: str | None = None
    taxable: Decimal | None = None
    treatment: str | None = Field(default=None, pattern="^(split|single)$")
    gst_rate: Decimal | None = None


@router.post("/invoices/preview")
def preview_invoice(body: PreviewIn, _: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    """The tax lines an invoice would carry, before it is raised."""
    def go() -> dict[str, Any]:
        taxable = body.taxable or Decimal(0)
        if body.milestone_id:
            m = s.execute(text("SELECT amount FROM project_milestones WHERE id = :i AND project_code = :p"),
                          {"i": body.milestone_id, "p": body.project}).scalar_one_or_none()
            if m is None:
                raise docs.FinanceError("Choose a milestone of this project.")
            taxable = Decimal(m)
        parties = fs.invoice_parties(s, body.project)
        lines = fs.tax_lines(fs.tax(s), docs.money(taxable), parties["supply_type"], body.treatment,
                             body.gst_rate if body.treatment == "single" else None) if taxable > 0 else []
        gst = sum((Decimal(x["gst"]) for x in lines), Decimal(0))
        return {**parties, "lines": lines, "taxable": str(docs.money(taxable)), "gst": str(docs.money(gst)),
                "total": str(docs.money(taxable + gst))}
    out: dict[str, Any] = _run(go)
    return out


@router.get("/projects/{code}/milestones")
def project_milestones(code: str, _: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    out: dict[str, Any] = _run(lambda: fs.milestones(s, code))
    return out


class MilestoneIn(BaseModel):
    id: str | None = None
    name: str = Field(max_length=120)
    percent: str = Field(max_length=12)


class MilestonePlanIn(BaseModel):
    items: list[MilestoneIn] = Field(max_length=20)


@router.put("/projects/{code}/milestones")
def save_milestones(code: str, body: MilestonePlanIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    out: dict[str, Any] = _run(lambda: fs.set_milestones(s, code, [m.model_dump() for m in body.items], user.email, user.full_name))
    return out


class PaymentIn(BaseModel):
    amount: Decimal = Field(gt=0, le=Decimal("1000000000"))
    date: dt.date
    reference: str = Field(default="", max_length=80)
    tds: Decimal = Field(default=Decimal("0"), ge=0, le=Decimal("100000000"))


@router.post("/invoices/{invoice_id}/payments", status_code=201)
def receive_payment(invoice_id: str, body: PaymentIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    _run(lambda: docs.receive_payment(s, _poster(s, user), invoice_id=invoice_id, amount=body.amount, on=body.date,
                                      reference=body.reference.strip(), tds=body.tds))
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
    tds_nature: str | None = None
    gst_treatment: str = Field(default="itc", pattern="^(itc|no_itc|exempt|nil|non_gst)$")
    tds: Decimal | None = Field(default=None, ge=0)
    date: dt.date
    due_date: dt.date | None = None


@router.post("/bills", status_code=201)
def record_bill(body: BillIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    doc_id = _run(lambda: docs.record_bill(s, _poster(s, user), vendor_id=body.vendor_id, kind=body.kind,
                                           project=body.project or None, description=body.description.strip(),
                                           taxable=body.taxable, gst_rate=body.rate(s), tds=body.tds, on=body.date,
                                           due=body.due_date, reference=body.reference, tds_nature=body.tds_nature or None,
                                           gst_treatment=body.gst_treatment))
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


@router.get("/cash/movements")
def cash_movements(month: str, _: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    """The bank entries behind one month of the cash-flow chart (month as YYYY-MM)."""
    try:
        start = date.fromisoformat(month + "-01")
    except ValueError:
        raise HTTPException(422, "Give the month as YYYY-MM, for example 2026-11.")
    end = (date(start.year + 1, 1, 1) if start.month == 12 else date(start.year, start.month + 1, 1)) - timedelta(days=1)
    return reports.cash_movements(s, start, end)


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


def full_view(s: Session, user: Principal) -> str:
    from ..commercial import visibility as vis
    return vis.level(s, user)


def mask_pnl(pnl: dict[str, Any], lvl: str) -> dict[str, Any]:
    """Cost of sales and gross profit follow the cost visibility of the user's role, like quotations and projects."""
    pnl["visibility"] = lvl
    if lvl == "full":
        return pnl
    pnl.update(cost_of_sales=None, gross_profit=None, wip=None, accounts=[a for a in pnl["accounts"] if a["type"] == "income"])
    if lvl == "prices":
        pnl["gross_margin_pct"] = None
    for p in pnl["projects"]:
        p.update(cost_of_sales=None, gross_profit=None)
        if lvl == "prices":
            p["gross_margin_pct"] = None
    return pnl


@router.get("/profit-and-loss")
def profit_and_loss(from_: date | None = None, to: date | None = None, user: Principal = Depends(VIEW),
                    s: Session = Depends(tenant_db)) -> dict[str, Any]:
    start, end = financial_year(s, date.today())
    return mask_pnl(reports.profit_and_loss(s, from_ or start, to or end), full_view(s, user))


# ---- finance setup: chart of accounts, account mapping, GST and TDS, lock date -------------------
# Managed by the finance manager (Finance at Manage level). Everyone in Finance can read it.

MANAGE = require_access("finance", "manage")


@router.get("/config")
def finance_config(user: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    m, p = fs.mapping(s), fs.pending(s)
    lock = tenant_config.get(s, fs.LOCK_KEY, {})
    accounts = [{"code": r[0], "name": r[1], "type": r[2], "active": r[3]} for r in s.execute(text(
        "SELECT code, name, type, active FROM accounts WHERE company = :c ORDER BY code"), {"c": COMPANY})]
    return {
        "chart": fs.chart(s),
        "accounts": accounts,
        "mapping": {"version": m.version, "accounts": m.accounts, "approved_by": m.approved_by, "approved_at": m.approved_at,
                    "purposes": [{"key": k, "label": label, "type": typ.value} for k, label, typ, _ in india_epc.PURPOSES]},
        "pending": p,
        "tax": fs.tax(s),
        "lock": {"lock_date": lock.get("lock_date"), "by_name": lock.get("by_name"), "at": lock.get("at"), "reason": lock.get("reason")},
        "company_state": fs.company_state(s),
        "me": user.email,
    }


class AccountIn(BaseModel):
    code: str = Field(max_length=6)
    name: str = Field(max_length=80)
    type: str
    group: str = Field(max_length=60)


@router.post("/accounts", status_code=201)
def add_account(body: AccountIn, user: Principal = Depends(MANAGE), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    _run(lambda: fs.add_account(s, body.code, body.name, body.type, body.group, user.email, user.full_name))
    return fs.chart(s)


class AccountEditIn(BaseModel):
    name: str = Field(max_length=80)
    group: str = Field(max_length=60)
    active: bool


@router.put("/accounts/{code}")
def edit_account(code: str, body: AccountEditIn, user: Principal = Depends(MANAGE), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    _run(lambda: fs.update_account(s, code, body.name, body.group, body.active, user.email, user.full_name))
    return fs.chart(s)


class MappingIn(BaseModel):
    accounts: dict[str, str]
    note: str = Field(default="", max_length=300)


@router.post("/mapping")
def propose_mapping(body: MappingIn, user: Principal = Depends(MANAGE), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    out: dict[str, Any] = _run(lambda: fs.propose_mapping(s, body.accounts, user.email, user.full_name, body.note))
    return out


class DecisionIn(BaseModel):
    reason: str = Field(default="", max_length=300)


@router.post("/mapping/approve")
def approve_mapping(user: Principal = Depends(MANAGE), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    m = _run(lambda: fs.decide_mapping(s, True, user.email, user.full_name))
    return {"version": m.version, "accounts": m.accounts}


@router.post("/mapping/reject")
def reject_mapping(body: DecisionIn, user: Principal = Depends(MANAGE), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    m = _run(lambda: fs.decide_mapping(s, False, user.email, user.full_name, body.reason))
    return {"version": m.version, "accounts": m.accounts}


@router.put("/tax")
def save_tax(body: dict[str, Any], user: Principal = Depends(MANAGE), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    out: dict[str, Any] = _run(lambda: fs.save_tax(s, body, user.email, user.full_name))
    return out


class LockIn(BaseModel):
    lock_date: dt.date | None = None
    reason: str = Field(default="", max_length=300)


@router.put("/lock")
def set_lock(body: LockIn, user: Principal = Depends(MANAGE), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    out: dict[str, Any] = _run(lambda: fs.set_lock(s, body.lock_date, body.reason, user.email, user.full_name))
    return out


class AnnualReturnsIn(BaseModel):
    filed: dict[str, date | None]


@router.get("/annual-returns")
def get_annual_returns(_: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    """When each year's GST annual return (GSTR-9) was filed: it can bring the credit-note deadline forward."""
    from ..finance.documents import ANNUAL_RETURNS_KEY, gst_year
    filed = tenant_config.get(s, ANNUAL_RETURNS_KEY, {})
    this = gst_year(date.today())
    start = int(this[:4])
    years = [f"{y}-{str(y + 1)[2:]}" for y in range(start - 2, start + 1)]
    return {"years": [{"year": y, "filed": filed.get(y), "deadline": f"{int(y[:4]) + 1}-11-30"} for y in years]}


@router.put("/annual-returns")
def put_annual_returns(body: AnnualReturnsIn, user: Principal = Depends(MANAGE), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    from ..finance.documents import ANNUAL_RETURNS_KEY
    current: dict[str, str] = dict(tenant_config.get(s, ANNUAL_RETURNS_KEY, {}))
    changes = []
    for y, d in body.filed.items():
        if not re.fullmatch(r"\d{4}-\d{2}", y) or int(y[5:]) != (int(y[:4]) + 1) % 100:
            raise HTTPException(422, "Name the financial year like 2025-26.")
        if d and d < date(int(y[:4]) + 1, 4, 1):
            raise HTTPException(422, f"The annual return for {y} cannot be filed before the year ends.")
        if d and d > date.today():
            raise HTTPException(422, "The filing date cannot be in the future.")
        old = current.get(y)
        new = d.isoformat() if d else None
        if old != new:
            changes.append(f"{y}: {new or 'not filed'}")
            if new:
                current[y] = new
            else:
                current.pop(y, None)
    tenant_config.put(s, ANNUAL_RETURNS_KEY, current, user.email)
    if changes:
        tenant_config.audit(s, user.email, user.full_name, "finance", "GST annual return filed", "; ".join(changes) + ".")
    return get_annual_returns(user, s)


@router.get("/history")
def finance_history(_: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    rows = s.execute(text("SELECT at, actor_name, subject, detail FROM settings_audit WHERE area = 'finance' ORDER BY at DESC LIMIT 100"))
    return [{"at": r[0].isoformat(), "by": r[1], "subject": r[2], "detail": r[3]} for r in rows]


@router.get("/invoices/{doc_id}/print")
def invoice_print(doc_id: str, _: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    """Everything a printed GST tax invoice needs, beyond the letterhead."""
    try:
        d = _doc(s, doc_id)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(404, "Document not found.") from None
    if d["type"] not in ("customer_invoice", "customer_credit_note", "supplier_debit_note"):
        raise HTTPException(404, "Only customer invoices, credit notes and debit notes print as GST documents.")
    if d["type"] == "supplier_debit_note":
        return _debit_note_print(s, d)
    if not d.get("tax_lines"):
        # Invoices from before the GST split: one line, tax split by place of supply.
        parties = fs.invoice_parties(s, d["project"])
        c, sg, ig = fs.split_gst(Decimal(d["gst"]), parties["supply_type"])
        rate = fs.plain((Decimal(d["gst"]) / Decimal(d["taxable"]) * 100).quantize(Decimal("0.01"))) if Decimal(d["taxable"]) else "0"
        d.update({"tax_lines": [{"description": d["description"], "hsn_sac": fs.tax(s)["single"]["code"], "taxable": d["taxable"],
                                 "rate": rate, "gst": d["gst"], "cgst": str(c), "sgst": str(sg), "igst": str(ig)}],
                  "cgst": str(c), "sgst": str(sg), "igst": str(ig)})
        for k in ("bill_to", "ship_to", "place_of_supply"):
            d[k] = d.get(k) or parties[k]
    co = s.execute(text("SELECT name, gstin FROM companies WHERE code = :c"), {"c": COMPANY}).first()
    state = fs.company_state(s)
    from ..platform import india
    d["supplier"] = {"name": co[0] if co else "", "gstin": (co[1] or "") if co else "", "state": state,
                     "state_code": india.CODE_OF.get(state, "")}
    d["place_code"] = india.CODE_OF.get(d.get("place_of_supply") or "", "")
    d["amount_in_words"] = fs.rupees_in_words(Decimal(d["total"]))
    if d["against_id"]:
        orig = s.execute(text("SELECT number, doc_date FROM finance_documents WHERE id = :i"), {"i": d["against_id"]}).first()
        d["against_date"] = orig.doc_date.isoformat() if orig else None
    return d


def _debit_note_print(s: Session, d: dict[str, Any]) -> dict[str, Any]:
    """A debit note to a supplier: issued by us, against their bill, for goods returned or a price reduced."""
    from ..platform import india
    v = s.execute(text("SELECT v.name, v.gstin, v.city FROM finance_documents f JOIN vendors v ON v.id = f.vendor_id WHERE f.id = :i"),
                  {"i": d["id"]}).first()
    bill = s.execute(text("SELECT number, doc_date FROM finance_documents WHERE id = :i"), {"i": d["against_id"]}).first()
    co = s.execute(text("SELECT name, gstin FROM companies WHERE code = :c"), {"c": COMPANY}).first()
    state = fs.company_state(s)
    taxable, gst = Decimal(d["taxable"]), Decimal(d["gst"])
    rate = fs.plain((gst / taxable * 100).quantize(Decimal("0.01"))) if taxable else "0"
    d["tax_lines"] = [{"description": d.get("reason") or d["description"], "hsn_sac": "", "taxable": d["taxable"], "rate": rate,
                       "gst": d["gst"], "cgst": d["cgst"], "sgst": d["sgst"], "igst": d["igst"]}]
    d["supplier"] = {"name": co[0] if co else "", "gstin": (co[1] or "") if co else "", "state": state, "state_code": india.CODE_OF.get(state, "")}
    d["recipient"] = {"name": v.name if v else d["counterparty"], "gstin": (v.gstin or "") if v else "", "city": (v.city or "") if v else ""}
    d["against_number"] = bill.number if bill else d.get("against_number")
    d["against_date"] = bill.doc_date.isoformat() if bill else None
    d["note_total"] = fs.plain(taxable + gst)
    d["amount_in_words"] = fs.rupees_in_words(taxable + gst)
    d["place_code"] = ""
    return d


# ---- proforma invoices: a request for payment without GST, before the tax invoice -----------------

from ..finance import proforma as pf  # noqa: E402


class ProformaIn(BaseModel):
    project: str = Field(min_length=1, max_length=20)
    milestone_id: str | None = None
    description: str = Field(default="", max_length=200)
    amount: Decimal | None = Field(default=None, gt=0, le=Decimal("1000000000"))
    date: dt.date
    valid_days: int = Field(default=15, ge=1, le=180)
    note: str = Field(default="", max_length=500)


@router.get("/proformas")
def proformas(project: str | None = None, _: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    return pf.list_for(s, project)


@router.post("/proformas", status_code=201)
def issue_proforma(body: ProformaIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    pid = _run(lambda: pf.issue(s, project=body.project, milestone_id=body.milestone_id, description=body.description,
                                amount=body.amount, on=body.date, valid_days=body.valid_days, note=body.note, by=user.email))
    out: dict[str, Any] = _run(lambda: pf.get(s, pid))
    return out


@router.get("/proformas/{pid}")
def get_proforma(pid: str, _: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    out: dict[str, Any] = _run(lambda: pf.get(s, pid))
    return out


class CancelIn(BaseModel):
    reason: str = Field(max_length=300)


@router.post("/proformas/{pid}/cancel")
def cancel_proforma(pid: str, body: CancelIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    out: dict[str, Any] = _run(lambda: pf.cancel(s, pid, body.reason, user.email))
    return out


# ---- GST and TDS for a month ------------------------------------------------------------------

@router.get("/gst")
def gst_summary(month: str | None = None, user: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    """GST charged and claimed for a month, by tax head, from the books; the invoices and bills behind it; TDS.
    It shows purchase values, so it opens only to roles that see costs."""
    from ..finance import gst
    if full_view(s, user) != "full":
        raise HTTPException(403, "The GST summary shows purchase values, which your role does not see. Ask the finance manager.")
    try:
        return gst.summary(s, month)
    except ValueError as err:
        raise HTTPException(422, str(err)) from None


# ---- credit notes to customers, debit notes to suppliers ------------------------------------------

class NoteIn(BaseModel):
    amount: Decimal = Field(gt=0, le=Decimal("1000000000"))
    reason: str = Field(max_length=40)
    note: str = Field(default="", max_length=300)
    date: dt.date


@router.get("/notes/reasons")
def note_reasons(_: Principal = Depends(VIEW)) -> dict[str, Any]:
    return {"credit": [{"key": k, "label": v} for k, v in docs.CREDIT_REASONS.items()],
            "debit": [{"key": k, "label": v} for k, v in docs.DEBIT_REASONS.items()]}


@router.post("/invoices/{invoice_id}/credit-notes", status_code=201)
def credit_note(invoice_id: str, body: NoteIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    doc_id = _run(lambda: docs.credit_note(s, _poster(s, user), invoice_id=invoice_id, amount=body.amount, reason=body.reason,
                                           note=body.note, on=body.date))
    return _doc(s, doc_id)


@router.post("/bills/{bill_id}/debit-notes", status_code=201)
def debit_note(bill_id: str, body: NoteIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    doc_id = _run(lambda: docs.debit_note(s, _poster(s, user), bill_id=bill_id, amount=body.amount, reason=body.reason,
                                          note=body.note, on=body.date))
    return _doc(s, doc_id)
