import { useEffect, useMemo, useRef, useState } from "react";
import { addDays, daysBetween, parseIso, type Plan, type PlanTask } from "../../lib/execution";
import { todayIso } from "../../lib/format";

const ROW = 34;
const HEAD = 46;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

type Row = { kind: "phase"; phase: string; start: string; finish: string; pct: number } | { kind: "task"; task: PlanTask };

/** Bars on a day grid: progress fill, dependency arrows, milestone diamonds, off days greyed, today marked. */
export function Gantt({ plan, onOpen }: { plan: Plan; onOpen: (t: PlanTask) => void }) {
  const [zoom, setZoom] = useState<"days" | "weeks">("days");
  const W = zoom === "days" ? 24 : 9;
  const today = todayIso();

  const rows = useMemo(() => {
    const out: Row[] = [];
    const phases = [...new Set(plan.tasks.map((t) => t.phase))];
    for (const ph of phases) {
      const ts = plan.tasks.filter((t) => t.phase === ph);
      const weight = ts.reduce((a, t) => a + Math.max(t.duration, 1), 0) || 1;
      out.push({
        kind: "phase", phase: ph,
        start: ts.reduce((a, t) => (t.start < a ? t.start : a), ts[0].start),
        finish: ts.reduce((a, t) => (t.finish > a ? t.finish : a), ts[0].finish),
        pct: Math.round(ts.reduce((a, t) => a + Math.max(t.duration, 1) * t.pct, 0) / weight),
      });
      for (const t of ts) out.push({ kind: "task", task: t });
    }
    return out;
  }, [plan.tasks]);

  let from = addDays(plan.start, -3);
  let to = addDays(plan.finish, 5);
  if (today < from && daysBetween(today, from) < 30) from = addDays(today, -2);
  if (today > to && daysBetween(to, today) < 30) to = addDays(today, 3);
  const days = daysBetween(from, to) + 1;
  const width = days * W;
  const height = HEAD + rows.length * ROW;
  const x = (iso: string) => daysBetween(from, iso) * W;
  const rowOf = new Map<string, number>();
  rows.forEach((r, i) => { if (r.kind === "task") rowOf.set(r.task.key, i); });
  const byKey = new Map(plan.tasks.map((t) => [t.key, t]));

  const months: { label: string; x: number }[] = [];
  for (let i = 0; i < days; i++) {
    const d = parseIso(addDays(from, i));
    if (i === 0 || d.getUTCDate() === 1) months.push({ label: `${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`, x: i * W });
  }
  // A month that starts only a few days into the chart takes the label; the stub before it stays unlabelled.
  if (months.length > 1 && months[1].x - months[0].x < 80) months[0].label = "";

  // Open around today (or the start), not at the far left.
  const scroller = useRef<HTMLDivElement>(null);
  const [left, setLeft] = useState(0);
  const focusX = x(today >= from && today <= to ? today : plan.start);
  useEffect(() => {
    const el = scroller.current;
    if (el) { el.scrollLeft = Math.max(0, focusX - el.clientWidth * 0.35); setLeft(el.scrollLeft); }
  }, [focusX, zoom]);
  // The month in view keeps its name at the left edge while the chart scrolls.
  const visible = [...months].reverse().find((m) => m.x <= left);
  const pinned = visible && visible.x < left ? { label: visible.label || months.find((m) => m.label)?.label || "", x: left } : null;
  const nextX = months.find((m) => m.x > left)?.x ?? Infinity;

  const arrows = plan.tasks.flatMap((t) => t.links.map((l) => {
    const p = byKey.get(l.task);
    if (!p) return null;
    const pr = rowOf.get(p.key)!; const sr = rowOf.get(t.key)!;
    const fromEnd = l.type === "FS" || l.type === "FF";
    const toStart = l.type === "FS" || l.type === "SS";
    const x1 = fromEnd ? x(p.finish) + (p.duration === 0 ? W / 2 : W) : x(p.start) + (p.duration === 0 ? W / 2 : 0);
    const y1 = HEAD + pr * ROW + ROW / 2;
    const x2 = toStart ? x(t.start) + (t.duration === 0 ? W / 2 - 6 : 0) : x(t.finish) + (t.duration === 0 ? W / 2 + 6 : W);
    const y2 = HEAD + sr * ROW + ROW / 2;
    const out = toStart ? -6 : 6;
    const mid = x1 + (fromEnd ? 6 : -6);
    const d = `M${x1},${y1} H${mid} V${y2 - (y2 > y1 ? 8 : -8)} H${x2 + out} V${y2} H${x2}`;
    return <path key={`${p.key}-${t.key}`} d={d} className="g-arrow" markerEnd="url(#g-head)" />;
  }));

  return (
    <div className="gantt">
      <div className="gantt-tools">
        <div className="segmented" role="radiogroup" aria-label="Zoom">
          {(["days", "weeks"] as const).map((z) => (
            <label key={z} className={zoom === z ? "on" : ""}>
              <input type="radio" name="g-zoom" checked={zoom === z} onChange={() => setZoom(z)} />{z === "days" ? "Days" : "Weeks"}
            </label>
          ))}
        </div>
        <ul className="gantt-key" aria-label="Key">
          <li><i className="k-bar" />Planned</li><li><i className="k-done" />Done</li><li><i className="k-blocked" />Blocked</li>
          <li><i className="k-late" />Late</li><li><i className="k-baseline" />Baseline</li><li><i className="k-ms" />Billing milestone</li><li><i className="k-off" />Holiday or weekly off</li><li><i className="k-today" />Today</li>
        </ul>
      </div>
      <div className="gantt-frame">
        <div className="gantt-names" style={{ height }}>
          <div className="gantt-names-head" style={{ height: HEAD }}>Task</div>
          {rows.map((r) => r.kind === "phase" ? (
            <div key={`p-${r.phase}`} className="gantt-name phase" style={{ height: ROW }}>{r.phase}<span>{r.pct}%</span></div>
          ) : (
            <button key={r.task.id} className="gantt-name" style={{ height: ROW }} onClick={() => onOpen(r.task)}
                    title={`${r.task.name}: ${r.task.status_label}, ${r.task.pct}%`}>
              <span className="nm">{r.task.name}</span>
              {r.task.status === "blocked" ? <span className="flag bad">Blocked</span> : r.task.late ? <span className="flag warn">Late</span> : null}
            </button>
          ))}
        </div>
        <div className="gantt-scroll" ref={scroller} onScroll={(e) => setLeft(e.currentTarget.scrollLeft)}>
          <svg width={width} height={height} role="img" aria-label={`Gantt chart, ${plan.start} to ${plan.finish}`}>
            <defs>
              <marker id="g-head" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="g-arrowhead" />
              </marker>
            </defs>
            {plan.off_days.map((o) => (
              <rect key={o.date} x={x(o.date)} y={HEAD} width={W} height={height - HEAD} className={o.holiday ? "g-holiday" : "g-off"}>
                <title>{o.reason}</title>
              </rect>
            ))}
            {rows.map((_, i) => <line key={i} x1={0} x2={width} y1={HEAD + (i + 1) * ROW} y2={HEAD + (i + 1) * ROW} className="g-row" />)}
            {months.map((m) => (
              <g key={m.x}>
                <line x1={m.x} x2={m.x} y1={0} y2={height} className="g-month" />
                {!(pinned && m.x < left) && <text x={m.x + 6} y={17} className="g-month-label">{m.label}</text>}
              </g>
            ))}
            {pinned && nextX - left > 70 && <text x={pinned.x + 6} y={17} className="g-month-label">{pinned.label}</text>}
            {Array.from({ length: days }, (_, i) => {
              const iso = addDays(from, i);
              const d = parseIso(iso);
              const show = zoom === "days" || d.getUTCDay() === 1;
              return show ? <text key={iso} x={i * W + (zoom === "days" ? W / 2 : 2)} y={38} className="g-day" textAnchor={zoom === "days" ? "middle" : "start"}>
                {d.getUTCDate()}</text> : null;
            })}
            <line x1={0} x2={width} y1={HEAD} y2={HEAD} className="g-head-line" />
            {arrows}
            {rows.map((r, i) => {
              const y = HEAD + i * ROW;
              if (r.kind === "phase") {
                return <rect key={`pb-${r.phase}`} x={x(r.start)} y={y + 14} width={x(r.finish) - x(r.start) + W} height={6} rx={2} className="g-phase" />;
              }
              const t = r.task;
              const cls = t.status === "blocked" ? "blocked" : t.status === "done" ? "done" : t.late ? "late" : "planned";
              if (t.duration === 0) {
                const cx = x(t.start) + W / 2; const cy = y + ROW / 2;
                return (
                  <g key={t.id} className={`g-ms ${cls}`} onClick={() => onOpen(t)} role="button" tabIndex={-1}>
                    <rect x={cx - 7} y={cy - 7} width={14} height={14} rx={2} transform={`rotate(45 ${cx} ${cy})`} />
                    <title>{`${t.name}: ${t.start}${t.milestone_name ? `. Bills ${t.milestone_name}` : ""}`}</title>
                  </g>
                );
              }
              const bx = x(t.start); const bw = x(t.finish) - bx + W;
              const moved = t.baseline_start && t.baseline_finish && (t.baseline_start !== t.start || t.baseline_finish !== t.finish);
              return (
                <g key={t.id} className={`g-bar ${cls}`} onClick={() => onOpen(t)}>
                  {moved && <rect x={x(t.baseline_start!)} y={y + ROW - 8} width={x(t.baseline_finish!) - x(t.baseline_start!) + W} height={3} rx={1.5} className="g-baseline" />}
                  <rect x={bx} y={y + 8} width={bw} height={ROW - 16} rx={4} className="g-bg" />
                  {t.pct > 0 && t.status !== "done" && <rect x={bx} y={y + 8} width={Math.max(4, (bw * t.pct) / 100)} height={ROW - 16} rx={4} className="g-fill" />}
                  {t.milestone_id && (
                    <rect x={bx + bw - 5} y={y + ROW / 2 - 5} width={10} height={10} rx={1.5} className="g-bill"
                          transform={`rotate(45 ${bx + bw} ${y + ROW / 2})`} />
                  )}
                  <title>{`${t.name}\n${t.start} to ${t.finish}, ${t.duration} working days\n${t.status_label}, ${t.pct}%${t.slip_days ? `\nBaseline ${t.baseline_start} to ${t.baseline_finish} (${t.slip_days > 0 ? "+" : ""}${t.slip_days} days)` : ""}${t.delay_label ? `\nDelay: ${t.delay_label}` : ""}${t.milestone_name ? `\nBills ${t.milestone_name}` : ""}`}</title>
                </g>
              );
            })}
            {today >= from && today <= to && (
              <g>
                <rect x={x(today)} y={HEAD - 18} width={W} height={16} rx={3} className="g-today-day" />
                <line x1={x(today) + W / 2} x2={x(today) + W / 2} y1={HEAD} y2={height} className="g-today" />
              </g>
            )}
          </svg>
        </div>
      </div>
    </div>
  );
}
