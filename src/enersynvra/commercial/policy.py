"""Quotation policy a company sets in Settings: margin floor, starting margin, GST, validity and payment terms."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from ..platform import approvals, tenant_config

KEY = "commercial.policy"

DEFAULT_TERMS = [
    {"label": "Advance with the purchase order", "percent": "10"},
    {"label": "On delivery of modules and inverters", "percent": "60"},
    {"label": "On completion of installation", "percent": "20"},
    {"label": "On commissioning and net-meter connection", "percent": "10"},
]
DEFAULT_NOTE = ("Prices are in Indian rupees. GST is charged at the rate shown. Net-metering approval fees payable to the "
                "DISCOM are at actuals. Modules carry the manufacturer's performance warranty; workmanship is warranted for 5 years.")


@dataclass
class Policy:
    margin_floor_pct: str = "12"
    default_margin_pct: str = "18"
    gst_rate: str = "18"
    validity_days: int = 30
    tariff_per_kwh: str = "8.50"
    payment_terms: list[dict[str, str]] = field(default_factory=lambda: [dict(t) for t in DEFAULT_TERMS])
    customer_note: str = DEFAULT_NOTE
    approval_rules: list[dict[str, Any]] = field(default_factory=lambda: [dict(r) for r in approvals.DEFAULT_RULES])
    cost_visibility: dict[str, str] = field(default_factory=dict)       # role key: full, margin or prices
    freight_mode: str = "included"          # included in prices, a separate line, or at actuals
    freight_rate_per_kwp: str = "0"         # starting estimate of delivery cost per kWp; 0 until the company sets it

    @property
    def rules(self) -> list[approvals.Rule]:
        return approvals.parse_rules(self.approval_rules)

    @property
    def floor(self) -> Decimal:
        """Quotes under this margin may need approval: the highest margin threshold in the rules."""
        return approvals.floor(self.rules)

    @property
    def default_margin(self) -> Decimal:
        return Decimal(self.default_margin_pct)


def load(s: Session) -> Policy:
    stored: dict[str, Any] = tenant_config.get(s, KEY, {})
    base = asdict(Policy())
    base.update({k: v for k, v in stored.items() if k in base})
    p = Policy(**base)
    p.margin_floor_pct = f"{p.floor.normalize():f}"
    return p


def save(s: Session, p: Policy, by: str) -> None:
    tenant_config.put(s, KEY, asdict(p), by)
