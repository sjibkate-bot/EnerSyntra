"""The site survey checklist a company sets in Settings.

Points are reworded, added, reordered or switched off, never deleted: each keeps a fixed key so old
surveys still make sense. A survey takes a copy of the active points when it is scheduled, so it always
shows the exact questions the surveyor answered.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from ..platform import tenant_config

KEY = "engineering.checklist"
ANSWERS = (True, False, "na")

DEFAULT: list[dict[str, Any]] = [
    {"key": "waterproofing_ok", "label": "Roof waterproofing is in good condition", "required": True, "allow_na": False, "note_on_no": True, "active": True},
    {"key": "structure_ok", "label": "Roof can take the extra load (or a structural check is booked)", "required": True, "allow_na": False, "note_on_no": True, "active": True},
    {"key": "inverter_location", "label": "Inverter location identified", "required": True, "allow_na": False, "note_on_no": False, "active": True},
    {"key": "cable_route", "label": "Cable route to the LT panel identified", "required": True, "allow_na": False, "note_on_no": False, "active": True},
    {"key": "earthing_location", "label": "Earthing pit locations identified", "required": True, "allow_na": False, "note_on_no": False, "active": True},
    {"key": "water_for_cleaning", "label": "Water available for module cleaning", "required": True, "allow_na": False, "note_on_no": False, "active": True},
]


class ChecklistError(ValueError):
    pass


def load(s: Session) -> list[dict[str, Any]]:
    return [dict(p) for p in tenant_config.get(s, KEY, DEFAULT)]


def active(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: p[k] for k in ("key", "label", "required", "allow_na", "note_on_no")} for p in points if p.get("active", True)]


def _slug(label: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:30] or "point"
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


def clean(before: list[dict[str, Any]], raw: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Validated points in the order given, and a plain-words list of what changed."""
    old = {p["key"]: p for p in before}
    taken = set(old)
    out: list[dict[str, Any]] = []
    changes: list[str] = []
    for p in raw:
        label = " ".join(str(p.get("label", "")).split())
        if len(label) < 3:
            raise ChecklistError("Write every checklist point as a short sentence.")
        if len(label) > 160:
            raise ChecklistError("Keep each checklist point under 160 characters.")
        key = p.get("key") or None
        if key and key not in old:
            raise ChecklistError("Unknown checklist point.")
        if not key:
            key = _slug(label, taken)
            taken.add(key)
            changes.append(f"Point added: {label}")
        item = {"key": key, "label": label, "required": bool(p.get("required", True)), "allow_na": bool(p.get("allow_na", False)),
                "note_on_no": bool(p.get("note_on_no", False)), "active": bool(p.get("active", True))}
        if key in old:
            o = old[key]
            if o["label"] != label:
                changes.append(f"Point reworded: \"{o['label']}\" to \"{label}\"")
            if o.get("active", True) != item["active"]:
                changes.append(f"Point {'switched on' if item['active'] else 'switched off'}: {label}")
            for k, words in (("required", "required"), ("allow_na", "'Not applicable' allowed"), ("note_on_no", "note needed on No")):
                if bool(o.get(k)) != item[k]:
                    changes.append(f"{label}: {words} {'on' if item[k] else 'off'}")
        out.append(item)
    if missing := set(old) - {p["key"] for p in out}:
        raise ChecklistError("Checklist points cannot be deleted because old surveys answered them; switch them off instead. "
                             f"Missing: {', '.join(old[k]['label'] for k in missing)}.")
    labels = [p["label"].lower() for p in out]
    if len(labels) != len(set(labels)):
        raise ChecklistError("Two checklist points have the same wording.")
    if not any(p["active"] for p in out):
        raise ChecklistError("Keep at least one checklist point switched on.")
    if [p["key"] for p in out if p["key"] in old] != [p["key"] for p in before if p["key"] in {x["key"] for x in out}]:
        changes.append("Points reordered")
    return out, changes


def missing(spec: list[dict[str, Any]], answers: dict[str, Any], notes: dict[str, str]) -> list[str]:
    """What must still be answered on this survey's own copy of the checklist."""
    out = []
    for p in spec:
        a = answers.get(p["key"])
        if p.get("required", True) and a not in ANSWERS:
            out.append(p["label"])
        elif a == "na" and not p.get("allow_na"):
            out.append(p["label"])
        elif a is False and p.get("note_on_no") and not str(notes.get(p["key"], "")).strip():
            out.append(f"Note for \"No\": {p['label']}")
    return out
