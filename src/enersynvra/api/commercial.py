"""Commercial: quotations priced from an approved design.

A salesperson prices each line; the margin is shown as they type. Finalising a quotation at or above the
company's margin floor approves it straight away. Below the floor it waits for someone with Manage access to
Commercial, who is not the person who submitted it. An approved quotation is locked, sets the opportunity's
value and moves it to Proposal; changes start a new revision.
"""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..commercial import policy as pol
from ..commercial import pricing as pr
from ..crm import pipeline
from ..platform.access import allows
from ..platform.auth import Principal
from ..platform.numbering import next_number
from .deps import UserContext, require_access, tenant_db, user_context
from .engineering import _move_stage
from .records import log_activity
from ..posting.money import fmt

router = APIRouter(prefix="/api/commercial", tags=["commercial"], dependencies=[Depends(require_access("commercial", "view"))])
EDIT = require_access("commercial", "edit")
MANAGE = require_access("commercial", "manage")
STATUS = {"draft": "Draft", "pending_approval": "Waiting for approval", "approved": "Approved", "superseded": "Replaced by a newer revision"}
ADDED_CATEGORIES = {"service": "Service", "bos": "Balance of system", "other": "Other"}

SQL = """
SELECT q.*, o.title, o.stage, o.capacity_kwp, o.value_inr, pa.name AS customer, pa.city, pa.gstin, pa.segment,
       d.number AS design_number, d.revision AS design_revision, d.status AS design_status, d.results AS design_results,
       (SELECT full_name FROM users u WHERE u.email = q.created_by) AS created_name,
       (SELECT full_name FROM users u WHERE u.email = q.submitted_by) AS submitted_name,
       (SELECT full_name FROM users u WHERE u.email = q.approved_by) AS approved_name
FROM quotations q JOIN opportunities o ON o.id = q.opportunity_id JOIN parties pa ON pa.id = o.party_id
JOIN designs d ON d.id = q.design_id
"""


def _j(v: Any) -> str:
    return json.dumps(v)


def _lines(raw: list[dict[str, Any]]) -> list[pr.Line]:
    return [pr.Line(str(x["code"]), str(x["name"]), str(x["category"]), str(x["unit"]), pr.d(x["qty"]),
                    pr.d(x["unit_cost"]), pr.d(x["unit_price"]), str(x.get("source", "design"))) for x in raw]


def _summary(r: Any) -> dict[str, Any]:
    t = r.totals
    return {"id": str(r.id), "number": r.number, "revision": r.revision, "status": r.status, "status_label": STATUS[r.status],
            "opportunity_id": str(r.opportunity_id), "opportunity": r.title, "customer": r.customer, "city": r.city,
            "dc_kwp": r.design_results["dc_kwp"], "price": t["price"], "total": t["total"], "margin_pct": t["margin_pct"],
            "below_floor": t["below_floor"], "valid_until": r.valid_until.isoformat(), "updated_at": r.updated_at.isoformat(),
            "created_by": r.created_name or r.created_by, "submitted_by": r.submitted_name or r.submitted_by,
            "approved_by": r.approved_name or r.approved_by}


def _full(s: Session, r: Any, ctx: UserContext | None = None) -> dict[str, Any]:
    out = _summary(r)
    lines = _lines(r.lines)
    res = r.design_results
    sav = pr.savings(Decimal(res["annual_kwh"]), Decimal(r.tariff_per_kwh), Decimal(r.totals["total"]))
    out.update({
        "lines": r.lines, "totals": r.totals, "gst_rate": pr.plain(Decimal(r.gst_rate)), "payment_terms": r.payment_terms,
        "tariff_per_kwh": str(r.tariff_per_kwh), "customer_note": r.customer_note, "internal_note": r.internal_note,
        "submitted_at": r.submitted_at.isoformat() if r.submitted_at else None, "submitted_email": r.submitted_by,
        "approved_at": r.approved_at.isoformat() if r.approved_at else None, "approval_note": r.approval_note,
        "created_at": r.created_at.isoformat(), "gstin": r.gstin, "segment": r.segment, "stage": r.stage,
        "design": {"id": str(r.design_id), "number": r.design_number, "revision": r.design_revision, "status": r.design_status,
                   "dc_kwp": res["dc_kwp"], "ac_kw": res["ac_kw"], "annual_kwh": res["annual_kwh"],
                   "yield_kwh_per_kwp": res["yield_kwh_per_kwp"]},
        "proposal_groups": pr.proposal_groups(lines), "savings": sav,
        "revisions": [{"id": str(x.id), "revision": x.revision, "status": x.status, "status_label": STATUS[x.status], "price": x.totals["price"]}
                      for x in s.execute(text("SELECT id, revision, status, totals FROM quotations WHERE number = :n ORDER BY revision DESC"),
                                         {"n": r.number})],
    })
    co = s.execute(text("SELECT c.name, c.gstin, t.name FROM companies c, tenants t WHERE c.code = 'IN01'")).first()
    profile = s.execute(text("SELECT value FROM tenant_config WHERE key = 'company.profile'")).scalar() or {}
    out["company"] = {"name": co[2] if co else "", "legal_name": co[0] if co else "", "gstin": (co[1] or "") if co else "",
                      "state": profile.get("state", "Maharashtra")}
    newer = s.execute(text("SELECT id FROM designs WHERE opportunity_id = :o AND status = 'approved'"), {"o": r.opportunity_id}).scalar()
    out["newer_design"] = bool(newer and str(newer) != str(r.design_id))
    return out


