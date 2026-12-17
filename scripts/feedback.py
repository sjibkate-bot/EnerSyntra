"""Feedback sent from the app, across every company: for the Iniksa team during testing.

    python scripts/feedback.py               # newest first, all companies
    python scripts/feedback.py --new         # only what nobody has looked at yet
    python scripts/feedback.py --csv out.csv # the same rows as a spreadsheet
"""

from __future__ import annotations

import argparse
import csv
import sys

from sqlalchemy import text

from enersynvra.platform import db


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--new", action="store_true", help="only feedback still marked new")
    ap.add_argument("--csv", help="write to this CSV file instead of the screen")
    a = ap.parse_args()
    with db.session() as s:
        tenants = s.execute(text("SELECT id, name FROM tenants ORDER BY name")).all()
    rows = []
    for tid, name in tenants:
        # Each company's rows are read under its own tenant setting, as the app does.
        with db.tenant_session(tid) as s:
            for r in s.execute(text("SELECT created_at, user_name, user_email, kind, status, page, screen, message FROM feedback "
                                    + ("WHERE status = 'new' " if a.new else "") + "ORDER BY created_at DESC")):
                rows.append([name, r[0].strftime("%Y-%m-%d %H:%M"), r[1], r[2], r[3], r[4], r[5], r[6], r[7]])
    rows.sort(key=lambda x: x[1], reverse=True)
    head = ["Company", "When", "Who", "Email", "Kind", "Status", "Page", "Screen", "Message"]
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([head, *rows])
        print(f"{len(rows)} rows written to {a.csv}")
        return
    if not rows:
        print("No feedback yet.")
    for r in rows:
        print(f"{r[1]}  {r[0]}  {r[2]} <{r[3]}>  {r[4].upper()} [{r[5]}]  {r[6]}  {r[7]}\n    {r[8]}\n")


if __name__ == "__main__":
    sys.exit(main())
