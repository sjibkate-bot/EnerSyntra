"""Password hashing (argon2) and signed access tokens (JWT, HS256).

Keycloak / OIDC replaces token issuing in Phase 1; the rest of the app only
depends on ``Principal``, so that swap does not touch the modules.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from .config import settings

_hasher = PasswordHasher()
# Verified against when an email is unknown, so response time does not reveal which emails exist.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    tenant_id: UUID
    email: str
    full_name: str
    role: str


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


def issue_token(p: Principal) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(p.user_id),
        "tid": str(p.tenant_id),
        "email": p.email,
        "name": p.full_name,
        "role": p.role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_ttl_minutes),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


def read_token(token: str) -> Principal:
    """Raises ``jwt.PyJWTError`` if the token is invalid or expired."""
    c = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub", "tid"]})
    return Principal(UUID(c["sub"]), UUID(c["tid"]), c["email"], c["name"], c["role"])
