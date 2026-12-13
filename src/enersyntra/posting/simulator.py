"""Rule simulator: see what a rule would post, without posting.

Used by finance before approving a rule change: run sample events against the
draft, check the resolved rule, the generated lines and the balance, and only
then approve.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

from .engine import PostingEngine
from .errors import PostingError
from .models import JournalLine, PostingEvent, Side
from .money import ZERO, fmt


@dataclass(frozen=True)
class Simulation:
    event: PostingEvent
    rule_label: str | None
    lines: tuple[JournalLine, ...]
    error_code: str | None
    error: str | None
    non_posting: bool = False

    @property
    def ok(self) -> bool:
        return self.error_code is None

    @property
    def total_debit(self) -> Decimal:
        return sum((ln.amount for ln in self.lines if ln.side is Side.DEBIT), ZERO)

    @property
    def total_credit(self) -> Decimal:
        return sum((ln.amount for ln in self.lines if ln.side is Side.CREDIT), ZERO)


def simulate(engine: PostingEngine, event: PostingEvent, include_drafts: Iterable[tuple[str, int]] = ()) -> Simulation:
    """Dry run one event. Never writes to the ledger or the exception queue."""
    drafts = list(include_drafts)
    try:
        draft = engine.build(event, drafts)
        engine.validate(event, draft)
    except PostingError as err:
        return Simulation(event, None, (), err.code, err.message)
    return Simulation(event, draft.rule.label, draft.lines, None, None, draft.rule.non_posting)


def simulate_rule(engine: PostingEngine, rule_id: str, version: int, samples: Iterable[PostingEvent]) -> list[Simulation]:
    """Test a draft rule version against sample events, as if it were approved."""
    return [simulate(engine, ev, [(rule_id, version)]) for ev in samples]


def render(sim: Simulation, account_names: dict[str, str] | None = None) -> str:
    names = account_names or {}
    head = f"{sim.event.event_key}  {sim.event.event_type}  {sim.event.event_date}  [{sim.event.source_document}]"
    if not sim.ok:
        return f"{head}\n  ERROR {sim.error_code}: {sim.error}"
    if sim.non_posting:
        return f"{head}\n  rule {sim.rule_label}: no ledger effect (commitment / memo only)"
    out = [f"{head}\n  rule {sim.rule_label}"]
    for ln in sim.lines:
        dr = fmt(ln.amount) if ln.side is Side.DEBIT else ""
        cr = fmt(ln.amount) if ln.side is Side.CREDIT else ""
        out.append(f"  {ln.account:<8} {names.get(ln.account, ''):<28} {dr:>14} {cr:>14}")
    flag = "balanced" if sim.total_debit == sim.total_credit else "NOT BALANCED"
    out.append(f"  {'':<37} {fmt(sim.total_debit):>14} {fmt(sim.total_credit):>14}  {flag}")
    return "\n".join(out)
