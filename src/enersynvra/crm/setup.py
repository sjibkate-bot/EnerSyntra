"""Sales setup a company can change in Settings: win chance per stage, lead sources, lost reasons.

The product defaults live here; a company's changes are stored in tenant_config.
Source keys never change once created, so old leads keep their source when a
source is renamed or switched off.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from ..platform import tenant_config
from . import pipeline

DEFAULT_SOURCES: list[dict[str, Any]] = [
    {"key": "website", "label": "Website enquiry", "active": True},
    {"key": "referral", "label": "Customer referral", "active": True},
    {"key": "channel_partner", "label": "Channel partner", "active": True},
    {"key": "exhibition", "label": "Exhibition", "active": True},
    {"key": "cold_call", "label": "Outbound call", "active": True},
    {"key": "whatsapp", "label": "WhatsApp", "active": True},
    {"key": "existing_customer", "label": "Existing customer", "active": True},
]

K_PROBABILITY, K_SOURCES, K_LOST = "sales.stage_probability", "sales.sources", "sales.lost_reasons"


@dataclass(frozen=True)
class SalesSetup:
    probability: dict[str, int]      # open stages are configurable; won = 100, lost = 0 always
    sources: list[dict[str, Any]]
    lost_reasons: list[str]

    @property
    def source_labels(self) -> dict[str, str]:
        return {x["key"]: x["label"] for x in self.sources}

    def source_label(self, key: str) -> str:
        return self.source_labels.get(key, key.replace("_", " ").capitalize())


def load(s: Session) -> SalesSetup:
    """Cached for the rest of the request's transaction."""
    cached = s.info.get("sales_setup")
    if isinstance(cached, SalesSetup):
        return cached
    prob = dict(pipeline.STAGE_PROBABILITY)
    prob.update({k: int(v) for k, v in tenant_config.get(s, K_PROBABILITY, {}).items() if k in pipeline.OPEN_STAGES})
    setup = SalesSetup(prob, list(tenant_config.get(s, K_SOURCES, DEFAULT_SOURCES)),
                       list(tenant_config.get(s, K_LOST, list(pipeline.LOST_REASONS))))
    s.info["sales_setup"] = setup
    return setup


def forget(s: Session) -> None:
    s.info.pop("sales_setup", None)
