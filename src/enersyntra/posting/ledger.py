"""Append-only journal store and balance queries.

This in-memory store defines the contract; the PostgreSQL implementation
(Phase 1) keeps the same behaviour with a unique index on ``event_key`` and
journal + lines written in one transaction.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable, Mapping, Protocol

from .models import Journal

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class ProcessedEvent:
    event_key: str
    fingerprint: str
    journal_id: str | None  # None for non-posting events (e.g. PO approval = commitment only)


class Ledger(Protocol):
    """What the posting engine needs from a journal store (in-memory or PostgreSQL)."""

    def next_journal_id(self, company: str) -> str: ...
    def record(self, journal: Journal | None, event_key: str, fingerprint: str) -> None: ...
    def processed(self, event_key: str) -> ProcessedEvent | None: ...
    def journal(self, journal_id: str) -> Journal: ...
    def has_journal(self, journal_id: str) -> bool: ...
    def reversed_by(self, journal_id: str) -> str | None: ...
    def journals(self, company: str | None = None) -> list[Journal]: ...
    def trial_balance(self, company: str) -> dict[str, Decimal]: ...


class InMemoryLedger:
    def __init__(self) -> None:
        self._journals: dict[str, Journal] = {}
        self._order: list[str] = []
        self._events: dict[str, ProcessedEvent] = {}
        self._reversed_by: dict[str, str] = {}
        self._seq: defaultdict[str, int] = defaultdict(int)

    # ---- writes (append only) ----------------------------------------------------

    def next_journal_id(self, company: str) -> str:
        self._seq[company] += 1
        return f"JE-{company}-{self._seq[company]:06d}"

    def record(self, journal: Journal | None, event_key: str, fingerprint: str) -> None:
        """Store a journal and its processed-event marker together (one transaction in Postgres)."""
        if event_key in self._events:
            raise RuntimeError(f"event {event_key} already recorded")  # guarded by the engine
        if journal is not None:
            if journal.journal_id in self._journals:
                raise RuntimeError(f"journal {journal.journal_id} exists")
            self._journals[journal.journal_id] = journal
            self._order.append(journal.journal_id)
            if journal.reverses:
                self._reversed_by[journal.reverses] = journal.journal_id
        self._events[event_key] = ProcessedEvent(event_key, fingerprint, journal.journal_id if journal else None)

    # ---- reads ----------------------------------------------------------------

    def processed(self, event_key: str) -> ProcessedEvent | None:
        return self._events.get(event_key)

    def journal(self, journal_id: str) -> Journal:
        return self._journals[journal_id]

    def has_journal(self, journal_id: str) -> bool:
        return journal_id in self._journals

    def reversed_by(self, journal_id: str) -> str | None:
        return self._reversed_by.get(journal_id)

    def journals(self, company: str | None = None) -> list[Journal]:
        return [self._journals[j] for j in self._order if company is None or self._journals[j].company == company]

    def trial_balance(self, company: str) -> dict[str, Decimal]:
        """Net balance per account, debit positive. Sums to zero when every journal balances."""
        tb: defaultdict[str, Decimal] = defaultdict(lambda: ZERO)
        for j in self.journals(company):
            for ln in j.lines:
                tb[ln.account] += ln.signed
        return dict(sorted(tb.items()))

    def balance(self, company: str, account: str, dimensions: Mapping[str, str] | None = None) -> Decimal:
        """Balance of one account, optionally filtered by dimensions (e.g. a project)."""
        want = dict(dimensions or {})
        total = ZERO
        for j in self.journals(company):
            for ln in j.lines:
                if ln.account == account and all(ln.dimensions.get(k) == v for k, v in want.items()):
                    total += ln.signed
        return total

    def lines_for(self, company: str, accounts: Iterable[str]) -> list[tuple[Journal, int]]:
        wanted = set(accounts)
        return [(j, ln.line_no) for j in self.journals(company) for ln in j.lines if ln.account in wanted]
