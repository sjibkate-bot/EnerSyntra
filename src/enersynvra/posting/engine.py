"""The posting engine: turns business events into balanced, immutable journals.

Fail closed: when anything is wrong (no rule, two rules, closed period, missing
amount or dimension, inactive account, imbalance) nothing is posted, nothing
goes to a suspense account, and the event lands in the exception queue with a
reason code for a person to resolve.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from types import MappingProxyType
from typing import Callable, Iterable

from .chart import ChartOfAccounts, PeriodCalendar
from .errors import (
    EmptyJournal,
    IdempotencyConflict,
    InvalidAccount,
    MissingAmount,
    MissingDimension,
    PeriodClosed,
    PostingError,
    ReversalError,
    Unbalanced,
)
from .ledger import InMemoryLedger, Ledger
from .models import Journal, JournalLine, PostingEvent, PostingRule, Side
from .money import ZERO
from .rules import RuleBook


class Outcome(str, Enum):
    POSTED = "posted"
    NON_POSTING = "non_posting"  # recognised event with no GL effect, e.g. PO approval
    DUPLICATE = "duplicate"  # same event retried: the original result is returned


@dataclass(frozen=True)
class PostingResult:
    outcome: Outcome
    journal: Journal | None
    rule: PostingRule | None


@dataclass(frozen=True)
class QueuedException:
    event: PostingEvent
    code: str
    message: str
    at: datetime


@dataclass
class ExceptionQueue:
    items: list[QueuedException] = field(default_factory=list)

    def add(self, event: PostingEvent, error: PostingError, at: datetime) -> None:
        self.items.append(QueuedException(event, error.code, error.message, at))

    def codes(self) -> list[str]:
        return [i.code for i in self.items]


@dataclass(frozen=True)
class Draft:
    """Journal lines a rule produces for an event, before validation and posting."""

    rule: PostingRule
    lines: tuple[JournalLine, ...]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PostingEngine:
    def __init__(
        self,
        chart: ChartOfAccounts,
        rules: RuleBook,
        periods: PeriodCalendar | None = None,
        ledger: Ledger | None = None,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self.chart = chart
        self.rules = rules
        self.periods = periods or PeriodCalendar()
        self.ledger: Ledger = ledger or InMemoryLedger()
        self.exceptions = ExceptionQueue()
        self.clock = clock

    # ---- building (shared with the simulator) -----------------------------------------------

    def build(self, event: PostingEvent, include_drafts: Iterable[tuple[str, int]] = ()) -> Draft:
        """Resolve the rule and generate journal lines. Raises PostingError; stores nothing."""
        if event.company != self.chart.company:
            raise InvalidAccount(f"event company {event.company} has no chart here ({self.chart.company})")
        rule = self.rules.resolve(event, include_drafts)
        if rule.non_posting:
            return Draft(rule, ())
        missing_dims = sorted(d for d in rule.required_dimensions if not event.dimensions.get(d))
        if missing_dims:
            raise MissingDimension(f"{rule.label} requires dimensions {missing_dims} on {event.event_key}")

        lines: list[JournalLine] = []
        for rl in rule.lines:
            if rl.amount_key not in event.amounts:
                raise MissingAmount(f"{rule.label} needs amount '{rl.amount_key}', event {event.event_key} has {sorted(event.amounts)}")
            amount = event.amounts[rl.amount_key]
            if amount == ZERO:
                continue  # e.g. no withholding on this bill: the line is simply not needed
            side = rl.side
            if amount < ZERO:  # a negative amount (e.g. favourable variance) posts on the other side
                side, amount = side.flipped(), -amount
            code = self._account_for(rl.account.code, rl.account.from_attribute, event, rule)
            lines.append(JournalLine(len(lines) + 1, code, side, amount, MappingProxyType(dict(event.dimensions)), rl.memo))
        return Draft(rule, tuple(lines))

    def _account_for(self, code: str | None, attr: str | None, event: PostingEvent, rule: PostingRule) -> str:
        if code is None:
            assert attr is not None
            code = event.attributes.get(attr)
            if not code:
                raise InvalidAccount(f"{rule.label} takes its account from attribute '{attr}', missing on {event.event_key}")
        self.chart.require_postable(code)
        return code

    def validate(self, event: PostingEvent, draft: Draft) -> None:
        if not self.periods.is_open(event.company, event.event_date):
            raise PeriodClosed(f"period {event.event_date:%Y-%m} is closed for {event.company}")
        if draft.rule.non_posting:
            return
        if not draft.lines:
            raise EmptyJournal(f"{draft.rule.label} produced no non-zero lines for {event.event_key}")
        dr = sum((ln.amount for ln in draft.lines if ln.side is Side.DEBIT), ZERO)
        cr = sum((ln.amount for ln in draft.lines if ln.side is Side.CREDIT), ZERO)
        if dr != cr:
            raise Unbalanced(f"{draft.rule.label} on {event.event_key}: debit {dr} != credit {cr}")

    # ---- posting ------------------------------------------------------------------------------

    def post(self, event: PostingEvent, by: str) -> PostingResult:
        seen = self.ledger.processed(event.event_key)
        if seen is not None:
            if seen.fingerprint != event.fingerprint():
                err = IdempotencyConflict(f"event key {event.event_key} was already used for a different event")
                self.exceptions.add(event, err, self.clock())
                raise err
            journal = self.ledger.journal(seen.journal_id) if seen.journal_id else None
            return PostingResult(Outcome.DUPLICATE, journal, None)

        try:
            draft = self.build(event)
            self.validate(event, draft)
        except PostingError as err:
            self.exceptions.add(event, err, self.clock())
            raise

        if draft.rule.non_posting:
            self.ledger.record(None, event.event_key, event.fingerprint())
            return PostingResult(Outcome.NON_POSTING, None, draft.rule)

        journal = Journal(
            journal_id=self.ledger.next_journal_id(event.company),
            company=event.company,
            journal_date=event.event_date,
            event_key=event.event_key,
            event_type=event.event_type,
            source_document=event.source_document,
            rule_id=draft.rule.rule_id,
            rule_version=draft.rule.version,
            lines=draft.lines,
            posted_by=by,
            posted_at=self.clock(),
        )
        assert journal.is_balanced  # validated above; belt and braces
        self.ledger.record(journal, event.event_key, event.fingerprint())
        return PostingResult(Outcome.POSTED, journal, draft.rule)

    # ---- reversal -------------------------------------------------------------------------

    def reverse(self, journal_id: str, on: date, by: str, reason: str) -> Journal:
        """Post the exact mirror of an existing journal.

        Uses the original journal's accounts and amounts, not today's rules, so a
        rule changed since then cannot distort the correction.
        """
        if not reason.strip():
            raise ReversalError("a reversal needs a reason")
        if not self.ledger.has_journal(journal_id):
            raise ReversalError(f"journal {journal_id} does not exist")
        original = self.ledger.journal(journal_id)
        if original.reverses:
            raise ReversalError(f"{journal_id} is itself a reversal; post a new event instead")
        if self.ledger.reversed_by(journal_id):
            raise ReversalError(f"{journal_id} was already reversed by {self.ledger.reversed_by(journal_id)}")
        if on < original.journal_date:
            raise ReversalError("a reversal cannot be dated before the journal it reverses")
        if not self.periods.is_open(original.company, on):
            raise PeriodClosed(f"period {on:%Y-%m} is closed for {original.company}")
        lines = tuple(
            JournalLine(ln.line_no, ln.account, ln.side.flipped(), ln.amount, ln.dimensions, f"Reversal of {journal_id}")
            for ln in original.lines
        )
        reversal = Journal(
            journal_id=self.ledger.next_journal_id(original.company),
            company=original.company,
            journal_date=on,
            event_key=f"REVERSAL:{journal_id}",
            event_type=f"{original.event_type}_REVERSED",
            source_document=original.source_document,
            rule_id=original.rule_id,
            rule_version=original.rule_version,
            lines=lines,
            posted_by=by,
            posted_at=self.clock(),
            reverses=journal_id,
            reason=reason,
        )
        self.ledger.record(reversal, reversal.event_key, reversal.event_key)
        return reversal

    def trial_balance_total(self, company: str) -> Decimal:
        return sum(self.ledger.trial_balance(company).values(), ZERO)
