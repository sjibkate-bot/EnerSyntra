"""Demo data for Survey & engineering: an item list with standard costs, and surveys and designs
at every stage, created through the same functions the API uses.

Photos are generated illustrations named "(sample)", not real site photos.
"""

from __future__ import annotations

import io
import struct
import zlib
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from enersynvra.api import engineering as api
from enersynvra.engineering import checklist as cl
from enersynvra.platform import files
from enersynvra.platform.auth import Principal

ITEMS = [
    # code, name, category, unit, unit cost (INR), Wp, AC kW, area m², make
    ("MOD-545", "Mono PERC module 545 Wp", "module", "nos", "13900", 545, "0", "2.580", "Tier-1, DCR"),
    ("MOD-580", "TOPCon bifacial module 580 Wp", "module", "nos", "15400", 580, "0", "2.580", "Tier-1"),
    ("INV-10", "String inverter 10 kW, three phase", "inverter", "nos", "62000", 0, "10", "0", ""),
    ("INV-30", "String inverter 30 kW", "inverter", "nos", "108000", 0, "30", "0", ""),
    ("INV-60", "String inverter 60 kW", "inverter", "nos", "192000", 0, "60", "0", ""),
    ("INV-110", "String inverter 110 kW", "inverter", "nos", "310000", 0, "110", "0", ""),
    ("STR-RCC", "Elevated GI structure, RCC roof", "structure", "set per kWp", "4200", 0, "0", "0", ""),
    ("STR-MS", "Rail structure, metal sheet roof", "structure", "set per kWp", "2200", 0, "0", "0", ""),
    ("STR-GM", "Ground mount structure", "structure", "set per kWp", "5500", 0, "0", "0", ""),
    ("CBL-DC4", "DC solar cable 4 sq mm", "cable", "m", "62", 0, "0", "0", ""),
    ("CBL-AC", "AC armoured cable, aluminium", "cable", "m", "980", 0, "0", "0", ""),
    ("DCDB", "DC distribution box with SPD", "bos", "nos", "18000", 0, "0", "0", ""),
    ("ACDB", "AC distribution box with MCCB", "bos", "nos", "26000", 0, "0", "0", ""),
    ("EARTH-KIT", "Chemical earthing kit", "bos", "nos", "7500", 0, "0", "0", ""),
    ("LA", "Lightning arrester, ESE type", "bos", "nos", "12500", 0, "0", "0", ""),
    ("MON-LOG", "Monitoring data logger", "bos", "nos", "22000", 0, "0", "0", ""),
    ("NET-METER", "Net meter (bidirectional)", "bos", "nos", "18000", 0, "0", "0", ""),
    ("SVC-INSTALL", "Installation and commissioning", "service", "kWp", "4500", 0, "0", "0", ""),
]

CHECK_ALL = {p["key"]: True for p in cl.DEFAULT}


