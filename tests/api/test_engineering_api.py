"""Survey & engineering: survey workflow with maker-checker, designs with revisions, and access."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from .conftest import ADMIN_URL, POSTGRES, login

pytestmark = pytest.mark.skipif(not POSTGRES, reason="PostgreSQL not reachable")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64

FULL = {
    "address": "Survey No. 12, Ranjangaon MIDC, Pune", "floors": "1", "roof_access": "staircase", "roof_type": "rcc_flat",
    "roof_condition": "good", "usable_area_m2": "900", "azimuth": "180", "tilt": "12", "shading": "none", "connection": "LT",
    "sanctioned_load_kva": "150", "discom": "MSEDCL", "meter_phase": "three", "distance_to_panel_m": "40",
}


def opp_id(client, h, title):
    return next(o["id"] for o in client.get("/api/crm/opportunities", headers=h).json() if o["title"] == title)


def test_demo_data_is_consistent(client):
    h = login(client, "projects@iniksa.com")
    surveys = client.get("/api/engineering/surveys", headers=h).json()
    demo = {s["customer"]: s["status"] for s in surveys}
    assert {k: demo[k] for k in ("Aravali Polymers", "Kaveri Auto Components", "Narmada Pharma Packaging")} == \
        {"Aravali Polymers": "approved", "Kaveri Auto Components": "submitted", "Narmada Pharma Packaging": "scheduled"}
    designs = client.get("/api/engineering/designs", headers=h).json()
    aravali = next(d for d in designs if d["customer"] == "Aravali Polymers")
    assert aravali["status"] == "approved" and aravali["ok"]
    assert client.get("/api/engineering/meta", headers=h).json()["surveyors"]


def test_full_survey_and_design_cycle(client):
    meera, sneha = login(client, "projects@iniksa.com"), login(client, "demo@iniksa.com")
    oid = opp_id(client, sneha, "Warehouse rooftop, phase 2")   # Malabar, still a lead
    r = client.post("/api/engineering/surveys", headers=meera,
                    json={"opportunity_id": oid, "scheduled_on": date.today().isoformat(), "surveyor": "Meera Kulkarni"})
    assert r.status_code == 201, r.text
    sv = r.json()
    assert client.get(f"/api/crm/opportunities/{oid}", headers=sneha).json()["stage"] == "survey"

    # Submitting an empty survey lists what is missing, including the photo.
    r = client.post(f"/api/engineering/surveys/{sv['id']}/submit", headers=meera)
    assert r.status_code == 422 and "At least one site photo" in r.json()["detail"]["missing"]

    checklist = {k["key"]: True for k in client.get("/api/engineering/meta", headers=meera).json()["checklist"]}
    r = client.put(f"/api/engineering/surveys/{sv['id']}", headers=meera, json={"data": FULL, "checklist": checklist})
    assert r.status_code == 200 and r.json()["progress"]["filled"] == r.json()["progress"]["required"]
    up = client.post(f"/api/records/survey/{sv['id']}/attachments", headers=meera, data={"category": "site_photo"},
                     files={"file": ("roof.png", PNG, "image/png")})
    assert up.status_code == 201, up.text
    assert client.post(f"/api/engineering/surveys/{sv['id']}/submit", headers=meera).status_code == 200

    # Maker-checker: the person who submitted cannot approve.
    r = client.post(f"/api/engineering/surveys/{sv['id']}/approve", headers=meera)
    assert r.status_code == 409 and "Someone other" in r.json()["detail"]
    assert client.put(f"/api/engineering/surveys/{sv['id']}", headers=meera, json={"data": FULL}).status_code == 200
    assert client.post(f"/api/engineering/surveys/{sv['id']}/approve", headers=sneha).status_code == 200
    assert client.put(f"/api/engineering/surveys/{sv['id']}", headers=meera, json={"data": FULL}).status_code == 409
    assert client.get(f"/api/crm/opportunities/{oid}", headers=sneha).json()["stage"] == "design"

    # Design: suggested from the survey, edited, then approved; capacity follows the design.
    r = client.post("/api/engineering/designs", headers=meera, json={"survey_id": sv["id"]})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["ok"] and d["inputs"]["roof_type"] == "rcc_flat" and d["inputs"]["ac_cable_m"] == 40
    inputs = dict(d["inputs"], inverter_count=1)    # one inverter: DC/AC far too high
    r = client.put(f"/api/engineering/designs/{d['id']}", headers=meera, json={"inputs": inputs})
    assert r.status_code == 200 and not r.json()["ok"]
    r = client.post(f"/api/engineering/designs/{d['id']}/approve", headers=sneha)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "design_failing"

    r = client.put(f"/api/engineering/designs/{d['id']}", headers=meera,
                   json={"inputs": d["inputs"], "bom_overrides": {"EARTH-KIT": "6"}, "notes": "Extra earthing for the DG set"})
    line = next(b for b in r.json()["bom"] if b["code"] == "EARTH-KIT")
    assert line["qty"] == "6" and "Changed by the engineer" in line["basis"]
    r = client.post(f"/api/engineering/designs/{d['id']}/approve", headers=sneha)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert client.get(f"/api/crm/opportunities/{oid}", headers=sneha).json()["capacity_kwp"] == d["dc_kwp"]
    assert client.put(f"/api/engineering/designs/{d['id']}", headers=meera, json={"inputs": d["inputs"]}).status_code == 409

    # Revision 2 carries the override; approving it replaces revision 1.
    r2 = client.post(f"/api/engineering/designs/{d['id']}/revise", headers=meera).json()
    assert r2["revision"] == 2 and next(b for b in r2["bom"] if b["code"] == "EARTH-KIT")["qty"] == "6"
    assert client.post(f"/api/engineering/designs/{d['id']}/revise", headers=meera).status_code == 409
    assert client.post(f"/api/engineering/designs/{r2['id']}/approve", headers=sneha).status_code == 200
    assert client.get(f"/api/engineering/designs/{d['id']}", headers=meera).json()["status"] == "superseded"
    summary = client.get(f"/api/engineering/opportunities/{oid}", headers=sneha).json()
    assert [x["revision"] for x in summary["designs"]] == [2]


def test_design_needs_an_approved_survey_and_preview_does_not_save(client):
    meera = login(client, "projects@iniksa.com")
    pending = next(s for s in client.get("/api/engineering/surveys", headers=meera).json() if s["status"] == "submitted")
    assert client.post("/api/engineering/designs", headers=meera, json={"survey_id": pending["id"]}).status_code == 409
    d = next(x for x in client.get("/api/engineering/designs", headers=meera).json() if x["status"] == "draft")
    full = client.get(f"/api/engineering/designs/{d['id']}", headers=meera).json()
    p = client.post("/api/engineering/designs/preview", headers=meera, json={"inputs": dict(full["inputs"], strings=1)})
    assert p.status_code == 200 and any(c["status"] == "fail" for c in p.json()["results"]["checks"])
    assert client.get(f"/api/engineering/designs/{d['id']}", headers=meera).json()["ok"] == full["ok"]


def test_engineering_access(client):
    sales, owner = login(client, "sales@iniksa.com"), login(client, "owner@iniksa.com")
    surveys = client.get("/api/engineering/surveys", headers=owner)
    assert surveys.status_code == 200
    sid = surveys.json()[0]["id"]
    assert client.put(f"/api/engineering/surveys/{sid}", headers=owner, json={"data": {}}).status_code == 403
    # Anyone who can see a record can comment on it; uploading needs Edit.
    assert client.post(f"/api/records/survey/{sid}/comments", headers=owner, json={"body": "Is the roof ready?"}).status_code == 201
    up = client.post(f"/api/records/survey/{sid}/attachments", headers=owner, data={"category": "site_photo"},
                     files={"file": ("roof.png", PNG, "image/png")})
    assert up.status_code == 403
    # Sales can see surveys (view by default) but cannot schedule one.
    oid = opp_id(client, sales, "Second campus, Wardha Road")
    r = client.post("/api/engineering/surveys", headers=sales,
                    json={"opportunity_id": oid, "scheduled_on": date.today().isoformat(), "surveyor": "Meera Kulkarni"})
    assert r.status_code == 403


def test_approved_design_is_locked_in_the_database():
    eng = create_engine(ADMIN_URL)
    for sql in ("UPDATE designs SET notes = 'changed' WHERE status = 'approved'", "DELETE FROM designs"):
        with pytest.raises(DBAPIError):
            with eng.begin() as c:
                c.execute(text(sql))
    eng.dispose()


def test_checklist_is_configurable_and_surveys_keep_their_copy(client):
    sneha, meera, ananya = login(client, "demo@iniksa.com"), login(client, "projects@iniksa.com"), login(client, "sales@iniksa.com")
    assert client.get("/api/settings/checklist", headers=ananya).status_code == 403
    pts = client.get("/api/settings/checklist", headers=sneha).json()["points"]
    old = next(s for s in client.get("/api/engineering/surveys", headers=meera).json() if s["status"] == "scheduled")
    new_pts = [dict(p) for p in pts]
    new_pts[0]["label"] = "Waterproofing checked: no leaks or ponding"
    new_pts.append({"label": "DG set can be synchronised with the plant", "required": True, "allow_na": True, "note_on_no": True})
    r = client.put("/api/settings/checklist", headers=sneha, json={"points": new_pts})
    assert r.status_code == 200
    assert client.put("/api/settings/checklist", headers=sneha, json={"points": new_pts[1:]}).status_code == 422
    hist = client.get("/api/settings/audit", headers=sneha).json()
    assert any("Point added: DG set" in h["detail"] for h in hist)
    # The survey scheduled earlier keeps the wording it was given.
    kept = client.get(f"/api/engineering/surveys/{old['id']}", headers=meera).json()
    assert kept["checklist_spec"][0]["label"] == pts[0]["label"] and len(kept["checklist_spec"]) == len(pts)
    # A new survey gets the new checklist, and its rules apply on submit.
    oid = next(o["id"] for o in client.get("/api/crm/opportunities", headers=sneha).json() if o["title"] == "Processing hall rooftop")
    sv = client.post("/api/engineering/surveys", headers=meera,
                     json={"opportunity_id": oid, "scheduled_on": date.today().isoformat(), "surveyor": "Meera Kulkarni"}).json()
    spec = sv["checklist_spec"]
    assert spec[0]["label"].startswith("Waterproofing checked") and spec[-1]["allow_na"]
    answers = {p["key"]: True for p in spec} | {spec[0]["key"]: False, spec[-1]["key"]: "na"}
    client.put(f"/api/engineering/surveys/{sv['id']}", headers=meera, json={"data": FULL, "checklist": answers})
    client.post(f"/api/records/survey/{sv['id']}/attachments", headers=meera, data={"category": "site_photo"},
                files={"file": ("roof.png", PNG, "image/png")})
    r = client.post(f"/api/engineering/surveys/{sv['id']}/submit", headers=meera)
    assert r.status_code == 422 and r.json()["detail"]["missing"] == [f'Note for "No": {spec[0]["label"]}']
    client.put(f"/api/engineering/surveys/{sv['id']}", headers=meera,
               json={"data": FULL, "checklist": answers, "checklist_notes": {spec[0]["key"]: "Ponding near the north parapet"}})
    assert client.post(f"/api/engineering/surveys/{sv['id']}/submit", headers=meera).status_code == 200


def _draft(client, h):
    d = next(x for x in client.get("/api/engineering/designs", headers=h).json() if x["status"] == "draft")
    return client.get(f"/api/engineering/designs/{d['id']}", headers=h).json()


def test_design_bill_of_materials_is_fully_editable(client):
    meera = login(client, "projects@iniksa.com")
    d = _draft(client, meera)
    url = f"/api/engineering/designs/{d['id']}"
    codes = [b["code"] for b in d["bom"]]
    assert "LA" in codes and "BAT-10" not in codes

    def put(edits, overrides=None):
        return client.put(url, headers=meera, json={"inputs": d["inputs"], "bom_overrides": overrides or {}, "bom_edits": edits, "notes": d["notes"]})

    assert "say why" in put({"removed": {"LA": ""}}).text
    assert "not an active item" in put({"added": [{"code": "NOPE-1", "qty": 1}]}).text
    assert "already on the bill" in put({"added": [{"code": "LA", "qty": 1}]}).text
    assert put({"added": [{"code": "LA", "qty": 0}]}).status_code == 422
    items = client.get("/api/engineering/items", headers=meera).json()
    spare = next(i["code"] for i in items if i["code"] not in codes and i["category"] not in ("module", "inverter"))
    r = put({"removed": {"LA": "Customer's building already has lightning protection."},
             "added": [{"code": spare, "qty": 2, "note": "Second inverter room"}]})
    assert r.status_code == 200, r.text
    got = r.json()
    assert "LA" not in [b["code"] for b in got["bom"]]
    added = [b for b in got["bom"] if b["basis"].startswith("Added by the engineer")]
    assert len(added) == 1 and added[0]["qty"] == "2" and "Second inverter room" in added[0]["basis"]
    # A save without edits keeps them; the quotation prices whatever the list holds.
    again = client.put(url, headers=meera, json={"inputs": d["inputs"], "bom_overrides": {}, "notes": d["notes"]}).json()
    assert [b["code"] for b in again["bom"]] == [b["code"] for b in got["bom"]]
    # Removing the modules leaves a warning, not a silent mismatch.
    mod = next(b["code"] for b in d["bom"] if b["category"] == "module")
    w = put({"removed": {mod: "Customer supplies the modules."}}).json()
    assert any(c["key"] == "bom-module" and c["status"] == "warn" for c in w["results"]["checks"])
    put({})


def _xlsx(rows):
    import io

    from openpyxl import Workbook
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_bill_of_materials_import_from_excel(client):
    meera, sales = login(client, "projects@iniksa.com"), login(client, "sales@iniksa.com")
    d = _draft(client, meera)
    url = f"/api/engineering/designs/{d['id']}"
    t = client.get("/api/engineering/bom-template", headers=meera)
    assert t.status_code == 200 and t.content[:2] == b"PK"
    assert client.get(f"{url}/bom-export", headers=meera).content[:2] == b"PK"
    mod = next(b for b in d["bom"] if b["category"] == "module")
    inv = next(b for b in d["bom"] if b["category"] == "inverter")
    head = ["Item code", "Name", "Unit", "Quantity", "Note"]
    bad = _xlsx([head, [mod["code"], "", "", mod["qty"], ""], ["NOPE-1", "", "", 2, ""], [inv["code"], "", "", "-1", ""],
                 [mod["code"], "", "", 1, ""]])
    up = lambda data, **f: client.post(f"{url}/bom-import", headers=meera, files={"file": ("bom.xlsx", data)}, data=f)
    r = up(bad, apply="true").json()
    assert r["problems"] == 3 and not r["applied"]
    assert [x["problem"] is None for x in r["rows"]] == [True, False, False, False]
    assert client.get(url, headers=meera).json()["bom"] == d["bom"]          # nothing saved
    assert "Item code and Quantity" in up(_xlsx([["Item", "Amount"], ["A", 1]])).text
    good = _xlsx([head, [mod["code"], "", "", mod["qty"], "As per drawing"], [inv["code"], "", "", inv["qty"], ""],
                  ["  earth-kit ", "", "", 3, "Three pits"]])
    dry = up(good).json()
    assert dry["problems"] == 0 and not dry["applied"]
    assert client.post(f"{url}/bom-import", headers=sales, files={"file": ("bom.xlsx", good)}, data={"apply": "true"}).status_code == 403
    r = up(good, apply="true", mode="replace").json()
    assert r["applied"]
    bom = r["design"]["bom"]
    assert sorted(b["code"] for b in bom) == sorted([mod["code"], inv["code"], "EARTH-KIT"])
    assert all(b["basis"].startswith("Imported from bom.xlsx") for b in bom)
    assert "already on the bill" in up(_xlsx([head, ["EARTH-KIT", "", "", 1, ""]]), mode="add").json()["rows"][0]["problem"]
    # Back to the suggested list.
    client.put(url, headers=meera, json={"inputs": d["inputs"], "bom_overrides": {}, "bom_edits": {}, "notes": d["notes"]})
    assert client.get(url, headers=meera).json()["bom"] == d["bom"]
