"""Company branding printed on every document: logo, colour, letterhead details, bank, signatory, footer.

One letterhead for all documents (proposal today; purchase orders, invoices, delivery challans, GRNs and
reports as they are built), so a company sets it once. The company name, legal name, GSTIN and state come
from the company profile; everything else lives here.

The logo is kept small (PNG or JPEG, up to 300 KB) and served inline with the branding, because printed
pages load it without a separate signed request.
"""

from __future__ import annotations

import base64
import re
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import tenant_config

KEY = "branding"
LOGO_KEY = "branding.logo"
MAX_LOGO = 300 * 1024
PAN = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
CIN = re.compile(r"^[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}$")
IFSC = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class BrandingError(ValueError):
    pass


@dataclass
class Branding:
    colour: str = "#007a32"
    address: str = ""
    phone: str = ""
    email: str = ""
    website: str = ""
    pan: str = ""
    cin: str = ""
    bank_account_name: str = ""
    bank_name: str = ""
    bank_account_number: str = ""
    bank_ifsc: str = ""
    bank_branch: str = ""
    signatory_name: str = ""
    signatory_title: str = ""
    footer: str = ""


LABELS = {
    "colour": "Brand colour", "address": "Address", "phone": "Phone", "email": "Email", "website": "Website", "pan": "PAN",
    "cin": "CIN", "bank_account_name": "Bank account name", "bank_name": "Bank", "bank_account_number": "Account number",
    "bank_ifsc": "IFSC", "bank_branch": "Branch", "signatory_name": "Authorised signatory", "signatory_title": "Signatory's title",
    "footer": "Footer text",
}


def load(s: Session) -> Branding:
    stored: dict[str, Any] = tenant_config.get(s, KEY, {})
    base = asdict(Branding())
    base.update({k: v for k, v in stored.items() if k in base})
    return Branding(**base)


def _luminance(hex_: str) -> float:
    def ch(c: int) -> float:
        v = c / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast_on_white(hex_: str) -> float:
    return 1.05 / (_luminance(hex_) + 0.05)


def clean(raw: dict[str, Any]) -> Branding:
    v = {k: " ".join(str(raw.get(k, "") or "").split()) for k in LABELS if k != "address"}
    v["address"] = "\n".join(line.strip() for line in str(raw.get("address", "") or "").splitlines() if line.strip())
    for k, limit in (("address", 400), ("footer", 300)):
        if len(v[k]) > limit:
            raise BrandingError(f"Keep the {LABELS[k].lower()} under {limit} characters.")
    for k in LABELS:
        if k not in ("address", "footer") and len(v[k]) > 120:
            raise BrandingError(f"{LABELS[k]} is too long.")
    if not HEX.match(v["colour"]):
        raise BrandingError("Choose a colour as a 6-digit code, for example #007a32.")
    if contrast_on_white(v["colour"]) < 4.5:
        raise BrandingError("That colour is too light to read as text on white paper. Choose a darker shade.")
    v["colour"] = v["colour"].lower()
    for k in ("pan", "cin", "bank_ifsc"):
        v[k] = v[k].upper().replace(" ", "")
    if v["pan"] and not PAN.match(v["pan"]):
        raise BrandingError("Enter a valid 10-character PAN, for example AAGCI5501N.")
    if v["cin"] and not CIN.match(v["cin"]):
        raise BrandingError("Enter a valid 21-character CIN, or leave it blank.")
    if v["bank_ifsc"] and not IFSC.match(v["bank_ifsc"]):
        raise BrandingError("Enter a valid 11-character IFSC, for example HDFC0001234.")
    v["bank_account_number"] = v["bank_account_number"].replace(" ", "")
    if v["bank_account_number"] and not re.fullmatch(r"[0-9]{6,18}", v["bank_account_number"]):
        raise BrandingError("Enter the bank account number as 6 to 18 digits.")
    if v["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v["email"]):
        raise BrandingError("Enter a valid email address.")
    if v["website"] and not re.fullmatch(r"(https?://)?[A-Za-z0-9.-]+\.[A-Za-z]{2,}(/\S*)?", v["website"]):
        raise BrandingError("Enter a website such as www.example.in.")
    return Branding(**v)


def save(s: Session, b: Branding, by: str) -> None:
    tenant_config.put(s, KEY, asdict(b), by)


def logo_from_bytes(data: bytes) -> dict[str, str]:
    if len(data) > MAX_LOGO:
        raise BrandingError("The logo must be 300 KB or smaller. Export it at about 600 pixels wide.")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        ct = "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        ct = "image/jpeg"
    else:
        raise BrandingError("Upload the logo as a PNG or JPEG image.")
    return {"content_type": ct, "data": base64.b64encode(data).decode()}


def letterhead(s: Session) -> dict[str, Any]:
    """Everything a printed document needs for its header and footer."""
    b = load(s)
    co = s.execute(text("SELECT c.name, c.gstin, t.name FROM companies c, tenants t WHERE c.code = 'IN01'")).first()
    profile = tenant_config.get(s, "company.profile", {})
    logo = tenant_config.get(s, LOGO_KEY, None)
    return {**asdict(b), "name": co[2] if co else "", "legal_name": co[0] if co else "", "gstin": (co[1] or "") if co else "",
            "state": profile.get("state", "Maharashtra"),
            "logo": f"data:{logo['content_type']};base64,{logo['data']}" if logo else None}


# ---- who sees the company's bank details ---------------------------------------------------------
# The bank account number and IFSC are shown in full only to the finance and purchase teams: people with
# Finance or Procurement at Edit or above, and whoever holds (or stands in for) the Finance head or
# Purchase head duty. Administrators run the system and see them masked, though they can still type in a
# new number. Everyone else sees the last 4 digits of the account and the bank's 4-letter IFSC prefix,
# the usual way bank details are shown on screen. Masking is done on the server.

BANK_FIELDS = ("bank_account_number", "bank_ifsc")
BANK_TEAMS = ("finance", "supply")
BANK_DUTIES = ("finance_head", "purchase_head")


def mask_account(n: str) -> str:
    return ("X" * max(len(n) - 4, 0)) + n[-4:] if n else ""


def mask_ifsc(c: str) -> str:
    return c[:4] + "X" * max(len(c) - 4, 0) if c else ""


def is_masked(v: str) -> bool:
    return "X" in (v or "").upper() and bool(re.search(r"X{3,}", (v or "").upper()))


def may_see_bank(s: Session, role: str, levels: dict[str, str], email: str) -> bool:
    import datetime as dt

    from . import approval_store
    from .access import LEVEL_RANK

    if role != "admin" and any(LEVEL_RANK.get(levels.get(m, "none"), 0) >= LEVEL_RANK["edit"] for m in BANK_TEAMS):
        return True
    today = dt.date.today()
    holders = approval_store.holders(s)
    return any(e == email for d in BANK_DUTIES if d in holders for e, _ in holders[d].people(today))


def for_viewer(head: dict[str, Any], allowed: bool) -> dict[str, Any]:
    """The letterhead as this person may see it: bank details masked unless they are allowed."""
    if allowed:
        return {**head, "bank_masked": False}
    return {**head, "bank_account_number": mask_account(head.get("bank_account_number", "")),
            "bank_ifsc": mask_ifsc(head.get("bank_ifsc", "")), "bank_masked": True}
