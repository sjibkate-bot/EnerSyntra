import { KeyboardEvent, MouseEvent, ReactNode, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { HUES, KIND_LABEL, fmt, useChartKind, type BiRow, type ChartDef, type ChartKind, type Drill, type Series } from "../lib/bi";

type Tip = { x: number; y: number; title: string; lines: string[] } | null;

/** A Business intelligence panel: the person picks how to see it (bar, line, donut, table) and clicks any part to see the records behind it. */
export function BiChart({ def, onDrill }: { def: ChartDef; onDrill: (d: Drill) => void }) {
  const [kind, setKind] = useChartKind(def.id, def.kinds);
  const [tip, setTip] = useState<Tip>(null);
  const box = useRef<HTMLDivElement>(null);
  const empty = def.rows.length === 0 || def.rows.every((r) => def.series.every((s) => !r.values[s.key]));

  const pick = (r: BiRow) => { const d = def.drill?.(r); if (d) onDrill(d); };
  const canPick = (r: BiRow) => !!def.drill && r.key !== "__other";
  const show = (e: MouseEvent, r: BiRow) => {
    const b = box.current?.getBoundingClientRect();
    if (!b) return;
    setTip({ x: e.clientX - b.left, y: e.clientY - b.top, title: r.label,
             lines: def.series.map((s) => `${s.label}: ${fmt(s.kind, r.values[s.key])}`).concat(r.sub ? [r.sub] : []) });
  };
  const mark = (r: BiRow) => ({
    onMouseMove: (e: MouseEvent) => show(e, r), onMouseLeave: () => setTip(null),
    ...(canPick(r) ? {
      role: "button", tabIndex: 0, onClick: () => pick(r), style: { cursor: "pointer" },
      onKeyDown: (e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(r); } },
      "aria-label": `${r.label}: ${def.series.map((s) => `${s.label} ${fmt(s.kind, r.values[s.key])}`).join(", ")}. Show the records`,
    } : {}),
  });

  return (
    <section className="panel bi-panel" aria-labelledby={`bi-${def.id}`}>
      <div className="panel-head bi-head">
        <h2 id={`bi-${def.id}`}>{def.title}</h2>
        <div className="bi-tools">
          {def.kinds.length > 1 && (
            <div className="segmented bi-kinds" role="radiogroup" aria-label={`Show ${def.title} as`}>
              {def.kinds.map((k) => (
                <label key={k} className={k === kind ? "on" : ""} title={KIND_LABEL[k]}>
                  <input type="radio" name={`kind-${def.id}`} checked={k === kind} onChange={() => setKind(k)} />
                  <KindIcon k={k} /><span className="sr-only">{KIND_LABEL[k]}</span>
                </label>
              ))}
            </div>
          )}
          {def.link && <Link className="aside" to={def.link.to}>{def.link.label}</Link>}
        </div>
      </div>
      <div className="panel-body bi-body" ref={box}>
        {empty ? <p className="empty">Nothing to show yet.</p> : (
          <>
            {kind === "bar" && (def.time ? <Columns def={def} mark={mark} /> : <Bars def={def} mark={mark} />)}
            {kind === "line" && <Lines def={def} mark={mark} />}
            {kind === "donut" && <Donut def={def} mark={mark} />}
            {kind === "table" && <Table def={def} pick={pick} canPick={canPick} />}
            {kind !== "table" && kind !== "donut" && <Legend series={plotted(def)} />}
            {def.drill && <p className="bi-hint">{kind === "table" ? "Select a row" : "Select any part of the chart"} to see the records behind it.</p>}
            {def.note && <p className="bi-hint">{def.note}</p>}
          </>
        )}
        {tip && (
          <div className="tooltip" style={{ left: tip.x, top: tip.y }} role="presentation">
            <strong>{tip.title}</strong>{tip.lines.map((l) => <div key={l}>{l}</div>)}
          </div>
        )}
      </div>
    </section>
  );
}

type MarkProps = (r: BiRow) => Record<string, unknown>;

/** "1 invoice", "3 invoices", "1 opportunity". */
function unitWord(label: string, v: number | null | undefined): string {
  const w = label.toLowerCase();
  if (v !== 1) return w;
  return w.endsWith("ies") ? w.slice(0, -3) + "y" : w.endsWith("s") && !w.endsWith("ss") ? w.slice(0, -1) : w;
}

/** Series drawn together share a unit; any others are shown as text beside each bar. */
function plotted(def: ChartDef): Series[] { return def.series.filter((s) => s.kind === def.series[0].kind); }
function extra(def: ChartDef): Series[] { return def.series.filter((s) => s.kind !== def.series[0].kind); }

function Legend({ series }: { series: Series[] }) {
  if (series.length < 2) return null;
  return (
    <ul className="bi-legend" aria-label="Key">
      {series.map((s) => <li key={s.key}><i style={{ background: s.color }} />{s.label}</li>)}
    </ul>
  );
}

