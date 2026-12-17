"""Project execution: working calendar, templates, plans drawn from them, approval by the Purchase head, progress."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from .conftest import POSTGRES, login

pytestmark = pytest.mark.skipif(not POSTGRES, reason="needs PostgreSQL")


def next_monday() -> date:
    # A Monday well ahead, with no fixed holiday in the following weeks (late January to April).
    d = date(date.today().year + 1, 2, 1)
    return d + timedelta(days=(7 - d.weekday()) % 7)


def test_templates_and_versions(client):
    admin = login(client, "demo@iniksa.com")
    tpls = {t["name"]: t for t in client.get("/api/execution/templates", headers=admin).json()}
    assert set(tpls) >= {"C&I rooftop", "Residential rooftop"} and tpls["C&I rooftop"]["billing_points"] == 4
    full = client.get(f"/api/execution/templates/{tpls['Residential rooftop']['id']}", headers=admin).json()
    tasks = full["tasks"] + [{"phase": "Commissioning", "name": "Customer training", "duration": 1, "links": [{"task": "handover"}]}]
    r = client.post("/api/execution/templates", headers=admin, json={"key": full["key"], "name": full["name"], "tasks": tasks})
    assert r.status_code == 201 and r.json()["version"] == full["version"] + 1
    loop = [{"key": "a", "phase": "One", "name": "First task", "duration": 2, "links": [{"task": "b"}]},
            {"key": "b", "phase": "One", "name": "Second task", "duration": 2, "links": [{"task": "a", "type": "SS"}]}]
    r = client.post("/api/execution/templates", headers=admin, json={"name": "Loop", "tasks": loop})
    assert r.status_code == 422 and "loop" in r.text and "First task" in r.text
    bad = [{"phase": "One", "name": "Only task", "duration": 2, "links": [{"task": "x", "type": "XX"}]}]
    assert client.post("/api/execution/templates", headers=admin, json={"name": "Bad", "tasks": bad}).status_code == 422
    assert client.post("/api/execution/templates", headers=login(client, "projects@iniksa.com"),
                       json={"name": "Mine", "tasks": loop[:1]}).status_code == 403


def test_working_calendar(client):
    admin = login(client, "demo@iniksa.com")
    cal = client.get("/api/execution/calendar", headers=admin).json()
    assert cal["weekly_offs"] == [6] and any(h["name"] == "Republic Day" for h in cal["holidays"])
    assert client.put("/api/execution/calendar", headers=admin, json={**cal, "weekly_offs": list(range(7))}).status_code == 422
    bad = {**cal, "holidays": cal["holidays"] + [{"date": "2027-03-01", "name": "Local fair", "state": "Atlantis"}]}
    assert client.put("/api/execution/calendar", headers=admin, json=bad).status_code == 422
    assert client.put("/api/execution/calendar", headers=login(client, "projects@iniksa.com"), json=cal).status_code == 403


def test_plan_from_template_draft_approval_and_progress(client):
    admin, meera, amit = login(client, "demo@iniksa.com"), login(client, "projects@iniksa.com"), login(client, "finance@iniksa.com")
    tpl = next(t for t in client.get("/api/execution/templates", headers=admin).json() if t["name"] == "C&I rooftop")
    start = next_monday()
    assert client.get("/api/execution/projects/PRJ-005/plan", headers=admin).json()["plan"] is None
    r = client.post("/api/execution/projects/PRJ-005/plan", headers=admin, json={"template_id": tpl["id"], "start_date": start.isoformat()})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["plan"]["status"] == "draft" and p["plan"]["approver"] == "Purchase head"
    by = {t["key"]: t for t in p["tasks"]}
    eng = by["eng"]
    assert eng["start"] == start.isoformat() and date.fromisoformat(eng["finish"]) == start + timedelta(days=7)   # 7 days, Sunday skipped
    assert all(date.fromisoformat(t["start"]).weekday() != 6 for t in p["tasks"])
    # PRJ-005 bills supply, installation and commissioning (no advance): tied by stage, so the kick-off bills nothing.
    assert by["kickoff"]["milestone_name"] is None
    assert [by[k]["milestone_name"] for k in ("modules_del", "installed", "handover")] == [
        "Supply of modules and inverters", "Installation complete", "Commissioning and handover"]
    # Draft: longer engineering pushes everything after it.
    r = client.put(f"/api/execution/projects/PRJ-005/tasks/{eng['id']}", headers=admin, json={"duration": 10})
    later = {t["key"]: t for t in r.json()["tasks"]}
    assert later["order"]["start"] > by["order"]["start"] and r.json()["finish"] > p["finish"]
    r = client.put(f"/api/execution/projects/PRJ-005/tasks/{eng['id']}", headers=admin, json={"links": [{"task": "handover"}]})
    assert r.status_code == 422 and "loop" in r.text
    r = client.put("/api/execution/projects/PRJ-005/plan", headers=admin, json={"start_date": (start + timedelta(days=7)).isoformat()})
    assert r.json()["start"] == (start + timedelta(days=7)).isoformat()
    # Waiting in the Purchase head's inbox; only that duty approves, and not whoever drew the plan up.
    assert any(x["project"] == "PRJ-005" for x in client.get("/api/approvals", headers=meera).json()["plans"])
    assert client.post("/api/execution/projects/PRJ-005/plan/approve", headers=amit, json={}).status_code == 403
    r = client.post("/api/execution/projects/PRJ-005/plan/approve", headers=meera, json={"note": "Agreed with site"})
    assert r.status_code == 200 and r.json()["plan"]["status"] == "approved" and r.json()["plan"]["approved_as"]
    # Finance re-saving the milestone plan keeps the ties for milestones whose names stay.
    ms = client.get("/api/finance/projects/PRJ-005/milestones", headers=amit).json()["items"]
    same = [{"id": m["id"], "name": m["name"], "percent": m["percent"]} for m in ms]
    assert client.put("/api/finance/projects/PRJ-005/milestones", headers=amit, json={"items": same}).status_code == 200
    tied = [t for t in client.get("/api/execution/projects/PRJ-005/plan", headers=admin).json()["tasks"] if t["milestone_id"]]
    assert len(tied) == sum(1 for t in p["tasks"] if t["milestone_id"])
    by = {t["key"]: t for t in client.get("/api/execution/projects/PRJ-005/plan", headers=admin).json()["tasks"]}
    # Approved: the structure is fixed, progress is recorded.
    assert client.put(f"/api/execution/projects/PRJ-005/tasks/{eng['id']}", headers=admin, json={"duration": 3}).status_code == 409
    kick = by["modules_del"]
    r = client.post(f"/api/execution/projects/PRJ-005/tasks/{kick['id']}/progress", headers=meera, json={"status": "done"})
    assert r.status_code == 200
    done = {t["key"]: t for t in r.json()["tasks"]}["modules_del"]
    assert done["status"] == "done" and done["pct"] == 100 and done["ready_to_invoice"]
    plan = client.get("/api/finance/projects/PRJ-005/milestones", headers=amit).json()
    ready = next(m for m in plan["items"] if m["id"] == kick["milestone_id"])
    assert ready["ready"] and ready["status_label"].startswith("Ready to invoice")
    r = client.post(f"/api/execution/projects/PRJ-005/tasks/{eng['id']}/progress", headers=meera, json={"status": "blocked", "pct": 20})
    assert r.status_code == 422 and "blocking" in r.text
    future = (date.today() + timedelta(days=3)).isoformat()
    r = client.post(f"/api/execution/projects/PRJ-005/tasks/{eng['id']}/progress", headers=meera,
                    json={"status": "in_progress", "pct": 20, "actual_start": future})
    assert r.status_code == 422
    r = client.post(f"/api/execution/projects/PRJ-005/tasks/{eng['id']}/progress", headers=meera, json={"status": "in_progress", "pct": 30})
    assert {t["key"]: t for t in r.json()["tasks"]}["eng"]["pct"] == 30
    assert client.post(f"/api/execution/projects/PRJ-005/tasks/{eng['id']}/progress", headers=login(client, "sales@iniksa.com"),
                       json={"status": "in_progress", "pct": 40}).status_code == 403


def test_seeded_running_plan(client):
    p = client.get("/api/execution/projects/PRJ-003/plan", headers=login(client, "demo@iniksa.com")).json()
    assert p["plan"]["status"] == "approved" and p["blocked_count"] == 1 and 0 < p["pct"] < 100
    assert p["next_milestone"]["milestone"] == "Commissioning"
    assert any(o["holiday"] for o in p["off_days"]) or p["off_days"]


def test_plan_change_needs_purchase_head_and_keeps_baseline(client):
    admin, meera = login(client, "demo@iniksa.com"), login(client, "projects@iniksa.com")
    tpl = next(t for t in client.get("/api/execution/templates", headers=admin).json() if t["name"] == "Residential rooftop")
    start = next_monday() + timedelta(days=21)
    assert client.post("/api/execution/projects/PRJ-006/plan", headers=admin, json={"template_id": tpl["id"], "start_date": start.isoformat()}).status_code == 201
    p = client.post("/api/execution/projects/PRJ-006/plan/approve", headers=meera, json={}).json()
    by = {t["key"]: t for t in p["tasks"]}
    assert all(t["baseline_finish"] == t["finish"] and t["slip_days"] == 0 for t in p["tasks"])
    # Direct edits are refused once approved; a change goes through a revision.
    assert client.put(f"/api/execution/projects/PRJ-006/tasks/{by['delivery']['id']}", headers=admin, json={"duration": 9}).status_code == 409
    body = {"tasks": {by["delivery"]["id"]: {"duration": 9}}, "reason_code": "material", "reason": "Modules short-shipped; balance next week"}
    pv = client.post("/api/execution/projects/PRJ-006/revisions/preview", headers=admin, json=body).json()
    assert pv["days"] > 0 and any(m["task"] == "Material delivered" for m in pv["moved"])
    assert client.post("/api/execution/projects/PRJ-006/revisions", headers=admin, json={**body, "reason": ""}).status_code == 422
    r = client.post("/api/execution/projects/PRJ-006/revisions", headers=admin, json=body)
    assert r.status_code == 201 and r.json()["pending_revision"]["number"] == 1 and r.json()["can_withdraw_revision"]
    assert r.json()["finish"] == p["finish"]                                    # nothing changes until approved
    assert client.post("/api/execution/projects/PRJ-006/revisions", headers=admin, json=body).status_code == 409
    assert any(x["project"] == "PRJ-006" and x["kind"] == "revision" for x in client.get("/api/approvals", headers=meera).json()["plans"])
    rid = r.json()["pending_revision"]["id"]
    assert client.post(f"/api/execution/projects/PRJ-006/revisions/{rid}/decision", headers=admin, json={"approve": True}).status_code == 403
    assert client.post(f"/api/execution/projects/PRJ-006/revisions/{rid}/decision", headers=meera, json={"approve": False}).status_code == 422
    seen = client.get("/api/execution/projects/PRJ-006/plan", headers=meera).json()
    assert seen["can_decide_revision"] and not seen["can_withdraw_revision"]
    a = client.post(f"/api/execution/projects/PRJ-006/revisions/{rid}/decision", headers=meera, json={"approve": True, "note": "OK"}).json()
    assert a["plan"]["revision"] == 1 and a["finish"] == pv["finish_after"] and a["slip_days"] == pv["days"]
    after = {t["key"]: t for t in a["tasks"]}
    assert after["delivery"]["duration"] == 9 and after["delivery"]["baseline_finish"] == by["delivery"]["finish"]
    assert after["handover"]["slip_days"] > 0 and a["revisions"][0]["status"] == "approved"
    # A returned change and a withdrawn one leave the plan as it is.
    r2 = client.post("/api/execution/projects/PRJ-006/revisions", headers=admin,
                     json={"tasks": {by["netmeter"]["id"]: {"duration": 15}}, "reason_code": "approvals", "reason": "DISCOM backlog"}).json()
    rid2 = r2["pending_revision"]["id"]
    back = client.post(f"/api/execution/projects/PRJ-006/revisions/{rid2}/decision", headers=meera,
                       json={"approve": False, "note": "Ask DISCOM for a date first"}).json()
    assert back["finish"] == a["finish"] and back["revisions"][0]["status"] == "rejected" and back["pending_revision"] is None
    r3 = client.post("/api/execution/projects/PRJ-006/revisions", headers=admin,
                     json={"start_date": (start + timedelta(days=7)).isoformat(), "reason_code": "customer", "reason": "Roof not ready"}).json()
    w = client.post(f"/api/execution/projects/PRJ-006/revisions/{r3['pending_revision']['id']}/withdraw", headers=admin).json()
    assert w["revisions"][0]["status"] == "withdrawn" and w["plan"]["start_date"] == a["plan"]["start_date"]


def test_delay_reason_required_when_late_or_blocked(client):
    meera = login(client, "projects@iniksa.com")
    p = client.get("/api/execution/projects/PRJ-003/plan", headers=meera).json()
    blocked = next(t for t in p["tasks"] if t["status"] == "blocked")
    assert blocked["delay_reason"] == "approvals" and blocked["delay_label"].startswith("DISCOM")
    assert p["revision"] == 1 and p["slip_days"] >= 1 and p["revisions"][0]["reason_label"] == "Material delivery"
    r = client.post(f"/api/execution/projects/PRJ-003/tasks/{blocked['id']}/progress", headers=meera,
                    json={"status": "blocked", "pct": 40, "note": "Still waiting for the inspector"})
    assert r.status_code == 422 and "reason for the delay" in r.text
    r = client.post(f"/api/execution/projects/PRJ-003/tasks/{blocked['id']}/progress", headers=meera,
                    json={"status": "blocked", "pct": 40, "note": "Still waiting for the inspector", "delay_reason": "weather"})
    assert r.status_code == 200
    assert client.post(f"/api/execution/projects/PRJ-003/tasks/{blocked['id']}/progress", headers=meera,
                       json={"status": "blocked", "pct": 40, "note": "x waiting", "delay_reason": "aliens"}).status_code == 422


def test_feedback_from_any_page(client):
    sales, admin = login(client, "sales@iniksa.com"), login(client, "demo@iniksa.com")
    r = client.post("/api/feedback", headers=sales, json={"kind": "idea", "message": "Show the site address on the opportunity card",
                                                         "page": "/app/crm", "screen": "1440x900"})
    assert r.status_code == 201
    assert client.post("/api/feedback", headers=sales, json={"kind": "idea", "message": "  "}).status_code == 422
    assert client.post("/api/feedback", headers=sales, json={"kind": "rant", "message": "Something else"}).status_code == 422
    items = client.get("/api/settings/feedback", headers=admin).json()
    mine = next(f for f in items if f["id"] == r.json()["id"])
    assert mine["by"] == "Ananya Kulkarni" and mine["page"] == "/app/crm" and mine["status"] == "new"
    assert client.put(f"/api/settings/feedback/{mine['id']}", headers=admin, json={"status": "seen"}).json()["status"] == "seen"
    assert client.get("/api/settings/feedback", headers=sales).status_code == 403