def sample_photo(variant: int) -> bytes:
    """A simple 480x320 PNG of a roof with panel rows, drawn without any image library."""
    w, h = 480, 320
    sky = [(150 + variant * 10, 190, 230), (200, 225, 245)]
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        for x in range(w):
            if y < 120:
                t = y / 120
                c = tuple(int(sky[0][i] * (1 - t) + sky[1][i] * t) for i in range(3))
            elif y < 300:
                c = (168, 168, 160) if (x // 6 + y // 6) % 9 else (150, 150, 144)     # roof slab
                px, py = (x - 30) % 70, (y - 140) % 40
                if 30 <= x < 450 and 140 <= y < 290 and px < 62 and py < 30:
                    c = (24, 52, 98) if (px % 15 and py % 10) else (180, 190, 205)    # module cells and frames
            else:
                c = (110, 110, 105)
            rows += bytes(c)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


def _attach(s: Session, tid: Any, survey_id: Any, name: str, variant: int, by: str) -> None:
    stored = files.save(io.BytesIO(sample_photo(variant)), tid, "site_photo")
    s.execute(text(
        "INSERT INTO record_attachments (tenant_id, entity_type, entity_id, category, filename, content_type, size_bytes, sha256, storage_key, uploaded_by) "
        "VALUES (:t, 'survey', :i, 'site_photo', :f, :ct, :sz, :h, :k, :by)"),
        {"t": tid, "i": survey_id, "f": name, "ct": stored.content_type, "sz": stored.size_bytes, "h": stored.sha256,
         "k": stored.storage_key, "by": by})


def seed_engineering(s: Session, tid: Any, today: date | None = None) -> None:
    T = today or date.today()
    for code, name, cat, unit, cost, wp, ac, area, make in ITEMS:
        s.execute(text("INSERT INTO items (tenant_id, code, name, category, unit, unit_cost, watt_peak, ac_kw, area_m2, make) "
                       "VALUES (:t, :c, :n, :cat, :u, :cost, :wp, :ac, :a, :m)"),
                  {"t": tid, "c": code, "n": name, "cat": cat, "u": unit, "cost": Decimal(cost), "wp": wp, "ac": Decimal(ac),
                   "a": Decimal(area), "m": make})

    def who(email: str) -> Principal:
        r = s.execute(text("SELECT id, email, full_name, role FROM users WHERE email = :e"), {"e": email}).one()
        return Principal(r[0], tid, r[1], r[2], r[3])

    meera, sneha = who("projects@iniksa.com"), who("demo@iniksa.com")
    opp = {title: oid for title, oid in s.execute(text("SELECT title, id FROM opportunities"))}

    def survey(title: str, days: int, data: dict[str, Any], photos: int = 2, notes: str = "") -> str:
        sv = api.schedule_survey(api.SurveyIn(opportunity_id=opp[title], scheduled_on=T + timedelta(days=days),
                                              surveyor="Meera Kulkarni"), user=meera, s=s)
        if data:
            api.save_survey(sv["id"], api.SurveyData(data=data, checklist=CHECK_ALL, notes=notes), user=meera, s=s)
        for i in range(photos):
            _attach(s, tid, sv["id"], f"{['Roof north side', 'Roof south side', 'LT panel room'][i]} (sample).png", i, meera.email)
        return str(sv["id"])

    # Aravali Polymers: surveyed, approved, design approved.
    a = survey("Rooftop with net metering", -18, {
        "address": "Plot E-112, RIICO Industrial Area, Bhiwadi, Rajasthan 301019", "gps": "28.2105, 76.8606",
        "contact_on_site": "Mr Saini, maintenance head", "floors": "1", "roof_access": "ladder", "roof_type": "metal_sheet",
        "roof_condition": "good", "usable_area_m2": "3300", "azimuth": "175", "tilt": "8", "shading": "none",
        "connection": "HT", "sanctioned_load_kva": "900", "discom": "JVVNL", "meter_phase": "ht", "distance_to_panel_m": "85",
        "dg_set_kva": "500"}, notes="Trapezoidal sheet, purlins at 1.4 m. Skylights on the east bay excluded from the usable area.")
    api.submit_survey(a, user=meera, s=s)
    api.approve_survey(a, user=sneha, s=s)
    da = api.start_design(api.DesignStart(survey_id=a), user=meera, s=s)
    api.approve_design(da["id"], user=sneha, s=s)

    # Deccan Cold Chain: surveyed and approved; design in draft with a shading warning to resolve.
    d = survey("Second warehouse, Chakan", -9, {
        "address": "Gat No. 348, Mahalunge, Chakan MIDC, Pune 410501", "gps": "18.7465, 73.8329", "contact_on_site": "Meera Kulkarni",
        "floors": "2", "roof_access": "staircase", "roof_type": "rcc_flat", "roof_condition": "good", "usable_area_m2": "1150",
        "azimuth": "190", "tilt": "15", "shading": "partial", "shading_notes": "Cold-room condenser units along the west parapet",
        "connection": "HT", "sanctioned_load_kva": "320", "discom": "MSEDCL", "meter_phase": "ht", "distance_to_panel_m": "60"})
    api.submit_survey(d, user=meera, s=s)
    api.approve_survey(d, user=sneha, s=s)
    api.start_design(api.DesignStart(survey_id=d), user=meera, s=s)

    # Kaveri Auto Components: surveyed by Meera, waiting for someone else to approve.
    k = survey("Plant 2 rooftop expansion", -3, {
        "address": "SIPCOT Phase II, Hosur, Tamil Nadu 635109", "gps": "12.7409, 77.8253", "contact_on_site": "S. Raghavan",
        "floors": "1", "roof_access": "staircase", "roof_type": "rcc_flat", "roof_condition": "good", "usable_area_m2": "2600",
        "azimuth": "180", "tilt": "12", "shading": "none", "connection": "HT", "sanctioned_load_kva": "900",
        "discom": "TANGEDCO", "meter_phase": "ht", "distance_to_panel_m": "70"}, photos=3)
    api.submit_survey(k, user=meera, s=s)

    # Narmada Pharma: survey booked for later this week, nothing filled in yet.
    survey("Battery storage add-on", 2, {}, photos=0)
