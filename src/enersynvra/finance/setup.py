"""Finance setup, owned by the finance manager: chart of accounts, account mapping, GST and TDS,
the lock date, and the billing milestones of each project.

* Chart of accounts: accounts are added, renamed, regrouped or switched off, never deleted. An
  account in use by the mapping, or with a balance, cannot be switched off.
* Account mapping: which account each posting purpose uses. A change is proposed by one finance
  manager and takes effect only when a different one approves it (maker-checker). Each approval
  is a new version, and journals show the version that posted them.
* GST and TDS: the rates and codes offered on invoices and bills. Defaults are a starting point for
  the company's CA to confirm; this module does not decide tax treatment.
* Lock date: nothing can be posted on or before it, so closed periods stay closed.
* Milestones: what a project is billed on. Each milestone is invoiced once; an invoiced milestone
  cannot be changed.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..platform import india, tenant_config
from ..posting.models import AccountType
from ..posting.money import fmt, to_money
from ..posting.templates import india_epc as t
from .documents import COMPANY, FinanceError

MAPPING_KEY, PENDING_KEY, TAX_KEY, LOCK_KEY = "finance.mapping", "finance.mapping_pending", "finance.tax", "finance.lock"
TYPE_LABELS = {"asset": "Assets", "liability": "Liabilities", "equity": "Equity", "income": "Income", "expense": "Expenses"}

# Starting points for the company's CA to confirm. Project invoices start at one rate (18%), as most EPCs
# invoice today. The 70:30 split (70% goods at the goods rate, 30% services at 18%) is kept as an option
# for companies whose CA applies it; it is off unless the finance manager chooses it.
DEFAULT_TAX: dict[str, Any] = {
    "gst_rates": ["0", "5", "18", "40"],
    "invoice_treatment": "single",
    "split": {"goods_pct": "70", "goods_rate": "5", "goods_code": "8541", "goods_label": "Solar power generating system: supply",
              "service_rate": "18", "service_code": "9954", "service_label": "Installation and commissioning services"},
    "single": {"rate": "18", "code": "9954", "label": "Solar power plant: supply and installation"},
    "tds": [
        {"key": "contractor_firm", "label": "Contractor: company or firm", "section": "393(1) · was 194C", "rate": "2"},
        {"key": "contractor_individual", "label": "Contractor: individual or HUF", "section": "393(1) · was 194C", "rate": "1"},
        {"key": "professional", "label": "Professional fees", "section": "393(1) · was 194J", "rate": "10"},
        {"key": "technical", "label": "Technical services", "section": "393(1) · was 194J", "rate": "2"},
        {"key": "goods", "label": "Purchase of goods", "section": "393(1) · was 194Q", "rate": "0.1"},
        {"key": "rent_plant", "label": "Rent of plant or machinery", "section": "393(1) · was 194-I", "rate": "2"},
    ],
}
PURPOSE_TYPE = {k: typ for k, _, typ, _ in t.PURPOSES}
PURPOSE_LABEL = {k: label for k, label, _, _ in t.PURPOSES}


def dec(v: Any, what: str) -> Decimal:
    try:
        d = Decimal(str(v).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        raise FinanceError(f"Enter {what} as a number.") from None
    if not d.is_finite():
        raise FinanceError(f"Enter {what} as a number.")
    return d


def plain(d: Decimal) -> str:
    s = format(d.normalize(), "f")
    return s


# ---- account mapping --------------------------------------------------------------------------

@dataclass(frozen=True)
class Mapping:
    version: int
    accounts: dict[str, str]
    approved_by: str
    approved_at: str | None


def mapping(s: Session) -> Mapping:
    raw = tenant_config.get(s, MAPPING_KEY, None)
    if not raw:
        return Mapping(1, dict(t.DEFAULT_MAPPING), t.APPROVER, None)
    return Mapping(int(raw["version"]), {**t.DEFAULT_MAPPING, **raw["accounts"]}, raw.get("approved_by", t.APPROVER),
                   raw.get("approved_at"))


def pending(s: Session) -> dict[str, Any] | None:
    p = tenant_config.get(s, PENDING_KEY, None)
    return p if p and p.get("accounts") else None


def _accounts(s: Session) -> dict[str, Any]:
    return {r.code: r for r in s.execute(text(
        "SELECT code, name, type, active, account_group FROM accounts WHERE company = :c ORDER BY code"), {"c": COMPANY})}


def check_mapping(s: Session, proposed: dict[str, str]) -> dict[str, str]:
    accs = _accounts(s)
    out: dict[str, str] = {}
    for key, typ in PURPOSE_TYPE.items():
        code = (proposed.get(key) or "").strip()
        a = accs.get(code)
        label = PURPOSE_LABEL[key]
        if a is None:
            raise FinanceError(f"{label}: choose an account from the chart.")
        if not a.active:
            raise FinanceError(f"{label}: {a.code} {a.name} is switched off. Switch it on first, or choose another account.")
        if a.type != typ.value:
            raise FinanceError(f"{label} needs a {TYPE_LABELS[typ.value].lower()[:-1]} account; {a.code} {a.name} is "
                               f"{TYPE_LABELS[a.type].lower()[:-1]}.")
        out[key] = code
    return out


def propose_mapping(s: Session, proposed: dict[str, str], by: str, by_name: str, note: str) -> dict[str, Any]:
    if pending(s):
        raise FinanceError("A mapping change is already waiting for approval. Approve, reject or withdraw it first.", 409)
    clean = check_mapping(s, proposed)
    current = mapping(s).accounts
    changes = [{"purpose": k, "label": PURPOSE_LABEL[k], "from": current[k], "to": v} for k, v in clean.items() if current[k] != v]
    if not changes:
        raise FinanceError("Nothing has changed.")
    if not note.strip():
        raise FinanceError("Say why the mapping is changing, so the approver can check it.")
    p = {"accounts": clean, "changes": changes, "proposed_by": by, "proposed_name": by_name,
         "proposed_at": dt.datetime.now(dt.timezone.utc).isoformat(), "note": note.strip()}
    tenant_config.put(s, PENDING_KEY, p, by)
    tenant_config.audit(s, by, by_name, "finance", "Account mapping proposed",
                        "; ".join(f"{c['label']}: {c['from']} to {c['to']}" for c in changes) + f". Reason: {note.strip()}")
    return p


def decide_mapping(s: Session, approve: bool, by: str, by_name: str, reason: str = "") -> Mapping:
    p = pending(s)
    if not p:
        raise FinanceError("There is no mapping change waiting.", 404)
    if p["proposed_by"] == by and approve:
        raise FinanceError("You proposed this change, so another finance manager must approve it.", 403)
    if not approve and p["proposed_by"] != by and not reason.strip():
        raise FinanceError("Say why you are rejecting it, so the proposer knows what to fix.")
    tenant_config.put(s, PENDING_KEY, {}, by)
    if not approve:
        what = "withdrawn" if p["proposed_by"] == by else "rejected"
        tenant_config.audit(s, by, by_name, "finance", f"Account mapping change {what}", reason.strip() or "Withdrawn by the proposer")
        return mapping(s)
    clean = check_mapping(s, p["accounts"])     # the chart may have changed since it was proposed
    m = Mapping(mapping(s).version + 1, clean, by, dt.datetime.now(dt.timezone.utc).isoformat())
    tenant_config.put(s, MAPPING_KEY, {"version": m.version, "accounts": m.accounts, "approved_by": by, "approved_at": m.approved_at,
                                       "proposed_by": p["proposed_by"]}, by)
    tenant_config.audit(s, by, by_name, "finance", f"Account mapping version {m.version} approved",
                        "; ".join(f"{c['label']}: {c['from']} to {c['to']}" for c in p["changes"]) + f". Proposed by {p['proposed_name']}.")
    return m


# ---- chart of accounts ------------------------------------------------------------------------

CODE_RE = re.compile(r"^\d{6}$")


def chart(s: Session) -> dict[str, Any]:
    m, p = mapping(s), pending(s)
    used: dict[str, list[str]] = {}
    for k, code in m.accounts.items():
        used.setdefault(code, []).append(PURPOSE_LABEL[k])
    balances = {r[0]: Decimal(r[1]) for r in s.execute(text(
        "SELECT account, SUM(CASE WHEN side = 'debit' THEN amount ELSE -amount END) FROM journal_lines "
        "WHERE company = :c GROUP BY account"), {"c": COMPANY})}
    tree: list[dict[str, Any]] = []
    accs = _accounts(s)
    for typ, label in TYPE_LABELS.items():
        groups: dict[str, list[dict[str, Any]]] = {}
        for a in accs.values():
            if a.type != typ:
                continue
            bal = balances.get(a.code, Decimal(0))
            groups.setdefault(a.account_group or "Other", []).append({
                "code": a.code, "name": a.name, "type": a.type, "group": a.account_group, "active": a.active,
                "balance": str(to_money(bal)), "used_for": used.get(a.code, []),
                "pending_use": bool(p and a.code in p["accounts"].values() and a.code not in m.accounts.values())})
        tree.append({"type": typ, "label": label, "groups": [{"name": g, "accounts": v} for g, v in sorted(groups.items())]})
    return {"tree": tree, "groups": sorted({a.account_group for a in accs.values() if a.account_group})}


def add_account(s: Session, code: str, name: str, typ: str, group: str, by: str, by_name: str) -> None:
    code, name, group = code.strip(), " ".join(name.split()), " ".join(group.split())
    if not CODE_RE.match(code):
        raise FinanceError("An account code is six digits, for example 140310.")
    if len(name) < 3:
        raise FinanceError("Give the account a name people will recognise.")
    if typ not in TYPE_LABELS:
        raise FinanceError("Choose the account type.")
    if not group:
        raise FinanceError("Choose a group, so the account sits in the right place in the chart.")
    if s.execute(text("SELECT 1 FROM accounts WHERE company = :c AND code = :code"), {"c": COMPANY, "code": code}).first():
        raise FinanceError(f"Account {code} already exists.", 409)
    if s.execute(text("SELECT 1 FROM accounts WHERE company = :c AND lower(name) = lower(:n)"), {"c": COMPANY, "n": name}).first():
        raise FinanceError(f"An account called {name} already exists.", 409)
    s.execute(text("INSERT INTO accounts (tenant_id, company, code, name, type, account_group) VALUES "
                   "(current_setting('app.tenant_id')::uuid, :c, :code, :n, :ty, :g)"),
              {"c": COMPANY, "code": code, "n": name, "ty": typ, "g": group})
    tenant_config.audit(s, by, by_name, "finance", f"Account {code} added", f"{name} ({TYPE_LABELS[typ][:-1]}, {group})")


def update_account(s: Session, code: str, name: str, group: str, active: bool, by: str, by_name: str) -> None:
    a = _accounts(s).get(code)
    if a is None:
        raise FinanceError("Account not found.", 404)
    name, group = " ".join(name.split()), " ".join(group.split())
    if len(name) < 3:
        raise FinanceError("Give the account a name people will recognise.")
    if not group:
        raise FinanceError("Choose a group.")
    if s.execute(text("SELECT 1 FROM accounts WHERE company = :c AND lower(name) = lower(:n) AND code <> :code"),
                 {"c": COMPANY, "n": name, "code": code}).first():
        raise FinanceError(f"An account called {name} already exists.", 409)
    if a.active and not active:
        m, p = mapping(s), pending(s)
        uses = [PURPOSE_LABEL[k] for k, v in m.accounts.items() if v == code]
        if uses:
            raise FinanceError(f"{code} is used for {', '.join(uses).lower()}. Change the account mapping before switching it off.")
        if p and code in p["accounts"].values():
            raise FinanceError(f"{code} is in the mapping change waiting for approval.")
        bal: Any = s.execute(text("SELECT COALESCE(SUM(CASE WHEN side = 'debit' THEN amount ELSE -amount END), 0) FROM journal_lines "
                                  "WHERE company = :c AND account = :a"), {"c": COMPANY, "a": code}).scalar_one()
        if Decimal(bal) != 0:
            raise FinanceError(f"{code} has a balance of ₹{fmt(abs(Decimal(bal)))}. Move the balance before switching it off.")
    changes = []
    if name != a.name:
        changes.append(f"name {a.name} to {name}")
    if group != a.account_group:
        changes.append(f"group {a.account_group or 'none'} to {group}")
    if active != a.active:
        changes.append("switched on" if active else "switched off")
    if not changes:
        return
    s.execute(text("UPDATE accounts SET name = :n, account_group = :g, active = :a WHERE company = :c AND code = :code"),
              {"n": name, "g": group, "a": active, "c": COMPANY, "code": code})
    tenant_config.audit(s, by, by_name, "finance", f"Account {code} changed", "; ".join(changes))


# ---- GST and TDS ------------------------------------------------------------------------------

def tax(s: Session) -> dict[str, Any]:
    saved = tenant_config.get(s, TAX_KEY, {})
    return {**DEFAULT_TAX, **saved}


def _rate(v: Any, what: str, top: Decimal = Decimal(40)) -> str:
    d = dec(v, what)
    if d < 0 or d > top:
        raise FinanceError(f"{what[0].upper() + what[1:]} must be between 0 and {plain(top)}%.")
    if d.as_tuple().exponent < -3:  # type: ignore[operator]
        raise FinanceError(f"Use at most three decimals for {what}.")
    return plain(d)


def _code(v: Any, what: str) -> str:
    c = str(v or "").strip()
    if not re.fullmatch(r"\d{4}(\d{2})?(\d{2})?", c):
        raise FinanceError(f"The {what} code is 4, 6 or 8 digits, for example 8541 or 9954.")
    return c


def clean_tax(body: dict[str, Any]) -> dict[str, Any]:
    rates = sorted({_rate(r, "a GST rate") for r in body.get("gst_rates", [])}, key=Decimal)
    if not rates:
        raise FinanceError("Keep at least one GST rate.")
    treatment = body.get("invoice_treatment")
    if treatment not in ("split", "single"):
        raise FinanceError("Choose how project invoices are taxed.")
    sp, si = body.get("split") or {}, body.get("single") or {}
    goods_pct = dec(sp.get("goods_pct"), "the goods share")
    if not Decimal(1) <= goods_pct <= Decimal(99):
        raise FinanceError("The goods share must be between 1% and 99%.")
    split = {"goods_pct": plain(goods_pct), "goods_rate": _rate(sp.get("goods_rate"), "the goods GST rate"),
             "goods_code": _code(sp.get("goods_code"), "goods HSN"), "goods_label": " ".join(str(sp.get("goods_label", "")).split())[:80],
             "service_rate": _rate(sp.get("service_rate"), "the services GST rate"),
             "service_code": _code(sp.get("service_code"), "services SAC"),
             "service_label": " ".join(str(sp.get("service_label", "")).split())[:80]}
    if len(split["goods_label"]) < 3 or len(split["service_label"]) < 3:
        raise FinanceError("Describe the goods and the services as they should print on the invoice.")
    single = {"rate": _rate(si.get("rate"), "the GST rate"), "code": _code(si.get("code"), "HSN or SAC"),
              "label": " ".join(str(si.get("label", "")).split())[:80]}
    if len(single["label"]) < 3:
        raise FinanceError("Describe the supply as it should print on the invoice.")
    natures, seen = [], set()
    for n in body.get("tds", []):
        label = " ".join(str(n.get("label", "")).split())[:60]
        if len(label) < 3:
            raise FinanceError("Give each TDS type a name, for example Contractor: company or firm.")
        key = n.get("key") or re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:40]
        if key in seen:
            raise FinanceError(f"{label} is listed twice.")
        seen.add(key)
        natures.append({"key": key, "label": label, "section": " ".join(str(n.get("section", "")).split())[:40],
                        "rate": _rate(n.get("rate"), f"the TDS rate for {label}", Decimal(30))})
    return {"gst_rates": rates, "invoice_treatment": treatment, "split": split, "single": single, "tds": natures}


def save_tax(s: Session, body: dict[str, Any], by: str, by_name: str) -> dict[str, Any]:
    new, old = clean_tax(body), tax(s)
    changes = []
    if new["gst_rates"] != old["gst_rates"]:
        changes.append(f"GST rates {', '.join(new['gst_rates'])}%")
    if new["invoice_treatment"] != old["invoice_treatment"]:
        changes.append("project invoices " + ("split into goods and services" if new["invoice_treatment"] == "split" else "at one rate"))
    if new["split"] != old["split"]:
        sp = new["split"]
        changes.append(f"split {sp['goods_pct']}% goods at {sp['goods_rate']}% ({sp['goods_code']}), rest services at "
                       f"{sp['service_rate']}% ({sp['service_code']})")
    if new["single"] != old["single"]:
        changes.append(f"single rate {new['single']['rate']}% ({new['single']['code']})")
    if new["tds"] != old["tds"]:
        changes.append("TDS types: " + "; ".join(f"{n['label']} {n['rate']}%" for n in new["tds"]))
    if changes:
        tenant_config.put(s, TAX_KEY, new, by)
        tenant_config.audit(s, by, by_name, "finance", "GST and TDS changed", "; ".join(changes))
    return new


def tds_nature(s: Session, key: str | None) -> dict[str, Any] | None:
    if not key:
        return None
    for n in tax(s)["tds"]:
        if n["key"] == key:
            return dict(n)
    raise FinanceError("Choose a TDS type from the list.")


# ---- GST on an invoice ------------------------------------------------------------------------

def company_state(s: Session) -> str:
    st: str = tenant_config.get(s, "company.profile", {}).get("state", "Maharashtra")
    return st


def split_gst(amount: Decimal, kind: str) -> tuple[Decimal, Decimal, Decimal]:
    """CGST and SGST halves within the state (SGST takes the odd paisa), IGST across states."""
    if kind == "intra":
        c = (amount / 2).quantize(Decimal("0.01"), ROUND_HALF_UP)
        return c, amount - c, Decimal("0.00")
    return Decimal("0.00"), Decimal("0.00"), amount


def tax_lines(cfg: dict[str, Any], taxable: Decimal, kind: str, treatment: str | None = None,
              rate: Decimal | None = None) -> list[dict[str, str]]:
    """The taxable lines of an invoice. The 70:30 split puts the goods share on the HSN line at the goods rate
    and the rest on the SAC line at the services rate; a single-rate invoice has one line."""
    mode = treatment or cfg["invoice_treatment"]
    if mode == "split":
        sp = cfg["split"]
        goods = to_money(taxable * Decimal(sp["goods_pct"]) / 100)
        parts = [(sp["goods_label"], sp["goods_code"], goods, Decimal(sp["goods_rate"])),
                 (sp["service_label"], sp["service_code"], taxable - goods, Decimal(sp["service_rate"]))]
    else:
        si = cfg["single"]
        parts = [(si["label"], si["code"], taxable, rate if rate is not None else Decimal(si["rate"]))]
    out = []
    for label, code, amt, r in parts:
        g = to_money(amt * r / 100)
        c, sg, ig = split_gst(g, kind)
        out.append({"description": label, "hsn_sac": code, "taxable": str(amt), "rate": plain(r), "gst": str(g),
                    "cgst": str(c), "sgst": str(sg), "igst": str(ig)})
    return out


# ---- lock date --------------------------------------------------------------------------------

def lock_date(s: Session) -> dt.date | None:
    v = tenant_config.get(s, LOCK_KEY, {}).get("lock_date")
    return dt.date.fromisoformat(v) if v else None


def check_open(s: Session, on: dt.date) -> None:
    lock = lock_date(s)
    if lock and on <= lock:
        raise FinanceError(f"The books are closed up to {lock:%d %b %Y}. Use a later date, or ask the finance manager to reopen the period.")


def set_lock(s: Session, new: dt.date | None, reason: str, by: str, by_name: str) -> dict[str, Any]:
    old = lock_date(s)
    if new and new >= dt.date.today():
        raise FinanceError("The lock date must be before today.")
    reopening = (old is not None) and (new is None or new < old)
    if reopening and not reason.strip():
        raise FinanceError("Reopening closed books needs a reason. It is recorded in the history.")
    if new == old:
        raise FinanceError("Nothing has changed.")
    value = {"lock_date": new.isoformat() if new else None, "by": by, "by_name": by_name,
             "at": dt.datetime.now(dt.timezone.utc).isoformat(), "reason": reason.strip()}
    tenant_config.put(s, LOCK_KEY, value, by)
    what = (f"Books reopened from {old:%d %b %Y} to " + (f"{new:%d %b %Y}" if new else "no lock date")) if reopening and old \
        else f"Books locked up to {new:%d %b %Y}" if new else "Lock date removed"
    tenant_config.audit(s, by, by_name, "finance", what, reason.strip() or "Period closed")
    return value


# ---- milestones -------------------------------------------------------------------------------

def _contract(s: Session, project: str) -> Decimal:
    v = s.execute(text("SELECT contract_value FROM projects WHERE code = :c"), {"c": project}).scalar_one_or_none()
    if v is None:
        raise FinanceError("Project not found.", 404)
    return Decimal(v)


def milestones(s: Session, project: str) -> dict[str, Any]:
    contract = _contract(s, project)
    rows = s.execute(text(
        "SELECT m.id, m.seq, m.name, m.percent, m.amount, d.id AS doc_id, d.number, d.doc_date, d.total, "
        "d.total - COALESCE((SELECT SUM(amount) FROM finance_allocations a WHERE a.target_id = d.id), 0) AS open, "
        "(SELECT f.id FROM proforma_invoices f WHERE f.milestone_id = m.id AND f.status = 'issued') AS pf_id, "
        "(SELECT f.number FROM proforma_invoices f WHERE f.milestone_id = m.id AND f.status = 'issued') AS pf_number, "
        "(SELECT t.name FROM project_tasks t WHERE t.milestone_id = m.id AND t.status = 'done') AS done_task "
        "FROM project_milestones m LEFT JOIN finance_documents d ON d.milestone_id = m.id "
        "WHERE m.project_code = :p ORDER BY m.seq, m.created_at"), {"p": project}).all()
    items = []
    for r in rows:
        if r.doc_id is None:
            status, label = "to_bill", f"Proforma {r.pf_number} sent" if r.pf_number else "Not yet invoiced"
            if r.done_task:
                label = f"Ready to invoice: {r.done_task} is done"
        elif Decimal(r.open) <= 0:
            status, label = "paid", f"Invoiced {r.number} · paid"
        else:
            status, label = "invoiced", f"Invoiced {r.number}"
        items.append({"id": str(r.id), "seq": r.seq, "name": r.name, "percent": plain(Decimal(r.percent)), "amount": str(r.amount),
                      "status": status, "status_label": label, "invoice_id": str(r.doc_id) if r.doc_id else None,
                      "invoice_number": r.number, "invoice_date": r.doc_date.isoformat() if r.doc_date else None,
                      "proforma_id": str(r.pf_id) if r.pf_id else None, "proforma_number": r.pf_number,
                      "ready": bool(r.done_task and r.doc_id is None), "done_task": r.done_task})
    other = s.execute(text("SELECT COALESCE(SUM(taxable), 0), COUNT(*) FROM finance_documents WHERE project_code = :p "
                           "AND doc_type = 'customer_invoice' AND milestone_id IS NULL"), {"p": project}).one()
    planned = sum((Decimal(i["amount"]) for i in items), Decimal(0))
    billed = sum((Decimal(i["amount"]) for i in items if i["status"] != "to_bill"), Decimal(0))
    return {"project": project, "contract_value": str(contract), "items": items, "planned": str(to_money(planned)),
            "billed_on_milestones": str(to_money(billed)), "left_to_bill": str(to_money(planned - billed)),
            "other_invoices": str(to_money(Decimal(other[0]))), "other_invoice_count": int(other[1]),
            "complete": planned == contract, "template": _standard_terms(s)}


def _standard_terms(s: Session) -> list[dict[str, str]]:
    """The company's standard payment terms from the quotation policy, as a starting plan."""
    from ..commercial import policy as pol
    return [{"name": x["label"], "percent": x["percent"]} for x in pol.load(s).payment_terms]


