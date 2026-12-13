"""Rooftop and ground-mount system design: capacity, checks, yearly generation and bill of materials.

This is a sales-stage design, good for proposals and the bill of materials. The final
engineering design (detailed shading, string and cable sizing) is done in PVsyst or
similar and its report attached; the yield factors here are deliberately simple and are
shown to the user with every result.

Pure functions only: no database, so every rule can be tested on its own.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

# Yearly generation per kWp for a south-facing, unshaded, well-tilted array in western/southern India.
BASE_YIELD_KWH_PER_KWP = Decimal("1450")
SHADING_FACTOR = {"none": Decimal("1.00"), "partial": Decimal("0.93"), "heavy": Decimal("0.80")}
ROOF_TYPES = {
    "rcc_flat": "RCC flat roof", "metal_sheet": "Metal sheet roof", "tile": "Tiled roof", "ground": "Ground mount",
}
# Mounting structure item code per roof type.
STRUCTURE_ITEM = {"rcc_flat": "STR-RCC", "metal_sheet": "STR-MS", "tile": "STR-RCC", "ground": "STR-GM"}
SPACING_FACTOR = {"rcc_flat": Decimal("1.35"), "metal_sheet": Decimal("1.10"), "tile": Decimal("1.15"), "ground": Decimal("1.60")}


def _q(v: Decimal, places: str = "0.01") -> Decimal:
    return v.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def orientation_factor(azimuth: int) -> Decimal:
    """Azimuth in degrees from north (180 = south). South-facing gives full yield; east or west loses about 12%."""
    off = abs(((azimuth - 180) + 180) % 360 - 180)
    if off <= 20:
        return Decimal("1.00")
    if off <= 45:
        return Decimal("0.97")
    if off <= 90:
        return Decimal("0.88")
    return Decimal("0.80")


def tilt_factor(tilt: int) -> Decimal:
    if tilt < 5:
        return Decimal("0.94")
    if tilt <= 25:
        return Decimal("1.00")
    if tilt <= 35:
        return Decimal("0.98")
    return Decimal("0.93")


@dataclass(frozen=True)
class Item:
    code: str
    name: str
    category: str
    unit: str
    unit_cost: Decimal
    watt_peak: int = 0          # modules
    ac_kw: Decimal = Decimal(0)  # inverters
    area_m2: Decimal = Decimal(0)  # modules


@dataclass(frozen=True)
class DesignInput:
    module_code: str
    module_count: int
    inverter_code: str
    inverter_count: int
    modules_per_string: int
    strings: int
    tilt: int = 15
    azimuth: int = 180
    roof_type: str = "rcc_flat"
    shading: str = "none"
    usable_area_m2: Decimal | None = None
    ac_cable_m: int = 40


@dataclass
class Check:
    key: str
    status: str   # pass | warn | fail
    message: str


@dataclass
class BomLine:
    code: str
    name: str
    category: str
    unit: str
    qty: Decimal
    unit_cost: Decimal
    basis: str

    @property
    def amount(self) -> Decimal:
        return _q(self.qty * self.unit_cost)


@dataclass
class DesignResult:
    dc_kwp: Decimal
    ac_kw: Decimal
    dc_ac_ratio: Decimal
    module_area_m2: Decimal
    area_needed_m2: Decimal
    yield_kwh_per_kwp: Decimal
    annual_kwh: Decimal
    factors: dict[str, Decimal]
    checks: list[Check] = field(default_factory=list)
    bom: list[BomLine] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(c.status == "fail" for c in self.checks)

    @property
    def bom_total(self) -> Decimal:
        return _q(sum((b.amount for b in self.bom), Decimal(0)))

    @property
    def cost_per_wp(self) -> Decimal:
        return _q(self.bom_total / (self.dc_kwp * 1000)) if self.dc_kwp else Decimal(0)


class DesignError(ValueError):
    pass


def compute(inp: DesignInput, items: dict[str, Item]) -> DesignResult:
    mod, inv = items.get(inp.module_code), items.get(inp.inverter_code)
    if mod is None or mod.category != "module":
        raise DesignError("Choose a solar module from the item list.")
    if inv is None or inv.category != "inverter":
        raise DesignError("Choose an inverter from the item list.")
    if inp.module_count < 1 or inp.inverter_count < 1:
        raise DesignError("Enter at least one module and one inverter.")
    if inp.roof_type not in ROOF_TYPES:
        raise DesignError("Choose the roof type.")
    if inp.shading not in SHADING_FACTOR:
        raise DesignError("Choose the shading level.")

    dc_kwp = _q(Decimal(inp.module_count * mod.watt_peak) / 1000)
    ac_kw = _q(inv.ac_kw * inp.inverter_count)
    raw_ratio = dc_kwp / ac_kw if ac_kw else Decimal(0)   # compared unrounded; shown to two places
    ratio = _q(raw_ratio)
    module_area = _q(mod.area_m2 * inp.module_count)
    area_needed = _q(module_area * SPACING_FACTOR[inp.roof_type])
    factors = {"orientation": orientation_factor(inp.azimuth), "tilt": tilt_factor(inp.tilt),
               "shading": SHADING_FACTOR[inp.shading]}
    yld = _q(BASE_YIELD_KWH_PER_KWP * factors["orientation"] * factors["tilt"] * factors["shading"], "1")
    annual = _q(dc_kwp * yld, "1")

    checks: list[Check] = []
    strung = inp.modules_per_string * inp.strings
    if strung != inp.module_count:
        checks.append(Check("strings", "fail", f"{inp.strings} strings of {inp.modules_per_string} modules make {strung}, "
                                                f"but the design has {inp.module_count} modules."))
    else:
        checks.append(Check("strings", "pass", f"{inp.strings} strings of {inp.modules_per_string} modules use all {inp.module_count} modules."))
    if not 12 <= inp.modules_per_string <= 30:
        checks.append(Check("string_length", "warn", f"{inp.modules_per_string} modules per string is unusual for a grid inverter; "
                                                      "check the inverter's MPPT voltage window."))
    if raw_ratio < Decimal("0.95"):
        checks.append(Check("dc_ac", "warn", f"DC/AC ratio {ratio} is low: the inverter is larger than the array needs."))
    elif raw_ratio > Decimal("1.35"):
        checks.append(Check("dc_ac", "fail", f"DC/AC ratio {ratio} is too high: the inverter will clip a lot of energy."))
    elif raw_ratio > Decimal("1.25"):
        checks.append(Check("dc_ac", "warn", f"DC/AC ratio {ratio} is on the high side; expect some clipping at midday."))
    else:
        checks.append(Check("dc_ac", "pass", f"DC/AC ratio {ratio} is within 0.95 to 1.25."))
    if inp.usable_area_m2:
        if area_needed > inp.usable_area_m2:
            checks.append(Check("area", "fail", f"Needs about {area_needed} m² including spacing; the survey found {inp.usable_area_m2} m² usable."))
        else:
            checks.append(Check("area", "pass", f"Needs about {area_needed} m² of the {inp.usable_area_m2} m² usable."))
    else:
        checks.append(Check("area", "warn", "No usable roof area from a survey; roof fit not checked."))
    if inp.shading == "heavy":
        checks.append(Check("shading", "warn", "Heavy shading: confirm the layout with a detailed shading study before quoting."))

    return DesignResult(dc_kwp, ac_kw, ratio, module_area, area_needed, yld, annual, factors, checks,
                        bom(inp, items, dc_kwp))


def bom(inp: DesignInput, items: dict[str, Item], dc_kwp: Decimal) -> list[BomLine]:
    """Bill of materials from rules of thumb used at proposal stage; every quantity can be overridden."""
    def line(code: str, qty: Decimal | int, basis: str) -> BomLine | None:
        it = items.get(code)
        if it is None or Decimal(qty) <= 0:
            return None
        return BomLine(it.code, it.name, it.category, it.unit, Decimal(qty), it.unit_cost, basis)

    kwp_ceil = Decimal(math.ceil(dc_kwp))
    lines = [
        line(inp.module_code, inp.module_count, "From the design"),
        line(inp.inverter_code, inp.inverter_count, "From the design"),
        line(STRUCTURE_ITEM[inp.roof_type], kwp_ceil, f"1 set per kWp, {ROOF_TYPES[inp.roof_type].lower()}"),
        line("CBL-DC4", Decimal(math.ceil(dc_kwp * 12)), "About 12 m of DC cable per kWp"),
        line("CBL-AC", Decimal(math.ceil(Decimal(inp.ac_cable_m) * Decimal("1.1"))), "Survey distance to the LT panel plus 10%"),
        line("DCDB", inp.inverter_count, "One per inverter"),
        line("ACDB", inp.inverter_count, "One per inverter"),
        line("EARTH-KIT", max(3, math.ceil(dc_kwp / 50) + 1), "At least 3 pits; one more per 50 kWp"),
        line("LA", max(1, math.ceil(dc_kwp / 50)), "One per 50 kWp of array"),
        line("MON-LOG", 1, "One data logger per site"),
        line("NET-METER", 1, "Net or bidirectional meter for DISCOM"),
        line("SVC-INSTALL", kwp_ceil, "Installation and commissioning per kWp"),
    ]
    return [ln for ln in lines if ln is not None]


def result_json(r: DesignResult) -> dict[str, Any]:
    return {
        "dc_kwp": str(r.dc_kwp), "ac_kw": str(r.ac_kw), "dc_ac_ratio": str(r.dc_ac_ratio),
        "module_area_m2": str(r.module_area_m2), "area_needed_m2": str(r.area_needed_m2),
        "yield_kwh_per_kwp": str(r.yield_kwh_per_kwp), "annual_kwh": str(r.annual_kwh),
        "factors": {k: str(v) for k, v in r.factors.items()}, "ok": r.ok,
        "checks": [{"key": c.key, "status": c.status, "message": c.message} for c in r.checks],
        "bom_total": str(r.bom_total), "cost_per_wp": str(r.cost_per_wp),
    }


def bom_json(lines: list[BomLine]) -> list[dict[str, Any]]:
    return [{"code": b.code, "name": b.name, "category": b.category, "unit": b.unit, "qty": str(b.qty),
             "unit_cost": str(b.unit_cost), "amount": str(b.amount), "basis": b.basis} for b in lines]


def suggest(target_kwp: Decimal, items: dict[str, Item], *, roof_type: str = "rcc_flat", usable_area_m2: Decimal | None = None,
            azimuth: int = 180, tilt: int = 15, shading: str = "none", ac_cable_m: int = 40,
            module_code: str | None = None) -> DesignInput:
    """A first design for a target size: the largest module, strings of about 22, and the inverter set
    that lands the DC/AC ratio nearest 1.12. The engineer adjusts from here."""
    modules = sorted((i for i in items.values() if i.category == "module" and i.watt_peak), key=lambda i: -i.watt_peak)
    inverters = [i for i in items.values() if i.category == "inverter" and i.ac_kw > 0]
    if not modules or not inverters:
        raise DesignError("Add at least one module and one inverter to the item list first.")
    mod = items[module_code] if module_code in items else modules[0]
    if usable_area_m2 and mod.area_m2:
        fits = int(usable_area_m2 / (mod.area_m2 * SPACING_FACTOR.get(roof_type, Decimal("1.35"))))
        target_kwp = min(target_kwp, Decimal(fits * mod.watt_peak) / 1000)
    n = max(1, round(target_kwp * 1000 / mod.watt_peak))
    per_string = 22 if n >= 22 else n
    strings = max(1, round(n / per_string))
    n = per_string * strings
    dc = Decimal(n * mod.watt_peak) / 1000

    def option(inv: Item) -> tuple[int, Decimal, int]:
        """(inverter count, distance from a 1.12 ratio, size): fewest inverters inside 1.0-1.25 wins."""
        count = max(1, math.ceil(dc / (inv.ac_kw * Decimal("1.25"))))
        ratio = dc / (inv.ac_kw * count)
        if ratio < Decimal("0.95"):
            return (10**6, abs(ratio - Decimal("1.12")), int(inv.ac_kw))
        return (count, abs(ratio - Decimal("1.12")), -int(inv.ac_kw))

    best = min(inverters, key=option)
    count = option(best)[0]
    return DesignInput(mod.code, n, best.code, count, per_string, strings, tilt=tilt, azimuth=azimuth, roof_type=roof_type,
                       shading=shading, usable_area_m2=usable_area_m2, ac_cable_m=ac_cable_m)
