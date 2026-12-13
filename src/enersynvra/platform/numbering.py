"""Document numbers per company: SVY-0001, DSN-0001, INV-0001 … gap-free within a transaction."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


def next_number(s: Session, prefix: str) -> str:
    n: Any = s.execute(text(
        "INSERT INTO document_counters (tenant_id, prefix, last_no) VALUES (current_setting('app.tenant_id')::uuid, :p, 1) "
        "ON CONFLICT (tenant_id, prefix) DO UPDATE SET last_no = document_counters.last_no + 1 RETURNING last_no"),
        {"p": prefix}).scalar_one()
    return f"{prefix}-{int(n):04d}"
