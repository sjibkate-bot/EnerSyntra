"""Core value objects of the posting engine.

Everything here is immutable. A posted journal is never edited: corrections
are new journals (reversals) that reference the original.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from types import MappingProxyType
from typing import Mapping

from .money import to_money


class AccountType(str, Enum):
    ASSET = "asset"
    LIABILITY = "liability"
    EQUITY = "equity"
    INCOME = "income"
    EXPENSE = "expense"


class Side(str, Enum):
    DEBIT = "debit"
    CREDIT = "credit"

    def flipped(self) -> "Side":
        return Side.CREDIT if self is Side.DEBIT else Side.DEBIT


class RuleStatus(str, Enum):
    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"


def _frozen(mapping: Mapping[str, object] | None) -> Mapping[str, object]:
    return MappingProxyType(dict(mapping or {}))


@dataclass(frozen=True)
class Account:
    code: str
    name: str
    type: AccountType
    active: bool = True


@dataclass(frozen=True)
class PostingEvent:
    """A business event that may affect the ledger, e.g. ``GRN_POSTED``.

    ``event_key`` is the idempotency key: the same business event retried
    must carry the same key and produces the same journal exactly once.
    """

    event_key: str
    company: str
    event_type: str
    event_date: date
    source_document: str
    amounts: Mapping[str, Decimal]
    attributes: Mapping[str, str] = field(default_factory=dict)
    dimensions: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.event_key:
            raise ValueError("event_key is required")
        object.__setattr__(self, "amounts", _frozen({k: to_money(v) for k, v in self.amounts.items()}))
        object.__setattr__(self, "attributes", _frozen(self.attributes))
        object.__setattr__(self, "dimensions", _frozen(self.dimensions))

    @classmethod
    def of(
        cls,
        event_key: str,
        company: str,
        event_type: str,
        event_date: date,
        source_document: str,
        amounts: Mapping[str, Decimal | int | str],
        attributes: Mapping[str, str] | None = None,
        dimensions: Mapping[str, str] | None = None,
    ) -> "PostingEvent":
        """Build an event from raw amounts (strings, ints or Decimals), converted with ``to_money``."""
        return cls(event_key, company, event_type, event_date, source_document,
                   {k: to_money(v) for k, v in amounts.items()}, attributes or {}, dimensions or {})

    def fingerprint(self) -> str:
        """Stable hash of the event content, used to detect a key reused for a different event."""
        payload = {
            "company": self.company,
            "event_type": self.event_type,
            "event_date": self.event_date.isoformat(),
            "source_document": self.source_document,
            "amounts": {k: str(v) for k, v in sorted(self.amounts.items())},
            "attributes": dict(sorted(self.attributes.items())),
            "dimensions": dict(sorted(self.dimensions.items())),
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class AccountRef:
    """Where a rule line posts: a fixed account code, or one named by an event attribute
    (for example the bank account chosen on a payment)."""

    code: str | None = None
    from_attribute: str | None = None

    def __post_init__(self) -> None:
        if (self.code is None) == (self.from_attribute is None):
            raise ValueError("AccountRef needs exactly one of code or from_attribute")

    def describe(self) -> str:
        return self.code if self.code is not None else f"<{self.from_attribute}>"


@dataclass(frozen=True)
class RuleLine:
    side: Side
    account: AccountRef
    amount_key: str
    memo: str = ""


@dataclass(frozen=True)
class PostingRule:
    """One version of an automatic accounting instruction.

    A rule applies to events of ``event_type`` for ``company`` whose attributes
    equal every entry in ``selectors``. Among matching rules, the highest
    ``priority`` wins, then the most selectors (most specific). A tie is an
    ambiguity and is never resolved silently.
    """

    rule_id: str
    version: int
    company: str
    event_type: str
    effective_from: date
    lines: tuple[RuleLine, ...]
    author: str
    selectors: Mapping[str, str] = field(default_factory=dict)
    priority: int = 0
    required_dimensions: frozenset[str] = frozenset()
    non_posting: bool = False
    description: str = ""
    status: RuleStatus = RuleStatus.DRAFT
    approved_by: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "selectors", _frozen(self.selectors))
        object.__setattr__(self, "lines", tuple(self.lines))
        object.__setattr__(self, "required_dimensions", frozenset(self.required_dimensions))
        if self.version < 1:
            raise ValueError("rule versions start at 1")
        if self.non_posting and self.lines:
            raise ValueError("a non-posting rule cannot have lines")
        if not self.non_posting and len(self.lines) < 2:
            raise ValueError("a posting rule needs at least one debit and one credit line")

    @property
    def specificity(self) -> int:
        return len(self.selectors)

    def matches(self, event: PostingEvent) -> bool:
        return (
            self.company == event.company
            and self.event_type == event.event_type
            and all(event.attributes.get(k) == v for k, v in self.selectors.items())
        )

    @property
    def label(self) -> str:
        return f"{self.rule_id} v{self.version}"


@dataclass(frozen=True)
class JournalLine:
    line_no: int
    account: str
    side: Side
    amount: Decimal
    dimensions: Mapping[str, str]
    memo: str = ""

    @property
    def signed(self) -> Decimal:
        """Debit positive, credit negative."""
        return self.amount if self.side is Side.DEBIT else -self.amount


@dataclass(frozen=True)
class Journal:
    journal_id: str
    company: str
    journal_date: date
    event_key: str
    event_type: str
    source_document: str
    rule_id: str
    rule_version: int
    lines: tuple[JournalLine, ...]
    posted_by: str
    posted_at: datetime
    reverses: str | None = None
    reason: str = ""

    @property
    def total_debit(self) -> Decimal:
        return sum((ln.amount for ln in self.lines if ln.side is Side.DEBIT), Decimal("0.00"))

    @property
    def total_credit(self) -> Decimal:
        return sum((ln.amount for ln in self.lines if ln.side is Side.CREDIT), Decimal("0.00"))

    @property
    def is_balanced(self) -> bool:
        return self.total_debit == self.total_credit
