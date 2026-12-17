import { useMemo, useState } from "react";
import { toIso, type Plan, type PlanTask } from "../../lib/execution";
import { todayIso } from "../../lib/format";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** A month at a time: the tasks running each working day, milestones marked, holidays and weekly offs named. */
export function PlanCalendar({ plan, onOpen }: { plan: Plan; onOpen: (t: PlanTask) => void }) {
  const today = todayIso();
  const initial = today >= plan.start && today <= plan.finish ? today : plan.start;
  const [month, setMonth] = useState(() => ({ y: Number(initial.slice(0, 4)), m: Number(initial.slice(5, 7)) - 1 }));
  const [picked, setPicked] = useState<string | null>(null);
  const off = useMemo(() => new Map(plan.off_days.map((o) => [o.date, o])), [plan.off_days]);

  const first = new Date(Date.UTC(month.y, month.m, 1));
  const lead = (first.getUTCDay() + 6) % 7;
  const inMonth = new Date(Date.UTC(month.y, month.m + 1, 0)).getUTCDate();
  const cells: (string | null)[] = [...Array(lead).fill(null)];
  for (let d = 1; d <= inMonth; d++) cells.push(toIso(new Date(Date.UTC(month.y, month.m, d))));
  while (cells.length % 7) cells.push(null);

  const running = (iso: string) => plan.tasks.filter((t) => t.start <= iso && iso <= t.finish && !(off.has(iso) && t.duration > 0));
  const shift = (n: number) => { setPicked(null); setMonth(({ y, m }) => ({ y: y + Math.floor((m + n) / 12), m: (((m + n) % 12) + 12) % 12 })); };
  const pickedTasks = picked ? running(picked) : [];

  return (
    <div className="plan-cal">
      <div className="plan-cal-head">
        <button className="btn btn-ghost btn-small" onClick={() => shift(-1)} aria-label="Previous month">‹</button>
        <h3>{MONTHS[month.m]} {month.y}</h3>
        <button className="btn btn-ghost btn-small" onClick={() => shift(1)} aria-label="Next month">›</button>
      </div>
      <div className="plan-cal-grid" role="grid" aria-label={`${MONTHS[month.m]} ${month.y}`}>
        {DOW.map((d) => <div key={d} className="dow" role="columnheader">{d}</div>)}
        {cells.map((iso, i) => {
          if (!iso) return <div key={`e${i}`} className="cell empty" />;
          const o = off.get(iso);
          const ts = running(iso);
          const ms = ts.filter((t) => t.duration === 0 || (t.milestone_id && t.finish === iso));
          const work = ts.filter((t) => !ms.includes(t));
          const cls = ["cell", o ? (o.holiday ? "holiday" : "off") : "", iso === today ? "today" : "", picked === iso ? "picked" : ""].join(" ");
          return (
            <button key={iso} className={cls} onClick={() => setPicked(iso === picked ? null : iso)}
                    aria-label={`${Number(iso.slice(8))} ${MONTHS[month.m]}: ${o ? o.reason + ". " : ""}${ts.length} task${ts.length === 1 ? "" : "s"}`}>
              <span className="num">{Number(iso.slice(8))}</span>
              {o && <span className="why">{o.holiday ? o.reason : "Off"}</span>}
              {ms.map((t) => <span key={t.id} className={`chip ms${t.status === "done" ? " done" : ""}`}>◆ {t.milestone_name ?? t.name}</span>)}
              {work.slice(0, 3).map((t) => (
                <span key={t.id} className={`chip ${t.status === "blocked" ? "blocked" : t.status === "done" ? "done" : t.late ? "late" : ""}`}>{t.name}</span>
              ))}
              {work.length > 3 && <span className="more">+{work.length - 3} more</span>}
              {ts.length > 0 && <span className="dots" aria-hidden="true">{ts.slice(0, 4).map((t) => <i key={t.id} className={t.status} />)}</span>}
            </button>
          );
        })}
      </div>
      {picked && (
        <div className="plan-cal-day" aria-live="polite">
          <h4>{Number(picked.slice(8))} {MONTHS[Number(picked.slice(5, 7)) - 1]}{off.get(picked) ? `: ${off.get(picked)!.reason}` : ""}</h4>
          {pickedTasks.length === 0 ? <p className="muted">Nothing is planned for this day.</p> : (
            <ul>
              {pickedTasks.map((t) => (
                <li key={t.id}><button className="link-btn" onClick={() => onOpen(t)}>{t.name}</button>
                  <span className="muted"> · {t.owner_role} · {t.status_label}{t.pct ? `, ${t.pct}%` : ""}</span></li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
