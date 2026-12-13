"""Posting errors. Each carries a stable code used by the exception queue."""

from __future__ import annotations


class PostingError(Exception):
    code = "POSTING_ERROR"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class RuleGap(PostingError):
    code = "RULE_GAP"


class AmbiguousRule(PostingError):
    code = "RULE_AMBIGUOUS"


class PeriodClosed(PostingError):
    code = "PERIOD_CLOSED"


class InvalidAccount(PostingError):
    code = "ACCOUNT_INVALID"


class MissingDimension(PostingError):
    code = "DIMENSION_MISSING"


class MissingAmount(PostingError):
    code = "AMOUNT_MISSING"


class Unbalanced(PostingError):
    code = "UNBALANCED"


class EmptyJournal(PostingError):
    code = "EMPTY_JOURNAL"


class IdempotencyConflict(PostingError):
    code = "IDEMPOTENCY_CONFLICT"


class ReversalError(PostingError):
    code = "REVERSAL_INVALID"


class GovernanceError(Exception):
    """Rule-change governance violations (maker-checker, versioning). Not queued:
    these are refused to the person making the change."""
