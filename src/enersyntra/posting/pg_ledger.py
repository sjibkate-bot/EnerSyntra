"""PostgreSQL journal store for the posting engine.

Same contract as ``InMemoryLedger``. The journal, its lines and the
processed-event marker are written inside the caller's transaction, so they
commit or roll back together. A unique key on (tenant, company, event_key)
makes exactly-once posting hold even under concurrent requests, and database
triggers refuse any update or delete of a posted journal.
"""

from __future__ import annotations

import json
from collections import defaultdict
from decimal import Decimal
from types import MappingProxyType
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from .ledger import ProcessedEvent
from .models import Journal, JournalLine, Side

ZERO = Decimal("0.00")


class PostgresLedger:
    def __init__(self, session: Session, tenant_id: UUID, company: str) -> None:
        self.s = session
        self.tenant_id = tenant_id
        self.company = company

    def _p(self, **kw: object) -> dict[str, object]:
        return {"t": str(self.tenant_id), "c": self.company, **kw}

    # ---- writes ------------------------------------------------------------------

    def next_journal_id(self, company: str) -> str:
        assert company == self.company
        n: int = self.s.execute(
            text(
                "INSERT INTO journal_counters (tenant_id, company, last_no) VALUES (:t, :c, 1) "
                "ON CONFLICT (tenant_id, company) DO UPDATE SET last_no = journal_counters.last_no + 1 "
                "RETURNING last_no"
            ),
            self._p(),
        ).scalar_one()
        return f"JE-{company}-{n:06d}"

    def record(self, journal: Journal | None, event_key: str, fingerprint: str) -> None:
        if journal is not None:
            self.s.execute(
                text(
                    "INSERT INTO journals (tenant_id, company, journal_id, journal_date, event_key, event_type, "
                    "source_document, rule_id, rule_version, posted_by, posted_at, reverses, reason) VALUES "
                    "(:t, :c, :j, :d, :k, :et, :src, :rid, :rv, :by, :at, :rev, :reason)"
                ),
                self._p(j=journal.journal_id, d=journal.journal_date, k=journal.event_key, et=journal.event_type,
                        src=journal.source_document, rid=journal.rule_id, rv=journal.rule_version,
                        by=journal.posted_by, at=journal.posted_at, rev=journal.reverses, reason=journal.reason),
            )
            for ln in journal.lines:
                self.s.execute(
                    text(
                        "INSERT INTO journal_lines (tenant_id, company, journal_id, line_no, account, side, amount, "
                        "dimensions, memo) VALUES (:t, :c, :j, :n, :a, :side, :amt, CAST(:dims AS jsonb), :memo)"
                    ),
                    self._p(j=journal.journal_id, n=ln.line_no, a=ln.account, side=ln.side.value, amt=ln.amount,
                            dims=json.dumps(dict(ln.dimensions)), memo=ln.memo),
                )
        self.s.execute(
            text(
                "INSERT INTO processed_events (tenant_id, company, event_key, fingerprint, journal_id) "
                "VALUES (:t, :c, :k, :f, :j)"
            ),
            self._p(k=event_key, f=fingerprint, j=journal.journal_id if journal else None),
        )

    # ---- reads -------------------------------------------------------------------

    def processed(self, event_key: str) -> ProcessedEvent | None:
        row = self.s.execute(
            text("SELECT event_key, fingerprint, journal_id FROM processed_events "
                 "WHERE tenant_id = :t AND company = :c AND event_key = :k"),
            self._p(k=event_key),
        ).first()
        return ProcessedEvent(row[0], row[1], row[2]) if row else None

    def has_journal(self, journal_id: str) -> bool:
        return self.s.execute(
            text("SELECT 1 FROM journals WHERE tenant_id = :t AND company = :c AND journal_id = :j"),
            self._p(j=journal_id),
        ).first() is not None

    def reversed_by(self, journal_id: str) -> str | None:
        return self.s.execute(
            text("SELECT journal_id FROM journals WHERE tenant_id = :t AND company = :c AND reverses = :j"),
            self._p(j=journal_id),
        ).scalar_one_or_none()

    def journal(self, journal_id: str) -> Journal:
        found = self._load("AND j.journal_id = :j", j=journal_id)
        if not found:
            raise KeyError(journal_id)
        return found[0]

    def journals(self, company: str | None = None, limit: int | None = None) -> list[Journal]:
        return self._load("", limit=limit)

    def _load(self, where: str, limit: int | None = None, **kw: object) -> list[Journal]:
        head_sql = (
            "SELECT j.journal_id, j.journal_date, j.event_key, j.event_type, j.source_document, j.rule_id, "
            "j.rule_version, j.posted_by, j.posted_at, j.reverses, j.reason FROM journals j "
            f"WHERE j.tenant_id = :t AND j.company = :c {where} ORDER BY j.journal_id"
        )
        if limit:
            head_sql = f"SELECT * FROM ({head_sql} DESC LIMIT {int(limit)}) x ORDER BY journal_id"
        heads = self.s.execute(text(head_sql), self._p(**kw)).all()
        if not heads:
            return []
        ids = [h[0] for h in heads]
        lines: defaultdict[str, list[JournalLine]] = defaultdict(list)
        for r in self.s.execute(
            text("SELECT journal_id, line_no, account, side, amount, dimensions, memo FROM journal_lines "
                 "WHERE tenant_id = :t AND company = :c AND journal_id = ANY(:ids) ORDER BY journal_id, line_no"),
            self._p(ids=ids),
        ):
            lines[r[0]].append(JournalLine(r[1], r[2], Side(r[3]), Decimal(r[4]), MappingProxyType(dict(r[5])), r[6]))
        return [
            Journal(h[0], self.company, h[1], h[2], h[3], h[4], h[5], h[6], tuple(lines[h[0]]), h[7], h[8], h[9], h[10])
            for h in heads
        ]

    def trial_balance(self, company: str) -> dict[str, Decimal]:
        rows = self.s.execute(
            text("SELECT account, SUM(CASE WHEN side = 'debit' THEN amount ELSE -amount END) FROM journal_lines "
                 "WHERE tenant_id = :t AND company = :c GROUP BY account ORDER BY account"),
            self._p(),
        ).all()
        return {r[0]: Decimal(r[1]).quantize(Decimal("0.01")) for r in rows}

    def balance(self, account: str, dimension: str | None = None, value: str | None = None) -> Decimal:
        sql = ("SELECT COALESCE(SUM(CASE WHEN side = 'debit' THEN amount ELSE -amount END), 0) FROM journal_lines "
               "WHERE tenant_id = :t AND company = :c AND account = :a")
        params = self._p(a=account)
        if dimension:
            sql += " AND dimensions ->> :dim = :val"
            params.update(dim=dimension, val=value)
        return Decimal(self.s.execute(text(sql), params).scalar_one()).quantize(Decimal("0.01"))