function Bars({ def, mark }: { def: ChartDef; mark: MarkProps }) {
  const ps = plotted(def), xs = extra(def);
  const max = Math.max(1, ...def.rows.flatMap((r) => ps.map((s) => Math.abs(r.values[s.key] ?? 0))));
  return (
    <ul className="bi-bars">
      {def.rows.map((r) => (
        <li key={r.key} className="bi-bar-row" {...mark(r)}>
          <span className="bi-bar-label">{r.label}{(r.sub || xs.length > 0) && <small>{[...xs.map((s) => `${fmt(s.kind, r.values[s.key])} ${unitWord(s.label, r.values[s.key])}`), r.sub].filter(Boolean).join(" · ")}</small>}</span>
          <span className="bi-bar-tracks">
            {ps.map((s) => (
              <span key={s.key} className="bi-bar-track">
                <span className="bi-bar-fill" style={{ width: `calc((100% - 76px) * ${Math.abs(r.values[s.key] ?? 0) / max})`, background: s.color }} />
                <span className="bi-bar-value">{fmt(s.kind, r.values[s.key])}</span>
              </span>
            ))}
          </span>
        </li>
      ))}
    </ul>
  );
}

const W = 640, H = 240, PAD = { l: 58, r: 12, t: 12, b: 30 };

function scale(def: ChartDef) {
  const ps = plotted(def);
  const vals = def.rows.flatMap((r) => ps.map((s) => r.values[s.key] ?? 0));
  const max = Math.max(0, ...vals), min = Math.min(0, ...vals);
  const span = max - min || 1;
  const step = niceStep(span / 4);
  const top = Math.ceil(max / step) * step, bottom = Math.floor(min / step) * step;
  const y = (v: number) => PAD.t + (H - PAD.t - PAD.b) * (1 - (v - bottom) / (top - bottom || 1));
  const ticks: number[] = [];
  for (let v = bottom; v <= top + 1e-9; v += step) ticks.push(v);
  return { ps, y, ticks };
}
function niceStep(raw: number) {
  const p = Math.pow(10, Math.floor(Math.log10(raw || 1)));
  const n = raw / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}
function Axis({ def, y, ticks, slot }: { def: ChartDef; y: (v: number) => number; ticks: number[]; slot: number }) {
  const k = plotted(def)[0].kind;
  const every = Math.ceil(def.rows.length / 8);
  return (
    <g>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} className={t === 0 ? "bi-zero" : "bi-gridline"} />
          <text x={PAD.l - 8} y={y(t) + 4} textAnchor="end" className="bi-tick">{fmt(k, t)}</text>
        </g>
      ))}
      {def.rows.map((r, i) => i % every === 0 && (
        <text key={r.key} x={PAD.l + slot * (i + 0.5)} y={H - 10} textAnchor="middle" className="bi-tick">{r.label}</text>
      ))}
    </g>
  );
}

function Columns({ def, mark }: { def: ChartDef; mark: MarkProps }) {
  const { ps, y, ticks } = scale(def);
  const slot = (W - PAD.l - PAD.r) / def.rows.length;
  const bw = Math.min(28, (slot * 0.7) / ps.length);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="bi-svg" role="img" aria-label={def.title}>
      <Axis def={def} y={y} ticks={ticks} slot={slot} />
      {def.rows.map((r, i) => (
        <g key={r.key} {...mark(r)} className="bi-mark">
          <rect x={PAD.l + slot * i} y={PAD.t} width={slot} height={H - PAD.t - PAD.b} className="bi-hit" />
          {ps.map((s, j) => {
            const v = r.values[s.key] ?? 0;
            const x = PAD.l + slot * (i + 0.5) - (bw * ps.length + 2 * (ps.length - 1)) / 2 + j * (bw + 2);
            const y0 = y(0), y1 = y(v);
            return <rect key={s.key} x={x} y={Math.min(y0, y1)} width={bw} height={Math.max(1, Math.abs(y1 - y0))} rx={3} fill={s.color} />;
          })}
        </g>
      ))}
    </svg>
  );
}

function Lines({ def, mark }: { def: ChartDef; mark: MarkProps }) {
  const { ps, y, ticks } = scale(def);
  const slot = (W - PAD.l - PAD.r) / def.rows.length;
  const x = (i: number) => PAD.l + slot * (i + 0.5);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="bi-svg" role="img" aria-label={def.title}>
      <Axis def={def} y={y} ticks={ticks} slot={slot} />
      {ps.map((s) => (
        <polyline key={s.key} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round"
                  points={def.rows.map((r, i) => `${x(i)},${y(r.values[s.key] ?? 0)}`).join(" ")} />
      ))}
      {def.rows.map((r, i) => (
        <g key={r.key} {...mark(r)} className="bi-mark">
          <rect x={x(i) - slot / 2} y={PAD.t} width={slot} height={H - PAD.t - PAD.b} className="bi-hit" />
          {ps.map((s) => <circle key={s.key} cx={x(i)} cy={y(r.values[s.key] ?? 0)} r={4.5} fill={s.color} className="bi-dot" />)}
        </g>
      ))}
    </svg>
  );
}

