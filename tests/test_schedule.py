"""Scheduling on working days, with the four link types and lag."""

from __future__ import annotations

import datetime as dt

import pytest

from enersynvra.execution.schedule import Calendar, Holiday, Link, ScheduleError, Task, dates, schedule

MON = dt.date(2027, 1, 4)   # a Monday


def run(tasks, cal=Calendar(), state=None):
    schedule(tasks)
    return dates(tasks, cal, MON, state)


def test_finish_to_start_skips_sundays():
    d = run([Task("a", 5), Task("b", 3, [Link("a")])])
    assert d["a"] == (MON, dt.date(2027, 1, 8))                  # Mon–Fri
    assert d["b"] == (dt.date(2027, 1, 9), dt.date(2027, 1, 12))  # Sat, then Mon–Tue (Sunday off)


def test_link_types_and_lag():
    d = run([Task("a", 10), Task("ss", 4, [Link("a", "SS", 2)]), Task("ff", 3, [Link("a", "FF", 0)]),
             Task("sf", 2, [Link("a", "SF", 5)]), Task("fs_lead", 2, [Link("a", "FS", -2)])])
    days = Calendar().working_days(MON, 20)
    assert d["ss"][0] == days[2]                        # starts 2 working days after a starts
    assert d["ff"][1] == d["a"][1]                      # finishes with a
    assert d["sf"][1] == days[5]                        # finishes 5 days after a starts
    assert d["fs_lead"][0] == days[8]                   # overlaps a's last 2 days


def test_latest_constraint_wins_and_milestones_take_no_time():
    d = run([Task("a", 3), Task("b", 6), Task("m", 0, [Link("a"), Link("b")]), Task("c", 1, [Link("m")])])
    days = Calendar().working_days(MON, 10)
    assert d["m"] == (days[6], days[6]) and d["c"][0] == days[6]


def test_holidays_by_state_and_second_fourth_saturdays():
    cal = Calendar(second_fourth_saturday=True,
                   holidays=(Holiday(dt.date(2027, 1, 26), "Republic Day"), Holiday(dt.date(2027, 1, 5), "Local holiday", "Gujarat")))
    assert cal.off_reason(dt.date(2027, 1, 9)) == "2nd or 4th Saturday" and cal.is_working(dt.date(2027, 1, 2))
    assert cal.off_reason(dt.date(2027, 1, 26)) == "Republic Day"
    assert not cal.is_working(dt.date(2027, 1, 5), "Gujarat") and cal.is_working(dt.date(2027, 1, 5), "Maharashtra")
    gj = run([Task("a", 2)], cal, "Gujarat")["a"]
    mh = run([Task("a", 2)], cal, "Maharashtra")["a"]
    assert gj[1] == dt.date(2027, 1, 6) and mh[1] == dt.date(2027, 1, 5)


def test_loops_and_bad_links_are_refused():
    with pytest.raises(ScheduleError, match="loop"):
        schedule([Task("a", 1, [Link("b")]), Task("b", 1, [Link("a")])])
    with pytest.raises(ScheduleError, match="not in the plan"):
        schedule([Task("a", 1, [Link("x")])])
    with pytest.raises(ScheduleError, match="itself"):
        schedule([Task("a", 1, [Link("a")])])
    with pytest.raises(ScheduleError, match="working day"):
        Calendar(weekly_offs=frozenset(range(7))).working_days(MON, 1)