def set_milestones(s: Session, project: str, plan: list[dict[str, Any]], by: str, by_name: str) -> dict[str, Any]:
    """Replace the milestones that are not yet invoiced. Invoiced ones must stay exactly as they are."""
    contract = _contract(s, project)
    current = {m["id"]: m for m in milestones(s, project)["items"]}
    billed = {k: m for k, m in current.items() if m["status"] != "to_bill"}
    if not plan:
        raise FinanceError("Add at least one milestone.")
    seen_ids: set[str] = set()
    for m in plan:
        if m.get("id") in billed:
            seen_ids.add(m["id"])
            b = billed[m["id"]]
            if " ".join(str(m.get("name", "")).split()) != b["name"] or dec(m.get("percent"), "the share") != Decimal(b["percent"]):
                raise FinanceError(f"{b['name']} has been invoiced ({b['invoice_number']}) and cannot be changed.")
    if set(billed) - seen_ids:
        raise FinanceError("An invoiced milestone cannot be removed.")
    total_pct = Decimal(0)
    names: set[str] = set()
    for m in plan:
        name = " ".join(str(m.get("name", "")).split())
        if len(name) < 3:
            raise FinanceError("Name every milestone, for example Modules delivered at site.")
        if name.lower() in names:
            raise FinanceError(f"{name} is listed twice.")
        names.add(name.lower())
        pct = dec(m.get("percent"), "each share")
        if pct <= 0 or pct > 100:
            raise FinanceError(f"{name}: the share must be more than 0% and at most 100%.")
        total_pct += pct
    if total_pct != 100:
        raise FinanceError(f"The milestones add up to {plain(total_pct)}%. They must add up to 100% of the contract.")
    # Amounts: the invoiced ones are fixed; the rest are shares of the contract, and the last open one
    # takes the rounding so the plan adds up to the contract value exactly.
    amounts: list[Decimal] = []
    for m in plan:
        amounts.append(Decimal(billed[m["id"]]["amount"]) if m.get("id") in billed else to_money(contract * dec(m["percent"], "") / 100))
    open_idx = [i for i, m in enumerate(plan) if m.get("id") not in billed]
    if open_idx:
        amounts[open_idx[-1]] += contract - sum(amounts, Decimal(0))
        if amounts[open_idx[-1]] <= 0:
            raise FinanceError("The open milestones leave nothing to bill. Check the shares.")
    elif sum(amounts, Decimal(0)) != contract:
        raise FinanceError("The invoiced milestones do not add up to the contract value; add a milestone for the rest.")
    # Plan tasks tied to an open milestone keep the tie if a milestone of the same name is still in the plan.
    ties = s.execute(text("SELECT t.id, lower(m.name) AS name FROM project_tasks t JOIN project_milestones m ON m.id = t.milestone_id "
                          "WHERE m.project_code = :p"), {"p": project}).all()
    s.execute(text("DELETE FROM project_milestones WHERE project_code = :p AND id NOT IN "
                   "(SELECT milestone_id FROM finance_documents WHERE milestone_id IS NOT NULL)"), {"p": project})
    for i, (m, amt) in enumerate(zip(plan, amounts), start=1):
        if m.get("id") in billed:
            continue
        s.execute(text("INSERT INTO project_milestones (tenant_id, project_code, seq, name, percent, amount, created_by) VALUES "
                       "(current_setting('app.tenant_id')::uuid, :p, :seq, :n, :pct, :a, :by)"),
                  {"p": project, "seq": i, "n": " ".join(str(m["name"]).split()), "pct": dec(m["percent"], ""), "a": amt, "by": by})
    new_ids = {r.name: r.id for r in s.execute(text("SELECT id, lower(name) AS name FROM project_milestones WHERE project_code = :p"),
                                                {"p": project})}
    for tie in ties:
        if tie.name in new_ids:
            s.execute(text("UPDATE project_tasks SET milestone_id = :m WHERE id = :t AND milestone_id IS DISTINCT FROM :m"),
                      {"m": new_ids[tie.name], "t": tie.id})
    tenant_config.audit(s, by, by_name, "finance", f"Billing milestones for {project}",
                        "; ".join(f"{' '.join(str(m['name']).split())} {plain(dec(m['percent'], ''))}%" for m in plan))
    return milestones(s, project)


