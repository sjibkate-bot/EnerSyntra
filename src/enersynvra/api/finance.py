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
