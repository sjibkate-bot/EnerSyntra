"""The roles a company can give its users: the six built-in roles plus its own custom roles.

Built-in roles are defined in code (access.ROLES) and cannot be changed. A custom role
is a named set of module levels that an administrator defines once in Settings and can
give to many people. Custom roles never include Settings: only the built-in Admin role
can open it. A custom role is never deleted, only archived, so old users and the change
history can always name it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Mapping

from sqlalchemy import text
from sqlalchemy.orm import Session

from .access import LEVEL_RANK, MODULE_LABELS, ROLE_DEFAULTS, ROLES


@dataclass(frozen=True)
class RoleDef:
    key: str
    label: str
    description: str
    defaults: dict[str, str]
    builtin: bool
    active: bool = True
    created_by: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_admin(self) -> bool:
        return self.key == "admin"


BUILTIN: dict[str, RoleDef] = {k: RoleDef(k, label, d, dict(ROLE_DEFAULTS[k]), True) for k, label, d in ROLES}


def catalog(s: Session) -> dict[str, RoleDef]:
    """Built-in roles first, then the company's custom roles by name. Cached for the transaction."""
    cached = s.info.get("roles")
    if isinstance(cached, dict):
        return cached
    out = dict(BUILTIN)
    for key, label, desc, defaults, active, by in s.execute(text(
            "SELECT key, label, description, defaults, active, created_by FROM tenant_roles ORDER BY lower(label)")):
        levels = defaults if isinstance(defaults, dict) else json.loads(defaults)
        out[key] = RoleDef(key, label, desc, {m: levels.get(m, "none") for m in MODULE_LABELS}, False, active, by)
    s.info["roles"] = out
    return out


def forget(s: Session) -> None:
    s.info.pop("roles", None)


def get(s: Session, key: str) -> RoleDef:
    """A role that a user already has. Unknown keys (which the database prevents) get no access."""
    return catalog(s).get(key) or RoleDef(key, key, "", {m: "none" for m in MODULE_LABELS}, False, False)


def effective(role: RoleDef, overrides: Mapping[str, str] | None = None) -> dict[str, str]:
    """Module levels for a user: the role's levels unless overridden. Admin always has everything."""
    if role.is_admin:
        return {m: "manage" for m in MODULE_LABELS}
    levels = dict(role.defaults)
    for module, level in (overrides or {}).items():
        if module in levels and level in LEVEL_RANK:
            levels[module] = level
    return levels
