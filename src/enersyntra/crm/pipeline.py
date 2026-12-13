"""Sales pipeline stages and the rules for moving an opportunity between them."""

from __future__ import annotations

from decimal import Decimal

OPEN_STAGES = ("lead", "survey", "design", "proposal", "negotiation")
CLOSED_STAGES = ("won", "lost")
ALL_STAGES = OPEN_STAGES + CLOSED_STAGES

# Display names: an opportunity in the "lead" stage is a lead that has been qualified.
STAGE_LABELS = {
    "lead": "Qualified", "survey": "Site survey", "design": "Design", "proposal": "Proposal sent",
    "negotiation": "Negotiation", "won": "Won", "lost": "Lost",
}

# Default win probability per stage, used when an opportunity enters a stage.
STAGE_PROBABILITY = {"lead": 10, "survey": 20, "design": 35, "proposal": 50, "negotiation": 70, "won": 100, "lost": 0}

LOST_REASONS = ("Price", "Chose a competitor", "Financing not available", "Roof or structure unsuitable",
                "DISCOM approval issue", "Project postponed", "No response")


class StageError(ValueError):
    pass


def check_move(current: str, target: str, lost_reason: str | None) -> None:
    """Raise ``StageError`` if an opportunity may not move from ``current`` to ``target``.

    Open opportunities can move to any other stage, forwards or back. Won and lost
    are final in this version: reopening needs a new opportunity, so history stays clear.
    """
    if target not in ALL_STAGES:
        raise StageError(f"Unknown stage '{target}'.")
    if current in CLOSED_STAGES:
        raise StageError(f"This opportunity is already {STAGE_LABELS[current].lower()} and cannot be moved.")
    if target == current:
        raise StageError(f"The opportunity is already in {STAGE_LABELS[target]}.")
    if target == "lost" and not (lost_reason or "").strip():
        raise StageError("Give a reason when marking an opportunity as lost.")


def weighted(value: Decimal, probability: int) -> Decimal:
    return (value * probability / 100).quantize(Decimal("0.01"))
