"""GST state codes: the first two digits of a GSTIN, and the state used for place of supply."""

from __future__ import annotations

STATE_CODES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka", "30": "Goa",
    "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry", "35": "Andaman and Nicobar Islands",
    "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
}
CODE_OF = {v: k for k, v in STATE_CODES.items()}


def state_of_gstin(gstin: str | None) -> str | None:
    return STATE_CODES.get((gstin or "")[:2]) if gstin else None


def supply_type(company_state: str, place_of_supply: str) -> str:
    """intra (CGST + SGST) when the place of supply is in the supplier's state, otherwise inter (IGST)."""
    return "intra" if company_state == place_of_supply else "inter"
