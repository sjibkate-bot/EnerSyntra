"""Request dependencies: the authenticated principal, its access, and a tenant-scoped transaction.

The token only proves who the user is. Role, module access and whether the account
is still active are read from the database on every request, so a change made in
Settings (a new role, lowered access, a deactivated user) applies immediately.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterator

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..platform import db
from ..platform import roles
from ..platform.access import LEVEL_LABELS, MODULE_LABELS, allows
from ..platform.auth import Principal, read_token

_bearer = HTTPBearer(auto_error=False)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> Principal:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    try:
        return read_token(creds.credentials)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has expired. Sign in again.") from None
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.") from None


@dataclass(frozen=True)
class UserContext:
    principal: Principal          # with the role as it is now, not as it was at sign-in
    levels: dict[str, str]
    must_change_password: bool

    @property
    def is_admin(self) -> bool:
        return self.principal.role == "admin"


def load_context(s: Session, p: Principal) -> UserContext | None:
    row = s.execute(text("SELECT email, full_name, role, active, must_change_password FROM users WHERE id = :i"),
                    {"i": p.user_id}).first()
    if not row or not row[3]:
        return None
    overrides: dict[str, str] = dict(s.execute(text("SELECT module, level FROM user_module_access WHERE user_id = :i"),
                               {"i": p.user_id}).all())
    principal = Principal(p.user_id, p.tenant_id, row[0], row[1], row[2])
    return UserContext(principal, roles.effective(roles.get(s, row[2]), overrides), bool(row[4]))


def user_context(p: Principal = Depends(current_user)) -> UserContext:
    with db.tenant_session(p.tenant_id) as s:
        ctx = load_context(s, p)
    if ctx is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your account is no longer active. Ask your administrator.")
    return ctx


def signed_in(ctx: UserContext = Depends(user_context)) -> Principal:
    """Any active user who has set their own password."""
    if ctx.must_change_password:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            {"code": "password_change_required", "message": "Set a new password to continue."})
    return ctx.principal


def tenant_db(ctx: UserContext = Depends(user_context)) -> Iterator[Session]:
    with db.tenant_session(ctx.principal.tenant_id) as s:
        yield s


def require_access(module: str, minimum: str = "view") -> Callable[..., Principal]:
    def check(ctx: UserContext = Depends(user_context), _: Principal = Depends(signed_in)) -> Principal:
        if not allows(ctx.levels, module, minimum):
            need = "see" if minimum == "view" else "change" if minimum == "edit" else "manage"
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                f"You do not have access to {need} {MODULE_LABELS[module]}. "
                                f"This needs {LEVEL_LABELS[minimum]} access; ask your administrator.")
        return ctx.principal

    return check


def require_admin(ctx: UserContext = Depends(user_context), _: Principal = Depends(signed_in)) -> Principal:
    if not ctx.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an administrator can open Settings.")
    return ctx.principal
