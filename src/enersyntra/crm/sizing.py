"""First-cut rooftop system size from what a lead tells us on the first call.

The estimate is the smallest of three limits, so the salesperson sees which one
binds: how much energy the site uses, how much load it is sanctioned for, and
how much roof it has. It is an indication for qualifying a lead, not a design;
Survey & Engineering replaces it with an engineered size.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

# Assumptions, shown to the user next to the estimate.
TARIFF_INR_PER_KWH = {"HT": Decimal("8.50"), "LT": Decimal("9.50"), None: Decimal("9.00")}
SPECIFIC_YIELD_KWH_PER_KWP = Decimal("1450")  # typical for much of India; site data replaces it later
SELF_CONSUMPTION_TARGET = Decimal("0.90")  # size to cover 90% of annual use
SANCTIONED_LOAD_LIMIT = Decimal("1.00")  # many DISCOM rules cap rooftop capacity at sanctioned load
ROOF_SQM_PER_KWP = Decimal("10")  # shadow-free roof needed per kWp, including walkways
INDICATIVE_COST_INR_PER_KWP = Decimal("42000")  # C&I rooftop, for an indicative deal value only


@dataclass(frozen=True)
class SizeEstimate:
    kwp: Decimal | None
    limited_by: str | None  # "consumption", "sanctioned_load" or "roof_area"
    by_consumption: Decimal | None
    by_sanctioned_load: Decimal | None
    by_roof_area: Decimal | None
    indicative_value_inr: Decimal | None
    annual_units_kwh: Decimal | None
    tariff_inr_per_kwh: Decimal

    def as_dict(self) -> dict[str, object]:
        def s(v: Decimal | None) -> str | None:
            return None if v is None else str(v)

        return {
            "kwp": s(self.kwp), "limited_by": self.limited_by, "by_consumption": s(self.by_consumption),
            "by_sanctioned_load": s(self.by_sanctioned_load), "by_roof_area": s(self.by_roof_area),
            "indicative_value_inr": s(self.indicative_value_inr), "annual_units_kwh": s(self.annual_units_kwh),
            "assumptions": {
                "tariff_inr_per_kwh": str(self.tariff_inr_per_kwh),
                "specific_yield_kwh_per_kwp": str(SPECIFIC_YIELD_KWH_PER_KWP),
                "self_consumption_target_pct": str(SELF_CONSUMPTION_TARGET * 100),
                "roof_sqm_per_kwp": str(ROOF_SQM_PER_KWP),
                "indicative_cost_inr_per_kwp": str(INDICATIVE_COST_INR_PER_KWP),
            },
        }


def _round5(v: Decimal) -> Decimal:
    """Round as systems are quoted: to 0.5 kWp for homes and small sites (under 20 kWp), else to 5 kWp."""
    step = Decimal("0.5") if v < 20 else Decimal("5")
    return ((v / step).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * step).quantize(Decimal("0.01"))


def estimate(monthly_bill_inr: Decimal | None, sanctioned_load_kva: Decimal | None, roof_area_sqm: Decimal | None,
             tariff_category: str | None = None) -> SizeEstimate:
    tariff = TARIFF_INR_PER_KWH.get(tariff_category, TARIFF_INR_PER_KWH[None])
    annual = by_use = by_load = by_roof = None
    if monthly_bill_inr and monthly_bill_inr > 0:
        annual = (monthly_bill_inr / tariff * 12).quantize(Decimal("1"))
        by_use = _round5(annual * SELF_CONSUMPTION_TARGET / SPECIFIC_YIELD_KWH_PER_KWP)
    if sanctioned_load_kva and sanctioned_load_kva > 0:
        by_load = _round5(sanctioned_load_kva * SANCTIONED_LOAD_LIMIT)
    if roof_area_sqm and roof_area_sqm > 0:
        by_roof = _round5(roof_area_sqm / ROOF_SQM_PER_KWP)

    limits = {k: v for k, v in (("consumption", by_use), ("sanctioned_load", by_load), ("roof_area", by_roof)) if v is not None}
    if not limits:
        return SizeEstimate(None, None, None, None, None, None, None, tariff)
    limited_by = min(limits, key=lambda k: limits[k])
    kwp = limits[limited_by]
    value = (kwp * INDICATIVE_COST_INR_PER_KWP).quantize(Decimal("0.01"))
    return SizeEstimate(kwp, limited_by, by_use, by_load, by_roof, value, annual, tariff)
