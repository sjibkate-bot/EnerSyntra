"""Finance setup: milestone invoices, the GST split, TDS deducted by customers, the account mapping with
maker-checker, the lock date, the chart of accounts, the printed tax invoice and cost masking."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from .conftest import POSTGRES, login

pytestmark = pytest.mark.skipif(not POSTGRES, reason="needs PostgreSQL")
TODAY = date.today().isoformat()


def ledger(client, h, account: str) -> Decimal:
    rows = client.get("/api/finance/trial-balance", headers=h).json()["rows"]
    return next((Decimal(r["balance"]) for r in rows if r["account"] == account), Decimal("0"))


def milestone(client, h, project: str, name: str) -> dict:
    return next(m for m in client.get(f"/api/finance/projects/{project}/milestones", headers=h).json()["items"] if m["name"] == name)


def test_seeded_milestones_show_what_is_billed(client):
    h = login(client, "finance@iniksa.com")
    plan = client.get("/api/finance/projects/PRJ-003/milestones", headers=h).json()
    assert plan["complete"] and plan["planned"] == plan["contract_value"] == "21000000.00"
    narmada = {m["name"]: m for m in client.get("/api/finance/projects/PRJ-004/milestones", headers=h).json()["items"]}
    assert narmada["Installation complete"]["proforma_number"] and narmada["Installation complete"]["status"] == "to_bill"
    by = {m["name"]: m for m in plan["items"]}
    assert by["Supply of modules and inverters"]["status"] == "paid"
    assert by["Installation complete"]["status"] == "invoiced"
    assert by["Commissioning"]["status"] == "to_bill" and by["Commissioning"]["amount"] == "2100000.00"
    assert [x["percent"] for x in plan["template"]] == ["10", "60", "20", "10"]


def test_milestone_invoice_is_18_percent_and_bills_once(client):
    h = login(client, "finance@iniksa.com")
    m = milestone(client, h, "PRJ-003", "Commissioning")
    r = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-003", "milestone_id": m["id"], "date": TODAY})
    inv = r.json()
    assert r.status_code == 201 and inv["taxable"] == "2100000.00" and inv["igst"] == "378000.00" and inv["total"] == "2478000.00"
    assert [(x["hsn_sac"], x["rate"]) for x in inv["tax_lines"]] == [("9954", "18")]


def test_milestone_invoice_splits_gst_70_30_when_chosen(client):
    h = login(client, "finance@iniksa.com")
    m = milestone(client, h, "PRJ-002", "Installation complete")
    preview = client.post("/api/finance/invoices/preview", headers=h, json={"project": "PRJ-002", "milestone_id": m["id"],
                                                                            "treatment": "split"}).json()
    assert preview["supply_type"] == "intra" and preview["place_of_supply"] == "Maharashtra"
    r = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-002", "milestone_id": m["id"], "treatment": "split",
                                                              "date": TODAY})
    assert r.status_code == 201, r.text
    inv = r.json()
    # 50% of 79.2 L: 70% goods at 5% and 30% services at 18%, within Maharashtra so CGST + SGST.
    assert inv["taxable"] == "3960000.00" and inv["gst"] == "352440.00" and inv["total"] == "4312440.00"
    assert inv["cgst"] == inv["sgst"] == "176220.00" and inv["igst"] == "0.00"
    assert [(x["hsn_sac"], x["rate"], x["taxable"]) for x in inv["tax_lines"]] == [("8541", "5", "2772000.00"), ("9954", "18", "1188000.00")]
    assert inv["milestone_name"] == "Installation complete" and inv["description"] == "Installation complete"
    assert preview["total"] == inv["total"]
    again = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-002", "milestone_id": m["id"], "date": TODAY})
    assert again.status_code == 409 and "already been invoiced" in again.text
    other = milestone(client, h, "PRJ-003", "Performance test after 3 months")
    r = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-002", "milestone_id": other["id"], "date": TODAY})
    assert r.status_code == 422 and "milestone of this project" in r.text


def test_inter_state_invoice_is_igst(client):
    h = login(client, "finance@iniksa.com")
    r = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-005", "description": "Variation: extra earthing pits",
                                                              "taxable": "100000", "date": TODAY})
    inv = r.json()
    assert r.status_code == 201 and inv["igst"] == "18000.00" and inv["cgst"] == "0.00" and inv["place_of_supply"] == "Gujarat"
    assert inv["milestone_id"] is None


def test_milestone_plan_rules(client):
    h = login(client, "finance@iniksa.com")
    url = "/api/finance/projects/PRJ-005/milestones"
    r = client.put(url, headers=h, json={"items": [{"name": "Supply", "percent": "50"}, {"name": "Installation", "percent": "30"}]})
    assert r.status_code == 422 and "add up to 80%" in r.text
    r = client.put(url, headers=h, json={"items": [{"name": "Supply", "percent": "50"}, {"name": "Installation", "percent": "30"},
                                                   {"name": "Commissioning", "percent": "20"}]})
    assert r.status_code == 200, r.text
    assert [x["amount"] for x in r.json()["items"]] == ["8600000.00", "5160000.00", "3440000.00"]
    # An invoiced milestone can be neither changed nor removed.
    plan = client.get("/api/finance/projects/PRJ-003/milestones", headers=h).json()["items"]
    edited = [{"id": x["id"], "name": x["name"], "percent": "55" if i == 0 else x["percent"]} for i, x in enumerate(plan)]
    r = client.put("/api/finance/projects/PRJ-003/milestones", headers=h, json={"items": edited})
    assert r.status_code == 422 and "cannot be changed" in r.text
    r = client.put("/api/finance/projects/PRJ-003/milestones", headers=h,
                   json={"items": [{"id": x["id"], "name": x["name"], "percent": x["percent"]} for x in plan[1:]]})
    assert r.status_code == 422 and "cannot be removed" in r.text
    # Only people who can edit Finance change milestones.
    assert client.put(url, headers=login(client, "vikram@iniksa.com"), json={"items": []}).status_code == 403


def test_customer_tds_settles_the_invoice_and_is_recoverable(client):
    h = login(client, "finance@iniksa.com")
    inv = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-001", "description": "Variation: extra inverter",
                                                                "taxable": "200000", "treatment": "single", "gst_rate": "18",
                                                                "date": TODAY}).json()
    tds0, bank0 = ledger(client, h, "140300"), ledger(client, h, "110100")
    r = client.post(f"/api/finance/invoices/{inv['id']}/payments", headers=h, json={"amount": "232000", "tds": "4000", "date": TODAY})
    assert r.status_code == 201 and r.json()["status"] == "paid"
    assert ledger(client, h, "140300") == tds0 + 4000 and ledger(client, h, "110100") == bank0 + 232000
    big = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-001", "description": "Variation: cable tray",
                                                                "taxable": "10000", "treatment": "single", "gst_rate": "18",
                                                                "date": TODAY}).json()
    r = client.post(f"/api/finance/invoices/{big['id']}/payments", headers=h, json={"amount": "9000", "tds": "2000", "date": TODAY})
    assert r.status_code == 422 and "TDS above 10%" in r.text


def test_supplier_tds_from_the_tds_type(client):
    h = login(client, "finance@iniksa.com")
    setup = client.get("/api/finance/setup", headers=h).json()
    patil = next(v["id"] for v in setup["vendors"] if v["name"].startswith("Patil"))
    r = client.post("/api/finance/bills", headers=h, json={"vendor_id": patil, "kind": "service", "project": "PRJ-005",
                                                           "description": "Earthing crew", "reference": "PE/T/9", "taxable": "50000",
                                                           "tds_nature": "contractor_firm", "date": TODAY})
    bill = r.json()
    assert r.status_code == 201 and bill["tds"] == "1000.00" and bill["cgst"] == bill["sgst"] == "4500.00" and bill["total"] == "58000.00"
    r = client.post("/api/finance/bills", headers=h, json={"vendor_id": patil, "kind": "service", "project": "PRJ-005",
                                                           "description": "Earthing crew", "reference": "PE/T/10", "taxable": "50000",
                                                           "tds_nature": "nope", "date": TODAY})
    assert r.status_code == 422 and "TDS type" in r.text


def test_account_mapping_needs_a_second_finance_manager(client):
    f, a = login(client, "finance@iniksa.com"), login(client, "demo@iniksa.com")
    r = client.post("/api/finance/accounts", headers=f, json={"code": "410200", "name": "Revenue - variations", "type": "income",
                                                              "group": "Revenue from projects"})
    assert r.status_code == 201, r.text
    cfg = client.get("/api/finance/config", headers=f).json()
    start = cfg["mapping"]["version"]
    accounts = {**cfg["mapping"]["accounts"], "revenue": "410200"}
    assert client.post("/api/finance/mapping", headers=f, json={"accounts": accounts}).status_code == 422   # a reason is needed
    bad = {**accounts, "receivable": "410100"}
    r = client.post("/api/finance/mapping", headers=f, json={"accounts": bad, "note": "x"})
    assert r.status_code == 422 and "asset account" in r.text
    r = client.post("/api/finance/mapping", headers=f, json={"accounts": accounts, "note": "Book variations separately"})
    assert r.status_code == 200 and r.json()["changes"][0]["to"] == "410200"
    assert client.post("/api/finance/mapping/approve", headers=f).status_code == 403          # not your own change
    # While the change waits, the account in it cannot be switched off.
    r = client.put("/api/finance/accounts/410200", headers=f, json={"name": "Revenue - variations", "group": "Revenue from projects",
                                                                    "active": False})
    assert r.status_code == 422 and "waiting for approval" in r.text
    r = client.post("/api/finance/mapping/approve", headers=a)
    assert r.status_code == 200 and r.json()["version"] == start + 1
    inv = client.post("/api/finance/invoices", headers=f, json={"project": "PRJ-005", "description": "Variation: monitoring",
                                                                "taxable": "50000", "treatment": "single", "gst_rate": "18",
                                                                "date": TODAY}).json()
    journal = next(j for j in client.get("/api/finance/journals?limit=20", headers=f).json() if j["journal_id"] == inv["journal_id"])
    assert journal["rule"] == f"AR-INVOICE v{start + 1}" and {ln["account"] for ln in journal["lines"]} >= {"410200"}
    # A mapped account cannot be switched off; put the mapping back the same way.
    r = client.put("/api/finance/accounts/410200", headers=f, json={"name": "Revenue - variations", "group": "Revenue from projects",
                                                                    "active": False})
    assert r.status_code == 422 and "account mapping" in r.text
    back = {**accounts, "revenue": "410100"}
    assert client.post("/api/finance/mapping", headers=a, json={"accounts": back, "note": "Back to one revenue account"}).status_code == 200
    assert client.post("/api/finance/mapping/approve", headers=f).json()["version"] == start + 2
    # Only the finance manager level changes setup.
    v = login(client, "vikram@iniksa.com")
    assert client.post("/api/finance/accounts", headers=v, json={"code": "410300", "name": "X", "type": "income", "group": "Y"}).status_code == 403
    history = client.get("/api/finance/history", headers=f).json()
    assert any(h["subject"] == f"Account mapping version {start + 1} approved" for h in history)


def test_chart_of_accounts_rules(client):
    h = login(client, "finance@iniksa.com")
    assert "six digits" in client.post("/api/finance/accounts", headers=h, json={"code": "41", "name": "Short", "type": "income",
                                                                                 "group": "G"}).text
    assert client.post("/api/finance/accounts", headers=h, json={"code": "110100", "name": "Again", "type": "asset",
                                                                 "group": "Bank and cash"}).status_code == 409
    r = client.put("/api/finance/accounts/110100", headers=h, json={"name": "Bank - current account", "group": "Bank and cash", "active": False})
    assert r.status_code == 422
    tree = client.get("/api/finance/config", headers=h).json()["chart"]["tree"]
    assert [t["label"] for t in tree] == ["Assets", "Liabilities", "Equity", "Income", "Expenses"]
    taxes = next(g for g in tree[0]["groups"] if g["name"] == "Taxes recoverable")
    assert {a["code"] for a in taxes["accounts"]} >= {"140100", "140110", "140120", "140300"}


def test_lock_date_closes_the_books(client):
    f = login(client, "finance@iniksa.com")
    cfg = client.get("/api/finance/config", headers=f).json()
    seeded = cfg["lock"]["lock_date"]
    assert seeded and date.fromisoformat(seeded) < date.today()
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    assert client.put("/api/finance/lock", headers=f, json={"lock_date": TODAY}).status_code == 422          # must be before today
    assert client.put("/api/finance/lock", headers=f, json={"lock_date": yesterday}).status_code == 200
    r = client.post("/api/finance/invoices", headers=f, json={"project": "PRJ-005", "description": "Back-dated", "taxable": "1000",
                                                              "date": yesterday})
    assert r.status_code == 422 and "closed up to" in r.text
    r = client.post("/api/finance/events", headers=f, json={"event_key": "LOCK-1", "event_type": "GRN_POSTED", "event_date": yesterday,
                                                            "amounts": {"value": "1"}, "attributes": {"document_type": "PO"},
                                                            "dimensions": {"warehouse": "WH-01"}})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "PERIOD_CLOSED"
    r = client.put("/api/finance/lock", headers=f, json={"lock_date": seeded})
    assert r.status_code == 422 and "needs a reason" in r.text
    assert client.put("/api/finance/lock", headers=f, json={"lock_date": seeded, "reason": "Test reopening"}).status_code == 200


def test_tax_setup_validation_and_save(client):
    f = login(client, "finance@iniksa.com")
    tax = client.get("/api/finance/config", headers=f).json()["tax"]
    assert tax["invoice_treatment"] == "single" and tax["single"]["rate"] == "18" and tax["split"]["goods_pct"] == "70"
    bad = {**tax, "split": {**tax["split"], "goods_pct": "0"}}
    assert client.put("/api/finance/tax", headers=f, json=bad).status_code == 422
    changed = {**tax, "gst_rates": ["0", "5", "18", "28", "40"]}
    r = client.put("/api/finance/tax", headers=f, json=changed)
    assert r.status_code == 200 and r.json()["gst_rates"] == ["0", "5", "18", "28", "40"]
    assert client.put("/api/finance/tax", headers=f, json=tax).json()["gst_rates"] == ["0", "5", "18", "40"]


def test_tax_invoice_print(client):
    h = login(client, "finance@iniksa.com")
    inv = next(d for d in client.get("/api/finance/receivables", headers=h).json()["invoices"] if d["project"] == "PRJ-003"
               and d["milestone_name"] == "Installation complete")
    p = client.get(f"/api/finance/invoices/{inv['id']}/print", headers=h).json()
    assert p["supplier"]["gstin"] == "27AAGCI5501N1Z3" and p["supplier"]["state_code"] == "27"
    assert p["place_of_supply"] == "Tamil Nadu" and p["place_code"] == "33" and Decimal(p["igst"]) > 0
    assert p["amount_in_words"].startswith("Rupees Forty Nine Lakh Fifty Six Thousand") and p["amount_in_words"].endswith("Only")
    assert p["bill_to"]["name"] == "Kaveri Auto Components"
    # The golden invoice from before the split still prints, as one line with CGST and SGST.
    old = next(d for d in client.get("/api/finance/receivables", headers=h).json()["invoices"] if d["number"] == "INV-0001")
    p = client.get(f"/api/finance/invoices/{old['id']}/print", headers=h).json()
    assert p["cgst"] == p["sgst"] == "27000.00" and len(p["tax_lines"]) == 1


def test_costs_and_margins_masked_by_role(client):
    full = client.get("/api/projects", headers=login(client, "finance@iniksa.com")).json()[0]
    assert full["budget_cost"] is not None and full["forecast_margin_pct"] is not None
    v = login(client, "vikram@iniksa.com")      # Sales: margin % only
    p = client.get("/api/projects", headers=v).json()[0]
    assert p["budget_cost"] is None and p["eac"] is None and p["forecast_margin_pct"] is not None
    pnl = client.get("/api/finance/profit-and-loss", headers=v).json()
    assert pnl["visibility"] == "margin" and pnl["cost_of_sales"] is None and pnl["gross_margin_pct"] is not None
    assert all(x["cost_of_sales"] is None and x["gross_profit"] is None for x in pnl["projects"])
    s = login(client, "service@iniksa.com")      # Service: prices only
    p = client.get("/api/projects", headers=s).json()[0]
    assert p["forecast_margin_pct"] is None and p["at_risk"] is None
    k = client.get("/api/dashboard", headers=s).json()["kpis"]
    assert k.get("forecast_margin_pct") is None


def test_cash_follows_a_remapped_bank_account(client):
    f, a = login(client, "finance@iniksa.com"), login(client, "demo@iniksa.com")
    assert client.post("/api/finance/accounts", headers=f, json={"code": "110300", "name": "Bank - SBI current account", "type": "asset",
                                                                 "group": "Bank and cash"}).status_code == 201
    accounts = client.get("/api/finance/config", headers=f).json()["mapping"]["accounts"]
    before = Decimal(client.get("/api/finance/cash", headers=f).json()["bank_balance"])
    client.post("/api/finance/mapping", headers=f, json={"accounts": {**accounts, "bank": "110300"}, "note": "Collections move to SBI"})
    assert client.post("/api/finance/mapping/approve", headers=a).status_code == 200
    adv = client.post("/api/finance/advances", headers=f, json={"project": "PRJ-005", "amount": "1000", "date": TODAY})
    assert adv.status_code == 201
    assert ledger(client, f, "110300") == Decimal("1000")
    assert Decimal(client.get("/api/finance/cash", headers=f).json()["bank_balance"]) == before + 1000
    assert Decimal(client.get("/api/dashboard", headers=f).json()["kpis"]["bank_balance"]) == before + 1000
    client.post("/api/finance/mapping", headers=a, json={"accounts": accounts, "note": "Back to HDFC"})
    assert client.post("/api/finance/mapping/approve", headers=f).status_code == 200


def test_proforma_has_no_gst_posts_nothing_and_converts_to_the_tax_invoice(client):
    h = login(client, "finance@iniksa.com")
    journals0 = len(client.get("/api/finance/journals?limit=500", headers=h).json())
    m = next(x for x in client.get("/api/finance/projects/PRJ-005/milestones", headers=h).json()["items"] if x["status"] == "to_bill")
    r = client.post("/api/finance/proformas", headers=h, json={"project": "PRJ-005", "milestone_id": m["id"], "date": TODAY})
    pi = r.json()
    assert r.status_code == 201 and pi["number"].startswith("PI-") and pi["amount"] == m["amount"] and pi["status"] == "issued"
    assert "gst" not in pi and pi["amount_in_words"].endswith("Only") and pi["bill_to"]["name"] == "Indus Precision Castings"
    assert len(client.get("/api/finance/journals?limit=500", headers=h).json()) == journals0       # nothing in the books
    again = client.post("/api/finance/proformas", headers=h, json={"project": "PRJ-005", "milestone_id": m["id"], "date": TODAY})
    assert again.status_code == 409 and "already open" in again.text
    # Raising the tax invoice on that milestone closes the proforma, and the invoice carries GST.
    inv = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-005", "milestone_id": m["id"], "date": TODAY}).json()
    assert Decimal(inv["gst"]) > 0
    done = client.get(f"/api/finance/proformas/{pi['id']}", headers=h).json()
    assert done["status"] == "converted" and done["invoice_number"] == inv["number"]
    assert client.post(f"/api/finance/proformas/{pi['id']}/cancel", headers=h, json={"reason": "late"}).status_code == 409
    r = client.post("/api/finance/proformas", headers=h, json={"project": "PRJ-005", "milestone_id": m["id"], "date": TODAY})
    assert r.status_code == 409 and "already been invoiced" in r.text


def test_proforma_for_other_work_cancel_and_convert(client):
    h = login(client, "finance@iniksa.com")
    r = client.post("/api/finance/proformas", headers=h, json={"project": "PRJ-001", "description": "Extra string of 22 modules",
                                                               "amount": "250000", "date": TODAY, "valid_days": 10})
    pi = r.json()
    assert r.status_code == 201 and pi["valid_until"] == (date.today() + timedelta(days=10)).isoformat()
    assert client.post(f"/api/finance/proformas/{pi['id']}/cancel", headers=h, json={"reason": ""}).status_code == 422
    assert client.post(f"/api/finance/proformas/{pi['id']}/cancel", headers=h, json={"reason": "Customer revised the scope"}).json()["status"] == "cancelled"
    pi2 = client.post("/api/finance/proformas", headers=h, json={"project": "PRJ-001", "description": "Extra string of 20 modules",
                                                                 "amount": "230000", "date": TODAY}).json()
    inv = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-001", "proforma_id": pi2["id"], "date": TODAY}).json()
    assert inv["taxable"] == "230000.00" and inv["gst"] == "41400.00" and inv["description"] == "Extra string of 20 modules"
    assert client.get(f"/api/finance/proformas/{pi2['id']}", headers=h).json()["status"] == "converted"
    wrong = client.post("/api/finance/proformas", headers=h, json={"project": "PRJ-001", "description": "Other", "amount": "1000", "date": TODAY}).json()
    r = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-002", "proforma_id": wrong["id"], "date": TODAY})
    assert r.status_code == 422 and "another project" in r.text
    assert client.post("/api/finance/proformas", headers=login(client, "vikram@iniksa.com"),
                       json={"project": "PRJ-001", "description": "x", "amount": "1", "date": TODAY}).status_code == 403


def test_purchase_gst_treatments(client):
    h = login(client, "finance@iniksa.com")
    setup = client.get("/api/finance/setup", headers=h).json()
    assert [t["key"] for t in setup["gst_treatments"]] == ["itc", "no_itc", "exempt", "nil", "non_gst"]
    patil = next(v["id"] for v in setup["vendors"] if v["name"].startswith("Patil"))
    wip0, cgst0, other0 = ledger(client, h, "131000"), ledger(client, h, "140110"), ledger(client, h, "520100")
    bill = {"vendor_id": patil, "kind": "service", "project": "PRJ-005", "description": "Crew meals at site", "taxable": "10000",
            "gst_rate": "18", "date": TODAY}
    # No input credit: the GST is paid but becomes project cost, not input GST.
    r = client.post("/api/finance/bills", headers=h, json={**bill, "reference": "PE/T/21", "gst_treatment": "no_itc"})
    b = r.json()
    assert r.status_code == 201 and b["gst_treatment"] == "no_itc" and b["gst"] == "1800.00" and b["total"] == "11800.00"
    assert ledger(client, h, "131000") == wip0 + Decimal("11800") and ledger(client, h, "140110") == cgst0
    # Exempt, nil rated and non-GST carry no GST.
    r = client.post("/api/finance/bills", headers=h, json={**bill, "reference": "PE/T/22", "gst_treatment": "exempt"})
    assert r.status_code == 422 and "0%" in r.text
    r = client.post("/api/finance/bills", headers=h, json={**bill, "reference": "PE/T/22", "gst_treatment": "non_gst", "gst_rate": "0"})
    assert r.status_code == 201 and r.json()["gst"] == "0.00" and r.json()["total"] == "10000.00"
    r = client.post("/api/finance/bills", headers=h, json={**bill, "reference": "PE/T/23", "gst_rate": "0"})
    assert r.status_code == 422 and "exempt" in r.text
    assert ledger(client, h, "520100") == other0


def test_gst_summary_agrees_with_the_books(client):
    h = login(client, "finance@iniksa.com")
    month = date.today().strftime("%Y-%m")
    g = client.get(f"/api/finance/gst?month={month}", headers=h).json()
    assert g["invoices_match_books"] and g["from"].endswith("-01")
    heads = {x["head"]: x for x in g["heads"]}
    assert sum(Decimal(x["output"]) for x in heads.values()) == Decimal(g["output_gst"])
    assert Decimal(g["net_gst"]) == Decimal(g["output_gst"]) - Decimal(g["input_gst"])
    # Invoices raised in these tests this month are listed with their tax split.
    assert any(i["igst"] != "0.00" for i in g["invoices"]) and any(i["cgst"] != "0.00" for i in g["invoices"])
    kinds = {x["key"]: x for x in g["inward"]}
    assert kinds["no_itc"]["count"] >= 1 and kinds["non_gst"]["gst"] == "0.00"
    last = client.get("/api/finance/gst", headers=h).json()          # default: the last complete month
    assert last["month"] < month
    assert client.get("/api/finance/gst?month=2026-13", headers=h).status_code == 422
    assert client.get("/api/finance/gst", headers=login(client, "vikram@iniksa.com")).status_code == 403


def test_credit_note_reverses_revenue_and_gst_and_reduces_the_invoice(client):
    h = login(client, "finance@iniksa.com")
    inv = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-002", "description": "Variation: extra earthing",
                                                                "taxable": "100000", "date": TODAY}).json()
    rev0, out0 = ledger(client, h, "410100"), ledger(client, h, "220110")
    r = client.post(f"/api/finance/invoices/{inv['id']}/credit-notes", headers=h,
                    json={"amount": "20000", "reason": "price_revision", "note": "Agreed 20% discount", "date": TODAY})
    cn = r.json()
    assert r.status_code == 201 and cn["number"].startswith("CN-") and cn["against_number"] == inv["number"]
    assert cn["taxable"] == "20000.00" and cn["cgst"] == cn["sgst"] == "1800.00" and cn["total"] == "23600.00"
    assert cn["tax_lines"][0]["hsn_sac"] == inv["tax_lines"][0]["hsn_sac"] and cn["reason"] == "Discount or price revision: Agreed 20% discount"
    assert ledger(client, h, "410100") == rev0 + 20000 and ledger(client, h, "220110") == out0 + 1800    # revenue and CGST down
    after = client.get(f"/api/finance/documents/{inv['id']}", headers=h).json()
    assert after["outstanding"] == "94400.00" and after["allocations"][0]["type"] == "customer_credit_note"
    # No more than is left before GST, nor more than is unpaid.
    r = client.post(f"/api/finance/invoices/{inv['id']}/credit-notes", headers=h, json={"amount": "90000", "reason": "billing_error", "date": TODAY})
    assert r.status_code == 422 and "left to credit" in r.text
    client.post(f"/api/finance/invoices/{inv['id']}/payments", headers=h, json={"amount": "94400", "date": TODAY})
    r = client.post(f"/api/finance/invoices/{inv['id']}/credit-notes", headers=h, json={"amount": "1000", "reason": "billing_error", "date": TODAY})
    assert r.status_code == 422 and "still unpaid" in r.text
    r = client.post(f"/api/finance/invoices/{inv['id']}/credit-notes", headers=h, json={"amount": "1", "reason": "other", "date": TODAY})
    assert r.status_code == 422 and "Say what" in r.text
    p = client.get(f"/api/finance/invoices/{cn['id']}/print", headers=h).json()
    assert p["type"] == "customer_credit_note" and p["against_number"] == inv["number"] and p["against_date"] == TODAY
    g = client.get(f"/api/finance/gst?month={date.today():%Y-%m}", headers=h).json()
    assert g["invoices_match_books"] and any(c["number"] == cn["number"] for c in g["credit_notes"])


def test_debit_note_reverses_cost_input_gst_and_tds(client):
    h = login(client, "finance@iniksa.com")
    setup = client.get("/api/finance/setup", headers=h).json()
    patil = next(v["id"] for v in setup["vendors"] if v["name"].startswith("Patil"))
    bill = client.post("/api/finance/bills", headers=h, json={"vendor_id": patil, "kind": "service", "project": "PRJ-005",
                                                              "description": "Cable laying", "reference": "PE/T/77", "taxable": "100000",
                                                              "tds_nature": "contractor_firm", "date": TODAY}).json()
    assert bill["total"] == "116000.00"
    wip0, cgst0, tds0 = ledger(client, h, "131000"), ledger(client, h, "140110"), ledger(client, h, "240200")
    r = client.post(f"/api/finance/bills/{bill['id']}/debit-notes", headers=h,
                    json={"amount": "10000", "reason": "deficiency", "note": "50 m of cable relaid at their cost", "date": TODAY})
    dn = r.json()
    assert r.status_code == 201 and dn["number"].startswith("DN-") and dn["against_number"] == bill["number"]
    assert dn["gst"] == "1800.00" and dn["tds"] == "200.00" and dn["total"] == "11600.00"
    assert ledger(client, h, "131000") == wip0 - 10000 and ledger(client, h, "140110") == cgst0 - 900
    assert ledger(client, h, "240200") == tds0 + 200            # TDS payable (a credit balance) falls by 200
    assert client.get(f"/api/finance/documents/{bill['id']}", headers=h).json()["outstanding"] == "104400.00"
    r = client.post(f"/api/finance/bills/{bill['id']}/debit-notes", headers=h, json={"amount": "95000", "reason": "returned", "date": TODAY})
    assert r.status_code == 422 and "left to reduce" in r.text
    assert client.post(f"/api/finance/bills/{bill['id']}/debit-notes", headers=login(client, "vikram@iniksa.com"),
                       json={"amount": "1", "reason": "returned", "date": TODAY}).status_code == 403
    # Printable: issued by us to the supplier, against their bill.
    pr = client.get(f"/api/finance/invoices/{dn['id']}/print", headers=h).json()
    assert pr["type"] == "supplier_debit_note" and pr["recipient"]["name"].startswith("Patil")
    assert pr["against_number"] == bill["number"] and pr["note_total"] == "11800" and pr["tax_lines"][0]["rate"] == "18"


def test_credit_note_deadline_and_annual_return(client):
    h = login(client, "finance@iniksa.com")
    inv = next(d for d in client.get("/api/finance/receivables", headers=h).json()["invoices"])
    d = client.get(f"/api/finance/documents/{inv['id']}", headers=h).json()
    fy_start = int(d["date"][:4]) if int(d["date"][5:7]) >= 4 else int(d["date"][:4]) - 1
    assert d["credit_note_by"] == f"{fy_start + 1}-11-30" and d["gst_year"] == f"{fy_start}-{str(fy_start + 1)[2:]}"
    years = client.get("/api/finance/annual-returns", headers=h).json()["years"]
    assert len(years) == 3 and all(y["filed"] is None for y in years)
    last = years[-2]["year"]                                     # last financial year: its return can be filed by now
    filed = date(int(last[:4]) + 1, 9, 15)
    if filed <= date.today():
        r = client.put("/api/finance/annual-returns", headers=h, json={"filed": {last: filed.isoformat()}})
        assert r.status_code == 200 and next(y for y in r.json()["years"] if y["year"] == last)["filed"] == filed.isoformat()
    assert client.put("/api/finance/annual-returns", headers=h, json={"filed": {years[-1]["year"]: TODAY}}).status_code == 422
    assert client.put("/api/finance/annual-returns", headers=login(client, "sales@iniksa.com"), json={"filed": {}}).status_code == 403


def test_credit_note_deadline_rule():
    from enersynvra.finance import documents
    class Cfg:  # the annual-return dates the company recorded
        filed: dict[str, str] = {}
    orig = documents.__dict__.get("tenant_config")
    import enersynvra.platform.tenant_config as tc
    real = tc.get
    tc.get = lambda s, key, default=None: Cfg.filed if key == documents.ANNUAL_RETURNS_KEY else real(s, key, default)  # type: ignore
    try:
        assert documents.gst_year(date(2026, 3, 31)) == "2025-26" and documents.gst_year(date(2026, 4, 1)) == "2026-27"
        assert documents.credit_note_deadline(None, date(2025, 6, 10))[0] == date(2026, 11, 30)   # type: ignore[arg-type]
        Cfg.filed = {"2025-26": "2026-10-05"}                                                     # filed earlier: that date wins
        assert documents.credit_note_deadline(None, date(2025, 6, 10))[0] == date(2026, 10, 5)    # type: ignore[arg-type]
        Cfg.filed = {"2025-26": "2026-12-20"}                                                     # filed later: 30 November wins
        assert documents.credit_note_deadline(None, date(2025, 6, 10))[0] == date(2026, 11, 30)   # type: ignore[arg-type]
    finally:
        tc.get = real
    assert orig is None