def _get(s: Session, qid: UUID) -> Any:
    r = s.execute(text(SQL + " WHERE q.id = :i"), {"i": qid}).first()
    if not r:
        raise HTTPException(404, "Quotation not found.")
    return r


def _design_lines(bom: list[dict[str, Any]], margin: Decimal, keep: dict[str, Decimal] | None = None) -> list[pr.Line]:
    out = []
    for b in bom:
        cost = Decimal(b["unit_cost"])
        price = (keep or {}).get(b["code"]) or pr.price_for_margin(cost, margin)
        out.append(pr.Line(b["code"], b["name"], b["category"], b["unit"], Decimal(b["qty"]), cost, price, "design"))
    return out


@router.get("/setup")
def setup(ctx: UserContext = Depends(user_context), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    p = pol.load(s)
    return {"margin_floor_pct": p.margin_floor_pct, "default_margin_pct": p.default_margin_pct, "gst_rates": [pr.plain(x) for x in pr.GST_RATES],
            "added_categories": [{"key": k, "label": v} for k, v in ADDED_CATEGORIES.items()],
            "can_approve": allows(ctx.levels, "commercial", "manage"), "can_edit": allows(ctx.levels, "commercial", "edit")}


@router.get("/ready-designs")
def ready_designs(s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    """Approved designs on open opportunities that have no quotation yet."""
    rows = s.execute(text(
        "SELECT d.id, d.number, d.revision, d.results, o.title, pa.name FROM designs d "
        "JOIN opportunities o ON o.id = d.opportunity_id JOIN parties pa ON pa.id = o.party_id "
        "WHERE d.status = 'approved' AND o.stage NOT IN ('won', 'lost') "
        "AND NOT EXISTS (SELECT 1 FROM quotations q WHERE q.opportunity_id = d.opportunity_id) ORDER BY pa.name"))
    return [{"id": str(r.id), "label": f"{r.name}: {r.title}", "design": f"{r.number} revision {r.revision}",
             "dc_kwp": r.results["dc_kwp"], "bom_total": r.results["bom_total"]} for r in rows]


@router.get("/quotes")
def list_quotes(s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    rows = s.execute(text(SQL + " WHERE q.status <> 'superseded' ORDER BY "
                                "array_position(ARRAY['pending_approval','draft','approved'], q.status), q.updated_at DESC"))
    return [_summary(r) for r in rows]


class StartIn(BaseModel):
    design_id: UUID


@router.post("/quotes", status_code=201)
def start(body: StartIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    d = s.execute(text("SELECT d.id, d.status, d.bom, d.opportunity_id, d.number, o.stage FROM designs d "
                       "JOIN opportunities o ON o.id = d.opportunity_id WHERE d.id = :i"), {"i": body.design_id}).first()
    if not d:
        raise HTTPException(422, "Choose a design from the list.")
    if d.status != "approved":
        raise HTTPException(409, "Only an approved design can be quoted, so the price matches what engineering signed off.")
    if d.stage in pipeline.CLOSED_STAGES:
        raise HTTPException(409, "This opportunity is closed.")
    if s.execute(text("SELECT 1 FROM quotations WHERE opportunity_id = :o"), {"o": d.opportunity_id}).first():
        raise HTTPException(409, "This opportunity already has a quotation. Open it, or start a new revision from it.")
    p = pol.load(s)
    lines = _design_lines(d.bom, p.default_margin)
    t = pr.totals(lines, Decimal(p.gst_rate), p.floor)
    number = next_number(s, "QT")
    qid: Any = s.execute(text(
        "INSERT INTO quotations (tenant_id, number, revision, opportunity_id, design_id, lines, totals, gst_rate, payment_terms, "
        "tariff_per_kwh, valid_until, customer_note, created_by) VALUES (current_setting('app.tenant_id')::uuid, :n, 1, :o, :d, "
        "CAST(:l AS jsonb), CAST(:t AS jsonb), :g, CAST(:pt AS jsonb), :tar, :v, :cn, :by) RETURNING id"),
        {"n": number, "o": d.opportunity_id, "d": d.id, "l": _j([pr.line_json(x) for x in lines]), "t": _j(pr.totals_json(t)),
         "g": Decimal(p.gst_rate), "pt": _j(p.payment_terms), "tar": Decimal(p.tariff_per_kwh),
         "v": dt.date.today() + dt.timedelta(days=p.validity_days), "cn": p.customer_note, "by": user.email}).scalar_one()
    log_activity(s, "opportunity", d.opportunity_id, "change", f"Quotation {number} started from design {d.number}", user)
    return get(qid, s)


@router.get("/quotes/{qid}")
def get(qid: UUID, s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _full(s, _get(s, qid))


class LineIn(BaseModel):
    code: str = ""
    name: str = Field(max_length=160)
    category: str = "service"
    unit: str = Field(default="lot", max_length=30)
    qty: str = "1"
    unit_cost: str = "0"
    unit_price: str
    source: str = "design"


class QuoteIn(BaseModel):
    lines: list[LineIn]
    gst_rate: str
    payment_terms: list[dict[str, Any]]
    tariff_per_kwh: str
    valid_until: dt.date
    customer_note: str = Field(default="", max_length=3000)
    internal_note: str = Field(default="", max_length=2000)
    apply_margin_pct: str | None = None     # reprice every line to this margin (the "Apply margin" button)


def _build(s: Session, r: Any, body: QuoteIn) -> tuple[list[pr.Line], pr.Totals, list[dict[str, str]]]:
    """Lines as the salesperson set them, with design lines held to the design's quantities and costs."""
    bom_rows: list[dict[str, Any]] = s.execute(text("SELECT bom FROM designs WHERE id = :i"), {"i": r.design_id}).scalar_one()
    design = {b["code"]: b for b in bom_rows}
    p = pol.load(s)
    try:
        lines: list[pr.Line] = []
        seen: set[str] = set()
        for x in body.lines:
            if x.source == "design":
                b = design.get(x.code)
                if b is None or x.code in seen:
                    continue
                seen.add(x.code)
                lines.append(pr.Line(b["code"], b["name"], b["category"], b["unit"], Decimal(b["qty"]), Decimal(b["unit_cost"]),
                                     pr.d(x.unit_price), "design"))
            else:
                cat = x.category if x.category in ADDED_CATEGORIES else "other"
                lines.append(pr.Line(x.code or "ADD", " ".join(x.name.split()), cat, x.unit.strip() or "lot", pr.d(x.qty),
                                     pr.d(x.unit_cost), pr.d(x.unit_price), "added"))
        for code, b in design.items():            # a design line can be repriced, never dropped
            if code not in seen:
                lines.insert(0, pr.Line(b["code"], b["name"], b["category"], b["unit"], Decimal(b["qty"]), Decimal(b["unit_cost"]),
                                        pr.price_for_margin(Decimal(b["unit_cost"]), p.default_margin), "design"))
        if body.apply_margin_pct not in (None, ""):
            m = pr.d(body.apply_margin_pct)
            for ln in lines:
                ln.unit_price = pr.price_for_margin(ln.unit_cost, m)
        pr.check_lines(lines)
        terms = pr.check_terms(body.payment_terms)
        if pr.d(body.tariff_per_kwh) <= 0:
            raise pr.PricingError("Enter the customer's electricity tariff in rupees per kWh.")
        t = pr.totals(lines, pr.d(body.gst_rate), p.floor)
    except pr.PricingError as err:
        raise HTTPException(422, str(err)) from None
    return lines, t, terms


@router.post("/quotes/{qid}/preview")
def preview(qid: UUID, body: QuoteIn, s: Session = Depends(tenant_db)) -> dict[str, Any]:
    r = _get(s, qid)
    lines, t, _ = _build(s, r, body)
    res = r.design_results
    return {"lines": [pr.line_json(x) for x in lines], "totals": pr.totals_json(t),
            "savings": pr.savings(Decimal(res["annual_kwh"]), pr.d(body.tariff_per_kwh), t.total)}


@router.put("/quotes/{qid}")
def save(qid: UUID, body: QuoteIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    r = _get(s, qid)
    if r.status != "draft":
        raise HTTPException(409, "Only a draft can be changed." if r.status == "pending_approval"
                            else "This revision is approved and locked. Start a new revision to change it.")
    if body.valid_until < dt.date.today():
        raise HTTPException(422, "The validity date has passed; choose a later date.")
    lines, t, terms = _build(s, r, body)
    s.execute(text("UPDATE quotations SET lines = CAST(:l AS jsonb), totals = CAST(:t AS jsonb), gst_rate = :g, payment_terms = CAST(:pt AS jsonb), "
                   "tariff_per_kwh = :tar, valid_until = :v, customer_note = :cn, internal_note = :inn, updated_at = now() WHERE id = :i"),
              {"i": qid, "l": _j([pr.line_json(x) for x in lines]), "t": _j(pr.totals_json(t)), "g": t.gst_rate, "pt": _j(terms),
               "tar": pr.d(body.tariff_per_kwh), "v": body.valid_until, "cn": body.customer_note.strip(), "inn": body.internal_note.strip()})
    return get(qid, s)


def _approve(s: Session, r: Any, user: Principal, note: str) -> None:
    try:
        with s.begin_nested():
            s.execute(text("UPDATE quotations SET status = 'superseded' WHERE opportunity_id = :o AND status = 'approved'"), {"o": r.opportunity_id})
            s.execute(text("UPDATE quotations SET status = 'approved', approved_by = :u, approved_at = now(), approval_note = :n, updated_at = now() "
                           "WHERE id = :i"), {"i": r.id, "u": user.email, "n": note})
    except IntegrityError:
        raise HTTPException(409, "Another revision was approved at the same moment. Reload and try again.") from None
    price = Decimal(r.totals["price"])
    s.execute(text("UPDATE opportunities SET value_inr = :v WHERE id = :o"), {"v": price, "o": r.opportunity_id})
    if r.stage in ("lead", "survey", "design"):
        _move_stage(s, r.opportunity_id, "proposal", f"Quotation {r.number} approved", user)
    log_activity(s, "opportunity", r.opportunity_id, "change",
                 f"Quotation {r.number} revision {r.revision} approved: ₹{fmt(price)} before GST, margin {r.totals['margin_pct']}%. "
                 f"Opportunity value set from the quotation", user)


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)


@router.post("/quotes/{qid}/finalise")
def finalise(qid: UUID, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    r = _get(s, qid)
    if r.status != "draft":
        raise HTTPException(409, "Only a draft can be finalised.")
    if Decimal(r.totals["price"]) <= 0:
        raise HTTPException(422, "Price the quotation before finalising it.")
    floor = pol.load(s).floor
    # Re-check against today's floor, not the one stored when the draft was last saved.
    below = Decimal(r.totals["margin_pct"]) < floor
    if below and not r.internal_note.strip():
        raise HTTPException(422, {"code": "reason_needed", "message": f"The margin is under the {pr.plain(floor)}% floor. "
                                  "Add a note for the approver explaining why, then finalise again.", "missing": ["Note for the approver"]})
    s.execute(text("UPDATE quotations SET submitted_by = :u, submitted_at = now(), status = :st, updated_at = now() WHERE id = :i"),
              {"i": qid, "u": user.email, "st": "pending_approval" if below else "draft"})
    if below:
        log_activity(s, "opportunity", r.opportunity_id, "change",
                     f"Quotation {r.number} sent for approval: margin {r.totals['margin_pct']}% is under the {pr.plain(floor)}% floor", user)
    else:
        _approve(s, _get(s, qid), user, f"Within the {pr.plain(floor)}% margin floor")
    return get(qid, s)


@router.post("/quotes/{qid}/approve")
def approve(qid: UUID, body: NoteIn, user: Principal = Depends(MANAGE), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    r = _get(s, qid)
    if r.status != "pending_approval":
        raise HTTPException(409, "Only a quotation waiting for approval can be approved.")
    if r.submitted_by == user.email:
        raise HTTPException(409, "Someone other than the person who submitted the quotation must approve a margin under the floor.")
    if not body.note.strip():
        raise HTTPException(422, "Add a short note: why this margin is acceptable.")
    _approve(s, r, user, body.note.strip())
    return get(qid, s)


@router.post("/quotes/{qid}/return")
def send_back(qid: UUID, body: NoteIn, user: Principal = Depends(MANAGE), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    r = _get(s, qid)
    if r.status != "pending_approval":
        raise HTTPException(409, "Only a quotation waiting for approval can be sent back.")
    if not body.note.strip():
        raise HTTPException(422, "Say what should change, so the salesperson knows what to do.")
    s.execute(text("UPDATE quotations SET status = 'draft', approval_note = :n, updated_at = now() WHERE id = :i"),
              {"i": qid, "n": body.note.strip()})
    log_activity(s, "opportunity", r.opportunity_id, "change", f"Quotation {r.number} sent back: {body.note.strip()}", user)
    return get(qid, s)


@router.post("/quotes/{qid}/revise", status_code=201)
def revise(qid: UUID, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    """A new draft from this revision. If engineering has approved a newer design, its lines are used, keeping prices item by item."""
    r = _get(s, qid)
    if r.status in ("draft", "pending_approval"):
        raise HTTPException(409, "This revision is still open; change it directly.")
    if s.execute(text("SELECT 1 FROM quotations WHERE number = :n AND status IN ('draft', 'pending_approval')"), {"n": r.number}).first():
        raise HTTPException(409, "A newer revision is already open.")
    design = s.execute(text("SELECT id, bom FROM designs WHERE opportunity_id = :o AND status = 'approved'"), {"o": r.opportunity_id}).first()
    if not design:
        raise HTTPException(409, "There is no approved design for this opportunity.")
    p = pol.load(s)
    old = _lines(r.lines)
    keep = {ln.code: ln.unit_price for ln in old if ln.source == "design"}
    lines = _design_lines(design.bom, p.default_margin, keep) + [ln for ln in old if ln.source == "added"]
    t = pr.totals(lines, Decimal(r.gst_rate), p.floor)
    rev = int(s.execute(text("SELECT max(revision) FROM quotations WHERE number = :n"), {"n": r.number}).scalar_one()) + 1
    new: Any = s.execute(text(
        "INSERT INTO quotations (tenant_id, number, revision, opportunity_id, design_id, lines, totals, gst_rate, payment_terms, tariff_per_kwh, "
        "valid_until, customer_note, internal_note, created_by) VALUES (current_setting('app.tenant_id')::uuid, :n, :rev, :o, :d, CAST(:l AS jsonb), "
        "CAST(:t AS jsonb), :g, CAST(:pt AS jsonb), :tar, :v, :cn, '', :by) RETURNING id"),
        {"n": r.number, "rev": rev, "o": r.opportunity_id, "d": design.id, "l": _j([pr.line_json(x) for x in lines]),
         "t": _j(pr.totals_json(t)), "g": r.gst_rate, "pt": _j(r.payment_terms), "tar": r.tariff_per_kwh,
         "v": max(r.valid_until, dt.date.today() + dt.timedelta(days=p.validity_days)), "cn": r.customer_note, "by": user.email}).scalar_one()
    log_activity(s, "opportunity", r.opportunity_id, "change", f"Quotation {r.number} revision {rev} started", user)
    return get(new, s)


@router.get("/opportunities/{opp_id}")
def for_opportunity(opp_id: UUID, ctx: UserContext = Depends(user_context), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    rows = s.execute(text(SQL + " WHERE q.opportunity_id = :o AND q.status <> 'superseded' ORDER BY q.revision DESC"), {"o": opp_id})
    design = s.execute(text("SELECT id FROM designs WHERE opportunity_id = :o AND status = 'approved'"), {"o": opp_id}).scalar()
    return {"quotes": [_summary(r) for r in rows], "approved_design_id": str(design) if design else None,
            "can_edit": allows(ctx.levels, "commercial", "edit")}
