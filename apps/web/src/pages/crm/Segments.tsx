import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { SegmentCell, Segments as SegmentsData } from "../../lib/crm";
import { inrCompact, kwp } from "../../lib/format";
import { LoadError, Loading } from "../Dashboard";
import { CrmHeader } from "./CrmTabs";
import { useTheme } from "../../lib/theme";

// Sequential shading by open pipeline value: one green hue, light to dark (text stays dark on every step).
// In dark mode the same hue runs dark to brighter, and text stays light on every step.
const LIGHT_RAMP = ["#f4f8f6", "#dcebe3", "#bcdacb", "#97c5ae", "#6fae8f"];
const DARK_RAMP = ["#131c25", "#14301f", "#184329", "#1d5834", "#236e40"];
let RAMP = LIGHT_RAMP;

function shade(value: number, max: number): string {
  if (value <= 0 || max <= 0) return RAMP[0];
  return RAMP[Math.min(RAMP.length - 1, 1 + Math.floor((value / max) * (RAMP.length - 1.01)))];
}

export default function Segments() {
  const [theme] = useTheme();
  RAMP = theme === "dark" ? DARK_RAMP : LIGHT_RAMP;
  const q = useQuery({ queryKey: ["segments"], queryFn: () => api<SegmentsData>("/api/crm/segments") });
  const [pick, setPick] = useState<{ industry?: string; tier?: string }>({});

  const view = useMemo(() => {
    if (!q.data) return null;
    const industries = [...new Set(q.data.cells.map((c) => c.industry))];
    const byKey = new Map(q.data.cells.map((c) => [`${c.industry}|${c.tier}`, c]));
    const rows = industries.map((ind) => {
      const cells = q.data!.tiers.map((t) => byKey.get(`${ind}|${t.key}`));
      const sum = (k: "customers" | "won" | "lost" | "open") => cells.reduce((s, c) => s + (c?.[k] ?? 0), 0);
      const open = cells.reduce((s, c) => s + Number(c?.open_value ?? 0), 0);
      const closed = sum("won") + sum("lost");
      return { industry: ind, cells, customers: sum("customers"), open, winRate: closed ? Math.round((sum("won") / closed) * 100) : null };
    }).sort((a, b) => b.open - a.open || a.industry.localeCompare(b.industry));
    const max = Math.max(...q.data.cells.map((c) => Number(c.open_value)), 0);
    return { rows, max };
  }, [q.data]);

  if (q.isLoading) return <Loading />;
  if (q.error || !q.data || !view) return <LoadError message={(q.error as Error)?.message ?? ""} />;

  const customers = q.data.customers.filter((c) => (!pick.industry || c.industry === pick.industry) && (!pick.tier || c.tier === pick.tier));
  const tierLabel = (k: string) => q.data!.tiers.find((t) => t.key === k)?.label ?? k;
  const totalOpen = view.rows.reduce((s, r) => s + r.open, 0);
  const top = view.rows[0];

  return (
    <div className="page">
      <CrmHeader title="Customer acquisition"
                 summary={top ? `${q.data.customers.length} customers across ${view.rows.length} industries. ${top.industry} carries the most open pipeline (${inrCompact(top.open)} of ${inrCompact(totalOpen)}).` : undefined} />

      <section className="panel" aria-labelledby="seg-h">
        <div className="panel-head">
          <h2 id="seg-h">Open pipeline by industry and system size</h2>
          <span className="aside">Select a cell to list its customers</span>
        </div>
        <div className="panel-body table-wrap">
          <table className="data matrix">
            <thead>
              <tr>
                <th>Industry</th>
                {q.data.tiers.map((t) => <th key={t.key} className="r">{t.label}</th>)}
                <th className="r">Customers</th><th className="r">Open pipeline</th><th className="r">Win rate</th>
              </tr>
            </thead>
            <tbody>
              {view.rows.map((r) => (
                <tr key={r.industry} className={pick.industry === r.industry && !pick.tier ? "picked" : undefined}>
                  <th scope="row">
                    <button className="cell-btn" onClick={() => setPick({ industry: r.industry })}>{r.industry}</button>
                  </th>
                  {r.cells.map((c, i) => (
                    <MatrixCell key={i} cell={c} max={view.max} picked={pick.industry === r.industry && pick.tier === q.data!.tiers[i].key}
                                onPick={() => c && setPick({ industry: r.industry, tier: c.tier })} />
                  ))}
                  <td className="r">{r.customers}</td>
                  <td className="r">{inrCompact(r.open)}</td>
                  <td className="r">{r.winRate === null ? <span className="muted">No closed deals</span> : `${r.winRate}%`}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="ramp-key" aria-hidden="true">
            <span>Less open pipeline</span>
            {RAMP.map((c) => <i key={c} style={{ background: c }} />)}
            <span>More</span>
          </div>
        </div>
      </section>

      <section className="panel" style={{ marginTop: 20 }} aria-labelledby="cust-h">
        <div className="panel-head">
          <h2 id="cust-h">
            {pick.industry ? `${pick.industry}${pick.tier ? `, ${tierLabel(pick.tier)}` : ""}` : "All customers"} ({customers.length})
          </h2>
          {pick.industry && <button className="link-btn" onClick={() => setPick({})}>Show all customers</button>}
        </div>
        <div className="panel-body table-wrap">
          <table className="data">
            <thead>
              <tr><th>Customer</th><th>Industry</th><th>Size</th><th className="r">Open opportunities</th><th className="r">Open pipeline</th><th className="r">Won to date</th></tr>
            </thead>
            <tbody>
              {customers.map((c) => (
                <tr key={c.id}>
                  <td><strong>{c.name}</strong><span className="sub">{c.city}, {c.state}{c.tariff_category ? ` · ${c.tariff_category}` : ""}</span></td>
                  <td>{c.industry}</td>
                  <td>{tierLabel(c.tier)}{c.size_kwp && <span className="sub">{kwp(c.size_kwp)}</span>}</td>
                  <td className="r">{c.open_opportunities}</td>
                  <td className="r">{Number(c.open_value) ? inrCompact(c.open_value) : "–"}</td>
                  <td className="r">{Number(c.won_value) ? inrCompact(c.won_value) : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

function MatrixCell({ cell, max, picked, onPick }: { cell?: SegmentCell; max: number; picked: boolean; onPick: () => void }) {
  if (!cell) return <td className="r cell-empty">–</td>;
  const open = Number(cell.open_value);
  return (
    <td className={`r cell${picked ? " picked" : ""}`} style={{ background: shade(open, max) }}>
      <button className="cell-btn" onClick={onPick}
              aria-label={`${cell.industry}, ${cell.customers} customers, ${inrCompact(open)} open pipeline`}>
        <span className="cell-value">{open ? inrCompact(open) : "–"}</span>
        <span className="cell-sub">{cell.customers} {cell.customers === 1 ? "customer" : "customers"}</span>
      </button>
    </td>
  );
}
