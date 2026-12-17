"""Project scheduling on working days.

Durations and lags are in working days. A working day is one that is not a weekly off (Sunday by default,
optionally the 2nd and 4th Saturdays) and not a company holiday; a holiday may apply to one state only, so a
site in Gujarat follows Gujarat's holidays.

Links between tasks, as in any planning tool:
* FS (finish to start): the task starts after the other finishes, plus lag.
* SS (start to start): the task starts when the other starts, plus lag.
* FF (finish to finish): the task finishes when the other finishes, plus lag.
* SF (start to finish): the task finishes when the other starts, plus lag.
A negative lag is an overlap. Each task starts as early as all its links allow, never before the project start.
A task of 0 days is a milestone: it happens on its start day.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

LINK_TYPES = {"FS": "Finish to start", "SS": "Start to start", "FF": "Finish to finish", "SF": "Start to finish"}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


class ScheduleError(ValueError):
    pass


@dataclass(frozen=True)
class Holiday:
    on: dt.date
    name: str
    state: str | None = None       # None: everywhere


@dataclass(frozen=True)
class Calendar:
    weekly_offs: frozenset[int] = frozenset({6})        # 0 = Monday … 6 = Sunday
    second_fourth_saturday: bool = False
    holidays: tuple[Holiday, ...] = ()

    def holiday(self, d: dt.date, state: str | None) -> Holiday | None:
        for h in self.holidays:
            if h.on == d and (h.state is None or h.state == state):
                return h
        return None

    def off_reason(self, d: dt.date, state: str | None = None) -> str | None:
        """Why a day is not worked, or None for a working day."""
        if d.weekday() in self.weekly_offs:
            return f"Weekly off ({WEEKDAYS[d.weekday()]})"
        if self.second_fourth_saturday and d.weekday() == 5 and (d.day - 1) // 7 in (1, 3):
            return "2nd or 4th Saturday"
        h = self.holiday(d, state)
        return h.name if h else None

    def is_working(self, d: dt.date, state: str | None = None) -> bool:
        return self.off_reason(d, state) is None

    def working_days(self, start: dt.date, count: int, state: str | None = None) -> list[dt.date]:
        """The first `count` working days on or after `start`."""
        if len(self.weekly_offs) >= 7:
            raise ScheduleError("Every day of the week is marked off; keep at least one working day.")
        out: list[dt.date] = []
        d = start
        while len(out) < count:
            if self.is_working(d, state):
                out.append(d)
            d += dt.timedelta(days=1)
            if (d - start).days > 3660:
                raise ScheduleError("The plan runs more than ten years; check durations and lags.")
        return out


@dataclass
class Link:
    task: str           # the other task's key
    type: str = "FS"
    lag: int = 0


@dataclass
class Task:
    key: str
    duration: int
    links: list[Link] = field(default_factory=list)
    start_n: int = 0    # working-day number from the project start (0 = first working day)
    finish_n: int = 0


def _order(tasks: dict[str, Task]) -> list[str]:
    """Tasks in an order where every task comes after the tasks it is linked to; a loop is an error."""
    seen: dict[str, int] = {}
    out: list[str] = []

    def visit(k: str, path: list[str]) -> None:
        if seen.get(k) == 2:
            return
        if seen.get(k) == 1:
            loop = path[path.index(k):] + [k]
            raise ScheduleError("These tasks wait on each other in a loop: " + " → ".join(loop) + ". Remove one of the links.")
        seen[k] = 1
        for ln in tasks[k].links:
            if ln.task not in tasks:
                raise ScheduleError(f"Task {k} is linked to {ln.task}, which is not in the plan.")
            visit(ln.task, path + [k])
        seen[k] = 2
        out.append(k)

    for k in tasks:
        visit(k, [])
    return out


def schedule(tasks: list[Task]) -> list[Task]:
    """Set each task's start and finish (in working-day numbers) as early as its links allow."""
    by_key: dict[str, Task] = {}
    for t in tasks:
        if t.key in by_key:
            raise ScheduleError(f"Two tasks share the key {t.key}.")
        if t.duration < 0:
            raise ScheduleError(f"Task {t.key}: the duration cannot be negative.")
        for ln in t.links:
            if ln.type not in LINK_TYPES:
                raise ScheduleError(f"Task {t.key}: unknown link type {ln.type}.")
            if ln.task == t.key:
                raise ScheduleError(f"Task {t.key} cannot be linked to itself.")
        by_key[t.key] = t
    for k in _order(by_key):
        t = by_key[k]
        span = max(t.duration, 1)
        earliest = 0
        for ln in t.links:
            p = by_key[ln.task]
            if ln.type == "FS":
                # a milestone (0 days) "finishes" on its start day, so the next task may start that same day
                s = (p.finish_n + 1 if p.duration > 0 else p.start_n) + ln.lag
            elif ln.type == "SS":
                s = p.start_n + ln.lag
            elif ln.type == "FF":
                s = p.finish_n + ln.lag - span + 1
            else:   # SF
                s = p.start_n + ln.lag - span + 1
            earliest = max(earliest, s)
        t.start_n = earliest
        t.finish_n = earliest + span - 1
    return tasks


def dates(tasks: list[Task], cal: Calendar, start: dt.date, state: str | None) -> dict[str, tuple[dt.date, dt.date]]:
    """Calendar dates for scheduled tasks: (start, finish) of each, on working days only."""
    last = max((t.finish_n for t in tasks), default=0)
    days = cal.working_days(start, last + 1, state)
    return {t.key: (days[t.start_n], days[t.start_n] if t.duration == 0 else days[t.finish_n]) for t in tasks}


def links_from(raw: list[dict[str, Any]]) -> list[Link]:
    out = []
    for x in raw or []:
        typ = str(x.get("type", "FS")).upper()
        if typ not in LINK_TYPES:
            raise ScheduleError(f"Unknown link type {typ}; use FS, SS, FF or SF.")
        lag = x.get("lag", 0)
        try:
            lag = int(lag)
        except (TypeError, ValueError):
            raise ScheduleError("A lag is a whole number of working days.") from None
        if not -60 <= lag <= 120:
            raise ScheduleError("A lag must be between -60 and 120 working days.")
        out.append(Link(task=str(x["task"]), type=typ, lag=lag))
    return out
