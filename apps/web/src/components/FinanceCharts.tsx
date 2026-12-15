import { useState } from "react";
import type { Bucket, CashMonth } from "../lib/finance";
import { inrCompact } from "../lib/format";
import { Tip, Tooltip } from "./Charts";

// Validated pair (dataviz validator, light surface): money in / money out.
const IN = "#007a32";
const OUT = "#2f6fb0";
const SLATE = "#55626f";
const GRID = "#e6eaee";
// Ageing: not due in a neutral, late buckets on one warm ramp, darker as they get older.
const AGE = { not_due: "#6b7a88", d1_30: "#c98a1e", d31_60: "#d2722a", d61_90: "#b9472b", d90: "#8f2a24" } as Record<string, string>;

const monthFmt = new Intl.DateTimeFormat("en-IN", { month: "short" });
const monthLong = new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric" });

function niceMax(v: number): number {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

/** Money in and out of the bank by month: paired bars on one axis, hover for figures. */
export function CashFlowChart({ months }: { months: CashMonth[] }) {
  const [tip, setTip] = useState<Tip>(null);
  const W = 640, H = 240, L = 56, R = 12, T = 12, B = 28;
  const max = niceMax(Math.max(...months.flatMap((m) => [Number(m.in), Number(m.out)]), 1));
  const y = (v: number) => T + (H - T - B) * (1 - v / max);
  const band = (W - L - R) / Math.max(months.length, 1);
  const bw = Math.min(22, band * 0.32);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * max);
  return (
    <div className="chart" onMouseLeave={() => setTip(null)}>
      <div className="legend" aria-hidden="true">
        <span><i style={{ background: IN }} />Money in</span>
        <span><i style={{ background: OUT }} />Money out</span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Money in and out of the bank by month">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke={GRID} />
            <text x={L - 8} y={y(t) + 4} textAnchor="end" fontSize="11" fill={SLATE}>{t === 0 ? "0" : inrCompact(t)}</text>
          </g>
        ))}
        {months.map((m, i) => {
          const cx = L + band * i + band / 2;
          const vin = Number(m.in), vout = Number(m.out);
          const show = (e: React.MouseEvent) => {
            const box = ((e.currentTarget as SVGGElement).ownerSVGElement as SVGSVGElement).getBoundingClientRect();
            setTip({ xPct: ((e.clientX - box.left) / box.width) * 100, yPct: ((e.clientY - box.top) / box.height) * 100,
                     title: monthLong.format(new Date(m.month)),
                     lines: [`In ${inrCompact(vin)}`, `Out ${inrCompact(vout)}`, `Net ${Number(m.net) >= 0 ? "+" : ""}${inrCompact(m.net)}`] });
          };
          return (
            <g key={m.month} onMouseMove={show}>
              <rect x={L + band * i} y={T} width={band} height={H - T - B} fill="transparent" />
              {vin > 0 && <rect x={cx - bw - 1} y={y(vin)} width={bw} height={y(0) - y(vin)} rx="3" fill={IN} />}
              {vout > 0 && <rect x={cx + 1} y={y(vout)} width={bw} height={y(0) - y(vout)} rx="3" fill={OUT} />}
              <text x={cx} y={H - 8} textAnchor="middle" fontSize="11" fill={SLATE}>{monthFmt.format(new Date(m.month))}</text>
            </g>
          );
        })}
        <line x1={L} x2={W - R} y1={y(0)} y2={y(0)} stroke="#c4ccd4" />
      </svg>
      <Tooltip tip={tip} />
    </div>
  );
}

/** Amounts by how late they are. Every bar is labelled, so colour is never the only cue. */
export function AgeingBars({ buckets, onPick }: { buckets: Bucket[]; onPick?: (key: string) => void }) {
  const max = Math.max(...buckets.map((b) => Number(b.amount)), 1);
  return (
    <ul className="ageing" aria-label="Amounts by how late they are">
      {buckets.map((b) => {
        const v = Number(b.amount);
        const body = (
          <>
            <span className="ageing-label">{b.label}</span>
            <span className="ageing-track">{v > 0 && <span style={{ width: `${(v / max) * 100}%`, background: AGE[b.key] ?? SLATE }} />}</span>
            <span className="ageing-value">{v ? inrCompact(v) : "–"}<span className="sub">{b.count ? `${b.count} ${b.count === 1 ? "document" : "documents"}` : ""}</span></span>
          </>
        );
        return <li key={b.key}>{onPick && b.count ? <button type="button" onClick={() => onPick(b.key)}>{body}</button> : <div>{body}</div>}</li>;
      })}
    </ul>
  );
}

/** Revenue booked per project with its gross margin. */
export function ProjectMarginBars({ rows }: { rows: { name: string; project: string | null; project_name?: string; revenue: string; gross_margin_pct: string | null; gross_profit: string | null }[] }) {
  const max = Math.max(...rows.map((r) => Number(r.revenue)), 1);
  return (
    <ul className="margin-bars" aria-label="Revenue and gross margin by project">
      {rows.map((r) => (
        <li key={r.project ?? r.name}>
          <span className="mb-name">{r.name}<span className="sub">{[r.project, r.project_name].filter(Boolean).join(" · ")}</span></span>
          <span className="mb-track">
            <span className="mb-rev" style={{ width: `${(Number(r.revenue) / max) * 100}%` }}>
              <span className="mb-gp" style={{ width: `${Math.max(0, Math.min(100, Number(r.gross_margin_pct ?? 0)))}%` }} />
            </span>
          </span>
          <span className="mb-value">{inrCompact(r.revenue)}<span className="sub">{r.gross_margin_pct !== null ? `${r.gross_margin_pct}% margin` : ""}</span></span>
        </li>
      ))}
    </ul>
  );
}

/** Simple labelled bars in one colour, for comparing a few categories. */
export function BarList({ rows, color = OUT, label }: { rows: { key: string; label: string; value: number; display: string; sub?: string }[]; color?: string; label: string }) {
  const max = Math.max(...rows.map((r) => r.value), 1);
  return (
    <ul className="ageing" aria-label={label}>
      {rows.map((r) => (
        <li key={r.key}><div>
          <span className="ageing-label">{r.label}</span>
          <span className="ageing-track"><span style={{ width: `${(r.value / max) * 100}%`, background: color }} /></span>
          <span className="ageing-value">{r.display}{r.sub && <span className="sub">{r.sub}</span>}</span>
        </div></li>
      ))}
    </ul>
  );
}
