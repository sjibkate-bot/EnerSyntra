"""Sales-stage system design: capacity, checks, generation and bill of materials."""

from __future__ import annotations

from decimal import Decimal

import pytest

from enersynvra.engineering.design import DesignError, DesignInput, Item, compute, orientation_factor, tilt_factor

ITEMS = {i.code: i for i in [
    Item("MOD-545", "Mono PERC module 545 Wp", "module", "nos", Decimal("13900"), watt_peak=545, area_m2=Decimal("2.58")),
    Item("INV-50", "String inverter 50 kW", "inverter", "nos", Decimal("165000"), ac_kw=Decimal("50")),
    Item("STR-RCC", "Elevated structure, RCC roof", "structure", "set/kWp", Decimal("4200")),
    Item("STR-MS", "Rail structure, metal sheet roof", "structure", "set/kWp", Decimal("2200")),
    Item("CBL-DC4", "DC cable 4 sq mm", "cable", "m", Decimal("62")),
    Item("CBL-AC", "AC armoured cable", "cable", "m", Decimal("980")),
    Item("DCDB", "DC distribution box", "bos", "nos", Decimal("18000")),
    Item("ACDB", "AC distribution box", "bos", "nos", Decimal("26000")),
    Item("EARTH-KIT", "Chemical earthing kit", "bos", "nos", Decimal("7500")),
    Item("LA", "Lightning arrester", "bos", "nos", Decimal("12500")),
    Item("MON-LOG", "Monitoring data logger", "bos", "nos", Decimal("22000")),
    Item("NET-METER", "Net meter", "bos", "nos", Decimal("18000")),
    Item("SVC-INSTALL", "Installation and commissioning", "service", "kWp", Decimal("4500")),
]}

# 184 x 545 Wp = 100.28 kWp on two 50 kW inverters, 8 strings of 23.
BASE = DesignInput("MOD-545", 184, "INV-50", 2, 23, 8, tilt=15, azimuth=180, roof_type="rcc_flat",
                   usable_area_m2=Decimal("700"), ac_cable_m=40)


def by(r, key):
    return next(c for c in r.checks if c.key == key)


def test_capacity_ratio_and_generation():
    r = compute(BASE, ITEMS)
    assert r.dc_kwp == Decimal("100.28") and r.ac_kw == Decimal("100.00") and r.dc_ac_ratio == Decimal("1.00")
    assert r.yield_kwh_per_kwp == Decimal("1450") and r.annual_kwh == Decimal("145406")
    assert r.ok and by(r, "strings").status == "pass" and by(r, "dc_ac").status == "pass"
    assert by(r, "area").status == "pass"  # 184 x 2.58 x 1.35 = 640.87 m² of 700


def test_bill_of_materials_rules():
    r = compute(BASE, ITEMS)
    q = {b.code: b.qty for b in r.bom}
    assert q["MOD-545"] == 184 and q["INV-50"] == 2 and q["STR-RCC"] == 101   # 1 set per kWp, rounded up
    assert q["CBL-DC4"] == 1204 and q["CBL-AC"] == 44                          # 12 m/kWp; 40 m + 10%
    assert q["EARTH-KIT"] == 4 and q["LA"] == 3 and q["DCDB"] == 2 and q["MON-LOG"] == 1
    assert r.bom_total == sum((b.amount for b in r.bom), Decimal(0))
    assert r.cost_per_wp == (r.bom_total / Decimal("100280")).quantize(Decimal("0.01"))


@pytest.mark.parametrize("change, key, status", [
    ({"strings": 7}, "strings", "fail"),
    ({"inverter_count": 1}, "dc_ac", "fail"),                 # 100 kWp on 50 kW
    ({"module_count": 230, "strings": 10}, "dc_ac", "warn"),  # 125.35 kWp on 100 kW = 1.25? -> 1.2535 warn
    ({"usable_area_m2": Decimal("500")}, "area", "fail"),
    ({"usable_area_m2": None}, "area", "warn"),
])
def test_checks(change, key, status):
    r = compute(DesignInput(**{**BASE.__dict__, **change}), ITEMS)
    assert by(r, key).status == status
    assert r.ok == (status != "fail" and all(c.status != "fail" for c in r.checks))


def test_orientation_tilt_and_shading_reduce_yield():
    assert orientation_factor(180) == 1 and orientation_factor(90) == Decimal("0.88") and orientation_factor(0) == Decimal("0.80")
    assert tilt_factor(0) == Decimal("0.94") and tilt_factor(15) == 1
    west = compute(DesignInput(**{**BASE.__dict__, "azimuth": 270, "shading": "partial"}), ITEMS)
    assert west.yield_kwh_per_kwp == Decimal("1187")  # 1450 x 0.88 x 0.93


def test_metal_sheet_uses_rail_structure_and_less_spacing():
    r = compute(DesignInput(**{**BASE.__dict__, "roof_type": "metal_sheet"}), ITEMS)
    assert "STR-MS" in {b.code for b in r.bom} and "STR-RCC" not in {b.code for b in r.bom}
    assert r.area_needed_m2 == Decimal("522.19")  # 474.72 x 1.10


@pytest.mark.parametrize("change, message", [
    ({"module_code": "INV-50"}, "solar module"),
    ({"inverter_code": "MOD-545"}, "inverter"),
    ({"module_count": 0}, "at least one"),
    ({"roof_type": "glass"}, "roof type"),
])
def test_invalid_inputs(change, message):
    with pytest.raises(DesignError, match=message):
        compute(DesignInput(**{**BASE.__dict__, **change}), ITEMS)


def test_suggestion_is_a_valid_starting_design():
    items = {**ITEMS, "INV-110": Item("INV-110", "String inverter 110 kW", "inverter", "nos", Decimal("310000"), ac_kw=Decimal("110"))}
    from enersynvra.engineering.design import suggest
    inp = suggest(Decimal("480"), items, roof_type="metal_sheet", usable_area_m2=Decimal("3300"))
    r = compute(inp, items)
    assert inp.module_count == inp.modules_per_string * inp.strings and r.ok
    assert Decimal("470") <= r.dc_kwp <= Decimal("490") and Decimal("0.95") <= r.dc_ac_ratio <= Decimal("1.25")
    assert inp.inverter_code == "INV-110" and inp.inverter_count == 4   # fewest inverters, not many small ones
    small = suggest(Decimal("480"), items, usable_area_m2=Decimal("700"))  # roof limits the size
    assert compute(small, items).area_needed_m2 <= Decimal("700")
