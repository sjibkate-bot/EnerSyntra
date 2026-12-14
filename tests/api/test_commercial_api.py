"""Commercial: quotations from approved designs, margin floor approval, locking and revisions."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from .conftest import ADMIN_URL, POSTGRES, login
from .test_engineering_api import FULL, PNG

pytestmark = pytest.mark.skipif(not POSTGRES, reason="PostgreSQL not reachable")


def body(q, **kw):
    b = {k: q[k] for k in ("lines", "gst_rate", "payment_terms", "tariff_per_kwh", "valid_until", "customer_note", "internal_note")}
    b.update(kw)
    return b


def opp(client, h, oid):
    return client.get(f"/api/crm/opportunities/{oid}", headers=h).json()


def test_demo_quotes_and_pending_approval(client):
    sneha, ananya = login(client, "demo@iniksa.com"), login(client, "sales@iniksa.com")
    quotes = client.get("/api/commercial/quotes", headers=sneha).json()
    pending = next(q for q in quotes if q["status"] == "pending_approval")
    assert pending["below_floor"] and pending["revision"] == 2
    # The salesperson who submitted cannot approve, and has no Manage access anyway.
    assert client.post(f"/api/commercial/quotes/{pending['id']}/approve", headers=ananya, json={"note": "ok"}).status_code == 403
    assert client.post(f"/api/commercial/quotes/{pending['id']}/approve", headers=sneha, json={"note": ""}).status_code == 422
    r = client.post(f"/api/commercial/quotes/{pending['id']}/approve", headers=sneha, json={"note": "Reference plant; second site next year."})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert Decimal(opp(client, sneha, pending["opportunity_id"])["value"]) == Decimal(r.json()["totals"]["price"])
    revs = {x["revision"]: x["status"] for x in r.json()["revisions"]}
    assert revs == {2: "approved", 1: "superseded"}


def test_quote_from_design_through_to_approval(client):
    meera, sneha, ananya = login(client, "projects@iniksa.com"), login(client, "demo@iniksa.com"), login(client, "sales@iniksa.com")
    # Its own surveyed opportunity, so the demo records other tests rely on stay as they are.
    oid = next(o["id"] for o in client.get("/api/crm/opportunities", headers=sneha).json() if o["title"] == "Second campus, Wardha Road")
    sv = client.post("/api/engineering/surveys", headers=meera,
                     json={"opportunity_id": oid, "scheduled_on": date.today().isoformat(), "surveyor": "Meera Kulkarni"}).json()
    checklist = {k["key"]: True for k in client.get("/api/engineering/meta", headers=meera).json()["checklist"]}
    client.put(f"/api/engineering/surveys/{sv['id']}", headers=meera, json={"data": {**FULL, "usable_area_m2": "20000"}, "checklist": checklist})
    client.post(f"/api/records/survey/{sv['id']}/attachments", headers=meera, data={"category": "site_photo"},
                files={"file": ("roof.png", PNG, "image/png")})
    assert client.post(f"/api/engineering/surveys/{sv['id']}/submit", headers=meera).status_code == 200
    assert client.post(f"/api/engineering/surveys/{sv['id']}/approve", headers=sneha).status_code == 200
    d = client.post("/api/engineering/designs", headers=meera, json={"survey_id": sv["id"]}).json()
    ready = client.get("/api/commercial/ready-designs", headers=ananya).json()
    assert d["id"] not in [x["id"] for x in ready]           # draft designs cannot be quoted
    assert client.post("/api/commercial/quotes", headers=ananya, json={"design_id": d["id"]}).status_code == 409
    assert client.post(f"/api/engineering/designs/{d['id']}/approve", headers=sneha).status_code == 200

    q = client.post("/api/commercial/quotes", headers=ananya, json={"design_id": d["id"]}).json()
    assert q["status"] == "draft" and q["totals"]["margin_pct"] == "18.0" and not q["totals"]["below_floor"]
    assert client.post("/api/commercial/quotes", headers=ananya, json={"design_id": d["id"]}).status_code == 409

    # Design lines keep the design's quantity and cost whatever the screen sends; prices are the salesperson's.
    tampered = [dict(ln, qty="1", unit_cost="1") if ln["source"] == "design" else ln for ln in q["lines"]]
    p = client.post(f"/api/commercial/quotes/{q['id']}/preview", headers=ananya, json=body(q, lines=tampered)).json()
    assert p["totals"]["cost"] == q["totals"]["cost"]
    # Payment terms must add up to 100%.
    bad = client.put(f"/api/commercial/quotes/{q['id']}", headers=ananya,
                     json=body(q, payment_terms=[{"label": "Advance", "percent": "50"}]))
    assert bad.status_code == 422 and "100%" in bad.json()["detail"]

    # Discount under the floor: a reason is required, then it waits for approval.
    q = client.put(f"/api/commercial/quotes/{q['id']}", headers=ananya, json=body(q, apply_margin_pct="8")).json()
    assert q["totals"]["below_floor"] and q["totals"]["margin_pct"] == "8.0"
    r = client.post(f"/api/commercial/quotes/{q['id']}/finalise", headers=ananya)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "reason_needed"
    q = client.put(f"/api/commercial/quotes/{q['id']}", headers=ananya, json=body(q, internal_note="Price match")).json()
    q = client.post(f"/api/commercial/quotes/{q['id']}/finalise", headers=ananya).json()
    assert q["status"] == "pending_approval"
    assert client.put(f"/api/commercial/quotes/{q['id']}", headers=ananya, json=body(q)).status_code == 409

    # Sent back, repriced at the standard margin, then approved straight away on finalising.
    q = client.post(f"/api/commercial/quotes/{q['id']}/return", headers=sneha, json={"note": "Hold 12% minimum"}).json()
    assert q["status"] == "draft" and q["approval_note"] == "Hold 12% minimum"
    q = client.put(f"/api/commercial/quotes/{q['id']}", headers=ananya, json=body(q, apply_margin_pct="14")).json()
    q = client.post(f"/api/commercial/quotes/{q['id']}/finalise", headers=ananya).json()
    assert q["status"] == "approved" and "floor" in q["approval_note"]
    o = opp(client, ananya, q["opportunity_id"])
    assert Decimal(o["value"]) == Decimal(q["totals"]["price"]) and o["stage"] == "proposal"
    assert client.put(f"/api/commercial/quotes/{q['id']}", headers=ananya, json=body(q)).status_code == 409

    # Revision 2 keeps prices; only one open revision at a time.
    r2 = client.post(f"/api/commercial/quotes/{q['id']}/revise", headers=ananya).json()
    assert r2["revision"] == 2 and r2["totals"]["price"] == q["totals"]["price"]
    assert client.post(f"/api/commercial/quotes/{q['id']}/revise", headers=ananya).status_code == 409


def test_policy_is_admin_only_and_audited(client):
    sneha, ananya = login(client, "demo@iniksa.com"), login(client, "sales@iniksa.com")
    assert client.get("/api/settings/quotations", headers=ananya).status_code == 403
    pol = client.get("/api/settings/quotations", headers=sneha).json()
    assert pol["margin_floor_pct"] == "12"
    bad = client.put("/api/settings/quotations", headers=sneha, json={**pol, "default_margin_pct": "10"})
    assert bad.status_code == 422
    ok = client.put("/api/settings/quotations", headers=sneha, json={**pol, "margin_floor_pct": "15", "default_margin_pct": "20"})
    assert ok.status_code == 200 and ok.json()["margin_floor_pct"] == "15"
    hist = client.get("/api/settings/audit", headers=sneha).json()
    assert any("Margin floor 12% to 15%" in h["detail"] for h in hist)
    assert client.get("/api/commercial/setup", headers=ananya).json()["margin_floor_pct"] == "15"
    client.put("/api/settings/quotations", headers=sneha, json=pol)


def test_commercial_access(client):
    finance, service = login(client, "finance@iniksa.com"), login(client, "service@iniksa.com")
    quotes = client.get("/api/commercial/quotes", headers=finance)
    assert quotes.status_code == 200
    q = quotes.json()[0]
    assert client.post(f"/api/commercial/quotes/{q['id']}/revise", headers=finance).status_code == 403
    assert client.get("/api/commercial/quotes", headers=service).status_code == 403


def test_approved_quote_is_locked_in_the_database():
    eng = create_engine(ADMIN_URL)
    for sql in ("UPDATE quotations SET totals = '{}' WHERE status = 'approved'", "DELETE FROM quotations"):
        with pytest.raises(DBAPIError):
            with eng.begin() as c:
                c.execute(text(sql))
    eng.dispose()
