"""Demo finance story for the seeded company: invoices, receipts, bills and payments that tie
to the ledger, so Receivables, Payables, Cash, Profit and loss and the Books all agree.

Called by db.py seed after the golden ledger scenario is posted. Dates are relative to the
day the seed runs, so ageing looks the same whenever the demo is reset.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from enersynvra.finance import documents as d
from enersynvra.posting.engine import PostingEngine

VENDORS = [
    # name, GSTIN, city, category, payment days
    ("Suryadeep Modules Pvt Ltd", "24AAKCS6614R1Z8", "Surat", "Solar modules", 30),
    ("Konkan Cables and Wires", "27AAFFK2287P1Z3", "Thane", "Cables", 45),
    ("Patil Electricals", "27ABCPP4410D1Z6", "Pune", "Installation subcontractor", 15),
    ("Shakti Mounting Structures", "27AAQCS9931H1Z1", "Nashik", "Mounting structures", 30),
]

D = Decimal

# Billing milestones per project: name and share of the contract (before GST). Seeded invoices are
# raised against these, so each milestone shows as invoiced, paid or still to bill.
MILESTONES = {
    "PRJ-001": [("Design and engineering", "2.667"), ("Modules delivered at site", "37.333"),
                ("Structure and modules installed", "20"), ("Commissioning and handover", "40")],
    "PRJ-002": [("Material delivered at site", "30"), ("Installation complete", "50"), ("Commissioning and handover", "20")],
    "PRJ-003": [("Supply of modules and inverters", "60"), ("Installation complete", "20"), ("Commissioning", "10"),
                ("Performance test after 3 months", "10")],
    "PRJ-004": [("Modules delivered at site", "40"), ("Installation complete", "40"), ("Commissioning and handover", "20")],
    "PRJ-005": [("Supply of modules and inverters", "60"), ("Installation complete", "25"), ("Commissioning and handover", "15")],
    "PRJ-006": [("Commissioning and handover", "100")],
}
# Exact amounts where the seeded invoices were raised before the plan was set up.
FIXED = {("PRJ-001", "Design and engineering"): "300000", ("PRJ-001", "Modules delivered at site"): "4200000"}


def seed_milestones(s: Session, by: str) -> dict[tuple[str, str], Any]:
    ids: dict[tuple[str, str], Any] = {}
    for code, plan in MILESTONES.items():
        contract = D(str(s.execute(text("SELECT contract_value FROM projects WHERE code = :c"), {"c": code}).scalar_one()))
        amounts = [D(FIXED.get((code, n), str(d.money(contract * D(pct) / 100)))) for n, pct in plan]
        amounts[-1] += contract - sum(amounts, D(0))
        for i, ((name, pct), amt) in enumerate(zip(plan, amounts), start=1):
            ids[(code, name)] = s.execute(text(
                "INSERT INTO project_milestones (tenant_id, project_code, seq, name, percent, amount, created_by) VALUES "
                "(current_setting('app.tenant_id')::uuid, :p, :i, :n, :pct, :a, :by) RETURNING id"),
                {"p": code, "i": i, "n": name, "pct": D(pct), "a": amt, "by": by}).scalar_one()
    return ids


def _journal(s: Session, event_key: str) -> str:
    j: str = s.execute(text("SELECT journal_id FROM processed_events WHERE event_key = :k"), {"k": event_key}).scalar_one()
    return j


def seed_finance(s: Session, engine: PostingEngine, by: str = "finance@iniksa.com", today: date | None = None) -> None:
    T = today or date.today()
    ago = lambda n: T - timedelta(days=n)  # noqa: E731
    p = d.Poster(engine, by)
    party = {code: pid for code, pid in s.execute(text("SELECT code, party_id FROM projects"))}
    budget_ratio = {code: D(str(b)) / D(str(c)) for code, c, b in s.execute(text("SELECT code, contract_value, budget_cost FROM projects"))}
    vendor: dict[str, Any] = {}
    for name, gstin, city, cat, days in VENDORS:
        vendor[name.split()[0]] = s.execute(text(
            "INSERT INTO vendors (tenant_id, name, gstin, city, category, payment_days) VALUES "
            "(current_setting('app.tenant_id')::uuid, :n, :g, :c, :cat, :d) RETURNING id"),
            {"n": name, "g": gstin, "c": city, "cat": cat, "d": days}).scalar_one()
    sury, konkan, patil = vendor["Suryadeep"], vendor["Konkan"], vendor["Patil"]
    ms = seed_milestones(s, by)
    from enersynvra.finance import setup as fs

    def single(project: str, taxable: str, gst: str, code: str = "9954") -> dict[str, Any]:
        """Tax details for invoices posted before the GST split was set up: one line at 18%."""
        parties = fs.invoice_parties(s, project)
        c, sg, ig = fs.split_gst(D(gst), parties["supply_type"])
        line = {"description": "Solar power plant: supply and installation", "hsn_sac": code, "taxable": taxable, "rate": "18",
                "gst": gst, "cgst": str(c), "sgst": str(sg), "igst": str(ig)}
        return {"cgst": c, "sgst": sg, "igst": ig, "lines": [line], "place": parties["place_of_supply"],
                "bill_to": parties["bill_to"], "ship_to": parties["ship_to"]}

    # 1. Documents for the journals already posted by the golden scenario and the extra events.
    reg = d.register_existing
    adv1 = reg(s, doc_type="customer_advance", number="RCPT-0001", on=date(2026, 7, 1), journal_id=_journal(s, "E01"),
               total=D("100000"), by=by, party_id=party["PRJ-001"], project="PRJ-001", description="Advance on order")
    inv1 = reg(s, doc_type="customer_invoice", number="INV-0001", on=date(2026, 8, 5), due=date(2026, 9, 4),
               journal_id=_journal(s, "E09"), total=D("354000"), taxable=D("300000"), gst=D("54000"), by=by,
               party_id=party["PRJ-001"], project="PRJ-001", description="Design and engineering",
               milestone_id=ms[("PRJ-001", "Design and engineering")], **single("PRJ-001", "300000", "54000"))
    d.register_allocation(s, adv1, inv1, D("100000"), _journal(s, "E10"))
    rc2 = reg(s, doc_type="customer_receipt", number="RCPT-0002", on=date(2026, 8, 20), journal_id=_journal(s, "E11"),
              total=D("254000"), by=by, party_id=party["PRJ-001"], project="PRJ-001", description="Payment for INV-0001")
    d.register_allocation(s, rc2, inv1, D("254000"))
    b1 = reg(s, doc_type="vendor_bill", number="BILL-0001", on=date(2026, 7, 12), due=date(2026, 8, 11),
             journal_id=_journal(s, "E04"), total=D("236000"), taxable=D("200000"), gst=D("36000"), by=by,
             vendor_id=sury, bill_kind="goods", project="PRJ-001", description="Modules for PRJ-001 (GRN-0001)")
    p1 = reg(s, doc_type="supplier_payment", number="PAY-0001", on=date(2026, 7, 20), journal_id=_journal(s, "E05"),
             total=D("236000"), by=by, vendor_id=sury, description="Payment for BILL-0001")
    d.register_allocation(s, p1, b1, D("236000"))
    reg(s, doc_type="customer_advance", number="RCPT-0014", on=date(2026, 9, 1), journal_id=_journal(s, "X01"),
        total=D("1584000"), by=by, party_id=party["PRJ-002"], project="PRJ-002", description="Advance 20% on order")
    b88 = reg(s, doc_type="vendor_bill", number="BILL-0088", on=date(2026, 9, 10), due=date(2026, 10, 10),
              journal_id=_journal(s, "X04"), total=D("3200340"), taxable=D("2860000"), gst=D("343200"), tds=D("2860"),
              by=by, vendor_id=sury, bill_kind="goods", project="PRJ-002", description="Modules for PRJ-002 (GRN-0031)")
    p77 = reg(s, doc_type="supplier_payment", number="PAY-0077", on=date(2026, 9, 25), journal_id=_journal(s, "X08"),
              total=D("3200340"), by=by, vendor_id=sury, description="Payment for BILL-0088")
    d.register_allocation(s, p77, b88, D("3200340"))
    inv52 = reg(s, doc_type="customer_invoice", number="INV-0052", on=date(2026, 9, 29), due=date(2026, 10, 29),
                journal_id=_journal(s, "X09"), total=D("6645760"), taxable=D("5632000"), gst=D("1013760"), by=by,
                party_id=party["PRJ-004"], project="PRJ-004", description="Modules delivered at site",
                milestone_id=ms[("PRJ-004", "Modules delivered at site")], **single("PRJ-004", "5632000", "1013760"))
    rc21 = reg(s, doc_type="customer_receipt", number="RCPT-0021", on=date(2026, 10, 11), journal_id=_journal(s, "X10"),
               total=D("4984320"), by=by, party_id=party["PRJ-004"], project="PRJ-004", description="Payment for INV-0052")
    d.register_allocation(s, rc21, inv52, D("4984320"))
    d.bump_counter(s, "GRN", 35)
    d.bump_counter(s, "ISS", 42)
    d.bump_counter(s, "REC", 1)

    # 2. Operations documents outside Finance (goods receipts, issues, cost recognition) post straight to the engine.
    def grn(project: str, value: str, on: date, item: str = "SOLAR_PANEL") -> None:
        n = d.next_number(s, "GRN")
        p.post(f"DEMO-{n}", "GRN_POSTED", on, n, {"value": D(value)}, {"document_type": "PO", "item_class": item},
               {"project": project, "warehouse": "WH-01"})

    def issue(project: str, cost: str, on: date, item: str = "SOLAR_PANEL") -> None:
        n = d.next_number(s, "ISS")
        p.post(f"DEMO-{n}", "MATERIAL_ISSUED", on, n, {"cost": D(cost)}, {"item_class": item}, {"project": project, "warehouse": "WH-01"})

    def recognise(project: str, revenue: str, on: date) -> None:
        """Cost of sales for a milestone, in line with the project's budgeted cost ratio."""
        n = d.next_number(s, "REC")
        amount = d.money((D(revenue) * budget_ratio[project]).quantize(D("1")))
        p.post(f"DEMO-{n}", "PROJECT_COST_RECOGNISED", on, n, {"amount": amount}, {}, {"project": project})

    def invoice(project: str, taxable: str, on: date, due: date, what: str) -> str:
        """An invoice on a milestone of the project; the amount must be the milestone's."""
        mid = ms[(project, what)]
        doc = d.raise_invoice(s, p, project=project, milestone_id=mid, description="", taxable=D(0), on=on, due=due)
        assert d.money(D(taxable)) == d.money(D(str(s.execute(text("SELECT taxable FROM finance_documents WHERE id = :i"),
                                                                       {"i": doc}).scalar_one()))), (project, what)
        recognise(project, taxable, on)
        return doc

    def bill(v: Any, kind: str, project: str, taxable: str, on: date, ref: str, what: str, contractor: bool = False,
             due: date | None = None) -> str:
        return d.record_bill(s, p, vendor_id=v, kind=kind, project=project, description=what, taxable=D(taxable),
                             gst_rate=D("18"), tds=None if contractor else D(0), on=on, due=due, reference=ref,
                             tds_nature="contractor_firm" if contractor else None)

    # Lotus Care Hospitals (PRJ-006): handed over; 10% retention still unpaid.
    grn("PRJ-006", "4000000", ago(205))
    gb6 = bill(sury, "goods", "PRJ-006", "4000000", ago(203), "SMP/26-27/0101", "Modules for PRJ-006")
    d.pay_supplier(s, p, bill_id=gb6, amount=d.outstanding(s, gb6), on=ago(175), reference="UTR HDFC 5520931")
    issue("PRJ-006", "4000000", ago(200))
    sb6 = bill(patil, "service", "PRJ-006", "1600000", ago(170), "PE/26-27/041", "Installation and commissioning, main campus", contractor=True)
    d.pay_supplier(s, p, bill_id=sb6, amount=d.outstanding(s, sb6), on=ago(150), reference="UTR HDFC 5691140")
    inv6 = invoice("PRJ-006", "6750000", ago(160), ago(130), "Commissioning and handover")
    # 10% retention held back by the customer until the defects period ends.
    d.receive_payment(s, p, invoice_id=inv6, amount=d.money(d.outstanding(s, inv6) * D("0.9")), on=ago(125), reference="UTR ICICI 7781203")

    # Kaveri Auto Components (PRJ-003): two milestones, the second partly paid and late.
    grn("PRJ-003", "9800000", ago(120))
    gb3 = bill(sury, "goods", "PRJ-003", "9800000", ago(118), "SMP/26-27/0233", "Modules and inverters for PRJ-003")
    issue("PRJ-003", "9800000", ago(115))
    d.pay_supplier(s, p, bill_id=gb3, amount=d.outstanding(s, gb3), on=ago(100), reference="UTR HDFC 5913307")
    inv3a = invoice("PRJ-003", "12600000", ago(110), ago(80), "Supply of modules and inverters")
    sb3 = bill(patil, "service", "PRJ-003", "2500000", ago(90), "PE/26-27/077", "Installation, Plant 1 roof", contractor=True)
    # Kaveri deducts 2% TDS as a works contract and pays the rest; the TDS is recoverable against their certificate.
    tds3a = d.money(D("12600000") * D("0.02"))
    d.receive_payment(s, p, invoice_id=inv3a, amount=d.outstanding(s, inv3a) - tds3a, tds=tds3a, on=ago(82), reference="UTR SBI 2290415")
    d.pay_supplier(s, p, bill_id=sb3, amount=d.outstanding(s, sb3), on=ago(60), reference="UTR HDFC 6103365")

    # Shree Ganesh Textiles (PRJ-001): milestone 2 paid, milestone 3 not yet due.
    grn("PRJ-001", "3900000", ago(75))
    gb1 = bill(sury, "goods", "PRJ-001", "3900000", ago(72), "SMP/26-27/0349", "Modules for PRJ-001")
    issue("PRJ-001", "3900000", ago(70))
    grn("PRJ-001", "600000", ago(60), "CABLE")
    gc1 = bill(konkan, "goods", "PRJ-001", "600000", ago(55), "KCW/1187", "DC and AC cables for PRJ-001")
    issue("PRJ-001", "600000", ago(50), "CABLE")
    inv1b = invoice("PRJ-001", "4200000", ago(70), ago(40), "Modules delivered at site")
    d.pay_supplier(s, p, bill_id=gb1, amount=d.outstanding(s, gb1), on=ago(40), reference="UTR HDFC 6040071")
    d.receive_payment(s, p, invoice_id=inv1b, amount=d.outstanding(s, inv1b), on=ago(38), reference="UTR AXIS 9012284")
    d.pay_supplier(s, p, bill_id=gc1, amount=d.outstanding(s, gc1), on=ago(12), reference="UTR HDFC 6620417")

    # Kaveri milestone 2, partly paid and late.
    inv3b = invoice("PRJ-003", "4200000", ago(50), ago(20), "Installation complete")
    bill(patil, "service", "PRJ-003", "1800000", ago(45), "PE/26-27/102", "Cabling and earthing, Plant 1", contractor=True, due=ago(30))
    d.receive_payment(s, p, invoice_id=inv3b, amount=D("2500000"), on=ago(5), reference="UTR SBI 2471196")

    # Cost of sales for the September invoice to Narmada Pharma (PRJ-004), plus its installation crew.
    recognise("PRJ-004", "5632000", date(2026, 9, 29))
    sb4 = bill(patil, "service", "PRJ-004", "1200000", ago(30), "PE/26-27/118", "Installation crew, packaging line roof", contractor=True)
    d.pay_supplier(s, p, bill_id=sb4, amount=d.outstanding(s, sb4), on=ago(8), reference="UTR HDFC 6612078")

    # Shree Ganesh milestone 3, not yet due, and the installation crew's bill.
    invoice("PRJ-001", "2250000", ago(20), T + timedelta(days=10), "Structure and modules installed")
    bill(patil, "service", "PRJ-001", "850000", ago(18), "PE/26-27/121", "Installation crew, weaving unit 1 roof", contractor=True,
         due=T + timedelta(days=4))

    # Deccan Cold Chain (PRJ-002): material delivered; advance applied to the invoice.
    issue("PRJ-002", "2860000", ago(15))
    gc2 = bill(konkan, "goods", "PRJ-002", "415000", ago(50), "KCW/1203", "Cables for PRJ-002 (GRN-0032)")
    d.pay_supplier(s, p, bill_id=gc2, amount=D("200000"), on=ago(10), reference="UTR HDFC 6631190")

    # Deccan Cold Chain invoice with the advance applied.
    inv2 = invoice("PRJ-002", "2376000", ago(12), T + timedelta(days=18), "Material delivered at site")
    adv2 = s.execute(text("SELECT id FROM finance_documents WHERE number = 'RCPT-0014'")).scalar_one()
    d.apply_advance(s, p, advance_id=adv2, invoice_id=inv2, amount=D("1584000"), on=ago(12))

    # Narmada Pharma (PRJ-004): panels received in September, bill arrived later and is due soon.
    bill(sury, "goods", "PRJ-004", "3640000", ago(25), "SMP/26-27/0391", "Modules for PRJ-004 (GRN-0035)", due=T + timedelta(days=5))

    # Indus Precision Castings (PRJ-005): advance on the purchase order.
    d.receive_advance(s, p, project="PRJ-005", amount=D("2000000"), on=ago(28), reference="UTR KOTAK 4410387",
                      description="Advance 10% on purchase order")


def seed_finance_setup(s: Session, by: str = "finance@iniksa.com", today: date | None = None) -> None:
    """Books closed to the end of the month before last, as after a normal month-end close."""
    from enersynvra.finance import setup as fs

    T = today or date.today()
    last_month_end = T.replace(day=1) - timedelta(days=1)
    lock = last_month_end.replace(day=1) - timedelta(days=1)
    fs.set_lock(s, lock, "", by, "Amit Deshpande")

    # A proforma sent to Narmada Pharma for the next milestone, waiting to become the tax invoice.
    from enersynvra.finance import proforma
    mid = s.execute(text("SELECT id FROM project_milestones WHERE project_code = 'PRJ-004' AND name = 'Installation complete'")).scalar_one()
    proforma.issue(s, project="PRJ-004", milestone_id=str(mid), description="", amount=None, on=T - timedelta(days=3), valid_days=15,
                   note="Please release payment on receipt; the tax invoice follows on payment.", by=by)
