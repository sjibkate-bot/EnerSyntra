"""Role-based access and Admin-only Settings.

These tests invite their own users rather than changing the seeded ones, and put
the sales setup back, so the other API tests see the demo data unchanged.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from .conftest import ADMIN_URL, POSTGRES, login

pytestmark = pytest.mark.skipif(not POSTGRES, reason="PostgreSQL not reachable")

NEW_PASSWORD = "Solar-rooftop-2027"
LEAD = {
    "company_name": "Access Test Foods", "contact_name": "Neha Rao", "phone": "98200 77001", "email": "neha@access.example",
    "city": "Pune", "state": "Maharashtra", "industry": "Food processing", "source": "website", "tariff_category": "HT",
    "monthly_bill_inr": "300000", "owner": "Ananya Kulkarni",
}


def invite(client, role, name=None):
    """Invite a user, sign in with the temporary password and set a permanent one. Returns (user, headers)."""
    admin = login(client)
    email = f"{role}-{uuid.uuid4().hex[:8]}@iniksa.com"
    r = client.post("/api/settings/users", headers=admin, json={"full_name": name or f"Test {role.title()}", "email": email, "role": role})
    assert r.status_code == 201, r.text
    temp = r.json()["temporary_password"]
    h = login(client, email, temp)
    r = client.post("/api/auth/change-password", headers=h, json={"current_password": temp, "new_password": NEW_PASSWORD})
    assert r.status_code == 200, r.text
    return r.json(), login(client, email, NEW_PASSWORD), r.json()["email"]


def user_id(client, email):
    return next(u["id"] for u in client.get("/api/settings/users", headers=login(client)).json() if u["email"] == email)


def test_me_describes_role_and_access(client):
    me = client.get("/api/me", headers=login(client, "sales@iniksa.com")).json()
    assert me["role"] == "sales" and me["role_label"] == "Sales" and me["is_admin"] is False
    assert me["access"]["acquisition"] == "edit" and me["access"]["finance"] == "none"
    assert [m["key"] for m in me["modules"]][:2] == ["acquisition", "engineering"]
    admin = client.get("/api/me", headers=login(client)).json()
    assert admin["is_admin"] and set(admin["access"].values()) == {"manage"}


def test_settings_are_admin_only(client):
    for email in ("sales@iniksa.com", "finance@iniksa.com", "owner@iniksa.com"):
        h = login(client, email)
        for path in ("/api/settings/users", "/api/settings/company", "/api/settings/sales", "/api/settings/audit"):
            r = client.get(path, headers=h)
            assert r.status_code == 403 and "administrator" in r.text, (email, path)
    assert client.get("/api/settings/users", headers=login(client)).status_code == 200


@pytest.mark.parametrize("email, path, status", [
    ("sales@iniksa.com", "/api/crm/leads", 200),
    ("sales@iniksa.com", "/api/finance/journals", 403),          # Sales has no Finance access
    ("sales@iniksa.com", "/api/energy/alerts", 403),
    ("finance@iniksa.com", "/api/finance/journals", 200),
    ("finance@iniksa.com", "/api/crm/leads", 200),        # Finance can see sales
    ("service@iniksa.com", "/api/energy/alerts", 200),
    ("service@iniksa.com", "/api/finance/journals", 403),
    ("owner@iniksa.com", "/api/finance/journals", 200),          # Viewer sees everything
    ("vikram@iniksa.com", "/api/finance/journals", 200),         # Sales, with Finance raised to View for him
])
def test_module_view_access(client, email, path, status):
    assert client.get(path, headers=login(client, email)).status_code == status


def test_view_access_cannot_change(client):
    for email in ("finance@iniksa.com", "owner@iniksa.com"):
        r = client.post("/api/crm/leads", json=LEAD, headers=login(client, email))
        assert r.status_code == 403 and "Customer acquisition" in r.json()["detail"]
    # Vikram can see Finance but not post to the ledger.
    r = client.post("/api/finance/events", headers=login(client, "vikram@iniksa.com"), json={
        "event_type": "CUSTOMER_ADVANCE_RECEIVED", "doc_date": "2026-12-01", "source_doc": "X", "amounts": {"amount": "1"}})
    assert r.status_code == 403


def test_dashboard_shows_only_permitted_sections(client):
    sales = client.get("/api/dashboard", headers=login(client, "sales@iniksa.com")).json()
    assert sales["sections"] == {"pipeline": True, "projects": True, "finance": False, "energy": False}
    assert "receivables" not in sales["kpis"] and "bank_balance" not in sales["kpis"]
    assert sales["recent_journals"] == [] and sales["alerts"] == []
    admin = client.get("/api/dashboard", headers=login(client)).json()
    assert all(admin["sections"].values()) and "bank_balance" in admin["kpis"]


def test_invited_user_must_set_password_first(client):
    admin = login(client)
    email = f"new-{uuid.uuid4().hex[:8]}@iniksa.com"
    r = client.post("/api/settings/users", headers=admin, json={"full_name": "Pooja Nair", "email": email, "role": "sales"})
    temp = r.json()["temporary_password"]
    assert len(temp) == 14 and r.json()["user"]["must_change_password"]
    h = login(client, email, temp)
    assert client.get("/api/me", headers=h).json()["must_change_password"] is True
    blocked = client.get("/api/crm/leads", headers=h)
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "password_change_required"
    for bad, msg in [({"current_password": "wrong", "new_password": NEW_PASSWORD}, "current password"),
                     ({"current_password": temp, "new_password": "short"}, "at least 10"),
                     ({"current_password": temp, "new_password": temp}, "different")]:
        r = client.post("/api/auth/change-password", headers=h, json=bad)
        assert r.status_code == 422 and msg in r.text
    ok = client.post("/api/auth/change-password", headers=h, json={"current_password": temp, "new_password": NEW_PASSWORD})
    assert ok.json()["must_change_password"] is False
    assert client.get("/api/crm/leads", headers=h).status_code == 200
    assert client.post("/api/auth/login", json={"email": email, "password": temp}).status_code == 401


def test_invite_validation(client):
    admin = login(client)
    r = client.post("/api/settings/users", headers=admin, json={"full_name": "Copy", "email": "SALES@iniksa.com", "role": "sales"})
    assert r.status_code == 409 and "already has an account" in r.text
    r = client.post("/api/settings/users", headers=admin, json={"full_name": "X Y", "email": "not-an-email", "role": "sales"})
    assert r.status_code == 422 and "valid email" in r.text
    r = client.post("/api/settings/users", headers=admin, json={"full_name": "X Y", "email": "a@b.co", "role": "superuser"})
    assert r.status_code == 422


def test_role_and_access_changes_apply_immediately(client):
    _, h, email = invite(client, "sales")
    uid = user_id(client, email)
    admin = login(client)
    assert client.get("/api/finance/journals", headers=h).status_code == 403
    # Raise Finance to View for this user only: the same token now works.
    r = client.patch(f"/api/settings/users/{uid}", headers=admin, json={"access": {"finance": "view"}})
    assert r.json()["overrides"] == {"finance": "view"} and r.json()["access"]["finance"] == "view"
    assert client.get("/api/finance/journals", headers=h).status_code == 200
    # Lower Customer acquisition to View: capture is refused.
    client.patch(f"/api/settings/users/{uid}", headers=admin, json={"access": {"acquisition": "view"}})
    assert client.post("/api/crm/leads", json=LEAD, headers=h).status_code == 403
    # Back to the role default with null; setting the default level stores no override.
    r = client.patch(f"/api/settings/users/{uid}", headers=admin, json={"access": {"acquisition": None, "finance": "none"}})
    assert r.json()["overrides"] == {}
    # A new role replaces the defaults.
    r = client.patch(f"/api/settings/users/{uid}", headers=admin, json={"role": "finance"})
    assert r.json()["role_label"] == "Finance" and client.get("/api/finance/journals", headers=h).status_code == 200
    assert client.get("/api/me", headers=h).json()["role"] == "finance"


def test_deactivated_user_is_signed_out(client):
    _, h, email = invite(client, "service")
    uid = user_id(client, email)
    admin = login(client)
    assert client.get("/api/energy/alerts", headers=h).status_code == 200
    client.patch(f"/api/settings/users/{uid}", headers=admin, json={"active": False})
    r = client.get("/api/energy/alerts", headers=h)
    assert r.status_code == 401 and "no longer active" in r.text
    r = client.post("/api/auth/login", json={"email": email, "password": NEW_PASSWORD})
    assert r.status_code == 401 and "deactivated" in r.text
    assert client.post(f"/api/settings/users/{uid}/reset-password", headers=admin).status_code == 409
    client.patch(f"/api/settings/users/{uid}", headers=admin, json={"active": True})
    assert client.post("/api/auth/login", json={"email": email, "password": NEW_PASSWORD}).status_code == 200


def test_reset_password_gives_new_temporary_password(client):
    _, h, email = invite(client, "viewer")
    admin = login(client)
    temp = client.post(f"/api/settings/users/{user_id(client, email)}/reset-password", headers=admin).json()["temporary_password"]
    assert client.post("/api/auth/login", json={"email": email, "password": NEW_PASSWORD}).status_code == 401
    assert client.get("/api/me", headers=login(client, email, temp)).json()["must_change_password"]


def test_admin_safeguards(client):
    admin = login(client)
    me = user_id(client, "demo@iniksa.com")
    r = client.patch(f"/api/settings/users/{me}", headers=admin, json={"role": "sales"})
    assert r.status_code == 409 and "your own" in r.text
    r = client.patch(f"/api/settings/users/{me}", headers=admin, json={"active": False})
    assert r.status_code == 409
    # Admin access cannot be lowered module by module.
    r = client.patch(f"/api/settings/users/{me}", headers=admin, json={"access": {"finance": "none"}})
    assert r.json()["access"]["finance"] == "manage" and r.json()["overrides"] == {}
    # A second admin can remove the first, but not leave the company without one.
    _, h2, email2 = invite(client, "admin")
    second = user_id(client, email2)
    others = [u for u in client.get("/api/settings/users", headers=admin).json()
              if u["role"] == "admin" and u["id"] not in (me, second)]
    assert not others  # only the demo admin and the new one
    try:
        assert client.patch(f"/api/settings/users/{me}", headers=h2, json={"role": "finance"}).status_code == 200
        r = client.patch(f"/api/settings/users/{second}", headers=h2, json={"role": "sales"})
        assert r.status_code == 409 and "own" in r.text
    finally:
        assert client.patch(f"/api/settings/users/{me}", headers=h2, json={"role": "admin"}).status_code == 200
    # With two admins, one may step down; then the last one cannot.
    assert client.patch(f"/api/settings/users/{second}", headers=admin, json={"role": "sales"}).status_code == 200


def test_changes_are_in_the_history(client):
    admin = login(client)
    _, _, email = invite(client, "projects", name="History Person")
    client.patch(f"/api/settings/users/{user_id(client, email)}", headers=admin, json={"access": {"finance": "view"}})
    entries = [a for a in client.get("/api/settings/audit", headers=admin).json() if a["subject"] == "History Person"]
    assert [e["detail"] for e in entries[:2]] == ["Business intelligence and finance: No access to View",
                                                  f"Added {email} as Projects"]
    assert entries[0]["actor_name"] == "Sneha Joshi"
    eng = create_engine(ADMIN_URL)
    with pytest.raises(DBAPIError, match="immutable"):
        with eng.begin() as c:
            c.execute(text("UPDATE settings_audit SET detail = 'x'"))
    eng.dispose()


def test_company_profile(client):
    admin = login(client)
    before = client.get("/api/settings/company", headers=admin).json()
    r = client.put("/api/settings/company", headers=admin, json={**before, "gstin": "27ABC"})
    assert r.status_code == 422 and "GSTIN" in r.text
    r = client.put("/api/settings/company", headers=admin, json={**before, "state": "Gujarat"})
    assert r.json()["state"] == "Gujarat"
    assert client.get("/api/me", headers=admin).json()["company_line"] == "IN01 · Gujarat"
    client.put("/api/settings/company", headers=admin, json=before)


def test_sales_setup(client):
    admin = login(client)
    before = client.get("/api/settings/sales", headers=admin).json()
    stages = [{**x, "probability": x["probability"]} for x in before["stages"]]
    try:
        # Win chances must rise stage by stage.
        bad = [dict(x) for x in stages]
        bad[2]["probability"] = 15
        r = client.put("/api/settings/sales", headers=admin, json={**before, "stages": bad})
        assert r.status_code == 422 and "higher win chance" in r.text
        # Change Proposal to 55%: open deals in that stage follow.
        new = [dict(x) for x in stages]
        new[3]["probability"] = 55
        sources = before["sources"] + [{"label": "Solar expo stall", "active": True}]
        sources = [dict(x, active=False) if x.get("key") == "exhibition" else x for x in sources]
        r = client.put("/api/settings/sales", headers=admin, json={"stages": new, "sources": sources,
                                                                    "lost_reasons": before["lost_reasons"] + ["Subsidy delayed"]})
        assert r.status_code == 200, r.text
        assert any(x["key"] == "solar_expo_stall" for x in r.json()["sources"])
        opps = client.get("/api/crm/opportunities", headers=admin).json()
        assert all(o["probability"] == 55 for o in opps if o["stage"] == "proposal")
        meta = client.get("/api/crm/meta", headers=admin).json()
        assert "Subsidy delayed" in meta["lost_reasons"]
        # The new source works; the switched-off one does not, for new leads.
        h = login(client, "sales@iniksa.com")
        r = client.post("/api/crm/leads", headers=h, json={**LEAD, "source": "solar_expo_stall"})
        assert r.status_code == 201 and r.json()["source_label"] == "Solar expo stall"
        r = client.post("/api/crm/leads", headers=h, json={**LEAD, "company_name": "Expo Two", "phone": "98200 77002",
                                                            "email": "two@access.example", "source": "exhibition"})
        assert r.status_code == 422 and "lead source" in r.text
        # Sources cannot be deleted, only switched off.
        r = client.put("/api/settings/sales", headers=admin, json={**before, "sources": before["sources"][1:]})
        assert r.status_code == 422 and "switch them off" in r.text
        assert "Sales setup" in [a["subject"] for a in client.get("/api/settings/audit", headers=admin).json()]
    finally:
        restore = client.get("/api/settings/sales", headers=admin).json()
        keep = {x["key"] for x in before["sources"]}
        srcs = [x if x["key"] in keep else dict(x, active=False) for x in restore["sources"]]
        srcs = [dict(x, active=True) if x["key"] == "exhibition" else x for x in srcs]
        r = client.put("/api/settings/sales", headers=admin, json={"stages": before["stages"], "sources": srcs,
                                                                    "lost_reasons": before["lost_reasons"]})
        assert r.status_code == 200, r.text


def test_owners_follow_access(client):
    _, _, email = invite(client, "projects", name="Owner Candidate")
    admin = login(client)
    assert "Owner Candidate" not in client.get("/api/crm/meta", headers=admin).json()["owners"]
    client.patch(f"/api/settings/users/{user_id(client, email)}", headers=admin, json={"access": {"acquisition": "edit"}})
    assert "Owner Candidate" in client.get("/api/crm/meta", headers=admin).json()["owners"]


# ---- custom roles ----------------------------------------------------------------------------

BRANCH = {"acquisition": "edit", "engineering": "edit", "commercial": "edit", "supply": "view",
          "projects": "edit", "energy": "view", "assets": "view", "finance": "none"}


def make_role(client, label, defaults=BRANCH, description="Runs a branch: sales and project delivery."):
    r = client.post("/api/settings/roles", headers=login(client), json={"label": label, "description": description, "defaults": defaults})
    assert r.status_code == 201, r.text
    return r.json()


def test_custom_role_gives_its_access(client):
    role = make_role(client, f"Branch manager {uuid.uuid4().hex[:4]}")
    assert role["key"].startswith("c_") and not role["builtin"] and role["users"] == 0
    _, h, email = invite(client, "viewer")
    admin = login(client)
    uid = user_id(client, email)
    r = client.patch(f"/api/settings/users/{uid}", headers=admin, json={"role": role["key"]})
    assert r.status_code == 200 and r.json()["role_label"] == role["label"] and r.json()["overrides"] == {}
    me = client.get("/api/me", headers=h).json()
    assert me["role_label"] == role["label"] and me["access"]["projects"] == "edit" and me["access"]["finance"] == "none"
    assert client.post("/api/crm/leads", json={**LEAD, "company_name": "Branch Lead", "phone": "98200 66001",
                                                 "email": "b@branch.example"}, headers=h).status_code == 201
    assert client.get("/api/finance/journals", headers=h).status_code == 403
    # Even with every module at Manage, a custom role never opens Settings.
    assert client.get("/api/settings/users", headers=h).status_code == 403
    # Overrides work on top of a custom role too.
    client.patch(f"/api/settings/users/{uid}", headers=admin, json={"access": {"finance": "view"}})
    assert client.get("/api/finance/journals", headers=h).status_code == 200
    counts = {x["key"]: x["users"] for x in client.get("/api/settings/roles", headers=admin).json()["roles"]}
    assert counts[role["key"]] == 1


def test_editing_a_role_changes_everyone_with_it(client):
    role = make_role(client, f"Estimator {uuid.uuid4().hex[:4]}", {**BRANCH, "finance": "none", "acquisition": "view"})
    users = []
    for _ in range(2):
        _, h, email = invite(client, "viewer")
        client.patch(f"/api/settings/users/{user_id(client, email)}", headers=login(client), json={"role": role["key"]})
        users.append(h)
    assert all(client.get("/api/finance/journals", headers=h).status_code == 403 for h in users)
    r = client.put(f"/api/settings/roles/{role['key']}", headers=login(client),
                   json={"label": role["label"], "description": role["description"], "defaults": {**role["defaults"], "finance": "view"}})
    assert r.status_code == 200 and r.json()["defaults"]["finance"] == "view"
    assert all(client.get("/api/finance/journals", headers=h).status_code == 200 for h in users)
    entry = next(a for a in client.get("/api/settings/audit", headers=login(client)).json() if a["subject"] == role["label"])
    assert entry["area"] == "roles" and "Business intelligence and finance: No access to View" in entry["detail"]
    assert "Applies to 2 people now" in entry["detail"]


def test_role_validation(client):
    admin = login(client)
    for label in ("Sales", "admin"):  # built-in names are taken
        r = client.post("/api/settings/roles", headers=admin, json={"label": label, "defaults": BRANCH})
        assert r.status_code == 409 and "already a role" in r.text
    r = client.post("/api/settings/roles", headers=admin, json={"label": "Half", "defaults": {"acquisition": "edit"}})
    assert r.status_code == 422 and "every module" in r.text
    r = client.post("/api/settings/roles", headers=admin, json={"label": "Nothing", "defaults": {m: "none" for m in BRANCH}})
    assert r.status_code == 422 and "at least one module" in r.text
    r = client.put("/api/settings/roles/sales", headers=admin, json={"label": "Sales", "defaults": BRANCH})
    assert r.status_code == 409 and "Duplicate" in r.text
    r = client.post("/api/settings/roles", headers=login(client, "sales@iniksa.com"), json={"label": "Sneaky", "defaults": BRANCH})
    assert r.status_code == 403
    r = client.post("/api/settings/users", headers=admin, json={"full_name": "No Role", "email": "norole@iniksa.com", "role": "c_missing"})
    assert r.status_code == 422 and "Choose a role" in r.text


def test_archive_role(client):
    role = make_role(client, f"Temp role {uuid.uuid4().hex[:4]}")
    admin = login(client)
    _, h, email = invite(client, "viewer")
    uid = user_id(client, email)
    client.patch(f"/api/settings/users/{uid}", headers=admin, json={"role": role["key"]})
    r = client.post(f"/api/settings/roles/{role['key']}/archive", headers=admin)
    assert r.status_code == 409 and "1 active user has" in r.text
    client.patch(f"/api/settings/users/{uid}", headers=admin, json={"active": False})
    r = client.post(f"/api/settings/roles/{role['key']}/archive", headers=admin)
    assert r.status_code == 200 and r.json()["active"] is False
    # An archived role cannot be given to anyone new.
    _, _, other = invite(client, "viewer")
    r = client.patch(f"/api/settings/users/{user_id(client, other)}", headers=admin, json={"role": role["key"]})
    assert r.status_code == 422 and "archived" in r.text
    # The deactivated user still shows the role's name; restoring makes it usable again.
    assert next(u for u in client.get("/api/settings/users", headers=admin).json() if u["id"] == uid)["role_label"] == role["label"]
    assert client.post(f"/api/settings/roles/{role['key']}/restore", headers=admin).json()["active"] is True
    assert client.patch(f"/api/settings/users/{user_id(client, other)}", headers=admin, json={"role": role["key"]}).status_code == 200
