"""Auth, dashboard, CRM, projects and energy endpoints."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..platform import db
from ..platform.auth import Principal, issue_token, verify_password
from .deps import current_user, tenant_db
from ..posting.pg_ledger import PostgresLedger
from .finance import COMPANY, engine_for, journal_json

router = APIRouter(prefix="/api")

OPEN_STAGES = ("lead", "survey", "design", "proposal", "negotiation")
ACTIVE_PROJECT_STAGES = ("planning", "procurement", "installation", "commissioning")
MARGIN_RISK_PCT = Decimal("12.0")  # forecast margin below this is flagged


def _d(v: object) -> str:
    return str(Decimal(str(v)).quantize(Decimal("0.01")))


# ---- auth ---------------------------------------------------------------------------

class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


@router.post("/auth/login")
def login(body: LoginIn) -> dict[str, Any]:
    with db.session() as s:
        row = s.execute(text("SELECT user_id, tenant_id, password_hash, active FROM auth_lookup(:e)"), {"e": body.email}).first()
    ok = verify_password(row[2] if row else None, body.password)
    if not row or not ok or not row[3]:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email or password is incorrect.")
    with db.tenant_session(row[1]) as s:
        u = s.execute(text("SELECT id, email, full_name, role FROM users WHERE id = :i"), {"i": row[0]}).one()
        tenant: str = s.execute(text("SELECT name FROM tenants WHERE id = :t"), {"t": row[1]}).scalar_one()
    p = Principal(u[0], row[1], u[1], u[2], u[3])
    return {"access_token": issue_token(p), "token_type": "bearer",
            "user": {"email": p.email, "name": p.full_name, "role": p.role, "tenant": tenant}}


@router.get("/me")
def me(user: Principal = Depends(current_user), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    tenant: str = s.execute(text("SELECT name FROM tenants WHERE id = :t"), {"t": str(user.tenant_id)}).scalar_one()
    return {"email": user.email, "name": user.full_name, "role": user.role, "tenant": tenant}


# ---- projects -------------------------------------------------------------------------

def _projects(s: Session) -> list[dict[str, Any]]:
    rows = s.execute(text(
        "SELECT p.code, p.name, pa.name, p.city, p.capacity_kwp, p.stage, p.contract_value, p.budget_cost, "
        "p.actual_cost, p.committed_cost, p.estimate_to_complete, p.billed, p.collected, p.target_commissioning "
        "FROM projects p JOIN parties pa ON pa.id = p.party_id ORDER BY p.code"
    )).all()
    out = []
    for r in rows:
        contract, budget = Decimal(r[6]), Decimal(r[7])
        eac = Decimal(r[8]) + Decimal(r[9]) + Decimal(r[10])  # estimate at completion
        budget_margin = (contract - budget) / contract * 100
        forecast_margin = (contract - eac) / contract * 100
        out.append({
            "code": r[0], "name": r[1], "customer": r[2], "city": r[3], "capacity_kwp": _d(r[4]), "stage": r[5],
            "contract_value": _d(contract), "budget_cost": _d(budget), "actual_cost": _d(r[8]),
            "committed_cost": _d(r[9]), "estimate_to_complete": _d(r[10]), "eac": _d(eac),
            "budget_margin_pct": _d(budget_margin), "forecast_margin_pct": _d(forecast_margin),
            "forecast_margin": _d(contract - eac), "billed": _d(r[11]), "collected": _d(r[12]),
            "receivable": _d(Decimal(r[11]) - Decimal(r[12])), "target_commissioning": r[13].isoformat(),
            "at_risk": forecast_margin < MARGIN_RISK_PCT,
        })
    return out


@router.get("/projects")
def projects(s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    return _projects(s)


# ---- CRM -------------------------------------------------------------------------------

@router.get("/crm/opportunities")
def opportunities(s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    rows = s.execute(text(
        "SELECT o.title, pa.name, pa.city, pa.segment, o.stage, o.capacity_kwp, o.value_inr, o.probability, o.owner, "
        "o.expected_close FROM opportunities o JOIN parties pa ON pa.id = o.party_id "
        "ORDER BY array_position(ARRAY['negotiation','proposal','design','survey','lead','won','lost'], o.stage), o.value_inr DESC"
    )).all()
    return [{"title": r[0], "customer": r[1], "city": r[2], "segment": r[3], "stage": r[4], "capacity_kwp": _d(r[5]),
             "value": _d(r[6]), "probability": r[7], "owner": r[8],
             "expected_close": r[9].isoformat() if r[9] else None} for r in rows]


# ---- energy ----------------------------------------------------------------------------

def _alerts(s: Session) -> list[dict[str, Any]]:
    rows = s.execute(text(
        "SELECT severity, plant, device, message, lost_kwh, raised_at FROM energy_alerts "
        "ORDER BY array_position(ARRAY['critical','warning','info'], severity), raised_at DESC"
    )).all()
    return [{"severity": r[0], "plant": r[1], "device": r[2], "message": r[3], "lost_kwh": _d(r[4]),
             "raised_at": r[5].isoformat()} for r in rows]


@router.get("/energy/alerts")
def alerts(s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    return _alerts(s)


# ---- dashboard ---------------------------------------------------------------------------

@router.get("/dashboard")
def dashboard(user: Principal = Depends(current_user), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    stage_rows = s.execute(text(
        "SELECT stage, COUNT(*), COALESCE(SUM(value_inr), 0), COALESCE(SUM(value_inr * probability / 100.0), 0), "
        "COALESCE(SUM(capacity_kwp), 0) FROM opportunities WHERE stage = ANY(:st) GROUP BY stage"
    ), {"st": list(OPEN_STAGES)}).all()
    by_stage = {r[0]: r for r in stage_rows}
    pipeline = [{"stage": st, "count": int(by_stage[st][1]) if st in by_stage else 0,
                 "value": _d(by_stage[st][2]) if st in by_stage else "0.00",
                 "capacity_kwp": _d(by_stage[st][4]) if st in by_stage else "0.00"} for st in OPEN_STAGES]
    pipeline_value = sum((Decimal(str(p["value"])) for p in pipeline), Decimal(0))
    weighted = sum((Decimal(by_stage[st][3]) for st in by_stage), Decimal(0))

    projs = _projects(s)
    active = [p for p in projs if p["stage"] in ACTIVE_PROJECT_STAGES]
    contract = sum((Decimal(p["contract_value"]) for p in active), Decimal(0))
    fm = sum((Decimal(p["forecast_margin"]) for p in active), Decimal(0))
    bm = sum((Decimal(p["contract_value"]) - Decimal(p["budget_cost"]) for p in active), Decimal(0))
    receivable = sum((Decimal(p["receivable"]) for p in projs), Decimal(0))

    eng = engine_for(s, user)
    names = {a.code: a.name for a in eng.chart}
    tb = eng.ledger.trial_balance(COMPANY)
    assert isinstance(eng.ledger, PostgresLedger)
    recent = [journal_json(j, names) for j in reversed(eng.ledger.journals(limit=6))]
    alerts = _alerts(s)

    return {
        "user": {"name": user.full_name},
        "kpis": {
            "pipeline_value": _d(pipeline_value),
            "pipeline_weighted": _d(weighted),
            "pipeline_count": sum(p["count"] for p in pipeline),
            "active_projects": len(active),
            "active_capacity_kwp": _d(sum((Decimal(p["capacity_kwp"]) for p in active), Decimal(0))),
            "forecast_margin_pct": _d(fm / contract * 100) if contract else "0.00",
            "budget_margin_pct": _d(bm / contract * 100) if contract else "0.00",
            "receivables": _d(receivable),
            "projects_at_risk": sum(1 for p in active if p["at_risk"]),
            "open_alerts": len(alerts),
            "lost_kwh_today": _d(sum((Decimal(a["lost_kwh"]) for a in alerts), Decimal(0))),
            "bank_balance": _d(tb.get("110100", Decimal(0))),
        },
        "pipeline": pipeline,
        "projects": projs,
        "alerts": alerts[:4],
        "recent_journals": recent,
        "ledger_balanced": sum(tb.values(), Decimal(0)) == 0,
    }