function Donut({ def, mark }: { def: ChartDef; mark: MarkProps }) {
  const s = def.series[0];
  const sorted = [...def.rows].filter((r) => (r.values[s.key] ?? 0) > 0).sort((a, b) => (b.values[s.key] ?? 0) - (a.values[s.key] ?? 0));
  const shown = sorted.length > 7 ? sorted.slice(0, 6) : sorted;
  const rest = sorted.slice(shown.length);
  const slices: BiRow[] = rest.length ? [...shown, { key: "__other", label: `Other (${rest.length})`, values: { [s.key]: rest.reduce((a, r) => a + (r.values[s.key] ?? 0), 0) } }] : shown;
  const total = slices.reduce((a, r) => a + (r.values[s.key] ?? 0), 0) || 1;
  const R = 80, r0 = 50, C = 100;
  let a0 = -Math.PI / 2;
  const colour = (i: number, r: BiRow) => (r.key === "__other" ? "#8b97a3" : HUES[i % HUES.length]);
  return (
    <div className="bi-donut">
      <svg viewBox="0 0 200 200" role="img" aria-label={`${def.title}, share of ${s.label.toLowerCase()}`}>
        {slices.map((r, i) => {
          const v = r.values[s.key] ?? 0, a1 = a0 + (v / total) * Math.PI * 2;
          const large = a1 - a0 > Math.PI ? 1 : 0;
          const p = (a: number, rad: number) => `${C + rad * Math.cos(a)},${C + rad * Math.sin(a)}`;
          const d = slices.length === 1
            ? `M${C},${C - R} A${R},${R} 0 1 1 ${C - 0.01},${C - R} L${C - 0.01},${C - r0} A${r0},${r0} 0 1 0 ${C},${C - r0} Z`
            : `M${p(a0, R)} A${R},${R} 0 ${large} 1 ${p(a1, R)} L${p(a1, r0)} A${r0},${r0} 0 ${large} 0 ${p(a0, r0)} Z`;
          a0 = a1;
          return <path key={r.key} d={d} fill={colour(i, r)} className="bi-slice" {...mark(r)} />;
        })}
        <text x={C} y={C - 2} textAnchor="middle" className="bi-donut-total">{fmt(s.kind, total)}</text>
        <text x={C} y={C + 16} textAnchor="middle" className="bi-tick">{s.label}</text>
      </svg>
      <ul className="bi-donut-key">
        {slices.map((r, i) => (
          <li key={r.key} {...mark(r)}>
            <i style={{ background: colour(i, r) }} /><span>{r.label}</span>
            <b>{fmt(s.kind, r.values[s.key])}</b><em>{Math.round(((r.values[s.key] ?? 0) / total) * 100)}%</em>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Table({ def, pick, canPick }: { def: ChartDef; pick: (r: BiRow) => void; canPick: (r: BiRow) => boolean }) {
  const sums = def.series.map((s) => (s.kind === "pct" ? null : def.rows.reduce((a, r) => a + (r.values[s.key] ?? 0), 0)));
  return (
    <div className="table-wrap">
      <table className="data">
        <thead><tr><th>{def.time ? "Month" : ""}</th>{def.series.map((s) => <th key={s.key} className="r">{s.label}</th>)}</tr></thead>
        <tbody>
          {def.rows.map((r) => (
            <tr key={r.key}>
              <td>{canPick(r) ? <button className="link-like row-link" onClick={() => pick(r)}>{r.label}</button> : r.label}
                {r.sub && <span className="sub">{r.sub}</span>}</td>
              {def.series.map((s) => <td key={s.key} className="r">{fmt(s.kind, r.values[s.key])}</td>)}
            </tr>
          ))}
        </tbody>
        {def.rows.length > 1 && sums.some((x) => x !== null) && (
          <tfoot><tr><td>Total</td>{def.series.map((s, i) => <td key={s.key} className="r">{sums[i] === null ? "" : fmt(s.kind, sums[i])}</td>)}</tr></tfoot>
        )}
      </table>
    </div>
  );
}

function KindIcon({ k }: { k: ChartKind }): ReactNode {
  const p = { width: 16, height: 16, viewBox: "0 0 16 16", "aria-hidden": true } as const;
  if (k === "bar") return <svg {...p}><rect x="2" y="3" width="9" height="2.5" rx="1" fill="currentColor" /><rect x="2" y="7" width="12" height="2.5" rx="1" fill="currentColor" /><rect x="2" y="11" width="6" height="2.5" rx="1" fill="currentColor" /></svg>;
  if (k === "line") return <svg {...p}><polyline points="1.5,12 5.5,7 9,9.5 14.5,3.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round" /></svg>;
  if (k === "donut") return <svg {...p}><circle cx="8" cy="8" r="5" fill="none" stroke="currentColor" strokeWidth="3" strokeDasharray="20 12" /></svg>;
  return <svg {...p}><path d="M2 3h12M2 6.5h12M2 10h12M2 13.5h12" stroke="currentColor" strokeWidth="1.5" /></svg>;
}