# ---- addresses for an invoice -----------------------------------------------------------------

def invoice_parties(s: Session, project: str) -> dict[str, Any]:
    r = s.execute(text(
        "SELECT p.name AS site, p.city, COALESCE(p.site_state, pa.state) AS site_state, pa.name, pa.gstin, pa.city AS pcity, "
        "pa.state AS pstate, pa.billing_address FROM projects p JOIN parties pa ON pa.id = p.party_id WHERE p.code = :c"),
        {"c": project}).first()
    if not r:
        raise FinanceError("Choose a project from the list.")
    bill = {"name": r.name, "gstin": r.gstin or "", "address": r.billing_address or f"{r.pcity}, {r.pstate}", "state": r.pstate,
            "state_code": india.CODE_OF.get(r.pstate, "")}
    ship = {"name": r.name, "address": f"{r.site}, {r.city}, {r.site_state}", "state": r.site_state,
            "state_code": india.CODE_OF.get(r.site_state, "")}
    kind = india.supply_type(company_state(s), r.site_state)
    return {"bill_to": bill, "ship_to": ship, "place_of_supply": r.site_state, "supply_type": kind}


# ---- amount in words, Indian style ------------------------------------------------------------

_ONES = ("", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen",
         "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen")
_TENS = ("", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety")


def _below_100(n: int) -> str:
    return _ONES[n] if n < 20 else (_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else ""))


def _below_1000(n: int) -> str:
    h, r = divmod(n, 100)
    parts = ([_ONES[h] + " Hundred"] if h else []) + ([_below_100(r)] if r else [])
    return " ".join(parts)


def number_in_words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts = []
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1000)
    if crore:
        parts.append(number_in_words(crore) + " Crore")
    if lakh:
        parts.append(_below_100(lakh) + " Lakh")
    if thousand:
        parts.append(_below_100(thousand) + " Thousand")
    if n:
        parts.append(_below_1000(n))
    return " ".join(parts)


def rupees_in_words(amount: Decimal) -> str:
    amount = to_money(amount)
    rupees = int(amount)
    paise = int((amount - rupees) * 100)
    words = f"Rupees {number_in_words(rupees)}"
    if paise:
        words += f" and {_below_100(paise)} Paise"
    return words + " Only"
