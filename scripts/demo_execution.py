"""Demo data for project execution: the working calendar, two work breakdown templates, and an approved plan with
progress on a running project. Fictional company; durations are typical, not a standard."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from enersynvra.execution import plans

ADMIN, PROJECTS = "demo@iniksa.com", "projects@iniksa.com"


def L(task: str, typ: str = "FS", lag: int = 0) -> dict[str, Any]:
    return {"task": task, "type": typ, "lag": lag}


CI_ROOFTOP = [
    {"key": "kickoff", "phase": "Start and engineering", "name": "Project kick-off and advance", "duration": 0, "owner_role": "Projects", "billing": True},
    {"key": "eng", "phase": "Start and engineering", "name": "Detailed engineering and drawings", "duration": 7, "owner_role": "Design", "links": [L("kickoff")]},
    {"key": "stability", "phase": "Start and engineering", "name": "Structural stability check", "duration": 4, "owner_role": "Design", "links": [L("eng", "SS", 2)]},
    {"key": "netmeter_app", "phase": "Start and engineering", "name": "Net-metering application to DISCOM", "duration": 3, "owner_role": "Liaison", "links": [L("eng")]},
    {"key": "order", "phase": "Procurement", "name": "Order modules, inverters and structure", "duration": 2, "owner_role": "Purchase", "links": [L("eng")]},
    {"key": "structure_del", "phase": "Procurement", "name": "Structure delivered at site", "duration": 7, "owner_role": "Purchase", "links": [L("order")]},
    {"key": "modules_del", "phase": "Procurement", "name": "Modules and inverters delivered at site", "duration": 15, "owner_role": "Purchase", "billing": True, "links": [L("order")]},
    {"key": "erection", "phase": "Installation", "name": "Structure erection", "duration": 8, "owner_role": "Site engineer", "links": [L("structure_del"), L("stability")]},
    {"key": "mounting", "phase": "Installation", "name": "Module mounting", "duration": 10, "owner_role": "Site engineer", "links": [L("erection", "SS", 4), L("modules_del", "FF", 2)]},
    {"key": "dc", "phase": "Installation", "name": "DC cabling and string connections", "duration": 8, "owner_role": "Site engineer", "links": [L("mounting", "SS", 3)]},
    {"key": "inverter", "phase": "Installation", "name": "Inverter and ACDB installation", "duration": 4, "owner_role": "Site engineer", "links": [L("modules_del")]},
    {"key": "ac", "phase": "Installation", "name": "AC cabling and earthing", "duration": 6, "owner_role": "Site engineer", "links": [L("dc", "FF", 2)]},
    {"key": "installed", "phase": "Installation", "name": "Installation complete", "duration": 0, "owner_role": "Projects", "billing": True, "links": [L("dc"), L("inverter"), L("ac")]},
    {"key": "tests", "phase": "Testing and commissioning", "name": "Pre-commissioning tests", "duration": 3, "owner_role": "Site engineer", "links": [L("installed")]},
    {"key": "inspector", "phase": "Testing and commissioning", "name": "Electrical inspector approval", "duration": 5, "owner_role": "Liaison", "links": [L("tests")]},
    {"key": "netmeter", "phase": "Testing and commissioning", "name": "Net meter installed by DISCOM", "duration": 7, "owner_role": "Liaison", "links": [L("inspector"), L("netmeter_app")]},
    {"key": "handover", "phase": "Testing and commissioning", "name": "Commissioning and handover", "duration": 1, "owner_role": "Projects", "billing": True, "links": [L("netmeter")]},
]

RESIDENTIAL = [
    {"key": "confirm", "phase": "Start", "name": "Order confirmed and advance", "duration": 0, "owner_role": "Projects", "billing": True},
    {"key": "design", "phase": "Start", "name": "Site check and final design", "duration": 2, "owner_role": "Design", "links": [L("confirm")]},
    {"key": "portal", "phase": "Start", "name": "PM Surya Ghar and DISCOM application", "duration": 3, "owner_role": "Liaison", "links": [L("design")]},
    {"key": "delivery", "phase": "Supply", "name": "Material delivered", "duration": 5, "owner_role": "Purchase", "billing": True, "links": [L("design")]},
    {"key": "modules", "phase": "Installation", "name": "Structure and modules", "duration": 3, "owner_role": "Site engineer", "links": [L("delivery")]},
    {"key": "wiring", "phase": "Installation", "name": "Inverter, wiring and earthing", "duration": 2, "owner_role": "Site engineer", "links": [L("modules", "SS", 1)]},
    {"key": "installed", "phase": "Installation", "name": "Installation complete", "duration": 0, "owner_role": "Projects", "billing": True, "links": [L("modules"), L("wiring")]},
    {"key": "netmeter", "phase": "Commissioning", "name": "Net meter installed by DISCOM", "duration": 10, "owner_role": "Liaison", "links": [L("installed"), L("portal")]},
    {"key": "handover", "phase": "Commissioning", "name": "Commissioning and handover", "duration": 1, "owner_role": "Projects", "billing": True, "links": [L("netmeter")]},
    {"key": "subsidy", "phase": "Commissioning", "name": "Subsidy claim submitted", "duration": 2, "owner_role": "Liaison", "links": [L("handover")]},
]


def _holidays(years: list[int]) -> list[dict[str, Any]]:
    # Fixed-date holidays only; festival dates change every year and are added by the company.
    out = []
    for y in years:
        out += [{"date": f"{y}-01-26", "name": "Republic Day", "state": None},
                {"date": f"{y}-05-01", "name": "Maharashtra Day", "state": "Maharashtra"},
                {"date": f"{y}-05-01", "name": "Gujarat Day", "state": "Gujarat"},
                {"date": f"{y}-08-15", "name": "Independence Day", "state": None},
                {"date": f"{y}-10-02", "name": "Gandhi Jayanti", "state": None},
                {"date": f"{y}-12-25", "name": "Christmas", "state": None}]
    return out


def seed_execution(s: Session, today: dt.date | None = None) -> None:
    T = today or dt.date.today()
    # Business intelligence: Finance and the owner (Viewer) may export; Admin always may.
    from enersynvra.platform import tenant_config
    tenant_config.put(s, "bi.export_roles", ["finance", "viewer"], ADMIN)
    plans.save_calendar(s, {"weekly_offs": [6], "second_fourth_saturday": False, "holidays": _holidays([T.year, T.year + 1])},
                        ADMIN, "Sneha Joshi")
    ci = plans.save_template(s, {"name": "C&I rooftop", "description": "Factory or commercial rooftop with net metering",
                                 "tasks": CI_ROOFTOP}, ADMIN, "Sneha Joshi")
    plans.save_template(s, {"name": "Residential rooftop", "description": "Home rooftop under PM Surya Ghar",
                            "tasks": RESIDENTIAL}, ADMIN, "Sneha Joshi")

    # Kaveri (PRJ-003): an approved plan well under way, so the Gantt and calendar have something to show.
    code = "PRJ-003"
    plans.create_plan(s, code, ci["id"], T - dt.timedelta(days=46), ADMIN)
    p = s.execute(text("SELECT id FROM project_plans WHERE project_code = :c"), {"c": code}).scalar_one()
    plans.approve(s, code, PROJECTS, "Dates agreed with the site team and Kaveri's plant head")
    # One approved change already: inverters reached site six working days late, so the plan moved (baseline kept).
    mod = s.execute(text("SELECT id FROM project_tasks WHERE plan_id = :p AND key = 'modules_del'"), {"p": p}).scalar_one()
    plans.propose_revision(s, code, {"tasks": {str(mod): {"duration": 21}}, "reason_code": "material",
                                     "reason": "Inverters held at the distributor's warehouse; delivery moved by six working days"}, ADMIN)
    rev = s.execute(text("SELECT id FROM plan_revisions WHERE plan_id = :p AND status = 'pending'"), {"p": p}).scalar_one()
    plans.decide_revision(s, code, rev, PROJECTS, True, "Agreed; the installation crew is rebooked")
    for t in s.execute(text("SELECT id, key, start_date, finish_date, duration FROM project_tasks WHERE plan_id = :p ORDER BY seq"),
                       {"p": p}).all():
        if t.key == "inspector" and t.start_date <= T:
            plans.update_progress(s, code, t.id, "blocked", 40, t.start_date, None,
                                  "Inspector's visit moved by the department; new slot requested", PROJECTS, "approvals")
        elif t.finish_date < T:
            plans.update_progress(s, code, t.id, "done", 100, t.start_date, t.finish_date, "", PROJECTS)
        elif t.start_date <= T:
            span = max((t.finish_date - t.start_date).days + 1, 1)
            done = min(95, max(5, round((T - t.start_date).days * 100 / span)))
            plans.update_progress(s, code, t.id, "in_progress", done, t.start_date, None, "", PROJECTS,
                                  "material" if t.finish_date < T else None)
