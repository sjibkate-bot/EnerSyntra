"""Project execution: working calendar, work breakdown templates, project plans and progress."""

from __future__ import annotations

import datetime as dt
from typing import Any, Callable, TypeVar

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..execution import plans
from ..execution.schedule import ScheduleError
from ..platform.auth import Principal
from .deps import require_access, require_admin, signed_in, tenant_db

router = APIRouter(prefix="/api/execution", tags=["execution"])
VIEW = require_access("projects", "view")
EDIT = require_access("projects", "edit")
T = TypeVar("T")


def _run(fn: Callable[[], T]) -> T:
    try:
        return fn()
    except plans.PlanError as e:
        raise HTTPException(e.status, e.message) from None
    except ScheduleError as e:
        raise HTTPException(422, str(e)) from None


# ---- working calendar (Settings, Admin) ---------------------------------------------------------

@router.get("/calendar")
def get_calendar(_: Principal = Depends(signed_in), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return plans.calendar_raw(s)


@router.put("/calendar")
def put_calendar(body: dict[str, Any], admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _run(lambda: plans.save_calendar(s, body, admin.email, admin.full_name))


# ---- templates (Settings, Admin; anyone in Projects can read them) -------------------------------

@router.get("/templates")
def list_templates(_: Principal = Depends(signed_in), s: Session = Depends(tenant_db)) -> list[dict[str, Any]]:
    return plans.templates(s)


@router.get("/templates/{tid}")
def get_template(tid: str, _: Principal = Depends(signed_in), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _run(lambda: plans.template(s, tid))


@router.post("/templates", status_code=201)
def save_template(body: dict[str, Any], admin: Principal = Depends(require_admin), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    """Save a template. With a key, this is a new version of that template; plans keep the version they were made from."""
    return _run(lambda: plans.save_template(s, body, admin.email, admin.full_name))


# ---- plans --------------------------------------------------------------------------------------

@router.get("/projects/{code}/plan")
def get_plan(code: str, user: Principal = Depends(VIEW), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    out = _run(lambda: plans.plan(s, code))
    if out.get("plan"):
        out["can_approve"] = plans.can_approve(s, out["plan"], user.email)
    return out


class PlanIn(BaseModel):
    template_id: str
    start_date: dt.date


@router.post("/projects/{code}/plan", status_code=201)
def create_plan(code: str, body: PlanIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _run(lambda: plans.create_plan(s, code, body.template_id, body.start_date, user.email))


class DraftIn(BaseModel):
    template_id: str | None = None
    start_date: dt.date | None = None


@router.put("/projects/{code}/plan")
def update_plan(code: str, body: DraftIn, _: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _run(lambda: plans.update_draft(s, code, body.start_date, body.template_id))


class TaskDraftIn(BaseModel):
    duration: int | None = Field(default=None, ge=0, le=365)
    links: list[dict[str, Any]] | None = None
    milestone_id: str | None = None
    set_milestone: bool = False


@router.put("/projects/{code}/tasks/{task_id}")
def update_task(code: str, task_id: str, body: TaskDraftIn, _: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _run(lambda: plans.update_task_draft(s, code, task_id, body.duration, body.links, body.milestone_id, body.set_milestone))


class ApproveIn(BaseModel):
    note: str = Field(default="", max_length=300)


@router.post("/projects/{code}/plan/approve")
def approve_plan(code: str, body: ApproveIn, user: Principal = Depends(signed_in), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    """The Purchase head (or the CEO when nobody holds that duty) approves; access is by the duty, not the module."""
    return _run(lambda: plans.approve(s, code, user.email, body.note))


class ProgressIn(BaseModel):
    status: str
    pct: int = Field(default=0, ge=0, le=100)
    actual_start: dt.date | None = None
    actual_finish: dt.date | None = None
    note: str = Field(default="", max_length=300)


@router.post("/projects/{code}/tasks/{task_id}/progress")
def progress(code: str, task_id: str, body: ProgressIn, user: Principal = Depends(EDIT), s: Session = Depends(tenant_db)) -> dict[str, Any]:
    return _run(lambda: plans.update_progress(s, code, task_id, body.status, body.pct, body.actual_start, body.actual_finish,
                                             body.note, user.email))
