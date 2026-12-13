"""Database setup: create the database, apply migrations, load demo data.

    python scripts/db.py migrate        # create database if missing, apply migrations/*.sql in order
    python scripts/db.py seed           # load the demo tenant (Iniksa Demo EPC)
    python scripts/db.py reset          # drop and recreate the database, then migrate and seed

Uses ENERSYNTRA_ADMIN_DATABASE_URL (owner) for schema changes and the app role,
with row-level security, for loading tenant data.
"""

from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from enersyntra.platform import db  # noqa: E402
from enersyntra.platform.auth import hash_password  # noqa: E402
from enersyntra.platform.config import settings  # noqa: E402
from enersyntra.posting.engine import PostingEngine  # noqa: E402
from enersyntra.posting.pg_ledger import PostgresLedger  # noqa: E402
from enersyntra.posting.templates import india_epc as t  # noqa: E402

DEMO_EMAIL = "demo@iniksa.com"
DEMO_PASSWORD = "EnerSyntra@2026"


def _server_url(url: str) -> str:
    return make_url(url).set(database="postgres").render_as_string(hide_password=False)


def create_database(admin_url: str, drop: bool = False) -> None:
    name = make_url(admin_url).database
    eng = create_engine(_server_url(admin_url), isolation_level="AUTOCOMMIT")
    with eng.connect() as c:
        if drop:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        if not c.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}).first():
            c.execute(text(f'CREATE DATABASE "{name}"'))
    eng.dispose()


def migrate(admin_url: str) -> None:
    create_database(admin_url)
    eng = create_engine(admin_url)
    with eng.begin() as c:
        c.execute(text("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz DEFAULT now())"))
        done = {r[0] for r in c.execute(text("SELECT name FROM schema_migrations"))}
    for f in sorted((ROOT / "migrations").glob("*.sql")):
        if f.name in done:
            continue
        with eng.begin() as c:
            with c.connection.dbapi_connection.cursor() as cur:  # raw driver: no placeholder parsing
                cur.execute(f.read_text())
            c.execute(text("INSERT INTO schema_migrations (name) VALUES (:n)"), {"n": f.name})
        print(f"applied {f.name}")
    eng.dispose()


# ---- demo data (fictional companies) --------------------------------------------------

PARTIES = [
    ("Shree Ganesh Textiles", "27AAACS4821K1Z2", "Bhiwandi", "Maharashtra", "Textiles"),
    ("Deccan Cold Chain", "27AAHFD7310L1Z9", "Pune", "Maharashtra", "Cold storage"),
    ("Kaveri Auto Components", "33AABCK5527M1Z4", "Hosur", "Tamil Nadu", "Auto components"),
    ("Narmada Pharma Packaging", "24AADCN2904P1Z7", "Vadodara", "Gujarat", "Pharma packaging"),
    ("Sahyadri Agro Processors", "27AAKFS3318Q1Z1", "Nashik", "Maharashtra", "Food processing"),
    ("Malabar Rubber Works", "32AAACM6612R1Z5", "Kochi", "Kerala", "Rubber goods"),
    ("Indus Precision Castings", "24AAECI8105S1Z3", "Rajkot", "Gujarat", "Foundry"),
    ("Lotus Care Hospitals", "27AAATL4470T1Z8", "Nagpur", "Maharashtra", "Healthcare"),
    ("Vindhya Building Products", "23AACCV9023U1Z6", "Indore", "Madhya Pradesh", "Building materials"),
    ("Godavari Dairy Cooperative", "37AAAAG1186V1Z2", "Rajahmundry", "Andhra Pradesh", "Dairy"),
    ("Konkan Marine Foods", "27AAJCK2259W1Z0", "Ratnagiri", "Maharashtra", "Seafood"),
    ("Aravali Polymers", "08AAECA7731X1Z4", "Bhiwadi", "Rajasthan", "Plastics"),
]

