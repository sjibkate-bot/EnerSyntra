"""Quotation pricing: cost from the approved design, selling price per line, margin and GST.

Pure functions, so every figure on the screen, the proposal and the approval rule comes from one place.
Margin is on the selling price: (price - cost) / price, the way EPC owners talk about it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

ONE = Decimal("1")
RUPEE = Decimal("1")
PAISA = Decimal("0.01")
GST_RATES = (Decimal("0"), Decimal("5"), Decimal("12"), Decimal("18"), Decimal("28"))

# How lines are grouped on the customer's proposal; costs never appear there.
PROPOSAL_GROUPS = {
    "module": "Solar modules", "inverter": "Inverters", "structure": "Mounting structure",
    "cable": "Cables and balance of system", "bos": "Cables and balance of system", "battery": "Battery storage",
    "service": "Installation, commissioning and approvals", "freight": "Delivery and freight to site", "other": "Other",
}


class PricingError(ValueError):
    pass


def d(v: Any) -> Decimal:
    if isinstance(v, float):
        raise PricingError("Amounts must not be floats.")
    try:
        return Decimal(str(v).replace(",", "").strip() or "0")
    except Exception:
        raise PricingError(f"'{v}' is not a number.") from None


def plain(v: Decimal) -> str:
    """'10', not '1E+1'."""
    return f"{v.normalize():f}"


def rupees(v: Decimal) -> Decimal:
    return v.quantize(RUPEE, rounding=ROUND_HALF_UP)


def price_for_margin(unit_cost: Decimal, margin_pct: Decimal) -> Decimal:
    """Selling price that gives the margin on price, rounded to the rupee."""
    if not Decimal("0") <= margin_pct < Decimal("100"):
        raise PricingError("Margin must be from 0 to 99%.")
    return rupees(unit_cost / (ONE - margin_pct / 100))


@dataclass
class Line:
    code: str
    name: str
    category: str
    unit: str
    qty: Decimal
    unit_cost: Decimal
    unit_price: Decimal
    source: str = "design"          # design (from the approved design), added (by the salesperson) or freight

    @property
    def cost(self) -> Decimal:
        return (self.qty * self.unit_cost).quantize(PAISA)

    @property
    def price(self) -> Decimal:
        return (self.qty * self.unit_price).quantize(PAISA)

    @property
    def margin_pct(self) -> Decimal | None:
        return ((self.price - self.cost) / self.price * 100).quantize(Decimal("0.1")) if self.price else None


@dataclass
class Totals:
    cost: Decimal
    price: Decimal
    margin: Decimal
    margin_pct: Decimal
    gst_rate: Decimal
    gst: Decimal
    total: Decimal
    floor_pct: Decimal
    below_floor: bool
    loss_lines: list[str] = field(default_factory=list)


def totals(lines: list[Line], gst_rate: Decimal, floor_pct: Decimal) -> Totals:
    if gst_rate not in GST_RATES:
        raise PricingError("Choose a GST rate from the list.")
    cost = sum((ln.cost for ln in lines), Decimal("0"))
    price = sum((ln.price for ln in lines), Decimal("0"))
    margin = price - cost
    pct = (margin / price * 100).quantize(Decimal("0.1")) if price else Decimal("0")
    gst = (price * gst_rate / 100).quantize(PAISA)
    return Totals(cost, price, margin, pct, gst_rate, gst, price + gst, floor_pct, pct < floor_pct,
                  [ln.name for ln in lines if ln.price < ln.cost and ln.source != "freight"])


def check_lines(lines: list[Line]) -> None:
    if not lines:
        raise PricingError("A quotation needs at least one line.")
    for ln in lines:
        if not ln.name.strip():
            raise PricingError("Every line needs a description.")
        if ln.qty <= 0:
            raise PricingError(f"{ln.name}: quantity must be more than zero.")
        if ln.unit_cost < 0 or ln.unit_price < 0:
            raise PricingError(f"{ln.name}: amounts cannot be negative.")


def check_terms(terms: list[dict[str, Any]]) -> list[dict[str, str]]:
    out = []
    for t in terms:
        label, pct = str(t.get("label", "")).strip(), d(t.get("percent", "0"))
        if not label:
            raise PricingError("Every payment milestone needs a name.")
        if pct <= 0:
            raise PricingError(f"{label}: enter a percentage above zero.")
        out.append({"label": label[:120], "percent": plain(pct)})
    if not out:
        raise PricingError("Add at least one payment milestone.")
    total = sum((d(t["percent"]) for t in out), Decimal("0"))
    if total != 100:
        raise PricingError(f"Payment milestones add up to {plain(total)}%; they must add up to 100%.")
    return out


def proposal_groups(lines: list[Line]) -> list[dict[str, str]]:
    """Price per group for the customer, in a fixed order; no costs."""
    order: list[str] = []
    sums: dict[str, Decimal] = {}
    for ln in lines:
        if ln.source == "freight" and ln.price == 0:
            continue                    # included in the other prices; the proposal says so in words
        g = PROPOSAL_GROUPS.get(ln.category, PROPOSAL_GROUPS["other"])
        if g not in sums:
            order.append(g)
            sums[g] = Decimal("0")
        sums[g] += ln.price
    return [{"label": g, "amount": str(sums[g])} for g in order]


def savings(annual_kwh: Decimal, tariff: Decimal, total_with_gst: Decimal) -> dict[str, str]:
    """First-year saving on the electricity bill and simple payback, for the proposal."""
    year = rupees(annual_kwh * tariff)
    payback = (total_with_gst / year).quantize(Decimal("0.1")) if year else Decimal("0")
    return {"first_year": str(year), "payback_years": str(payback)}


def line_json(ln: Line) -> dict[str, Any]:
    return {"code": ln.code, "name": ln.name, "category": ln.category, "unit": ln.unit, "qty": plain(ln.qty),
            "unit_cost": str(ln.unit_cost), "unit_price": str(ln.unit_price), "source": ln.source,
            "cost": str(ln.cost), "price": str(ln.price), "margin_pct": str(ln.margin_pct) if ln.margin_pct is not None else None}


def totals_json(t: Totals) -> dict[str, Any]:
    return {"cost": str(t.cost), "price": str(t.price), "margin": str(t.margin), "margin_pct": str(t.margin_pct),
            "gst_rate": plain(t.gst_rate), "gst": str(t.gst), "total": str(t.total), "floor_pct": plain(t.floor_pct),
            "below_floor": t.below_floor, "loss_lines": t.loss_lines}
