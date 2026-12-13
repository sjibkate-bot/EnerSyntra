"""Per-company settings that an administrator can change (tenant_config table).

Values are JSON. Reads fall back to the product default when a company has not
changed a setting, so new settings need no data migration.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


def get(s: Session, key: str, default: Any) -> Any:
    v = s.execute(text("SELECT value FROM tenant_config WHERE key = :k"), {"k": key}).scalar_one_or_none()
    return default if v is None else v


def put(s: Session, key: str, value: Any, by: str) -> None:
    s.execute(text(
        "INSERT INTO tenant_config (tenant_id, key, value, updated_by) "
        "VALUES (current_setting('app.tenant_id')::uuid, :k, CAST(:v AS jsonb), :by) "
        "ON CONFLICT (tenant_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now(), updated_by = EXCLUDED.updated_by"),
        {"k": key, "v": json.dumps(value), "by": by})


def audit(s: Session, actor_email: str, actor_name: str, area: str, subject: str, detail: str) -> None:
    s.execute(text(
        "INSERT INTO settings_audit (tenant_id, actor, actor_name, area, subject, detail) "
        "VALUES (current_setting('app.tenant_id')::uuid, :a, :n, :ar, :su, :d)"),
        {"a": actor_email, "n": actor_name, "ar": area, "su": subject, "d": detail})