# party, title, stage, kWp, value (INR), probability, owner, days to close
OPPORTUNITIES = [
    ("Sahyadri Agro Processors", "Rooftop + carport, cold store block", "negotiation", 420, 17640000, 75, "Ananya Kulkarni", 12),
    ("Malabar Rubber Works", "Factory rooftop, phase 1", "negotiation", 260, 11180000, 70, "Rahul Menon", 20),
    ("Vindhya Building Products", "Ground-mount captive plant", "proposal", 900, 35100000, 50, "Ananya Kulkarni", 35),
    ("Godavari Dairy Cooperative", "Chilling centre rooftops (4 sites)", "proposal", 340, 14620000, 45, "Kiran Reddy", 40),
    ("Konkan Marine Foods", "Processing hall rooftop", "proposal", 210, 9240000, 40, "Rahul Menon", 28),
    ("Aravali Polymers", "Rooftop with net metering", "design", 480, 20160000, 30, "Vikram Shekhawat", 55),
    ("Deccan Cold Chain", "Second warehouse, Chakan", "design", 150, 6600000, 35, "Ananya Kulkarni", 60),
    ("Kaveri Auto Components", "Plant 2 rooftop expansion", "survey", 350, 14700000, 20, "Kiran Reddy", 75),
    ("Narmada Pharma Packaging", "Battery storage add-on", "survey", 120, 7800000, 20, "Vikram Shekhawat", 90),
    ("Lotus Care Hospitals", "Second campus, Wardha Road", "lead", 180, 7920000, 10, "Ananya Kulkarni", 120),
    ("Indus Precision Castings", "Open-access solar feasibility", "lead", 2000, 76000000, 5, "Vikram Shekhawat", 150),
    ("Malabar Rubber Works", "Warehouse rooftop, phase 2", "lead", 140, 6020000, 10, "Rahul Menon", 140),
    ("Shree Ganesh Textiles", "Weaving unit 1 rooftop", "won", 250, 11250000, 100, "Ananya Kulkarni", -60),
    ("Konkan Marine Foods", "Diesel replacement study", "lost", 90, 4050000, 0, "Rahul Menon", -20),
]

# code, party, name, kWp, stage, contract, budget, actual, committed, to-complete, billed, collected, target (days)
PROJECTS = [
    ("PRJ-001", "Shree Ganesh Textiles", "Weaving unit 1 rooftop", 250, "installation",
     11250000, 9200000, 5840000, 1860000, 1910000, 5625000, 4500000, 38),
    ("PRJ-002", "Deccan Cold Chain", "Bhosari cold store rooftop", 180, "procurement",
     7920000, 6410000, 1230000, 4150000, 1340000, 1584000, 1584000, 64),
    ("PRJ-003", "Kaveri Auto Components", "Plant 1 rooftop", 500, "commissioning",
     21000000, 17150000, 16280000, 640000, 990000, 16800000, 12600000, 9),
    ("PRJ-004", "Narmada Pharma Packaging", "Packaging line rooftop", 320, "installation",
     14080000, 11520000, 7160000, 2890000, 2640000, 5632000, 4224000, 30),
    ("PRJ-005", "Indus Precision Castings", "Foundry shed rooftop", 400, "planning",
     17200000, 13930000, 320000, 0, 13610000, 1720000, 1720000, 120),
    ("PRJ-006", "Lotus Care Hospitals", "Main campus rooftop", 150, "handed_over",
     6750000, 5540000, 5790000, 0, 0, 6750000, 6075000, -45),
]

ALERTS = [
    ("critical", "Lotus Care Hospitals · 150 kWp", "INV-02 (Sungrow SG50CX)", "No data for 3 h 20 min; communication lost", 96),
    ("warning", "Sahyadri Agro (legacy) · 200 kWp", "String 3B", "Output 31% below weather-adjusted expectation since 10:40", 42),
    ("warning", "Kaveri Auto Components · 500 kWp", "INV-05 (Huawei SUN2000-100KTL)", "Insulation resistance trending low", 0),
    ("info", "Lotus Care Hospitals · 150 kWp", "Module cleaning", "Soiling loss estimated at 4.8%; cleaning visit due", 18),
]

