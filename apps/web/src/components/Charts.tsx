import { useState } from "react";
import type { Project } from "../lib/types";
import { inrCompact, pct, stageLabel } from "../lib/format";

const INK = "#0b1a2b";
const SLATE = "#55626f";
const GRID = "#e6eaee";
const BRAND = "#007a32";
const BUDGET = "#9aa8a1";
const CRITICAL = "#c6342c";

/** A tooltip anchored at a point given as a percentage of the chart's width and height. */
export type Tip = { xPct: number; yPct: number; title: string; lines: string[] } | null;

export function Tooltip({ tip }: { tip: Tip }) {
  if (!tip) return null;
  return (
    <div className="tooltip" style={{ left: `${tip.xPct}%`, top: `${tip.yPct}%` }} role="status">
      <strong>{tip.title}</strong>
      {tip.lines.map((l) => (
        <div key={l}>{l}</div>
      ))}
    </div>
  );
}

/**
 * Budget vs forecast margin per project (dumbbell). The move from the hollow budget
 * marker to the filled forecast marker is the margin the project has gained or lost.
 */
export function MarginDumbbell({ projects, floor }: { projects: Project[]; floor: number }) {
  const [tip, setTip] = useState<Tip>(null);
  const W = 640;
  const left = 178;
  const right = 70; // room for the forecast value column
  const rowH = 40;
  const top = 26;
  const H = top + projects.length * rowH + 12;
  const max = 25;
  const x = (v: number) => left + (Math.max(0, Math.min(v, max)) / max) * (W - left - right);
  const ticks = [0, 5, 10, 15, 20, 25];

  return (
    <div className="chart" onMouseLeave={() => setTip(null)}>
      <div className="legend" aria-hidden="true">
        <span>
          <svg width="12" height="12"><circle cx="6" cy="6" r="4.5" fill="#fff" stroke={BUDGET} strokeWidth="2" /></svg>
          Budget margin
        </span>
        <span>
          <svg width="12" height="12"><circle cx="6" cy="6" r="5" fill={BRAND} /></svg>
          Forecast margin
        </span>
        <span>
          <svg width="18" height="12"><path d="M0 6h18" stroke={SLATE} strokeWidth="1.5" strokeDasharray="4 3" /></svg>
          Margin floor {floor}%
        </span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Budget versus forecast gross margin for each active project">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={top - 6} y2={H - 8} stroke={GRID} />
            <text x={x(t)} y={top - 12} textAnchor="middle" fontSize="11" fill={SLATE}>
              {t}%
            </text>
          </g>
        ))}
        <text x={W} y={top - 12} textAnchor="end" fontSize="11" fill={SLATE}>Forecast</text>
        <line x1={x(floor)} x2={x(floor)} y1={top - 6} y2={H - 8} stroke={SLATE} strokeWidth="1.5" strokeDasharray="6 4" />
        {projects.map((p, i) => {
          const y = top + i * rowH + rowH / 2;
          const b = Number(p.budget_margin_pct);
          const f = Number(p.forecast_margin_pct);
          const color = p.at_risk ? CRITICAL : BRAND;
          const show = () =>
            setTip({
              xPct: (x(f) / W) * 100,
              yPct: ((y - 8) / H) * 100,
              title: `${p.code} · ${p.customer}`,
              lines: [
                `Budget ${pct(b)} → forecast ${pct(f)}`,
                p.forecast_margin !== null ? `Forecast margin ${inrCompact(p.forecast_margin)} on ${inrCompact(p.contract_value)}`
                  : `Contract ${inrCompact(p.contract_value)}`,
              ],
            });
          return (
            <g key={p.code} onMouseEnter={show} onFocus={show} tabIndex={0}
               aria-label={`${p.code} ${p.customer}: budget ${pct(b)}, forecast ${pct(f)}${p.at_risk ? ", at risk" : ""}`}>
              <rect x={0} y={y - rowH / 2} width={W} height={rowH} fill="transparent" />
              <text x={0} y={y - 2} fontSize="12.5" fontWeight="600" fill={INK}>{p.code}</text>
              <text x={0} y={y + 13} fontSize="11.5" fill={SLATE}>{p.customer.length > 24 ? p.customer.slice(0, 23) + "…" : p.customer}</text>
              <line x1={x(b)} x2={x(f)} y1={y} y2={y} stroke={color} strokeWidth="2" strokeOpacity="0.45" />
              <circle cx={x(b)} cy={y} r="5" fill="#fff" stroke={BUDGET} strokeWidth="2" />
              <circle cx={x(f)} cy={y} r="6" fill={color} stroke="#fff" strokeWidth="2" />
              <text x={W} y={y + 4} fontSize="12.5" fontWeight="600" fill={p.at_risk ? CRITICAL : INK} textAnchor="end">{pct(f)}</text>
            </g>
          );
        })}
      </svg>
      <Tooltip tip={tip} />
    </div>
  );
}

/** Open pipeline value by stage: one series, horizontal bars with the value at the tip. */
export function PipelineBars({ stages }: { stages: { stage: string; count: number; value: string; capacity_kwp: string }[] }) {
  const [tip, setTip] = useState<Tip>(null);
  const W = 520;
  const left = 104;
  const right = 84;
  const rowH = 38;
  const barH = 18;
  const H = stages.length * rowH + 6;
  const max = Math.max(...stages.map((s) => Number(s.value)), 1);
  const w = (v: number) => (v / max) * (W - left - right);

  return (
    <div className="chart" onMouseLeave={() => setTip(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Open pipeline value by stage">
        <line x1={left} x2={left} y1={0} y2={H - 4} stroke="#c3cdc8" />
        {stages.map((s, i) => {
          const y = i * rowH + rowH / 2;
          const v = Number(s.value);
          const bw = Math.max(w(v), v > 0 ? 3 : 0);
          const show = () =>
            setTip({ xPct: ((left + bw) / W) * 100, yPct: ((y - barH / 2) / H) * 100, title: stageLabel[s.stage], lines: [`${s.count} opportunities`, `${inrCompact(s.value)} · ${Number(s.capacity_kwp).toLocaleString("en-IN")} kWp`] });
          return (
            <g key={s.stage} onMouseEnter={show} onFocus={show} tabIndex={0}
               aria-label={`${stageLabel[s.stage]}: ${s.count} opportunities, ${inrCompact(s.value)}`}>
              <rect x={0} y={y - rowH / 2} width={W} height={rowH} fill="transparent" />
              <text x={0} y={y + 4} fontSize="12.5" fill={INK}>{stageLabel[s.stage]}</text>
              <text x={left - 10} y={y + 4} fontSize="11.5" fill={SLATE} textAnchor="end">{s.count}</text>
              {/* square at the baseline, 4px rounded at the data end */}
              <path d={`M${left} ${y - barH / 2}h${Math.max(bw - 4, 0)}a4 4 0 0 1 4 4v${barH - 8}a4 4 0 0 1 -4 4h${-Math.max(bw - 4, 0)}z`} fill={BRAND} />
              <text x={left + bw + 8} y={y + 4} fontSize="12" fontWeight="600" fill={INK}>{inrCompact(s.value)}</text>
            </g>
          );
        })}
      </svg>
      <Tooltip tip={tip} />
    </div>
  );
}
