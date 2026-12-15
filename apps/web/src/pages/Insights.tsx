import { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { MarginDumbbell, PipelineBars } from "../components/Charts";
import { AgeingBars, BarList, CashFlowChart, ProjectMarginBars } from "../components/FinanceCharts";
import { api } from "../lib/api";
import { useCan } from "../lib/access";
import type { Lead, Opp } from "../lib/crm";
import type { Overview, ProfitLoss } from "../lib/finance";
import type { Dashboard } from "../lib/types";
import { inrCompact, kwp } from "../lib/format";
import { LoadError, Loading } from "./Dashboard";

const MARGIN_FLOOR = 12;

function Panel({ id, title, aside, children }: { id: string; title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="panel" aria-labelledby={id}>
      <div className="panel-head"><h2 id={id}>{title}</h2>{aside}</div>
      <div className="panel-body">{children}</div>
    </section>
  );
}

/** Business intelligence: how the business is doing, as charts; each section shows only if the role may see it. */
export default function Insights() {
  const sales = useCan("acquisition", "view");
  const finance = useCan("finance", "view");
  const projects = useCan("projects", "view");
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: () => api<Dashboard>("/api/dashboard") });
  const leads = useQuery({ queryKey: ["leads"], queryFn: () => api<Lead[]>("/api/crm/leads"), enabled: sales });
  const opps = useQuery({ queryKey: ["opps"], queryFn: () => api<Opp[]>("/api/crm/opportunities"), enabled: sales });
  const fin = useQuery({ queryKey: ["fin", "overview"], queryFn: () => api<Overview>("/api/finance/overview"), enabled: finance });
  const pnl = useQuery({ queryKey: ["fin", "pnl"], queryFn: () => api<ProfitLoss>("/api/finance/profit-and-loss"), enabled: finance });
  const loading = dash.isLoading || (sales && (leads.isLoading || opps.isLoading)) || (finance && (fin.isLoading || pnl.isLoading));
  if (loading) return <Loading />;
  if (dash.error || !dash.data) return <LoadError message={(dash.error as Error)?.message ?? ""} />;

  const L = leads.data ?? [], O = opps.data ?? [];
  const won = O.filter((o) => o.stage === "won"), lost = O.filter((o) => o.stage === "lost");
  const winRate = won.length + lost.length ? Math.round((won.length / (won.length + lost.length)) * 100) : null;
  const worked = L.filter((l) => l.status !== "new");
  const qualifiedRate = worked.length ? Math.round((L.filter((l) => l.status === "qualified").length / worked.length) * 100) : null;
  const bySource = Object.values(L.reduce<Record<string, { key: string; label: string; n: number; kwp: number }>>((acc, l) => {
    const e = (acc[l.source] ??= { key: l.source, label: l.source_label, n: 0, kwp: 0 });
    e.n += 1; e.kwp += Number(l.estimated_kwp ?? 0);
    return acc;
  }, {})).sort((a, b) => b.n - a.n);
  const p = pnl.data;

  return (
    <div className="page page-wide">
      <div className="page-head">
        <div><h1>Business intelligence</h1><p>How sales, projects and money are trending. Every chart is built from live records; hover a chart for figures.</p></div>
      </div>

      <section className={`panel kpis kpis-${[sales, sales, finance && !!p, finance && !!fin.data].filter(Boolean).length}`} aria-label="Headline figures">
        {sales && <div className="kpi"><div className="kpi-label">Open pipeline</div><div className="kpi-value">{inrCompact(dash.data.kpis.pipeline_value ?? 0)}</div>
          <div className="kpi-sub">{inrCompact(dash.data.kpis.pipeline_weighted ?? 0)} weighted by win chance</div></div>}
        {sales && <div className="kpi"><div className="kpi-label">Win rate</div><div className="kpi-value">{winRate !== null ? `${winRate}%` : "–"}</div>
          <div className="kpi-sub">{won.length} won, {lost.length} lost{qualifiedRate ? ` · ${qualifiedRate}% of worked leads qualify` : ` · ${L.filter((l) => ["new", "contacted"].includes(l.status)).length} leads being worked`}</div></div>}
        {finance && p && <div className="kpi"><div className="kpi-label">Gross margin this year</div><div className="kpi-value">{p.gross_margin_pct ? `${p.gross_margin_pct}%` : "–"}</div>
          <div className="kpi-sub">{p.gross_profit !== null ? `${inrCompact(p.gross_profit)} on ${inrCompact(p.revenue)} revenue` : `On ${inrCompact(p.revenue)} revenue`}</div></div>}
        {finance && fin.data && <div className="kpi"><div className="kpi-label">Cash position</div><div className="kpi-value">{inrCompact(fin.data.cash.bank_balance)}</div>
          <div className="kpi-sub">{inrCompact(fin.data.receivables.total)} to collect · {inrCompact(fin.data.payables.total)} to pay</div></div>}
      </section>

      {sales && (
        <>
          <h2 className="section-h">Sales</h2>
          <div className="grid-2 even">
            <Panel id="bi-pipe" title="Pipeline by stage" aside={<Link className="aside" to="/app/crm">Open the pipeline</Link>}>
              <PipelineBars stages={dash.data.pipeline} />
            </Panel>
            <Panel id="bi-src" title="Where leads come from" aside={<span className="aside">{L.length} leads</span>}>
              <BarList label="Leads by source" rows={bySource.map((s) => ({ key: s.key, label: s.label, value: s.n, display: `${s.n} ${s.n === 1 ? "lead" : "leads"}`, sub: kwp(s.kwp) }))} />
            </Panel>
          </div>
        </>
      )}

      {finance && fin.data && p && (
        <>
          <h2 className="section-h">Money</h2>
          <div className="grid-2">
            <Panel id="bi-cash" title="Money in and out of the bank" aside={<Link className="aside" to="/app/finance">Open Finance</Link>}>
              <CashFlowChart months={fin.data.cash.months} />
            </Panel>
            <Panel id="bi-age" title="Customer payments, by how late" aside={<Link className="aside" to="/app/finance/receivables">Receivables</Link>}>
              <AgeingBars buckets={fin.data.receivables.buckets} />
            </Panel>
          </div>
          <div className="grid-2 even">
            <Panel id="bi-pm" title="Revenue and margin by project" aside={<span className="aside">Dark part is gross profit</span>}>
              <ProjectMarginBars rows={p.projects} />
            </Panel>
            {projects && dash.data.projects.some((x) => x.forecast_margin_pct !== null) ? (
              <Panel id="bi-fc" title="Project margins, budget against forecast" aside={<Link className="aside" to="/app/projects">All projects</Link>}>
                <MarginDumbbell projects={dash.data.projects.filter((x) => x.stage !== "handed_over")} floor={MARGIN_FLOOR} />
              </Panel>
            ) : <div />}
          </div>
        </>
      )}

      {!finance && projects && dash.data.projects.some((x) => x.forecast_margin_pct !== null) && (
        <>
          <h2 className="section-h">Projects</h2>
          <div className="grid-2">
            <Panel id="bi-fc2" title="Project margins, budget against forecast" aside={<Link className="aside" to="/app/projects">All projects</Link>}>
              <MarginDumbbell projects={dash.data.projects.filter((x) => x.stage !== "handed_over")} floor={MARGIN_FLOOR} />
            </Panel>
            <Panel id="bi-cap" title="Capacity by project stage">
              <BarList label="Capacity by project stage" color="#007a32" rows={Object.values(dash.data.projects.reduce<Record<string, { key: string; label: string; value: number; n: number }>>((acc, x) => {
                const e = (acc[x.stage] ??= { key: x.stage, label: x.stage.replace("_", " ").replace(/^./, (c) => c.toUpperCase()), value: 0, n: 0 });
                e.value += Number(x.capacity_kwp); e.n += 1; return acc;
              }, {})).map((r) => ({ key: r.key, label: r.label, value: r.value, display: kwp(r.value), sub: `${r.n} ${r.n === 1 ? "project" : "projects"}` }))} />
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}
