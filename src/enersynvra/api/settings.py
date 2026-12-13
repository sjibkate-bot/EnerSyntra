"""Settings: users and their access, company profile, sales setup, change history. Admin only.

Every change is written to settings_audit in the same transaction, so the history
can never disagree with what was saved.
"""

from __future__ import annotations

import re
import secrets
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..crm import pipeline, setup
from ..platform import tenant_config
from ..platform.access import (LEVEL_HELP, LEVEL_LABELS, LEVELS, MODULE_LABELS, MODULES, ROLE_DEFAULTS, ROLE_LABELS,
                               ROLES, effective)
from ..platform.auth import Principal, hash_password
from .deps import require_admin, tenant_db

router = APIRouter(prefix="/api/settings", tags=["settings"])
Role = Literal["admin", "sales", "projects", "service", "finance", "viewer"]
Level = Literal["none", "view", "edit", "manage"]
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
GSTIN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
STATES = ("Andhra Pradesh", "Gujarat", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Rajasthan",
          "Tamil Nadu", "Telangana", "Uttar Pradesh")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def _audit(s: Session, admin: Principal, area: str, subject: str, detail: str) -> None:
    tenant_config.audit(s, admin.email, admin.full_name, area, subject, detail)


def _temporary_password() -> str:
    """Readable, 14 characters, e.g. 'kq7m-x2rp-9tdw'. Shown once to the administrator."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))


# ---- reference -----------------------------------------------------------------------------

@router.get("/roles")
def roles(_: Principal = Depends(require_admin)) -> dict[str, Any]:
    return {
        "roles": [{"key": k, "label": label, "description": d, "defaults": ROLE_DEFAULTS[k]} for k, label, d in ROLES],
        "modules": [{"key": k, "label": label} for k, label in MODULES],
        "levels": [{"key": k, "label": LEVEL_LABELS[k], "help": LEVEL_HELP[k]} for k in LEVELS],
    }


# ---- users ---------------------------------------------------------------------------------

def _overrides(s: Session) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for uid, module, level in s.execute(text("SELECT user_id, module, level FROM user_module_access")):
        out.setdefault(str(uid), {})[module] = level
    return out


def _user_json(r: Any, overrides: dict[str, str]) -> dict[str, Any]:
    role = r.role
    own = {} if role == "admin" else {m: lvl for m, lvl in overrides.items() if lvl != ROLE_DEFAULTS[role][m]}
    return {
        "id": str(r.id), "email": r.email, "full_name": r.full_name, "role": role, "role_label": ROLE_LABELS[role],
        "active": r.active, "must_change_password": r.must_change_password,
        "last_sign_in_at": r.last_sign_in_at.isoformat() if r.last_sign_in_at else None,
        "created_at": r.created_at.isoformat(),
        "access": effective(role, own), "overrides": own,
    }


USER_COLS = "id, email, full_name, role, active, must_change_password, last_sign_in_at, created_at"


def _get_user(s: Session, user_id: UUID, lock: bool = False) -> Any:
    r = s.execute(text(f"SELECT {USER_COLS} FROM users WHERE id = :i" + (" FOR UPDATE" if lock else "")),
                  {"i": user_id}).first()
    if not r:
        raise HTTPException(404, "User not found.")
    return r


@router.get("/users")
def list_users(_: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    ov = _overrides(s)
    rows = s.execute(text(f"SELECT {USER_COLS} FROM users ORDER BY active DESC, full_name")).all()
    return [_user_json(r, ov.get(str(r.id), {})) for r in rows]


@router.get("/users/{user_id}")
def get_user(user_id: UUID, _: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _user_json(_get_user(s, user_id), _overrides(s).get(str(user_id), {}))


class InviteIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=254)
    role: Role

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Enter the person's full name.")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL.match(v):
            raise ValueError("Enter a valid email address.")
        return v


@router.post("/users", status_code=201)
def invite(body: InviteIn, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    password = _temporary_password()
    try:
        with s.begin_nested():
            uid: UUID = s.execute(text(
                "INSERT INTO users (tenant_id, email, full_name, role, password_hash, must_change_password) "
                "VALUES (current_setting('app.tenant_id')::uuid, :e, :n, :r, :h, true) RETURNING id"),
                {"e": body.email, "n": body.full_name, "r": body.role, "h": hash_password(password)}).scalar_one()
    except IntegrityError:
        raise HTTPException(409, "This email address already has an account.") from None
    _audit(s, admin, "users", body.full_name, f"Added {body.email} as {ROLE_LABELS[body.role]}")
    return {"user": _user_json(_get_user(s, uid), {}), "temporary_password": password}


class UserPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    role: Role | None = None
    active: bool | None = None
    # A module set to null goes back to the role's default.
    access: dict[str, Level | None] | None = None

    @field_validator("access")
    @classmethod
    def _modules(cls, v: dict[str, str | None] | None) -> dict[str, str | None] | None:
        if v and (bad := [m for m in v if m not in MODULE_LABELS]):
            raise ValueError(f"Unknown module: {', '.join(bad)}.")
        return v


def _active_admins(s: Session) -> int:
    return int(s.execute(text("SELECT count(*) FROM users WHERE active AND role = 'admin'")).scalar_one())


@router.patch("/users/{user_id}")
def update_user(user_id: UUID, body: UserPatch, admin: Principal = Depends(require_admin),
                s: Session = Depends(tenant_db)) -> dict[str, Any]:
    u = _get_user(s, user_id, lock=True)
    changes: list[str] = []
    is_self = user_id == admin.user_id
    losing_admin = u.role == "admin" and u.active and (
        (body.role is not None and body.role != "admin") or body.active is False)
    if losing_admin and is_self:
        raise HTTPException(409, "You cannot remove your own Admin role or deactivate yourself. Ask another administrator.")
    if losing_admin and _active_admins(s) <= 1:
        raise HTTPException(409, "The company needs at least one active Admin. Make someone else Admin first.")

    if body.full_name is not None and " ".join(body.full_name.split()) != u.full_name:
        name = " ".join(body.full_name.split())
        s.execute(text("UPDATE users SET full_name = :n WHERE id = :i"), {"n": name, "i": user_id})
        changes.append(f"Name changed from {u.full_name} to {name}")
    role = u.role
    if body.role is not None and body.role != u.role:
        role = body.role
        s.execute(text("UPDATE users SET role = :r WHERE id = :i"), {"r": role, "i": user_id})
        changes.append(f"Role changed from {ROLE_LABELS[u.role]} to {ROLE_LABELS[role]}")
        if role == "admin":
            s.execute(text("DELETE FROM user_module_access WHERE user_id = :i"), {"i": user_id})
    if body.active is not None and body.active != u.active:
        s.execute(text("UPDATE users SET active = :a WHERE id = :i"), {"a": body.active, "i": user_id})
        changes.append("Reactivated" if body.active else "Deactivated; can no longer sign in")
    if body.access is not None and role != "admin":
        current = _overrides(s).get(str(user_id), {})
        for module, level in body.access.items():
            before = effective(role, current)[module]
            if level is None or level == ROLE_DEFAULTS[role][module]:
                s.execute(text("DELETE FROM user_module_access WHERE user_id = :i AND module = :m"), {"i": user_id, "m": module})
                after = ROLE_DEFAULTS[role][module]
            else:
                s.execute(text(
                    "INSERT INTO user_module_access (tenant_id, user_id, module, level) "
                    "VALUES (current_setting('app.tenant_id')::uuid, :i, :m, :l) "
                    "ON CONFLICT (user_id, module) DO UPDATE SET level = EXCLUDED.level"), {"i": user_id, "m": module, "l": level})
                after = level
            if before != after:
                changes.append(f"{MODULE_LABELS[module]}: {LEVEL_LABELS[before]} to {LEVEL_LABELS[after]}")
    if changes:
        _audit(s, admin, "users", u.full_name, "; ".join(changes))
    return _user_json(_get_user(s, user_id), _overrides(s).get(str(user_id), {}))


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: UUID, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    u = _get_user(s, user_id, lock=True)
    if not u.active:
        raise HTTPException(409, "Reactivate this user before resetting the password.")
    password = _temporary_password()
    s.execute(text("UPDATE users SET password_hash = :h, must_change_password = true WHERE id = :i"),
              {"h": hash_password(password), "i": user_id})
    _audit(s, admin, "users", u.full_name, "Password reset; a new password must be set at next sign-in")
    return {"temporary_password": password}


# ---- company -------------------------------------------------------------------------------

class CompanyIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    legal_name: str = Field(default="", max_length=200)
    gstin: str = Field(default="", max_length=15)
    state: str
    financial_year_start: str = "April"

    @field_validator("gstin")
    @classmethod
    def _gstin(cls, v: str) -> str:
        v = v.strip().upper()
        if v and not GSTIN.match(v):
            raise ValueError("Enter a valid 15-character GSTIN, or leave it blank.")
        return v

    @field_validator("state")
    @classmethod
    def _state(cls, v: str) -> str:
        if v not in STATES:
            raise ValueError("Choose a state from the list.")
        return v

    @field_validator("financial_year_start")
    @classmethod
    def _fy(cls, v: str) -> str:
        if v not in MONTHS:
            raise ValueError("Choose a month.")
        return v


def _company(s: Session) -> dict[str, Any]:
    name: str = s.execute(text("SELECT name FROM tenants")).scalar_one()
    profile = tenant_config.get(s, "company.profile", {})
    co = s.execute(text("SELECT name, gstin FROM companies WHERE code = 'IN01'")).first()
    return {"name": name, "legal_name": co[0] if co else "", "gstin": (co[1] or "") if co else "",
            "state": profile.get("state", "Maharashtra"), "financial_year_start": profile.get("financial_year_start", "April"),
            "states": list(STATES), "months": list(MONTHS)}


@router.get("/company")
def get_company(_: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _company(s)


@router.put("/company")
def put_company(body: CompanyIn, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    before = _company(s)
    name = " ".join(body.name.split())
    s.execute(text("UPDATE tenants SET name = :n"), {"n": name})
    s.execute(text("UPDATE companies SET name = :n, gstin = :g WHERE code = 'IN01'"),
              {"n": body.legal_name.strip() or name, "g": body.gstin or None})
    tenant_config.put(s, "company.profile", {"state": body.state, "financial_year_start": body.financial_year_start}, admin.email)
    after = _company(s)
    labels = {"name": "Company name", "legal_name": "Legal name", "gstin": "GSTIN", "state": "State",
              "financial_year_start": "Financial year starts"}
    changes = [f"{label}: {before[k] or 'blank'} to {after[k] or 'blank'}" for k, label in labels.items() if before[k] != after[k]]
    if changes:
        _audit(s, admin, "company", "Company profile", "; ".join(changes))
    return after


# ---- sales setup ---------------------------------------------------------------------------

class StageIn(BaseModel):
    key: str
    probability: int = Field(ge=1, le=99)


class SourceIn(BaseModel):
    key: str | None = Field(default=None, max_length=40)   # none for a new source
    label: str = Field(min_length=2, max_length=60)
    active: bool = True


class SalesIn(BaseModel):
    stages: list[StageIn]
    sources: list[SourceIn] = Field(min_length=1)
    lost_reasons: list[str] = Field(min_length=1)


def _sales(s: Session) -> dict[str, Any]:
    cfg = setup.load(s)
    return {"stages": [{"key": k, "label": pipeline.STAGE_LABELS[k], "probability": cfg.probability[k]}
                       for k in pipeline.OPEN_STAGES],
            "sources": cfg.sources, "lost_reasons": cfg.lost_reasons}


@router.get("/sales")
def get_sales(_: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _sales(s)


def _slug(label: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:30] or "source"
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


@router.put("/sales")
def put_sales(body: SalesIn, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    before = setup.load(s)
    changes: list[str] = []

    # Win chance per open stage: must rise from stage to stage, and applies to open deals in that stage now.
    prob = {x.key: x.probability for x in body.stages}
    if set(prob) != set(pipeline.OPEN_STAGES):
        raise HTTPException(422, "Give a win chance for every open stage.")
    seq = [prob[k] for k in pipeline.OPEN_STAGES]
    if any(b <= a for a, b in zip(seq, seq[1:])):
        raise HTTPException(422, "Each stage should have a higher win chance than the stage before it.")
    for k in pipeline.OPEN_STAGES:
        if prob[k] != before.probability[k]:
            s.execute(text("UPDATE opportunities SET probability = :p WHERE stage = :st"), {"p": prob[k], "st": k})
            changes.append(f"{pipeline.STAGE_LABELS[k]} win chance {before.probability[k]}% to {prob[k]}%")

    # Lead sources: existing keys keep their key; labels must be unique; at least one active.
    old = {x["key"]: x for x in before.sources}
    taken = set(old)
    sources: list[dict[str, Any]] = []
    for src in body.sources:
        label = " ".join(src.label.split())
        if src.key and src.key not in old:
            raise HTTPException(422, f"Unknown lead source: {src.key}.")
        key = src.key or _slug(label, taken)
        taken.add(key)
        sources.append({"key": key, "label": label, "active": src.active})
        if not src.key:
            changes.append(f"Lead source added: {label}")
        else:
            o = old[src.key]
            if o["label"] != label:
                changes.append(f"Lead source renamed: {o['label']} to {label}")
            if o["active"] != src.active:
                changes.append(f"Lead source {'switched on' if src.active else 'switched off'}: {label}")
    if missing := set(old) - {x["key"] for x in sources}:
        raise HTTPException(422, "Lead sources cannot be deleted because old leads use them; switch them off instead. "
                                 f"Missing: {', '.join(old[k]['label'] for k in missing)}.")
    labels = [x["label"].lower() for x in sources]
    if len(labels) != len(set(labels)):
        raise HTTPException(422, "Two lead sources have the same name.")
    if not any(x["active"] for x in sources):
        raise HTTPException(422, "Keep at least one lead source switched on.")

    reasons = [" ".join(r.split()) for r in body.lost_reasons if r.strip()]
    if not reasons:
        raise HTTPException(422, "Keep at least one lost reason.")
    if len({r.lower() for r in reasons}) != len(reasons):
        raise HTTPException(422, "Two lost reasons have the same text.")
    if any(len(r) > 80 for r in reasons):
        raise HTTPException(422, "Keep each lost reason under 80 characters.")
    added = [r for r in reasons if r not in before.lost_reasons]
    removed = [r for r in before.lost_reasons if r not in reasons]
    if added:
        changes.append("Lost reasons added: " + ", ".join(added))
    if removed:
        changes.append("Lost reasons removed: " + ", ".join(removed))

    tenant_config.put(s, setup.K_PROBABILITY, {k: prob[k] for k in pipeline.OPEN_STAGES}, admin.email)
    tenant_config.put(s, setup.K_SOURCES, sources, admin.email)
    tenant_config.put(s, setup.K_LOST, reasons, admin.email)
    setup.forget(s)
    if changes:
        _audit(s, admin, "sales", "Sales setup", "; ".join(changes))
    return _sales(s)


# ---- change history ------------------------------------------------------------------------

@router.get("/audit")
def audit(limit: int = 200, _: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    rows = s.execute(text("SELECT id, at, actor, actor_name, area, subject, detail FROM settings_audit "
                          "ORDER BY at DESC LIMIT :l"), {"l": max(1, min(limit, 500))})
    return [{"id": str(r[0]), "at": r[1].isoformat(), "actor": r[2], "actor_name": r[3], "area": r[4],
             "subject": r[5], "detail": r[6]} for r in rows]
