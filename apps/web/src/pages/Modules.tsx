import { Fragment, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { CheckIcon, SeverityIcon } from "../components/Brand";
import { api } from "../lib/api";
import { ago, date, dayMonth, eventLabel, inr, inr2, inrCompact, kwp, pct, stageLabel } from "../lib/format";
import type { Alert, Journal, Opportunity, Project, TrialBalance } from "../lib/types";
import { LoadError, Loading } from "./Dashboard";

const stagePill: Record<string, string> = { negotiation: "pill-good", won: "pill-good", lost: "pill-critical", proposal: "pill-info" };

export function Crm() {
  const { data, isLoading, error } = useQuery({ queryKey: ["opps"], queryFn: () => api<Opportunity[]>("/api/crm/opportunities") });
  if (isLoading) return <Loading />;
  if (error || !data) return <LoadError message={(error as Error)?.message ?? ""} />;
  const open = data.filter((o) => !["won", "lost"].includes(o.stage));
  const total = open.reduce((s, o) => s + Number(o.value), 0);
  const weighted = open.reduce((s, o) => s + (Number(o.value) * o.probability) / 100, 0);
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Customer acquisition</h1>
          <p>{open.length} open opportunities worth {inrCompact(total)}, {inrCompact(weighted)} weighted by probability.</p>
        </div>
      </div>
      <section className="panel">
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>Opportunity</th><th>Stage</th><th className="r">Capacity</th><th className="r">Value</th>
                <th className="r">Probability</th><th>Owner</th><th>Expected close</th>
              </tr>
            </thead>
            <tbody>
              {data.map((o) => (
                <tr key={o.customer + o.title}>
                  <td>{o.title}<span className="sub">{o.customer} · {o.city} · {o.segment}</span></td>
                  <td><span className={`pill ${stagePill[o.stage] ?? ""}`}>{stageLabel[o.stage]}</span></td>
                  <td className="r">{kwp(o.capacity_kwp)}</td>
                  <td className="r">{inrCompact(o.value)}</td>
                  <td className="r">{o.probability}%</td>
                  <td>{o.owner}</td>
                  <td className="nowrap">{o.expected_close ? date(o.expected_close) : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

export function Projects() {
  const { data, isLoading, error } = useQuery({ queryKey: ["projects"], queryFn: () => api<Project[]>("/api/projects") });
  if (isLoading) return <Loading />;
  if (error || !data) return <LoadError message={(error as Error)?.message ?? ""} />;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Project execution</h1>
          <p>Estimate at completion is cost incurred, plus open commitments, plus the estimate for work not yet committed.</p>
        </div>
      </div>
      <section className="panel">
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>Project</th><th>Stage</th><th className="r">Contract</th><th className="r">Estimate at completion</th>
                <th className="r">Budget margin</th><th className="r">Forecast margin</th><th className="r">Receivable</th><th>Target commissioning</th>
              </tr>
            </thead>
            <tbody>
              {data.map((p) => (
                <tr key={p.code}>
                  <td><strong>{p.code}</strong> {p.name}<span className="sub">{p.customer} · {p.city} · {kwp(p.capacity_kwp)}</span></td>
                  <td><span className="pill">{stageLabel[p.stage]}</span></td>
                  <td className="r">{inrCompact(p.contract_value)}</td>
                  <td className="r">{inrCompact(p.eac)}<span className="sub">{inrCompact(p.actual_cost)} spent, {inrCompact(p.committed_cost)} committed</span></td>
                  <td className="r">{pct(p.budget_margin_pct)}</td>
                  <td className="r">
                    {p.at_risk ? (
                      <span className="pill pill-critical"><SeverityIcon severity="critical" />{pct(p.forecast_margin_pct)} at risk</span>
                    ) : pct(p.forecast_margin_pct)}
                  </td>
                  <td className="r">{inrCompact(p.receivable)}</td>
                  <td className="nowrap">{date(p.target_commissioning)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

export function Finance() {
  const tb = useQuery({ queryKey: ["tb"], queryFn: () => api<TrialBalance>("/api/finance/trial-balance") });
  const js = useQuery({ queryKey: ["journals"], queryFn: () => api<Journal[]>("/api/finance/journals?limit=100") });
  const [open, setOpen] = useState<string | null>(null);
  if (tb.isLoading || js.isLoading) return <Loading />;
  if (tb.error || js.error || !tb.data || !js.data) return <LoadError message={((tb.error ?? js.error) as Error)?.message ?? ""} />;
  const balanced = Number(tb.data.total) === 0;
  const debit = tb.data.rows.reduce((s, r) => s + Math.max(Number(r.balance), 0), 0);
  const credit = tb.data.rows.reduce((s, r) => s + Math.max(-Number(r.balance), 0), 0);

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Business intelligence: ledger</h1>
          <p>Every journal below was produced by the posting engine from a business event, through an approved rule.</p>
        </div>
        {balanced && <span className="status-ok"><CheckIcon />Trial balance agrees</span>}
      </div>

      <div className="grid-2 even" style={{ marginTop: 0 }}>
        <section className="panel" aria-labelledby="tb-h">
          <div className="panel-head"><h2 id="tb-h">Trial balance, {tb.data.company}</h2></div>
          <div className="panel-body table-wrap">
            <table className="data">
              <thead><tr><th>Account</th><th className="r">Debit</th><th className="r">Credit</th></tr></thead>
              <tbody>
                {tb.data.rows.map((r) => {
                  const b = Number(r.balance);
                  return (
                    <tr key={r.account}>
                      <td>{r.name}<span className="sub">{r.account}</span></td>
                      <td className="r">{b > 0 ? inr2(b) : b === 0 ? <span className="sub">settled</span> : ""}</td>
                      <td className="r">{b < 0 ? inr2(-b) : ""}</td>
                    </tr>
                  );
                })}
              </tbody>
              <tfoot><tr><td>Total</td><td className="r">{inr2(debit)}</td><td className="r">{inr2(credit)}</td></tr></tfoot>
            </table>
          </div>
        </section>

        <section className="panel" aria-labelledby="j-h">
          <div className="panel-head"><h2 id="j-h">Journals</h2><span className="aside">{js.data.length} posted, newest first</span></div>
          <div className="panel-body table-wrap">
            <table className="data">
              <thead><tr><th>Journal</th><th>Date</th><th className="r">Amount</th></tr></thead>
              <tbody>
                {js.data.map((j) => (
                  <Fragment key={j.journal_id}>
                    <tr>
                      <td>
                        <button className="link-btn" style={{ padding: 0, color: "var(--ink)", textDecoration: "none", fontWeight: 600, textAlign: "left" }}
                                aria-expanded={open === j.journal_id} onClick={() => setOpen(open === j.journal_id ? null : j.journal_id)}>
                          {open === j.journal_id ? "▾" : "▸"} {eventLabel(j.event_type)}
                        </button>
                        <span className="sub">{j.journal_id} · {j.source_document} · rule {j.rule}</span>
                      </td>
                      <td className="nowrap">{dayMonth(j.date)}</td>
                      <td className="r">{inr(j.total)}</td>
                    </tr>
                    {open === j.journal_id && (
                      <tr>
                        <td colSpan={3} style={{ background: "var(--mist)" }}>
                          <table className="lines">
                            <colgroup><col /><col style={{ width: "22%" }} /><col style={{ width: "22%" }} /></colgroup>
                            <tbody>
                              {j.lines.map((l) => (
                                <tr key={l.line}>
                                  <td>{l.account} {l.account_name}{l.dimensions.project ? ` · ${l.dimensions.project}` : ""}</td>
                                  <td className="r">{l.side === "debit" ? inr2(l.amount) : ""}</td>
                                  <td className="r">{l.side === "credit" ? inr2(l.amount) : ""}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}

export function Energy() {
  const { data, isLoading, error } = useQuery({ queryKey: ["alerts"], queryFn: () => api<Alert[]>("/api/energy/alerts") });
  if (isLoading) return <Loading />;
  if (error || !data) return <LoadError message={(error as Error)?.message ?? ""} />;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Energy intelligence</h1>
          <p>Preview with sample alerts. Live inverter connections arrive in release 2.</p>
        </div>
      </div>
      <section className="panel">
        <div className="table-wrap">
          <table className="data">
            <thead><tr><th>Severity</th><th>Alert</th><th>Plant and device</th><th className="r">Energy lost today</th><th>Raised</th></tr></thead>
            <tbody>
              {data.map((a) => (
                <tr key={a.raised_at + a.device}>
                  <td><span className={`pill pill-${a.severity}`}><SeverityIcon severity={a.severity} />{a.severity[0].toUpperCase() + a.severity.slice(1)}</span></td>
                  <td>{a.message}</td>
                  <td>{a.plant}<span className="sub">{a.device}</span></td>
                  <td className="r">{Number(a.lost_kwh).toLocaleString("en-IN")} kWh</td>
                  <td>{ago(a.raised_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

const PLANNED: Record<string, { title: string; release: string; items: string[] }> = {
  engineering: {
    title: "Survey & engineering",
    release: "First release (month 9)",
    items: ["GPS site survey with geo-tagged photos", "Roof geometry on a satellite map", "System sizing and string checks",
            "Energy estimate from irradiance data", "BOM generated from the approved design"],
  },
  commercial: {
    title: "Commercial management",
    release: "First release (month 9)",
    items: ["Cost build-up from the BOM", "Margin approval below threshold", "Customer ROI and payback",
            "Branded proposal with digital acceptance", "Contract, milestones and sales order"],
  },
  supply: {
    title: "Procurement & supply chain",
    release: "First release (month 9)",
    items: ["Requisitions from project BOMs", "Purchase orders with budget checks", "Goods receipt with serial capture",
            "Three-way match of PO, receipt and bill", "Stock valuation reconciled to the ledger"],
  },
  assets: {
    title: "Asset lifecycle management",
    release: "Release 2 (month 14)",
    items: ["Digital asset passport for every plant", "AMC contracts and renewals", "Preventive and reactive work orders",
            "Technician mobile app", "Warranty claims to manufacturers"],
  },
};

export function Planned() {
  const { slug = "" } = useParams();
  const m = PLANNED[slug];
  if (!m) return <LoadError message="This module does not exist." />;
  return (
    <div className="page">
      <div className="page-head"><div><h1>{m.title}</h1><p>Planned for {m.release}.</p></div></div>
      <section className="panel planned">
        <div className="panel-body">
          <p>This module is designed but not built yet. It will cover:</p>
          <ul>{m.items.map((i) => <li key={i}>{i}</li>)}</ul>
        </div>
      </section>
    </div>
  );
}