USERS = [
    (DEMO_EMAIL, "Sneha Joshi", "admin"),
    ("finance@iniksa.com", "Amit Deshpande", "finance"),
    ("sales@iniksa.com", "Ananya Kulkarni", "sales"),
]


def _extra_events() -> list:
    """More ledger activity on other projects, beyond the blueprint golden scenario."""
    d = date(2026, 9, 1)
    site2 = {"project": "PRJ-002", "warehouse": "WH-01"}
    site4 = {"project": "PRJ-004", "warehouse": "WH-02"}
    return [
        t.ev("X01", "CUSTOMER_ADVANCE_RECEIVED", d, "RCPT-0014", {"amount": "1584000"}, t.BANK_ATTR, {"project": "PRJ-002"}),
        t.ev("X02", "GRN_POSTED", d + timedelta(days=6), "GRN-0031", {"value": "2860000"},
             {"document_type": "PO", "item_class": "SOLAR_PANEL"}, site2),
        t.ev("X03", "GRN_POSTED", d + timedelta(days=7), "GRN-0032", {"value": "415000"},
             {"document_type": "PO", "item_class": "CABLE"}, site2),
        t.ev("X04", "VENDOR_BILL_POSTED", d + timedelta(days=9), "BILL-0088",
             {"goods": "2860000", "input_gst": "343200", "tds": "2860", "payable": "3200340"}),
        t.ev("X05", "GRN_POSTED", d + timedelta(days=12), "GRN-0035", {"value": "3640000"},
             {"document_type": "PO", "item_class": "SOLAR_PANEL"}, site4),
        t.ev("X06", "MATERIAL_ISSUED", d + timedelta(days=15), "ISS-0042", {"cost": "3120000"}, {"item_class": "SOLAR_PANEL"}, site4),
        t.ev("X07", "PROJECT_COST_ACCRUED", d + timedelta(days=20), "SUBCON-0019", {"amount": "485000"}, {}, {"project": "PRJ-004"}),
        t.ev("X08", "SUPPLIER_PAYMENT", d + timedelta(days=24), "PAY-0077", {"amount": "3200340"}, t.BANK_ATTR),
        t.ev("X09", "CUSTOMER_INVOICE_POSTED", d + timedelta(days=28), "INV-0052",
             {"receivable": "6645760", "revenue": "5632000", "output_gst": "1013760"}, {}, {"project": "PRJ-004"}),
        t.ev("X10", "CUSTOMER_RECEIPT", d + timedelta(days=40), "RCPT-0021", {"amount": "4984320"}, t.BANK_ATTR, {"project": "PRJ-004"}),
    ]


