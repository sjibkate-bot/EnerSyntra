"""Demo data for Commercial, made through the same functions the API uses.

Aravali Polymers: revision 1 approved at the standard margin; the customer then asked for a lower price,
so revision 2 is discounted under the margin floor and waits for the Admin to approve it.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from enersynvra.api import commercial as api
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
    api.finalise(r2["id"], user=ananya, s=s)                   # under the 12% floor: waits for the Admin
