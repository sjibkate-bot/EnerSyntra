"""Versioned posting rules with maker-checker approval and deterministic resolution."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Iterable

from .errors import AmbiguousRule, GovernanceError, RuleGap
from .models import PostingEvent, PostingRule, RuleStatus


class RuleBook:
    """Holds every version of every rule.

    * A new version is proposed as a draft by its author.
    * A different person approves it (maker-checker); authors cannot approve their own changes.
    * For an event, each rule contributes its latest approved version that is effective
      on the event date. Among those that match the event, the highest priority wins, then
      the most specific. A tie raises ``AmbiguousRule``; no match raises ``RuleGap``.
    """

    def __init__(self) -> None:
        self._versions: dict[tuple[str, int], PostingRule] = {}

    # ---- governance -------------------------------------------------------------

    def propose(self, rule: PostingRule) -> PostingRule:
        if rule.status is not RuleStatus.DRAFT:
            raise GovernanceError("rules enter the book as drafts")
        expected = self.latest_version(rule.rule_id) + 1
        if rule.version != expected:
            raise GovernanceError(f"{rule.rule_id}: next version must be {expected}, got {rule.version}")
        for other in self._versions.values():
            if other.rule_id == rule.rule_id and (other.company, other.event_type) != (rule.company, rule.event_type):
                raise GovernanceError(f"{rule.rule_id}: company and event type cannot change between versions")
        self._versions[(rule.rule_id, rule.version)] = rule
        return rule

    def approve(self, rule_id: str, version: int, approver: str) -> PostingRule:
        rule = self.get(rule_id, version)
        if rule.status is not RuleStatus.DRAFT:
            raise GovernanceError(f"{rule.label} is {rule.status.value}, not a draft")
        if approver == rule.author:
            raise GovernanceError(f"{rule.label}: the author ({approver}) cannot approve their own rule")
        approved = replace(rule, status=RuleStatus.APPROVED, approved_by=approver)
        self._versions[(rule_id, version)] = approved
        return approved

    def reject(self, rule_id: str, version: int, reviewer: str) -> PostingRule:
        rule = self.get(rule_id, version)
        if rule.status is not RuleStatus.DRAFT:
            raise GovernanceError(f"{rule.label} is {rule.status.value}, not a draft")
        rejected = replace(rule, status=RuleStatus.REJECTED, approved_by=reviewer)
        self._versions[(rule_id, version)] = rejected
        return rejected

    # ---- lookup ----------------------------------------------------------------

    def get(self, rule_id: str, version: int) -> PostingRule:
        try:
            return self._versions[(rule_id, version)]
        except KeyError:
            raise GovernanceError(f"unknown rule {rule_id} v{version}") from None

    def latest_version(self, rule_id: str) -> int:
        return max((v for (rid, v) in self._versions if rid == rule_id), default=0)

    def all(self) -> list[PostingRule]:
        return sorted(self._versions.values(), key=lambda r: (r.rule_id, r.version))

    def effective_rules(self, on: date, include_drafts: Iterable[tuple[str, int]] = ()) -> list[PostingRule]:
        """Per rule id, the version that governs postings dated ``on``.

        ``include_drafts`` lets the simulator test a draft as if it were approved,
        without changing what live postings use.
        """
        trial = set(include_drafts)
        by_id: dict[str, PostingRule] = {}
        for rule in self._versions.values():
            usable = rule.status is RuleStatus.APPROVED or (rule.rule_id, rule.version) in trial
            if not usable or rule.effective_from > on:
                continue
            current = by_id.get(rule.rule_id)
            if current is None or (rule.effective_from, rule.version) > (current.effective_from, current.version):
                by_id[rule.rule_id] = rule
        return list(by_id.values())

    def resolve(self, event: PostingEvent, include_drafts: Iterable[tuple[str, int]] = ()) -> PostingRule:
        matching = [r for r in self.effective_rules(event.event_date, include_drafts) if r.matches(event)]
        if not matching:
            raise RuleGap(
                f"no approved rule for {event.event_type} in {event.company} on {event.event_date} "
                f"with attributes {dict(event.attributes)}"
            )
        matching.sort(key=lambda r: (r.priority, r.specificity), reverse=True)
        best = matching[0]
        tied = [r for r in matching if (r.priority, r.specificity) == (best.priority, best.specificity)]
        if len(tied) > 1:
            names = ", ".join(sorted(r.label for r in tied))
            raise AmbiguousRule(f"{event.event_type}: rules {names} match equally; set priority or narrow selectors")
        return best