def seed(admin_url: str, app_url: str, tenant_name: str = "Iniksa Demo EPC", users=USERS, with_data: bool = True) -> UUID:
    admin = create_engine(admin_url)
    with admin.begin() as c:
        existing = c.execute(text("SELECT id FROM tenants WHERE name = :n"), {"n": tenant_name}).scalar_one_or_none()
        if existing:
            print(f"tenant '{tenant_name}' already exists; skipping")
            return UUID(str(existing))
        tid = UUID(str(c.execute(text("INSERT INTO tenants (name) VALUES (:n) RETURNING id"), {"n": tenant_name}).scalar_one()))
    admin.dispose()

    db.configure(app_url)
    today = date.today()
    with db.tenant_session(tid) as s:  # from here on, row-level security applies
        p = {"t": str(tid)}
        for email, name, role in users:
            s.execute(text("INSERT INTO users (tenant_id, email, full_name, role, password_hash) VALUES (:t, :e, :n, :r, :h)"),
                      {**p, "e": email, "n": name, "r": role, "h": hash_password(DEMO_PASSWORD)})
        s.execute(text("INSERT INTO companies (tenant_id, code, name, gstin) VALUES (:t, :c, :n, :g)"),
                  {**p, "c": t.COMPANY, "n": f"{tenant_name} Pvt Ltd", "g": "27AAGCI5501N1Z3"})
        for a in t.ACCOUNTS:
            s.execute(text("INSERT INTO accounts (tenant_id, company, code, name, type) VALUES (:t, :c, :code, :n, :ty)"),
                      {**p, "c": t.COMPANY, "code": a.code, "n": a.name, "ty": a.type.value})
        if not with_data:
            return tid
        party_ids = {}
        for name, gstin, city, state, seg in PARTIES:
            party_ids[name] = s.execute(text(
                "INSERT INTO parties (tenant_id, name, gstin, city, state, segment) VALUES (:t, :n, :g, :c, :s, :seg) RETURNING id"),
                {**p, "n": name, "g": gstin, "c": city, "s": state, "seg": seg}).scalar_one()
        for party, title, stage, kwp, value, prob, owner, days in OPPORTUNITIES:
            s.execute(text(
                "INSERT INTO opportunities (tenant_id, party_id, title, stage, capacity_kwp, value_inr, probability, owner, expected_close) "
                "VALUES (:t, :pid, :ti, :st, :k, :v, :pr, :o, :ec)"),
                {**p, "pid": party_ids[party], "ti": title, "st": stage, "k": kwp, "v": value, "pr": prob, "o": owner,
                 "ec": today + timedelta(days=days)})
        for code, party, name, kwp, stage, contract, budget, actual, committed, etc, billed, collected, days in PROJECTS:
            s.execute(text(
                "INSERT INTO projects (tenant_id, code, party_id, name, city, capacity_kwp, stage, contract_value, budget_cost, "
                "actual_cost, committed_cost, estimate_to_complete, billed, collected, target_commissioning) VALUES "
                "(:t, :code, :pid, :n, (SELECT city FROM parties WHERE id = :pid), :k, :st, :cv, :bc, :ac, :cc, :etc, :b, :col, :tc)"),
                {**p, "code": code, "pid": party_ids[party], "n": name, "k": kwp, "st": stage, "cv": contract, "bc": budget,
                 "ac": actual, "cc": committed, "etc": etc, "b": billed, "col": collected, "tc": today + timedelta(days=days)})
        now = datetime.now(timezone.utc)
        for i, (sev, plant, device, msg, lost) in enumerate(ALERTS):
            s.execute(text("INSERT INTO energy_alerts (tenant_id, severity, plant, device, message, lost_kwh, raised_at) "
                           "VALUES (:t, :s, :p, :d, :m, :l, :r)"),
                      {**p, "s": sev, "p": plant, "d": device, "m": msg, "l": lost, "r": now - timedelta(minutes=35 + 50 * i)})

        engine = PostingEngine(t.chart(), t.rule_book(), ledger=PostgresLedger(s, tid, t.COMPANY))
        for event in t.golden_scenario() + _extra_events():
            engine.post(event, by="finance@iniksa.com")
        tb = engine.ledger.trial_balance(t.COMPANY)
        assert sum(tb.values(), Decimal(0)) == 0, "seeded ledger does not balance"
    print(f"seeded tenant '{tenant_name}' ({tid}); sign in as {DEMO_EMAIL} / {DEMO_PASSWORD}")
    return tid


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "migrate"
    if cmd == "reset":
        create_database(settings.admin_database_url, drop=True)
        migrate(settings.admin_database_url)
        seed(settings.admin_database_url, settings.database_url)
    elif cmd == "migrate":
        migrate(settings.admin_database_url)
    elif cmd == "seed":
        seed(settings.admin_database_url, settings.database_url)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
