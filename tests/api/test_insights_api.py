"""Business intelligence: who may export, and the bank entries behind a month of the cash-flow chart."""

from __future__ import annotations

from datetime import date

import pytest

from .conftest import POSTGRES, login

pytestmark = pytest.mark.skipif(not POSTGRES, reason="needs PostgreSQL")


def test_export_permission_by_role(client):
    admin = login(client, "demo@iniksa.com")
    me = lambda h: client.get("/api/me", headers=h).json()  # noqa: E731
    assert me(admin)["can_export"] is True                                   # Admin always
    assert me(login(client, "finance@iniksa.com"))["can_export"] is True     # seeded: Finance and Viewer
    assert me(login(client, "owner@iniksa.com"))["can_export"] is True
    assert me(login(client, "sales@iniksa.com"))["can_export"] is False
    before = client.get("/api/settings/export-roles", headers=admin).json()["roles"]
    r = client.put("/api/settings/export-roles", headers=admin, json={"roles": before + ["sales"]})
    assert r.status_code == 200 and "sales" in r.json()["roles"]
    assert me(login(client, "sales@iniksa.com"))["can_export"] is True
    hist = client.get("/api/settings/audit", headers=admin).json()
    assert any("May now export: Sales" in (h.get("detail") or "") for h in (hist if isinstance(hist, list) else hist.get("items", [])))
    assert client.put("/api/settings/export-roles", headers=admin, json={"roles": ["no_such_role"]}).status_code == 422
    assert client.put("/api/settings/export-roles", headers=login(client, "finance@iniksa.com"), json={"roles": []}).status_code == 403
    client.put("/api/settings/export-roles", headers=admin, json={"roles": before})
    assert me(login(client, "sales@iniksa.com"))["can_export"] is False


def test_cash_month_drill_down(client):
    amit = login(client, "finance@iniksa.com")
    months = client.get("/api/finance/cash", headers=amit).json()["months"]
    busy = next(m for m in reversed(months) if float(m["in"]) or float(m["out"]))
    rows = client.get(f"/api/finance/cash/movements?month={busy['month'][:7]}", headers=amit).json()
    assert rows and all(r["date"].startswith(busy["month"][:7]) for r in rows)
    total_in = sum(float(r["amount"]) for r in rows if r["direction"] == "in")
    total_out = sum(float(r["amount"]) for r in rows if r["direction"] == "out")
    assert round(total_in, 2) == float(busy["in"]) and round(total_out, 2) == float(busy["out"])
    assert client.get("/api/finance/cash/movements?month=2026-13", headers=amit).status_code == 422
    assert client.get(f"/api/finance/cash/movements?month={date.today():%Y-%m}", headers=login(client, "sales@iniksa.com")).status_code == 403
