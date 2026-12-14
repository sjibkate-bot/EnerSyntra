"""Demo data for Commercial, made through the same functions the API uses.

Approvers: Meera Kulkarni is Purchase head, Amit Deshpande Finance head, Suresh Joshi CEO.
Aravali Polymers: revision 1 approved at the standard margin; the customer then asked for a lower price,
so revision 2 is discounted under the floor on a deal above ₹2 Cr. Purchase and Finance have approved it,
and it now waits for the CEO.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from enersynvra.api import commercial as api
from enersynvra.platform import approval_store
from enersynvra.platform.auth import Principal


def _who(s: Session, tid: Any, email: str) -> Principal:
    r = s.execute(text("SELECT id, email, full_name, role FROM users WHERE email = :e"), {"e": email}).one()
    return Principal(r[0], tid, r[1], r[2], r[3])


def _body(q: dict[str, Any], **kw: Any) -> api.QuoteIn:
    fields = {"gst_rate": q["gst_rate"], "payment_terms": q["payment_terms"], "tariff_per_kwh": q["tariff_per_kwh"],
              "valid_until": dt.date.fromisoformat(q["valid_until"]), "customer_note": q["customer_note"],
              "internal_note": q["internal_note"], **kw}
    return api.QuoteIn(lines=[api.LineIn(**{k: ln[k] for k in ("code", "name", "category", "unit", "qty", "unit_cost", "unit_price", "source")})
                              for ln in q["lines"]], **fields)


def seed_commercial(s: Session, tid: Any) -> None:
    ananya = _who(s, tid, "sales@iniksa.com")
    meera, amit = _who(s, tid, "projects@iniksa.com"), _who(s, tid, "finance@iniksa.com")
    ids = {e: str(i) for e, i in s.execute(text("SELECT email, id FROM users"))}
    approval_store.write_holders(s, [
        {"duty": "purchase_head", "user_id": ids["projects@iniksa.com"]},
        {"duty": "finance_head", "user_id": ids["finance@iniksa.com"]},
        {"duty": "ceo", "user_id": ids["owner@iniksa.com"], "delegate_user_id": None},
    ], "demo@iniksa.com")
    design = s.execute(text("SELECT d.id FROM designs d JOIN opportunities o ON o.id = d.opportunity_id "
                            "WHERE o.title = 'Rooftop with net metering' AND d.status = 'approved'")).scalar_one()
    q = api.start(api.StartIn(design_id=design), user=ananya, s=s)
    extra = {"code": "", "name": "Net-metering liaison with the DISCOM", "category": "service", "unit": "lot", "qty": "1",
             "unit_cost": "45000", "unit_price": "60000", "source": "added"}
    q["lines"].append(extra)
    q = api.save(q["id"], _body(q, tariff_per_kwh="8.20"), user=ananya, s=s)
    q = api.finalise(q["id"], user=ananya, s=s)               # 18% margin: approved straight away

    r2 = api.revise(q["id"], user=ananya, s=s)
    r2 = api.save(r2["id"], _body(r2, apply_margin_pct="10.5", internal_note=(
        "Aravali has a competing offer about 8% lower. Matching it wins a 480 kWp reference plant in Bhiwadi, "
        "and they have a second plant in Neemrana coming up next year.")), user=ananya, s=s)
    api.finalise(r2["id"], user=ananya, s=s)                   # under the floor on a ₹2 Cr+ deal: Purchase, Finance, CEO
    api.approve(r2["id"], api.NoteIn(note="Module price can drop about 2% on the next order with Suryadeep; costs hold."),
                user=meera, s=s)
    api.approve(r2["id"], api.NoteIn(note="10.5% is acceptable with 10% advance; cash flow stays positive."), user=amit, s=s)
