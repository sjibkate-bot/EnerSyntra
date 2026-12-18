"""Duty holders, and business-rule changes that wait for the CEO.

An administrator can propose a change to the quotation policy or to who holds each duty. If a CEO is
assigned and the administrator is not the CEO, the change waits until the CEO approves it. Without a CEO
(a company still setting up) or when the CEO makes the change, it applies at once. Either way it is audited.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable
from typing import Any

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import tenant_config
from .approvals import DUTIES, Holder
from .auth import Principal

AREAS = {"quotations": "Quotation policy", "approvers": "Approvers", "procurement": "Purchase approvals"}


def holders(s: Session) -> dict[str, Holder]:
    rows = s.execute(text(
        "SELECT d.duty, u.email, u.full_name, du.email AS d_email, du.full_name AS d_name, d.delegate_until "
        "FROM duty_holders d JOIN users u ON u.id = d.user_id LEFT JOIN users du ON du.id = d.delegate_user_id WHERE u.active"))
    return {r.duty: Holder(r.email, r.full_name, r.d_email, r.d_name, r.delegate_until) for r in rows}


def holders_json(s: Session) -> list[dict[str, Any]]:
    rows = {r.duty: r for r in s.execute(text(
        "SELECT d.duty, d.user_id, u.full_name, d.delegate_user_id, du.full_name AS d_name, d.delegate_until "
        "FROM duty_holders d JOIN users u ON u.id = d.user_id LEFT JOIN users du ON du.id = d.delegate_user_id"))}
    out = []
    for duty, label in DUTIES.items():
        r = rows.get(duty)
        out.append({"duty": duty, "label": label, "user_id": str(r.user_id) if r else None, "user_name": r.full_name if r else None,
                    "delegate_user_id": str(r.delegate_user_id) if r and r.delegate_user_id else None,
                    "delegate_name": r.d_name if r else None,
                    "delegate_until": r.delegate_until.isoformat() if r and r.delegate_until else None})
    return out


def write_holders(s: Session, value: list[dict[str, Any]], by: str) -> None:
    s.execute(text("DELETE FROM duty_holders"))
    for h in value:
        if not h.get("user_id"):
            continue
        s.execute(text(
            "INSERT INTO duty_holders (tenant_id, duty, user_id, delegate_user_id, delegate_until, updated_by) "
            "VALUES (current_setting('app.tenant_id')::uuid, :d, :u, :du, :until, :by)"),
            {"d": h["duty"], "u": h["user_id"], "du": h.get("delegate_user_id") or None,
             "until": dt.date.fromisoformat(h["delegate_until"]) if h.get("delegate_until") else None, "by": by})


def pending(s: Session, area: str | None = None) -> list[dict[str, Any]]:
    rows = s.execute(text(
        "SELECT pc.id, pc.area, pc.summary, pc.proposed_by, pc.proposed_at, u.full_name FROM policy_changes pc "
        "LEFT JOIN users u ON u.email = pc.proposed_by WHERE pc.status = 'pending' AND (CAST(:a AS text) IS NULL OR pc.area = :a) "
        "ORDER BY pc.proposed_at"), {"a": area})
    return [{"id": str(r.id), "area": r.area, "area_label": AREAS[r.area], "summary": r.summary,
             "proposed_by": r.full_name or r.proposed_by, "proposed_at": r.proposed_at.isoformat()} for r in rows]


def apply_or_propose(s: Session, admin: Principal, area: str, value: Any, summary: str,
                     apply: Callable[[Session, Any, str], None]) -> dict[str, Any]:
    """Apply now when there is no CEO or the CEO is making the change; otherwise wait for the CEO."""
    ceo = holders(s).get("ceo")
    if ceo is None or ceo.email == admin.email:
        apply(s, value, admin.email)
        how = "no CEO is assigned yet" if ceo is None else "made by the CEO"
        tenant_config.audit(s, admin.email, admin.full_name, area, AREAS[area], f"{summary} (applied at once: {how})")
        return {"status": "applied", "message": "Saved."}
    if s.execute(text("SELECT 1 FROM policy_changes WHERE area = :a AND status = 'pending'"), {"a": area}).first():
        raise HTTPException(409, f"A change to {AREAS[area].lower()} is already waiting for the CEO. Withdraw it first, or wait for the decision.")
    s.execute(text("INSERT INTO policy_changes (tenant_id, area, summary, proposed, proposed_by) "
                   "VALUES (current_setting('app.tenant_id')::uuid, :a, :s, CAST(:p AS jsonb), :by)"),
              {"a": area, "s": summary, "p": json.dumps(value), "by": admin.email})
    tenant_config.audit(s, admin.email, admin.full_name, area, AREAS[area], f"Proposed, waiting for the CEO: {summary}")
    return {"status": "pending", "message": f"Sent to {ceo.name} (CEO) for approval. It takes effect once approved."}
