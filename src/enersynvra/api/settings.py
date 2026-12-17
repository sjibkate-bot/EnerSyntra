"""Settings: users and their access, company profile, sales setup, change history. Admin only.

Every change is written to settings_audit in the same transaction, so the history
can never disagree with what was saved.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import secrets
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..commercial import policy as quote_policy
from ..commercial import pricing
from ..commercial import visibility
from ..engineering import checklist as survey_checklist
from ..platform import approval_store, approvals, branding
from ..crm import pipeline, setup
from ..platform import tenant_config
from ..platform import roles as catalog
from ..platform.access import LEVEL_HELP, LEVEL_LABELS, LEVELS, MODULE_LABELS, MODULES
from ..platform.auth import Principal, hash_password
from .deps import require_admin, tenant_db

router = APIRouter(prefix="/api/settings", tags=["settings"])
RoleKey = str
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

def _role_json(s: Session, r: catalog.RoleDef, users: dict[str, int]) -> dict[str, Any]:
    return {"key": r.key, "label": r.label, "description": r.description, "builtin": r.builtin, "active": r.active,
            "defaults": catalog.effective(r), "users": users.get(r.key, 0), "is_admin": r.is_admin}


def _role_counts(s: Session) -> dict[str, int]:
    return {k: int(n) for k, n in s.execute(text("SELECT role, count(*) FROM users WHERE active GROUP BY role"))}


@router.get("/roles")
def roles_info(_: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    counts = _role_counts(s)
    return {
        "roles": [_role_json(s, r, counts) for r in catalog.catalog(s).values()],
        "modules": [{"key": k, "label": label} for k, label in MODULES],
        "levels": [{"key": k, "label": LEVEL_LABELS[k], "help": LEVEL_HELP[k]} for k in LEVELS],
    }


# ---- users ---------------------------------------------------------------------------------

def _overrides(s: Session) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for uid, module, level in s.execute(text("SELECT user_id, module, level FROM user_module_access")):
        out.setdefault(str(uid), {})[module] = level
    return out


def _user_json(s: Session, r: Any, overrides: dict[str, str]) -> dict[str, Any]:
    role = catalog.get(s, r.role)
    own = {} if role.is_admin else {m: lvl for m, lvl in overrides.items() if lvl != role.defaults[m]}
    return {
        "id": str(r.id), "email": r.email, "full_name": r.full_name, "role": role.key, "role_label": role.label,
        "role_builtin": role.builtin,
        "active": r.active, "must_change_password": r.must_change_password,
        "last_sign_in_at": r.last_sign_in_at.isoformat() if r.last_sign_in_at else None,
        "created_at": r.created_at.isoformat(),
        "access": catalog.effective(role, own), "overrides": own,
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
    return [_user_json(s, r, ov.get(str(r.id), {})) for r in rows]


@router.get("/users/{user_id}")
def get_user(user_id: UUID, _: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _user_json(s, _get_user(s, user_id), _overrides(s).get(str(user_id), {}))


class InviteIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=254)
    role: RoleKey = Field(min_length=2, max_length=44)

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
    _check_role(s, body.role)
    password = _temporary_password()
    try:
        with s.begin_nested():
            uid: UUID = s.execute(text(
                "INSERT INTO users (tenant_id, email, full_name, role, password_hash, must_change_password) "
                "VALUES (current_setting('app.tenant_id')::uuid, :e, :n, :r, :h, true) RETURNING id"),
                {"e": body.email, "n": body.full_name, "r": body.role, "h": hash_password(password)}).scalar_one()
    except IntegrityError:
        raise HTTPException(409, "This email address already has an account.") from None
    _audit(s, admin, "users", body.full_name, f"Added {body.email} as {catalog.get(s, body.role).label}")
    return {"user": _user_json(s, _get_user(s, uid), {}), "temporary_password": password}


class UserPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    role: RoleKey | None = Field(default=None, min_length=2, max_length=44)
    active: bool | None = None
    # A module set to null goes back to the role's default.
    access: dict[str, Level | None] | None = None

    @field_validator("access")
    @classmethod
    def _modules(cls, v: dict[str, str | None] | None) -> dict[str, str | None] | None:
        if v and (bad := [m for m in v if m not in MODULE_LABELS]):
            raise ValueError(f"Unknown module: {', '.join(bad)}.")
        return v


def _check_role(s: Session, key: str, current: str | None = None) -> None:
    """A user can be given any built-in role or an active custom role (or keep the one they have)."""
    if key == current:
        return
    r = catalog.catalog(s).get(key)
    if r is None:
        raise HTTPException(422, "Choose a role from the list.")
    if not r.active:
        raise HTTPException(422, f"The role {r.label} is archived. Restore it in Settings, Roles, or choose another role.")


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
        _check_role(s, body.role, current=u.role)
        role = body.role
        s.execute(text("UPDATE users SET role = :r WHERE id = :i"), {"r": role, "i": user_id})
        changes.append(f"Role changed from {catalog.get(s, u.role).label} to {catalog.get(s, role).label}")
        if role == "admin":
            s.execute(text("DELETE FROM user_module_access WHERE user_id = :i"), {"i": user_id})
    if body.active is not None and body.active != u.active:
        s.execute(text("UPDATE users SET active = :a WHERE id = :i"), {"a": body.active, "i": user_id})
        changes.append("Reactivated" if body.active else "Deactivated; can no longer sign in")
    if body.access is not None and role != "admin":
        current = _overrides(s).get(str(user_id), {})
        rd = catalog.get(s, role)
        for module, level in body.access.items():
            before = catalog.effective(rd, current)[module]
            if level is None or level == rd.defaults[module]:
                s.execute(text("DELETE FROM user_module_access WHERE user_id = :i AND module = :m"), {"i": user_id, "m": module})
                after = rd.defaults[module]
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
    return _user_json(s, _get_user(s, user_id), _overrides(s).get(str(user_id), {}))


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


# ---- export from business intelligence ------------------------------------------------------
# Which roles may download Business intelligence as Excel or PDF. Admin always may. An export holds only
# what the person can already see on screen, so cost masking and module access still apply.

EXPORT_KEY = "bi.export_roles"


def export_roles(s: Session) -> list[str]:
    keys = tenant_config.get(s, EXPORT_KEY, [])
    return [k for k in keys if isinstance(k, str)]


class ExportRolesIn(BaseModel):
    roles: list[str] = Field(default_factory=list, max_length=50)


@router.get("/export-roles")
def get_export_roles(_: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return {"roles": export_roles(s)}


@router.put("/export-roles")
def put_export_roles(body: ExportRolesIn, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    cat = catalog.catalog(s)
    unknown = [k for k in body.roles if k not in cat]
    if unknown:
        raise HTTPException(422, "One of those roles no longer exists. Reload the page and try again.")
    keys = sorted({k for k in body.roles if k != "admin"})
    before = set(export_roles(s))
    tenant_config.put(s, EXPORT_KEY, keys, admin.email)
    added = [cat[k].label for k in keys if k not in before]
    removed = [cat[k].label for k in before if k not in keys and k in cat]
    if added or removed:
        parts = ([f"May now export: {', '.join(added)}"] if added else []) + ([f"May no longer export: {', '.join(removed)}"] if removed else [])
        _audit(s, admin, "roles", "Export from Business intelligence", "; ".join(parts) + ".")
    return {"roles": keys}


# ---- feedback (what testers sent) ---------------------------------------------------------------

@router.get("/feedback")
def list_feedback(_: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    rows = s.execute(text("SELECT id, user_name, user_email, kind, message, page, screen, status, created_at FROM feedback "
                          "ORDER BY created_at DESC LIMIT 500"))
    return [{"id": str(r[0]), "by": r[1], "email": r[2], "kind": r[3], "message": r[4], "page": r[5], "screen": r[6],
             "status": r[7], "at": r[8].isoformat()} for r in rows]


class FeedbackStatusIn(BaseModel):
    status: Literal["new", "seen", "done"]


@router.put("/feedback/{fid}")
def set_feedback_status(fid: UUID, body: FeedbackStatusIn, _: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    n = s.execute(text("UPDATE feedback SET status = :s WHERE id = :i RETURNING id"), {"s": body.status, "i": str(fid)}).first()
    if not n:
        raise HTTPException(404, "Feedback not found.")
    return {"id": str(fid), "status": body.status}


# ---- custom roles --------------------------------------------------------------------------

class RoleIn(BaseModel):
    label: str = Field(min_length=2, max_length=60)
    description: str = Field(default="", max_length=240)
    defaults: dict[str, Level]

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Give the role a name.")
        return v

    @field_validator("defaults")
    @classmethod
    def _defaults(cls, v: dict[str, str]) -> dict[str, str]:
        if set(v) != set(MODULE_LABELS):
            raise ValueError("Set an access level for every module.")
        if all(lvl == "none" for lvl in v.values()):
            raise ValueError("Give the role access to at least one module.")
        return v


def _label_free(s: Session, label: str, except_key: str | None = None) -> None:
    for r in catalog.catalog(s).values():
        if r.key != except_key and r.label.lower() == label.lower():
            raise HTTPException(409, f"There is already a role called {r.label}. Choose another name.")


def _custom(s: Session, key: str) -> catalog.RoleDef:
    r = catalog.catalog(s).get(key)
    if r is None:
        raise HTTPException(404, "Role not found.")
    if r.builtin:
        raise HTTPException(409, "Built-in roles cannot be changed. Duplicate it as a custom role instead.")
    return r


@router.post("/roles", status_code=201)
def create_role(body: RoleIn, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    _label_free(s, body.label)
    taken = set(catalog.catalog(s))
    base = "c_" + (re.sub(r"[^a-z0-9]+", "_", body.label.lower()).strip("_")[:30] or "role")
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    s.execute(text(
        "INSERT INTO tenant_roles (tenant_id, key, label, description, defaults, created_by) "
        "VALUES (current_setting('app.tenant_id')::uuid, :k, :l, :d, CAST(:df AS jsonb), :by)"),
        {"k": key, "l": body.label, "d": body.description.strip(), "df": json.dumps(body.defaults), "by": admin.email})
    catalog.forget(s)
    summary = "; ".join(f"{MODULE_LABELS[m]}: {LEVEL_LABELS[body.defaults[m]]}" for m, _ in MODULES if body.defaults[m] != "none")
    _audit(s, admin, "roles", body.label, f"Role created. {summary}")
    return _role_json(s, catalog.get(s, key), _role_counts(s))


@router.put("/roles/{key}")
def update_role(key: str, body: RoleIn, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    r = _custom(s, key)
    _label_free(s, body.label, except_key=key)
    changes: list[str] = []
    if body.label != r.label:
        changes.append(f"Renamed from {r.label} to {body.label}")
    if body.description.strip() != r.description:
        changes.append("Description changed")
    for m, _ in MODULES:
        if body.defaults[m] != r.defaults[m]:
            changes.append(f"{MODULE_LABELS[m]}: {LEVEL_LABELS[r.defaults[m]]} to {LEVEL_LABELS[body.defaults[m]]}")
    s.execute(text("UPDATE tenant_roles SET label = :l, description = :d, defaults = CAST(:df AS jsonb) WHERE key = :k"),
              {"k": key, "l": body.label, "d": body.description.strip(), "df": json.dumps(body.defaults)})
    catalog.forget(s)
    if changes:
        n = _role_counts(s).get(key, 0)
        who = f" Applies to {n} {'person' if n == 1 else 'people'} now." if n else ""
        _audit(s, admin, "roles", body.label, "; ".join(changes) + "." + who)
    return _role_json(s, catalog.get(s, key), _role_counts(s))


@router.post("/roles/{key}/archive")
def archive_role(key: str, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    r = _custom(s, key)
    n = _role_counts(s).get(key, 0)
    if n:
        raise HTTPException(409, f"{n} active {'user has' if n == 1 else 'users have'} the role {r.label}. "
                                 "Give them another role first.")
    s.execute(text("UPDATE tenant_roles SET active = false WHERE key = :k"), {"k": key})
    catalog.forget(s)
    _audit(s, admin, "roles", r.label, "Role archived; it can no longer be given to users")
    return _role_json(s, catalog.get(s, key), _role_counts(s))


@router.post("/roles/{key}/restore")
def restore_role(key: str, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    r = _custom(s, key)
    _label_free(s, r.label, except_key=key)
    s.execute(text("UPDATE tenant_roles SET active = true WHERE key = :k"), {"k": key})
    catalog.forget(s)
    _audit(s, admin, "roles", r.label, "Role restored")
    return _role_json(s, catalog.get(s, key), _role_counts(s))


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


# ---- quotation policy and approvers (changes wait for the CEO once one is assigned) ----------------

class QuotePolicyIn(BaseModel):
    default_margin_pct: str
    gst_rate: str
    validity_days: int = Field(ge=1, le=180)
    tariff_per_kwh: str
    payment_terms: list[dict[str, Any]]
    customer_note: str = Field(default="", max_length=3000)
    approval_rules: list[dict[str, Any]] = Field(min_length=1)
    cost_visibility: dict[str, str] = {}
    freight_mode: str = "included"
    freight_rate_per_kwp: str = "0"


def _visibility(s: Session, p: Any) -> list[dict[str, Any]]:
    return [{"role": r.key, "label": r.label, "level": p.cost_visibility.get(r.key) or visibility.DEFAULTS.get(r.key, "prices")}
            for r in catalog.catalog(s).values() if getattr(r, "active", True)]


def _policy_json(s: Session, p: Any) -> dict[str, Any]:
    from dataclasses import asdict
    return {**asdict(p), "approval_rules": approvals.rules_json(p.rules), "gst_rates": [pricing.plain(x) for x in pricing.GST_RATES],
            "duties": [{"key": k, "label": v} for k, v in approvals.DUTIES.items()],
            "pending": approval_store.pending(s, "quotations"), "ceo": _ceo_name(s),
            "visibility": _visibility(s, p), "visibility_levels": [{"key": k, "label": v} for k, v in visibility.LEVELS.items()],
            "freight_modes": [{"key": "included", "label": "Included in prices"}, {"key": "line", "label": "Separate line on the proposal"},
                              {"key": "actuals", "label": "At actuals, invoiced on delivery"}]}


def _ceo_name(s: Session) -> str | None:
    c = approval_store.holders(s).get("ceo")
    return c.name if c else None


@router.get("/quotations")
def get_quote_policy(_: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _policy_json(s, quote_policy.load(s))


@router.put("/quotations")
def put_quote_policy(body: QuotePolicyIn, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    before = quote_policy.load(s)
    try:
        rules = approvals.parse_rules(body.approval_rules)
        floor = approvals.floor(rules)
        start = pricing.d(body.default_margin_pct)
        if not floor <= start < Decimal("90"):
            raise pricing.PricingError(f"The starting margin should be at or above {pricing.plain(floor)}%, the highest margin in "
                                       "the approval rules, so new quotations do not need approval by default.")
        gst = pricing.d(body.gst_rate)
        if gst not in pricing.GST_RATES:
            raise pricing.PricingError("Choose a GST rate from the list.")
        if pricing.d(body.tariff_per_kwh) <= 0:
            raise pricing.PricingError("Enter a typical electricity tariff above zero.")
        terms = pricing.check_terms(body.payment_terms)
        roles_now = catalog.catalog(s)
        cv = {k: v for k, v in body.cost_visibility.items() if k in roles_now}
        if any(v not in visibility.LEVELS for v in cv.values()):
            raise pricing.PricingError("Choose what each role sees from the list.")
        cv = {**{k: x["level"] for x in _visibility(s, before) for k in [x["role"]]}, **cv}
        if body.freight_mode not in ("included", "line", "actuals"):
            raise pricing.PricingError("Choose how delivery and freight are charged by default.")
        rate = pricing.d(body.freight_rate_per_kwp or "0")
        if rate < 0:
            raise pricing.PricingError("The freight rate cannot be negative.")
    except (pricing.PricingError, approvals.ApprovalError) as err:
        raise HTTPException(422, str(err)) from None
    after = quote_policy.Policy(pricing.plain(floor), pricing.plain(start), pricing.plain(gst), body.validity_days,
                                str(pricing.d(body.tariff_per_kwh).quantize(Decimal("0.01"))), terms, body.customer_note.strip(),
                                [{k: v for k, v in r.items() if k != "describe"} for r in approvals.rules_json(rules)], cv,
                                body.freight_mode, pricing.plain(rate))
    changes = []
    labels = {"default_margin_pct": "Starting margin", "gst_rate": "Default GST rate", "freight_mode": "Freight charged",
              "freight_rate_per_kwp": "Freight estimate (₹ per kWp)",
              "validity_days": "Quotation validity (days)", "tariff_per_kwh": "Typical tariff (₹/kWh)"}
    for k, label in labels.items():
        if str(getattr(before, k)) != str(getattr(after, k)):
            suffix = "%" if k.endswith("pct") or k == "gst_rate" else ""
            changes.append(f"{label} {getattr(before, k)}{suffix} to {getattr(after, k)}{suffix}")
    if before.payment_terms != after.payment_terms:
        changes.append("Standard payment terms: " + ", ".join(f"{t['label']} {t['percent']}%" for t in terms))
    if before.customer_note != after.customer_note:
        changes.append("Standard proposal terms text changed")
    old_rules = {r.name: r for r in before.rules}
    new_rules = {r.name: r for r in rules}
    for name, r in new_rules.items():
        o = old_rules.get(name)
        steps = " then ".join(approvals.DUTIES[x] for x in r.steps)
        if o is None:
            changes.append(f"Approval rule added: {name} ({r.describe()}: {steps})")
        elif o != r:
            changes.append(f"Approval rule changed: {name} ({r.describe()}: {steps})")
    changes += [f"Approval rule removed: {n}" for n in old_rules if n not in new_rules]
    for x in _visibility(s, before):
        if cv.get(x["role"]) != x["level"]:
            changes.append(f"{x['label']} sees: {visibility.LEVELS[x['level']]} to {visibility.LEVELS[cv[x['role']]]}")
    if not changes:
        return {**_policy_json(s, before), "result": {"status": "unchanged", "message": "Nothing changed."}}
    from dataclasses import asdict
    result = approval_store.apply_or_propose(s, admin, "quotations", asdict(after), "; ".join(changes),
                                             lambda ss, v, by: quote_policy.save(ss, quote_policy.Policy(**v), by))
    return {**_policy_json(s, quote_policy.load(s)), "result": result}


class HolderIn(BaseModel):
    duty: str
    user_id: UUID | None = None
    delegate_user_id: UUID | None = None
    delegate_until: str | None = None


class ApproversIn(BaseModel):
    holders: list[HolderIn]


def _approvers_json(s: Session) -> dict[str, Any]:
    users = [{"id": str(r.id), "name": r.full_name, "email": r.email, "role": catalog.get(s, r.role).label}
             for r in s.execute(text("SELECT id, full_name, email, role FROM users WHERE active ORDER BY full_name"))]
    return {"holders": approval_store.holders_json(s), "users": users, "pending": approval_store.pending(s, "approvers"),
            "ceo": _ceo_name(s)}


@router.get("/approvers")
def get_approvers(_: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _approvers_json(s)


@router.put("/approvers")
def put_approvers(body: ApproversIn, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    names = {str(r.id): r.full_name for r in s.execute(text("SELECT id, full_name FROM users WHERE active"))}
    before = {h["duty"]: h for h in approval_store.holders_json(s)}
    value, changes = [], []
    seen: set[str] = set()
    for h in body.holders:
        if h.duty not in approvals.DUTIES or h.duty in seen:
            raise HTTPException(422, "Unknown or repeated duty.")
        seen.add(h.duty)
        label = approvals.DUTIES[h.duty]
        uid = str(h.user_id) if h.user_id else None
        did = str(h.delegate_user_id) if h.delegate_user_id else None
        for x in (uid, did):
            if x and x not in names:
                raise HTTPException(422, f"{label}: choose an active user.")
        if did and not uid:
            raise HTTPException(422, f"{label}: choose who holds the duty before choosing a stand-in.")
        if did and did == uid:
            raise HTTPException(422, f"{label}: the stand-in must be someone else.")
        until = None
        if did:
            if not h.delegate_until:
                raise HTTPException(422, f"{label}: say until when the stand-in may approve.")
            try:
                until = dt.date.fromisoformat(h.delegate_until)
            except ValueError:
                raise HTTPException(422, f"{label}: enter a valid date.") from None
            if until < dt.date.today():
                raise HTTPException(422, f"{label}: the stand-in date has already passed.")
        value.append({"duty": h.duty, "user_id": uid, "delegate_user_id": did, "delegate_until": until.isoformat() if until else None})
        b = before[h.duty]
        if b["user_id"] != uid:
            changes.append(f"{label}: {b['user_name'] or 'nobody'} to {names[uid] if uid else 'nobody'}")
        if b["delegate_user_id"] != did or b["delegate_until"] != (until.isoformat() if until else None):
            changes.append(f"{label} stand-in: " + (f"{names[did]} until {until:%d %b %Y}" if did and until else "none"))
    if not changes:
        return {**_approvers_json(s), "result": {"status": "unchanged", "message": "Nothing changed."}}
    result = approval_store.apply_or_propose(s, admin, "approvers", value, "; ".join(changes), approval_store.write_holders)
    return {**_approvers_json(s), "result": result}


@router.post("/changes/{cid}/withdraw")
def withdraw_change(cid: UUID, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    r = s.execute(text("SELECT area, summary, status FROM policy_changes WHERE id = :i"), {"i": cid}).first()
    if not r or r.status != "pending":
        raise HTTPException(409, "This change is no longer waiting.")
    s.execute(text("UPDATE policy_changes SET status = 'withdrawn', decided_by = :u, decided_at = now() WHERE id = :i"),
              {"i": cid, "u": admin.email})
    _audit(s, admin, r.area, approval_store.AREAS[r.area], f"Withdrawn before the CEO decided: {r.summary}")
    return {"status": "withdrawn"}


# ---- survey checklist (operational: audited, applies to surveys scheduled from now on) -----------

class ChecklistIn(BaseModel):
    points: list[dict[str, Any]] = Field(min_length=1, max_length=40)


@router.get("/checklist")
def get_checklist(_: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return {"points": survey_checklist.load(s)}


@router.put("/checklist")
def put_checklist(body: ChecklistIn, admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    before = survey_checklist.load(s)
    try:
        points, changes = survey_checklist.clean(before, body.points)
    except survey_checklist.ChecklistError as err:
        raise HTTPException(422, str(err)) from None
    if changes:
        tenant_config.put(s, survey_checklist.KEY, points, admin.email)
        _audit(s, admin, "engineering", "Survey checklist", "; ".join(changes))
    return {"points": points}


# ---- branding: one letterhead for every printed document --------------------------------------------

def _shown(key: str, value: str) -> str:
    """How a branding value appears in the change history; bank account numbers are masked."""
    if not value:
        return "blank"
    if key == "bank_account_number":
        return f"ending {value[-4:]}"
    if key == "bank_ifsc":
        return branding.mask_ifsc(value)
    return value.replace("\n", ", ")


def _branding_for(s: Session, admin: Principal) -> dict[str, Any]:
    # Administrators see the bank details masked unless they also hold a finance or purchase duty.
    return branding.for_viewer(branding.letterhead(s), branding.may_see_bank(s, admin.role, {}, admin.email))


@router.get("/branding")
def get_branding(admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _branding_for(s, admin)


@router.put("/branding")
def put_branding(body: dict[str, Any], admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    before = branding.load(s)
    # A masked value sent back unchanged keeps what is stored; only a newly typed number replaces it.
    body = {**body, **{k: getattr(before, k) for k in branding.BANK_FIELDS if branding.is_masked(str(body.get(k) or ""))}}
    try:
        after = branding.clean(body)
    except branding.BrandingError as err:
        raise HTTPException(422, str(err)) from None
    changes = []
    for k, label in branding.LABELS.items():
        old, new = getattr(before, k), getattr(after, k)
        if old != new:
            changes.append(f"{label}: {_shown(k, old)} to {_shown(k, new)}")
    if changes:
        branding.save(s, after, admin.email)
        _audit(s, admin, "company", "Branding", "; ".join(changes))
    return _branding_for(s, admin)


@router.post("/branding/logo")
async def upload_logo(file: UploadFile = File(...), admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    data = await file.read(branding.MAX_LOGO + 1)
    try:
        logo = branding.logo_from_bytes(data)
    except branding.BrandingError as err:
        raise HTTPException(422, str(err)) from None
    tenant_config.put(s, branding.LOGO_KEY, logo, admin.email)
    _audit(s, admin, "company", "Branding", f"Logo changed ({file.filename or 'image'}, {len(data) // 1024} KB)")
    return _branding_for(s, admin)


@router.delete("/branding/logo")
def remove_logo(admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    tenant_config.put(s, branding.LOGO_KEY, None, admin.email)
    _audit(s, admin, "company", "Branding", "Logo removed")
    return _branding_for(s, admin)
