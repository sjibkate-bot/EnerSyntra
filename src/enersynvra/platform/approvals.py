"""Approval chains: which rules a document triggers, who must approve, in what order.

Duties (Purchase head, Finance head, CEO) are held by users, separately from the screens their role opens.
Steps always run in the fixed order below. Each step needs a different person, none of them the submitter.
If a duty in the chain has no holder, the CEO takes that step; with no CEO either, the chain cannot start.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from itertools import product
from typing import Any

DUTIES = {"purchase_head": "Purchase head", "finance_head": "Finance head", "ceo": "CEO"}
ORDER = list(DUTIES)


class ApprovalError(ValueError):
    pass


@dataclass(frozen=True)
class Rule:
    name: str
    below_margin_pct: Decimal | None
    above_value_inr: Decimal | None
    below_cost: bool
    steps: tuple[str, ...]

    def matches(self, margin_pct: Decimal, price: Decimal, has_loss_line: bool) -> bool:
        conds = []
        if self.below_margin_pct is not None:
            conds.append(margin_pct < self.below_margin_pct)
        if self.above_value_inr is not None:
            conds.append(price > self.above_value_inr)
        if self.below_cost:
            conds.append(has_loss_line)
        return bool(conds) and all(conds)

    def describe(self) -> str:
        parts = []
        if self.below_margin_pct is not None:
            parts.append(f"margin under {_plain(self.below_margin_pct)}%")
        if self.above_value_inr is not None:
            parts.append(f"price above {_rupees(self.above_value_inr)}")
        if self.below_cost:
            parts.append("a line priced below cost")
        return " and ".join(parts)


@dataclass(frozen=True)
class Holder:
    email: str
    name: str
    delegate_email: str | None = None
    delegate_name: str | None = None
    delegate_until: dt.date | None = None

    def people(self, today: dt.date) -> list[tuple[str, str]]:
        """(email, acting as) for everyone who may act for this duty today."""
        out = [(self.email, "holder")]
        if self.delegate_email and self.delegate_until and self.delegate_until >= today:
            out.append((self.delegate_email, "delegate"))
        return out


def _plain(v: Decimal) -> str:
    return f"{v.normalize():f}"


def _rupees(v: Decimal) -> str:
    """₹2 Cr, ₹50 L, ₹75,000: the way an Indian sales team says it."""
    if v >= Decimal("10000000"):
        return f"₹{_plain((v / Decimal('10000000')).quantize(Decimal('0.01')))} Cr"
    if v >= Decimal("100000"):
        return f"₹{_plain((v / Decimal('100000')).quantize(Decimal('0.01')))} L"
    return f"₹{v:,.0f}"


def _num(v: Any, what: str) -> Decimal | None:
    if v in (None, ""):
        return None
    try:
        n = Decimal(str(v).replace(",", ""))
    except Exception:
        raise ApprovalError(f"{what}: enter a number.") from None
    if n < 0:
        raise ApprovalError(f"{what} cannot be negative.")
    return n


def parse_rules(raw: list[dict[str, Any]]) -> list[Rule]:
    rules = []
    for r in raw:
        name = " ".join(str(r.get("name", "")).split())
        if not name:
            raise ApprovalError("Give every approval rule a name.")
        margin = _num(r.get("below_margin_pct"), f"{name}: margin")
        if margin is not None and margin >= 100:
            raise ApprovalError(f"{name}: the margin must be under 100%.")
        value = _num(r.get("above_value_inr"), f"{name}: price")
        below_cost = bool(r.get("below_cost"))
        if margin is None and value is None and not below_cost:
            raise ApprovalError(f"{name}: set at least one condition.")
        steps = [s for s in ORDER if s in set(r.get("steps") or [])]
        if not steps:
            raise ApprovalError(f"{name}: choose who must approve.")
        if any(s not in DUTIES for s in r.get("steps") or []):
            raise ApprovalError(f"{name}: unknown approver.")
        rules.append(Rule(name[:80], margin, value, below_cost, tuple(steps)))
    names = [x.name.lower() for x in rules]
    if len(names) != len(set(names)):
        raise ApprovalError("Two approval rules have the same name.")
    return rules


def rules_json(rules: list[Rule]) -> list[dict[str, Any]]:
    return [{"name": r.name, "below_margin_pct": _plain(r.below_margin_pct) if r.below_margin_pct is not None else None,
             "above_value_inr": _plain(r.above_value_inr) if r.above_value_inr is not None else None,
             "below_cost": r.below_cost, "steps": list(r.steps), "describe": r.describe()} for r in rules]


def floor(rules: list[Rule]) -> Decimal:
    """The highest margin threshold: under it, at least one rule may ask for approval."""
    return max((r.below_margin_pct for r in rules if r.below_margin_pct is not None), default=Decimal("0"))


def match(rules: list[Rule], margin_pct: Decimal, price: Decimal, has_loss_line: bool) -> tuple[list[Rule], list[str]]:
    """Rules that apply and the steps they need together, in the fixed order."""
    hit = [r for r in rules if r.matches(margin_pct, price, has_loss_line)]
    needed = {s for r in hit for s in r.steps}
    return hit, [s for s in ORDER if s in needed]


def plan(steps: list[str], holders: dict[str, Holder], submitter: str, today: dt.date) -> list[str]:
    """The chain to run: steps without a holder go to the CEO. Raises if distinct people cannot complete it."""
    chain: list[str] = []
    for s in steps:
        duty = s if s in holders else "ceo"
        if duty not in holders:
            raise ApprovalError(f"No one holds the {DUTIES[s]} duty and no CEO is set. An administrator can assign them in "
                                "Settings, Approvals.")
        if duty not in chain:
            chain.append(duty)
    chain = [s for s in ORDER if s in chain]
    options = [[e for e, _ in holders[s].people(today) if e != submitter] for s in chain]
    if not any(len(set(pick)) == len(pick) for pick in product(*options)):
        names = ", ".join(DUTIES[s] for s in chain)
        raise ApprovalError(f"This needs {names}, each approved by a different person other than you, and the people "
                            "assigned today cannot cover that. Ask an administrator to set a delegate in Settings, Approvals.")
    return chain


def acting_as(duty: str, holders: dict[str, Holder], email: str, today: dt.date) -> str | None:
    h = holders.get(duty)
    if not h:
        return None
    return next((as_ for e, as_ in h.people(today) if e == email), None)


DEFAULT_RULES: list[dict[str, Any]] = [
    {"name": "Under the floor", "below_margin_pct": "12", "above_value_inr": None, "below_cost": False, "steps": ["finance_head"]},
    {"name": "Deep discount", "below_margin_pct": "10", "above_value_inr": None, "below_cost": False,
     "steps": ["purchase_head", "finance_head", "ceo"]},
    {"name": "Large deal under the floor", "below_margin_pct": "12", "above_value_inr": "20000000", "below_cost": False,
     "steps": ["purchase_head", "finance_head", "ceo"]},
    {"name": "Priced below cost", "below_margin_pct": None, "above_value_inr": None, "below_cost": True, "steps": ["ceo"]},
]
