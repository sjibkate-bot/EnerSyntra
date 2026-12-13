"""CRM API: lead capture, duplicates, qualification, pipeline moves, history, segmentation."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from .conftest import ADMIN_URL, POSTGRES, login

pytestmark = pytest.mark.skipif(not POSTGRES, reason="PostgreSQL not reachable")

LEAD = {
    "company_name": "Nashik Valley Wines", "contact_name": "Asha Pawar", "designation": "Director",
    "phone": "+91 98230 11223", "email": "asha@nashikvalley.example", "city": "Nashik", "state": "Maharashtra",
    "industry": "Food processing", "source": "website", "tariff_category": "HT", "monthly_bill_inr": "620000",
    "sanctioned_load_kva": "260", "roof_area_sqm": "3100", "owner": "Ananya Kulkarni", "notes": "Wants a site visit next week.",
}


def test_meta_lists_stages_sources_and_owners(client):
    m = client.get("/api/crm/meta", headers=login(client)).json()
    assert [s["label"] for s in m["stages"]][:5] == ["Qualified", "Site survey", "Design", "Proposal sent", "Negotiation"]
    assert "Ananya Kulkarni" in m["owners"] and "Amit Deshpande" not in m["owners"]  # finance users do not own deals


def test_estimate_endpoint(client):
    r = client.post("/api/crm/estimate", json={"monthly_bill_inr": "620000", "sanctioned_load_kva": "260",
                                               "roof_area_sqm": "3100", "tariff_category": "HT"}, headers=login(client)).json()
    assert r["kwp"] == "260.00" and r["limited_by"] == "sanctioned_load"


def test_create_lead_and_estimate_is_stored(client):
    h = login(client, "sales@iniksa.com")
    r = client.post("/api/crm/leads", json=LEAD, headers=h)
    assert r.status_code == 201, r.text
    lead = r.json()
    assert lead["status"] == "new" and lead["estimated_kwp"] == "260.00" and lead["created_by"] == "sales@iniksa.com"


@pytest.mark.parametrize("change,message", [
    ({"phone": None, "email": None}, "phone number or an email"),
    ({"gstin": "27ABC"}, "15 characters"),
    ({"email": "not-an-email"}, "email address"),
    ({"industry": "Space mining"}, "industry from the list"),
])
def test_lead_validation(client, change, message):
    r = client.post("/api/crm/leads", json={**LEAD, **change}, headers=login(client))
    assert r.status_code == 422 and message in r.text


def test_finance_role_cannot_capture_leads(client):
    assert client.post("/api/crm/leads", json=LEAD, headers=login(client, "finance@iniksa.com")).status_code == 403


def test_duplicate_check_finds_customer_by_gstin_and_phone(client):
    h = login(client)
    found = client.get("/api/crm/duplicates", params={"gstin": "27aaacs4821k1z2"}, headers=h).json()
    assert any(f["kind"] == "customer" and f["name"] == "Shree Ganesh Textiles" and "same GSTIN" in f["reasons"] for f in found)
    by_phone = client.get("/api/crm/duplicates", params={"phone": "9820041122"}, headers=h).json()
    assert {f["kind"] for f in by_phone} == {"customer", "lead"}  # existing customer and their open lead
    by_name = client.get("/api/crm/duplicates", params={"company": "Shree Ganesh Textiles Pvt Ltd"}, headers=h).json()
    assert any("same company name" in f["reasons"] for f in by_name)


def test_qualify_creates_customer_opportunity_and_history(client):
    h = login(client, "sales@iniksa.com")
    lead = client.post("/api/crm/leads", json={**LEAD, "company_name": "Qualify Test Foods", "phone": "98230 99887",
                                               "email": "q@qualify.example"}, headers=h).json()
    r = client.post(f"/api/crm/leads/{lead['id']}/qualify", json={"title": "Main plant rooftop", "capacity_kwp": "260"}, headers=h)
    assert r.status_code == 200, r.text
    opp_id = r.json()["opportunity_id"]
    opps = {o["id"]: o for o in client.get("/api/crm/opportunities", headers=h).json()}
    assert opps[opp_id]["stage"] == "lead" and opps[opp_id]["customer"] == "Qualify Test Foods"
    assert opps[opp_id]["value"] == "10920000.00"  # 260 kWp × ₹42,000 indicative
    hist = client.get(f"/api/crm/opportunities/{opp_id}/history", headers=h).json()
    assert hist[0]["to_stage"] == "lead" and hist[0]["from_stage"] is None
    again = client.post(f"/api/crm/leads/{lead['id']}/qualify", json={"title": "Again", "capacity_kwp": "10"}, headers=h)
    assert again.status_code == 409


def test_qualify_can_link_existing_customer(client):
    h = login(client)
    leads = client.get("/api/crm/leads?status=new", headers=h).json()
    repeat = next(l for l in leads if l["company_name"] == "Shree Ganesh Textiles")
    customer = next(f for f in client.get("/api/crm/duplicates", params={"gstin": repeat["gstin"]}, headers=h).json()
                    if f["kind"] == "customer")
    before = client.get("/api/crm/segments", headers=h).json()["customers"]
    r = client.post(f"/api/crm/leads/{repeat['id']}/qualify",
                    json={"title": "Weaving unit 2 rooftop", "capacity_kwp": "380", "existing_customer_id": customer["id"]}, headers=h)
    assert r.status_code == 200
    after = client.get("/api/crm/segments", headers=h).json()["customers"]
    assert len(after) == len(before)  # no second customer record


def test_disqualify_needs_reason(client):
    h = login(client)
    lead = client.post("/api/crm/leads", json={**LEAD, "company_name": "Too Small Ltd", "phone": "98230 00001",
                                               "email": "s@small.example"}, headers=h).json()
    assert client.post(f"/api/crm/leads/{lead['id']}/disqualify", json={"reason": ""}, headers=h).status_code == 422
    r = client.post(f"/api/crm/leads/{lead['id']}/disqualify", json={"reason": "Load under 20 kW"}, headers=h).json()
    assert r["status"] == "disqualified" and r["disqualify_reason"] == "Load under 20 kW"


def test_stage_moves_and_history(client):
    h = login(client, "sales@iniksa.com")
    opp = next(o for o in client.get("/api/crm/opportunities", headers=h).json() if o["stage"] == "survey")
    moved = client.post(f"/api/crm/opportunities/{opp['id']}/stage", json={"to_stage": "design", "note": "Survey report approved"},
                        headers=h).json()
    assert moved["stage"] == "design" and moved["probability"] == 35 and moved["days_in_stage"] == 0
    lost = client.post(f"/api/crm/opportunities/{opp['id']}/stage", json={"to_stage": "lost"}, headers=h)
    assert lost.status_code == 409 and "reason" in lost.json()["detail"]
    lost = client.post(f"/api/crm/opportunities/{opp['id']}/stage", json={"to_stage": "lost", "lost_reason": "Price"}, headers=h)
    assert lost.json()["stage"] == "lost" and lost.json()["lost_reason"] == "Price"
    reopen = client.post(f"/api/crm/opportunities/{opp['id']}/stage", json={"to_stage": "lead"}, headers=h)
    assert reopen.status_code == 409
    hist = client.get(f"/api/crm/opportunities/{opp['id']}/history", headers=h).json()
    assert [x["to_stage"] for x in hist[:2]] == ["lost", "design"]
    assert hist[0]["note"].startswith("Lost: Price") and hist[1]["note"] == "Survey report approved"


def test_stage_history_is_append_only():
    eng = create_engine(ADMIN_URL)
    with pytest.raises(DBAPIError, match="immutable"):
        with eng.begin() as c:
            c.execute(text("DELETE FROM opportunity_stage_history"))
    eng.dispose()


def test_segments_add_up(client):
    h = login(client)
    seg = client.get("/api/crm/segments", headers=h).json()
    assert {t["key"] for t in seg["tiers"]} == {"small", "mid", "large"}
    assert sum(c["customers"] for c in seg["cells"]) == len(seg["customers"])
    foundry = next(c for c in seg["cells"] if c["industry"] == "Foundry")
    assert foundry["tier"] == "large"  # 2 MW open-access enquiry


def test_other_tenant_sees_no_crm_data(client):
    h = login(client, "other@example.com")
    assert client.get("/api/crm/leads", headers=h).json() == []
    assert client.get("/api/crm/opportunities", headers=h).json() == []
    assert client.get("/api/crm/segments", headers=h).json()["customers"] == []


# ---- individual (residential) customers --------------------------------------------------------

INDIVIDUAL = {
    "customer_type": "individual", "company_name": "Meera Nair", "property_type": "villa", "phone": "98200 11122",
    "gstin": "27ABCPN1234D1Z5", "city": "Pune", "state": "Maharashtra", "source": "website", "tariff_category": "LT",
    "monthly_bill_inr": "9500", "sanctioned_load_kva": "10", "roof_area_sqm": "120", "owner": "Ananya Kulkarni",
}


def test_individual_lead_needs_no_company_fields(client):
    h = login(client, "sales@iniksa.com")
    r = client.post("/api/crm/leads", json=INDIVIDUAL, headers=h)
    assert r.status_code == 201, r.text
    lead = r.json()
    assert lead["customer_type"] == "individual" and lead["industry"] == "Residential"
    assert lead["contact_name"] == "Meera Nair" and lead["property_label"] == "Villa"
    assert lead["gstin"] == "27ABCPN1234D1Z5" and lead["estimated_kwp"] == "7.50"
    opp = client.post(f"/api/crm/leads/{lead['id']}/qualify", json={"title": "Villa rooftop", "capacity_kwp": "7.5"}, headers=h)
    assert opp.status_code == 200
    seg = client.get("/api/crm/segments", headers=h).json()
    assert any(c["name"] == "Meera Nair" and c["industry"] == "Residential" for c in seg["customers"])


@pytest.mark.parametrize("payload,message", [
    ({**INDIVIDUAL, "property_type": None}, "property type"),
    ({**LEAD, "contact_name": ""}, "contact person"),
    ({**LEAD, "industry": None}, "industry from the list"),
])
def test_required_fields_by_customer_type(client, payload, message):
    r = client.post("/api/crm/leads", json=payload, headers=login(client))
    assert r.status_code == 422 and message in r.text


def test_individual_duplicates_ignore_name(client):
    h = login(client)
    same_name = client.get("/api/crm/duplicates", params={"company": "Rajesh Iyer", "customer_type": "individual"}, headers=h).json()
    assert same_name == []
    same_phone = client.get("/api/crm/duplicates", params={"phone": "9881022417", "customer_type": "individual"}, headers=h).json()
    assert [d["name"] for d in same_phone] == ["Rajesh Iyer"]


def _new_lead(client, h, name, phone):
    return client.post("/api/crm/leads", json={**LEAD, "company_name": name, "phone": phone,
                                               "email": f"{phone[-4:]}@contact.example"}, headers=h).json()


@pytest.mark.parametrize("payload, message", [
    ({"channel": "call", "notes": ""}, "what was discussed"),
    ({"channel": "call", "notes": "   "}, "what was discussed"),
    ({"channel": "call", "notes": "ok"}, "at least 10 characters"),
    ({"notes": "Discussed the roof and the bills."}, "channel"),
    ({"channel": "fax", "notes": "Discussed the roof and the bills."}, "channel"),
    ({"channel": "call", "notes": "Discussed the roof and the bills.", "follow_up_on": "2020-01-01"}, "in the past"),
])
def test_contact_needs_channel_and_discussion(client, payload, message):
    h = login(client, "sales@iniksa.com")
    lead = _new_lead(client, h, "Contact Check Ltd", "98230 00101")
    r = client.post(f"/api/crm/leads/{lead['id']}/contacted", json=payload, headers=h)
    assert r.status_code == 422 and message in r.text
    assert client.get(f"/api/crm/leads/{lead['id']}", headers=h).json()["status"] == "new"
    # Nothing is recorded when the contact is refused.
    assert not [a for a in client.get(f"/api/records/lead/{lead['id']}/activity", headers=h).json() if a["kind"] == "contact"]


def test_contacts_are_kept_as_history(client):
    h = login(client, "sales@iniksa.com")
    lead = _new_lead(client, h, "History Hotels", "98230 00202")
    first = client.post(f"/api/crm/leads/{lead['id']}/contacted", headers=h, json={
        "channel": "call", "notes": "Spoke to Asha; she will send the last 12 months of bills.", "follow_up_on": "2099-01-15"})
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "contacted" and first.json()["next_follow_up_on"] == "2099-01-15"
    assert first.json()["last_contacted_at"]
    # A second contact is added to the history; the lead stays Contacted and the follow-up moves.
    second = client.post(f"/api/crm/leads/{lead['id']}/contacted", headers=h, json={
        "channel": "visit", "notes": "Site visit done; roof is RCC, about 3,000 m² usable."}).json()
    assert second["status"] == "contacted" and second["next_follow_up_on"] is None
    contacts = [a for a in client.get(f"/api/records/lead/{lead['id']}/activity", headers=h).json() if a["kind"] == "contact"]
    assert [(c["channel_label"], c["follow_up_on"]) for c in contacts] == [("Site visit", None), ("Phone call", "2099-01-15")]
    assert contacts[1]["body"].startswith("Spoke to Asha") and contacts[0]["author_name"] == "Ananya Kulkarni"


def test_contact_history_follows_lead_to_opportunity(client):
    h = login(client, "sales@iniksa.com")
    lead = _new_lead(client, h, "Follow Through Foods", "98230 00303")
    client.post(f"/api/crm/leads/{lead['id']}/contacted", headers=h, json={"channel": "meeting", "notes": "Met the director at their office."})
    opp = client.post(f"/api/crm/leads/{lead['id']}/qualify", headers=h, json={"title": "Rooftop", "capacity_kwp": "250"}).json()
    acts = client.get(f"/api/records/opportunity/{opp['opportunity_id']}/activity", headers=h).json()
    assert any(a["kind"] == "contact" and a["from_lead"] and a["channel_label"] == "Meeting" for a in acts)
    # A qualified lead takes no more lead contacts.
    late = client.post(f"/api/crm/leads/{lead['id']}/contacted", headers=h, json={"channel": "call", "notes": "Called again about the price."})
    assert late.status_code == 409


def test_contact_needs_sales_role(client):
    h = login(client, "sales@iniksa.com")
    lead = _new_lead(client, h, "Role Check Ltd", "98230 00404")
    r = client.post(f"/api/crm/leads/{lead['id']}/contacted", headers=login(client, "finance@iniksa.com"),
                    json={"channel": "call", "notes": "Finance should not log sales calls."})
    assert r.status_code == 403


def test_contact_entries_cannot_be_changed():
    eng = create_engine(ADMIN_URL)
    with pytest.raises(DBAPIError, match="immutable"):
        with eng.begin() as c:
            c.execute(text("UPDATE record_comments SET body = 'rewritten' WHERE kind = 'contact'"))
    eng.dispose()
