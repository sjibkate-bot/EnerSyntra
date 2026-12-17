import { useMemo, useState } from "react";
import { NavLink, Navigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BiChart } from "../components/BiChart";
import { DrillDrawer } from "../components/DrillDrawer";
import { api } from "../lib/api";
import { useCan, useMe } from "../lib/access";
import { HUES, exportCharts, exportStamp, fmt, type BiRow, type ChartDef, type Drill, type DrillColumn } from "../lib/bi";
import type { Lead, Opp } from "../lib/crm";
import type { FinDoc, Overview, Payables, ProfitLoss, Receivables } from "../lib/finance";
import type { Dashboard, Project } from "../lib/types";
import type { Plan } from "../lib/execution";
import { inrCompact } from "../lib/format";
import { printLight } from "../lib/theme";
import { LoadError, Loading } from "./Dashboard";

type Tab = "overview" | "sales" | "projects" | "finance";
const TAB_LABEL: Record<Tab, string> = { overview: "Overview", sales: "Sales", projects: "Projects", finance: "Finance" };
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const monthLabel = (iso: string) => `${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(2, 4)}`;
const stageLabel = (s: string) => s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
const n = (v: string | number | null | undefined) => (v === null || v === undefined || v === "" ? null : Number(v));
const BUCKETS: [string, string][] = [["not_due", "Not due yet"], ["d1_30", "1–30 days late"], ["d31_60", "31–60 days late"], ["d61_90", "61–90 days late"], ["d90", "Over 90 days late"]];
const bucketOf = (d: FinDoc) => (d.days_late <= 0 ? "not_due" : d.days_late <= 30 ? "d1_30" : d.days_late <= 60 ? "d31_60" : d.days_late <= 90 ? "d61_90" : "d90");

// ---- drill-down columns ------------------------------------------------------------------------

const OPP_COLS: DrillColumn<Opp>[] = [
  { label: "Opportunity", value: (o) => o.title, link: (o) => `/app/crm/opportunities/${o.id}` },
  { label: "Customer", value: (o) => o.customer },
  { label: "Stage", value: (o) => o.stage_label },
  { label: "Owner", value: (o) => o.owner },
  { label: "Capacity", kind: "kwp", value: (o) => n(o.capacity_kwp) },
  { label: "Value", kind: "money", value: (o) => n(o.value) },
  { label: "Win chance", kind: "pct", value: (o) => o.probability },
  { label: "Expected close", kind: "date", value: (o) => o.expected_close },
];
const LEAD_COLS: DrillColumn<Lead>[] = [
  { label: "Lead", value: (l) => l.company_name || l.contact_name, link: (l) => `/app/crm/leads/${l.id}` },
  { label: "Contact", value: (l) => l.contact_name },
  { label: "City", value: (l) => l.city },
  { label: "Source", value: (l) => l.source_label },
  { label: "Status", value: (l) => stageLabel(l.status) },
  { label: "Owner", value: (l) => l.owner },
  { label: "Estimated", kind: "kwp", value: (l) => n(l.estimated_kwp) },
  { label: "Created", kind: "date", value: (l) => l.created_at.slice(0, 10) },
];
const PROJECT_COLS: DrillColumn<Project>[] = [
  { label: "Project", value: (p) => `${p.code} ${p.name}`, link: (p) => `/app/projects/${p.code}` },
  { label: "Customer", value: (p) => p.customer },
  { label: "Stage", value: (p) => stageLabel(p.stage) },
  { label: "Capacity", kind: "kwp", value: (p) => n(p.capacity_kwp) },
  { label: "Contract value", kind: "money", value: (p) => n(p.contract_value) },
  { label: "Plan done", kind: "pct", value: (p) => (p.plan ? p.plan.pct : null) },
  { label: "Target commissioning", kind: "date", value: (p) => p.target_commissioning },
];
const docCols = (page: "receivables" | "payables"): DrillColumn<FinDoc>[] => [
  { label: page === "receivables" ? "Invoice" : "Bill", value: (d) => d.number, link: (d) => `/app/finance/${page}?doc=${d.id}` },
  { label: page === "receivables" ? "Customer" : "Supplier", value: (d) => d.counterparty },
  { label: "Project", value: (d) => d.project ?? "" },
  { label: "Date", kind: "date", value: (d) => d.date },
  { label: "Due", kind: "date", value: (d) => d.due_date },
  { label: "Total", kind: "money", value: (d) => n(d.total) },
  { label: "Outstanding", kind: "money", value: (d) => n(d.outstanding) },
  { label: "Status", value: (d) => d.status_label },
];
type Move = { date: string; what: string; document: string; document_id: string | null; project: string | null; counterparty: string | null; description: string | null; bank: string; direction: "in" | "out"; amount: string };
const MOVE_COLS: DrillColumn<Move>[] = [
  { label: "Date", kind: "date", value: (m) => m.date },
  { label: "What", value: (m) => m.what },
  { label: "Document", value: (m) => m.document, link: (m) => (m.document_id ? `/app/finance/${m.what.toLowerCase().includes("payment") || m.direction === "out" ? "payables" : "receivables"}?doc=${m.document_id}` : null) },
  { label: "Party", value: (m) => m.counterparty ?? "" },
  { label: "Project", value: (m) => m.project ?? "" },
  { label: "Bank", value: (m) => m.bank },
  { label: "Money in", kind: "money", value: (m) => (m.direction === "in" ? n(m.amount) : null) },
  { label: "Money out", kind: "money", value: (m) => (m.direction === "out" ? n(m.amount) : null) },
];
type TaskRow = Plan["tasks"][number];
const TASK_COLS: DrillColumn<TaskRow>[] = [
  { label: "Task", value: (t) => t.name },
  { label: "Phase", value: (t) => t.phase },
  { label: "Owner", value: (t) => t.owner_role },
  { label: "Start", kind: "date", value: (t) => t.start },
  { label: "Finish", kind: "date", value: (t) => t.finish },
  { label: "Status", value: (t) => (t.late && t.status !== "done" ? `${t.status_label}, late` : t.status_label) },
  { label: "Done", kind: "pct", value: (t) => t.pct },
];
type Fact = { what: string; value: string | number | null; kind: "money" | "pct" | "text" };
const FACT_COLS: DrillColumn<Fact>[] = [
  { label: "Figure", value: (f) => f.what },
  { label: "Value", value: (f) => fmt(f.kind, f.value) },
];

/** Business intelligence, module by module. Every chart can be shown as bar, line, donut or table where that suits the data,
 *  and any part of a chart opens the records behind it. Export follows the role's permission. */
export default function Insights() {
  const { tab = "overview" } = useParams();
  const me = useMe().data;
  const qc = useQueryClient();
  const sales = useCan("acquisition", "view");
  const finance = useCan("finance", "view");
  const projects = useCan("projects", "view");
  const tabs = (["overview", "sales", "projects", "finance"] as Tab[]).filter((t) => t === "overview" || (t === "sales" ? sales : t === "projects" ? projects : finance));
  const current = (tabs.includes(tab as Tab) ? tab : null) as Tab | null;
  const canExport = !!me?.can_export;
  const stamp = exportStamp(me?.name ?? "", me?.tenant ?? "");
  const [drill, setDrill] = useState<Drill | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const need = (t: Tab) => current === t || current === "overview";
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: () => api<Dashboard>("/api/dashboard") });
  const leads = useQuery({ queryKey: ["leads"], queryFn: () => api<Lead[]>("/api/crm/leads"), enabled: sales && need("sales") });
  const opps = useQuery({ queryKey: ["opps"], queryFn: () => api<Opp[]>("/api/crm/opportunities"), enabled: sales && need("sales") });
  const projs = useQuery({ queryKey: ["projects"], queryFn: () => api<Project[]>("/api/projects"), enabled: projects && need("projects") });
  const fin = useQuery({ queryKey: ["fin", "overview"], queryFn: () => api<Overview>("/api/finance/overview"), enabled: finance && need("finance") });
  const pnl = useQuery({ queryKey: ["fin", "pnl"], queryFn: () => api<ProfitLoss>("/api/finance/profit-and-loss"), enabled: finance && need("finance") });
  const recv = useQuery({ queryKey: ["fin", "receivables"], queryFn: () => api<Receivables>("/api/finance/receivables"), enabled: finance && current === "finance" });
  const pay = useQuery({ queryKey: ["fin", "payables"], queryFn: () => api<Payables>("/api/finance/payables"), enabled: finance && current === "finance" });

  const fetchRecv = () => qc.fetchQuery({ queryKey: ["fin", "receivables"], queryFn: () => api<Receivables>("/api/finance/receivables") });
  const fetchOpps = () => qc.fetchQuery({ queryKey: ["opps"], queryFn: () => api<Opp[]>("/api/crm/opportunities") });

  const charts = useMemo(() => {
    const out: Record<Tab, ChartDef[]> = { overview: [], sales: [], projects: [], finance: [] };
    const L = leads.data ?? [], O = opps.data ?? [], P = projs.data ?? [];

    // ---- Sales
    if (sales && leads.data && opps.data && dash.data) {
      const open = O.filter((o) => o.stage !== "won" && o.stage !== "lost");
      const pipeline: ChartDef = {
        id: "sales-stage", title: "Open pipeline by stage", kinds: ["bar", "donut", "table"],
        series: [{ key: "value", label: "Value", kind: "money", color: HUES[1] }, { key: "count", label: "Opportunities", kind: "count", color: HUES[0] }],
        rows: dash.data.pipeline.map((s) => ({ key: s.stage, label: O.find((o) => o.stage === s.stage)?.stage_label ?? stageLabel(s.stage), values: { value: Number(s.value), count: s.count } })),
        drill: (r) => ({ title: `${r.label}: opportunities`, summary: `${fmt("money", r.values.value)} open`, columns: OPP_COLS,
                         load: async () => (await fetchOpps()).filter((o) => o.stage === r.key) }),
        link: { to: "/app/crm", label: "Open the pipeline" },
      };
      const bySource = group(L, (l) => l.source, (l) => l.source_label);
      const months = lastMonths(12);
      out.sales = [
        pipeline,
        { id: "sales-owner", title: "Open pipeline by salesperson", kinds: ["bar", "donut", "table"],
          series: [{ key: "value", label: "Value", kind: "money", color: HUES[1] }, { key: "weighted", label: "Weighted by win chance", kind: "money", color: HUES[0] }],
          rows: group(open, (o) => o.owner, (o) => o.owner).map((g) => ({ key: g.key, label: g.label, values: { value: sum(g.items, (o) => o.value), weighted: sum(g.items, (o) => o.weighted_value) }, sub: `${g.items.length} open` })),
          drill: (r) => ({ title: `${r.label}: open opportunities`, columns: OPP_COLS, load: () => open.filter((o) => o.owner === r.key) }) },
        { id: "sales-source", title: "Where leads come from", kinds: ["bar", "donut", "table"],
          series: [{ key: "count", label: "Leads", kind: "count", color: HUES[0] }, { key: "kwp", label: "Estimated capacity", kind: "kwp", color: HUES[2] }],
          rows: bySource.map((g) => ({ key: g.key, label: g.label, values: { count: g.items.length, kwp: sum(g.items, (l) => l.estimated_kwp) } })),
          drill: (r) => ({ title: `Leads from ${r.label.toLowerCase()}`, columns: LEAD_COLS, load: () => L.filter((l) => l.source === r.key) }) },
        { id: "sales-leads-month", title: "New leads by month", kinds: ["bar", "line", "table"], time: true,
          series: [{ key: "count", label: "New leads", kind: "count", color: HUES[0] }, { key: "qualified", label: "Qualified so far", kind: "count", color: HUES[1] }],
          rows: months.map((m) => { const ls = L.filter((l) => l.created_at.slice(0, 7) === m); return { key: m, label: monthLabel(m), values: { count: ls.length, qualified: ls.filter((l) => l.status === "qualified").length } }; }),
          drill: (r) => ({ title: `Leads created in ${r.label}`, columns: LEAD_COLS, load: () => L.filter((l) => l.created_at.slice(0, 7) === r.key) }) },
        { id: "sales-segment", title: "Open pipeline by segment", kinds: ["donut", "bar", "table"],
          series: [{ key: "value", label: "Value", kind: "money", color: HUES[1] }, { key: "kwp", label: "Capacity", kind: "kwp", color: HUES[2] }],
          rows: group(open, (o) => o.segment, (o) => stageLabel(o.segment)).map((g) => ({ key: g.key, label: g.label, values: { value: sum(g.items, (o) => o.value), kwp: sum(g.items, (o) => o.capacity_kwp) } })),
          drill: (r) => ({ title: `${r.label}: open opportunities`, columns: OPP_COLS, load: () => open.filter((o) => o.segment === r.key) }) },
      ];
      out.overview.push(pipeline);
    }

    // ---- Projects
    if (projects && projs.data) {
      const live = P.filter((p) => p.stage !== "handed_over");
      const byStage: ChartDef = {
        id: "proj-stage", title: "Capacity by project stage", kinds: ["bar", "donut", "table"],
        series: [{ key: "kwp", label: "Capacity", kind: "kwp", color: HUES[1] }, { key: "count", label: "Projects", kind: "count", color: HUES[0] }],
        rows: group(P, (p) => p.stage, (p) => stageLabel(p.stage)).map((g) => ({ key: g.key, label: g.label, values: { kwp: sum(g.items, (p) => p.capacity_kwp), count: g.items.length } })),
        drill: (r) => ({ title: `Projects in ${r.label.toLowerCase()}`, columns: PROJECT_COLS, load: () => P.filter((p) => p.stage === r.key) }),
        link: { to: "/app/projects", label: "All projects" },
      };
      const projectDrill = (r: BiRow): Drill => {
        const p = P.find((x) => x.code === r.key)!;
        return { title: `${p.code} ${p.name}`, summary: p.customer, columns: FACT_COLS, load: () => projectFacts(p) };
      };
      out.projects = [
        byStage,
        { id: "proj-progress", title: "Plan progress by project", kinds: ["bar", "table"],
          series: [{ key: "pct", label: "Done", kind: "pct", color: HUES[1] }],
          rows: P.filter((p) => p.plan).map((p) => ({ key: p.code, label: `${p.code} ${p.name}`,
            values: { pct: p.plan!.pct },
            sub: p.plan!.status === "draft" ? "Draft, awaiting approval" : [p.plan!.blocked ? `${p.plan!.blocked} blocked` : "", p.plan!.late ? `${p.plan!.late} late` : ""].filter(Boolean).join(" · ") || undefined })),
          drill: (r) => ({ title: `${r.label}: plan tasks`, summary: `${fmt("pct", r.values.pct)} done`, columns: TASK_COLS,
                           load: async () => (await api<Plan>(`/api/execution/projects/${r.key}/plan`)).tasks }),
          note: "Projects without a plan are not shown." },
        { id: "proj-billing", title: "Contract, billed and collected", kinds: ["bar", "table"],
          series: [{ key: "contract", label: "Contract", kind: "money", color: HUES[0] }, { key: "billed", label: "Billed", kind: "money", color: HUES[2] }, { key: "collected", label: "Collected", kind: "money", color: HUES[1] }],
          rows: live.map((p) => ({ key: p.code, label: `${p.code} ${p.name}`, values: { contract: n(p.contract_value), billed: n(p.billed), collected: n(p.collected) } })),
          drill: projectDrill },
        ...(live.some((p) => p.forecast_margin_pct !== null) ? [{
          id: "proj-margin", title: "Margin: budget against forecast", kinds: ["bar", "table"],
          series: [{ key: "budget", label: "Budget margin", kind: "pct", color: HUES[7] }, { key: "forecast", label: "Forecast margin", kind: "pct", color: HUES[1] }],
          rows: live.filter((p) => p.forecast_margin_pct !== null).map((p) => ({ key: p.code, label: `${p.code} ${p.name}`, values: { budget: n(p.budget_margin_pct), forecast: n(p.forecast_margin_pct) }, sub: p.at_risk ? "At risk" : undefined })),
          drill: projectDrill } as ChartDef] : []),
      ];
      out.overview.push(byStage);
    }

    // ---- Finance
    if (finance && fin.data && pnl.data) {
      const cash: ChartDef = {
        id: "fin-cash", title: "Money in and out of the bank", kinds: ["bar", "line", "table"], time: true,
        series: [{ key: "in", label: "Money in", kind: "money", color: HUES[1] }, { key: "out", label: "Money out", kind: "money", color: HUES[0] }, { key: "net", label: "Net", kind: "money", color: HUES[2] }],
        rows: fin.data.cash.months.map((m) => ({ key: m.month.slice(0, 7), label: monthLabel(m.month), values: { in: n(m.in), out: n(m.out), net: n(m.net) } })),
        drill: (r) => ({ title: `Bank entries in ${r.label}`, summary: `${fmt("money", r.values.in)} in, ${fmt("money", r.values.out)} out`, columns: MOVE_COLS,
                         load: () => api<Move[]>(`/api/finance/cash/movements?month=${r.key}`) }),
        link: { to: "/app/finance", label: "Open Finance" },
      };
      const p = pnl.data;
      out.finance = [
        cash,
        { id: "fin-recv-age", title: "Customer payments, by how late", kinds: ["bar", "donut", "table"],
          series: [{ key: "amount", label: "Outstanding", kind: "money", color: HUES[0] }, { key: "count", label: "Invoices", kind: "count", color: HUES[2] }],
          rows: fin.data.receivables.buckets.map((b) => ({ key: b.key, label: b.label, values: { amount: n(b.amount), count: b.count } })),
          drill: (r) => ({ title: `Invoices: ${r.label.toLowerCase()}`, columns: docCols("receivables"),
                           load: async () => (await fetchRecv()).invoices.filter((d) => Number(d.outstanding) > 0 && bucketOf(d) === r.key) }),
          link: { to: "/app/finance/receivables", label: "Receivables" } },
        ...(recv.data ? [{
          id: "fin-recv-customer", title: "Outstanding by customer", kinds: ["bar", "donut", "table"],
          series: [{ key: "outstanding", label: "Outstanding", kind: "money", color: HUES[0] }, { key: "overdue", label: "Overdue", kind: "money", color: HUES[6] }],
          rows: recv.data.summary.by_customer.map((c) => ({ key: c.name, label: c.name, values: { outstanding: n(c.outstanding), overdue: n(c.overdue) }, sub: `${c.documents} open` })),
          drill: (r: BiRow) => ({ title: `${r.label}: open invoices`, columns: docCols("receivables"),
                                  load: () => recv.data!.invoices.filter((d) => d.counterparty === r.key && Number(d.outstanding) > 0) }) } as ChartDef] : []),
        ...(pay.data ? [{
          id: "fin-pay-age", title: "Supplier bills, by how late", kinds: ["bar", "donut", "table"],
          series: [{ key: "amount", label: "To pay", kind: "money", color: HUES[3] }, { key: "count", label: "Bills", kind: "count", color: HUES[2] }],
          rows: BUCKETS.map(([k, label]) => { const ds = pay.data!.bills.filter((d) => Number(d.outstanding) > 0 && bucketOf(d) === k); return { key: k, label, values: { amount: sum(ds, (d) => d.outstanding), count: ds.length } }; }),
          drill: (r: BiRow) => ({ title: `Bills: ${r.label.toLowerCase()}`, columns: docCols("payables"),
                                  load: () => pay.data!.bills.filter((d) => Number(d.outstanding) > 0 && bucketOf(d) === r.key) }),
          link: { to: "/app/finance/payables", label: "Payables" } } as ChartDef] : []),
        { id: "fin-project-pnl", title: "Revenue and gross profit by project, this financial year", kinds: ["bar", "donut", "table"],
          series: [{ key: "revenue", label: "Revenue", kind: "money", color: HUES[0] },
                   ...(p.gross_profit !== null ? [{ key: "profit", label: "Gross profit", kind: "money" as const, color: HUES[1] }] : []),
                   ...(p.projects.some((x) => x.gross_margin_pct !== null) ? [{ key: "margin", label: "Margin", kind: "pct" as const, color: HUES[2] }] : [])],
          rows: p.projects.map((x) => ({ key: x.project ?? "", label: x.project ? `${x.project} ${x.project_name}` : x.name, values: { revenue: n(x.revenue), profit: n(x.gross_profit), margin: n(x.gross_margin_pct) } })),
          drill: (r) => (r.key ? { title: `${r.label}: invoices`, columns: docCols("receivables"),
                                   load: async () => (await fetchRecv()).invoices.filter((d) => d.project === r.key) } : null),
          note: p.visibility === "prices" ? "Costs and margins are hidden for your role." : p.visibility === "margin" ? "Costs are hidden for your role." : undefined,
          link: { to: "/app/finance/profit-and-loss", label: "Profit and loss" } },
      ];
      out.overview.push(cash);
    }
    return out;
  }, [sales, projects, finance, leads.data, opps.data, projs.data, fin.data, pnl.data, recv.data, pay.data, dash.data]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!current) return <Navigate to="/app/insights" replace />;
  const loading = dash.isLoading || leads.isLoading || opps.isLoading || projs.isLoading || fin.isLoading || pnl.isLoading;
  if (loading) return <Loading />;
  if (dash.error || !dash.data) return <LoadError message={(dash.error as Error)?.message ?? ""} />;
  const shown = charts[current];

  async function excel() {
    setBusy(true); setError(null);
    try { await exportCharts(shown, `Business intelligence ${TAB_LABEL[current!]}`, stamp); }
    catch { setError("The Excel file could not be made. Try again."); }
    finally { setBusy(false); }
  }

  return (
    <div className={`page page-wide bi-page${canExport ? "" : " bi-no-print"}`}>
      <div className="print-only bi-print-head"><strong>{me?.tenant}</strong> · Business intelligence: {TAB_LABEL[current]}<br /><small>{stamp}</small></div>
      <div className="page-head">
        <div><h1>Business intelligence</h1><p>How each part of the business is doing, from live records. Choose how to see each chart, and select any part of it to see the records behind it.</p></div>
        {canExport && (
          <div className="head-actions no-print">
            <button className="btn btn-ghost" onClick={excel} disabled={busy || shown.length === 0}>{busy ? "Preparing…" : "Export to Excel"}</button>
            <button className="btn btn-ghost" onClick={() => printLight()} disabled={shown.length === 0}>Save as PDF</button>
          </div>
        )}
      </div>
      <nav className="tabs no-print" aria-label="Business intelligence by module">
        {tabs.map((t) => <NavLink key={t} to={t === "overview" ? "/app/insights" : `/app/insights/${t}`} end>{TAB_LABEL[t]}</NavLink>)}
      </nav>
      {error && <div className="form-error" role="alert">{error}</div>}

      {current === "overview" && <Kpis dash={dash.data} opps={opps.data} pnl={pnl.data} fin={fin.data} onDrill={setDrill} sales={sales} finance={finance} />}

      {shown.length === 0 ? <p className="empty">Nothing to show for your role here yet.</p> : (
        <div className="bi-grid">
          {shown.map((c) => <BiChart key={c.id} def={c} onDrill={setDrill} />)}
        </div>
      )}
      {!canExport && <p className="fine no-print">Exporting to Excel or PDF is turned off for your role. Ask your administrator if you need it.</p>}
      {drill && <DrillDrawer drill={drill} onClose={() => setDrill(null)} canExport={canExport} stamp={stamp} />}
    </div>
  );
}

function Kpis({ dash, opps, pnl, fin, onDrill, sales, finance }: {
  dash: Dashboard; opps?: Opp[]; pnl?: ProfitLoss; fin?: Overview; onDrill: (d: Drill) => void; sales: boolean; finance: boolean;
}) {
  const O = opps ?? [];
  const won = O.filter((o) => o.stage === "won"), lost = O.filter((o) => o.stage === "lost");
  const winRate = won.length + lost.length ? Math.round((won.length / (won.length + lost.length)) * 100) : null;
  const items = [
    sales && { label: "Open pipeline", value: inrCompact(dash.kpis.pipeline_value ?? 0), sub: `${inrCompact(dash.kpis.pipeline_weighted ?? 0)} weighted by win chance`,
      drill: { title: "Open opportunities", columns: OPP_COLS, load: () => O.filter((o) => o.stage !== "won" && o.stage !== "lost") } as Drill },
    sales && { label: "Win rate", value: winRate !== null ? `${winRate}%` : "–", sub: `${won.length} won, ${lost.length} lost`,
      drill: { title: "Won and lost opportunities", columns: [...OPP_COLS.slice(0, 6), { label: "Reason lost", value: (o: Opp) => o.lost_reason ?? "" }], load: () => [...won, ...lost] } as Drill },
    finance && pnl && { label: "Gross margin this year", value: pnl.gross_margin_pct ? `${pnl.gross_margin_pct}%` : "–",
      sub: pnl.gross_profit !== null ? `${inrCompact(pnl.gross_profit)} on ${inrCompact(pnl.revenue)} revenue` : `On ${inrCompact(pnl.revenue)} revenue`,
      drill: { title: "Profit and loss by project, this financial year", columns: [
        { label: "Project", value: (x: ProfitLoss["projects"][number]) => (x.project ? `${x.project} ${x.project_name}` : x.name), link: (x: ProfitLoss["projects"][number]) => (x.project ? `/app/projects/${x.project}` : null) },
        { label: "Revenue", kind: "money", value: (x: ProfitLoss["projects"][number]) => n(x.revenue) },
        { label: "Cost of sales", kind: "money", value: (x: ProfitLoss["projects"][number]) => n(x.cost_of_sales) },
        { label: "Gross profit", kind: "money", value: (x: ProfitLoss["projects"][number]) => n(x.gross_profit) },
        { label: "Margin", kind: "pct", value: (x: ProfitLoss["projects"][number]) => n(x.gross_margin_pct) },
      ], load: () => pnl.projects } as Drill },
    finance && fin && { label: "Cash position", value: inrCompact(fin.cash.bank_balance), sub: `${inrCompact(fin.receivables.total)} to collect · ${inrCompact(fin.payables.total)} to pay`,
      drill: { title: "Latest bank entries", columns: MOVE_COLS.filter((c) => c.label !== "Bank" && c.label !== "Project"),
               load: () => fin.cash.recent.map((m) => ({ ...m, document_id: null, project: null, bank: "" })) } as Drill },
  ].filter(Boolean) as { label: string; value: string; sub: string; drill: Drill }[];
  if (!items.length) return null;
  return (
    <section className={`panel kpis kpis-${items.length} bi-kpis`} aria-label="Headline figures">
      {items.map((k) => (
        <button key={k.label} className="kpi kpi-btn" onClick={() => onDrill(k.drill)} aria-label={`${k.label}: ${k.value}. Show the records`}>
          <div className="kpi-label">{k.label}</div><div className="kpi-value">{k.value}</div><div className="kpi-sub">{k.sub}</div>
        </button>
      ))}
    </section>
  );
}

function projectFacts(p: Project): Fact[] {
  const f: Fact[] = [
    { what: "Contract value", value: n(p.contract_value), kind: "money" },
    { what: "Billed", value: n(p.billed), kind: "money" },
    { what: "Collected", value: n(p.collected), kind: "money" },
    { what: "To collect", value: n(p.receivable), kind: "money" },
  ];
  if (p.budget_cost !== null) f.push({ what: "Budget cost", value: n(p.budget_cost), kind: "money" }, { what: "Actual cost so far", value: n(p.actual_cost), kind: "money" },
    { what: "Committed (ordered, not yet billed)", value: n(p.committed_cost), kind: "money" }, { what: "Forecast final cost", value: n(p.eac), kind: "money" });
  if (p.budget_margin_pct !== null) f.push({ what: "Budget margin", value: n(p.budget_margin_pct), kind: "pct" }, { what: "Forecast margin", value: n(p.forecast_margin_pct), kind: "pct" });
  if (p.plan) f.push({ what: "Plan", value: p.plan.status === "draft" ? "Draft, awaiting approval" : `${p.plan.pct}% done`, kind: "text" });
  return f;
}

function group<T>(items: T[], key: (t: T) => string, label: (t: T) => string) {
  const m = new Map<string, { key: string; label: string; items: T[] }>();
  for (const it of items) {
    const k = key(it) || "unknown";
    if (!m.has(k)) m.set(k, { key: k, label: label(it) || "Not set", items: [] });
    m.get(k)!.items.push(it);
  }
  return [...m.values()].sort((a, b) => b.items.length - a.items.length);
}
function sum<T>(items: T[], v: (t: T) => string | number | null | undefined) { return items.reduce((a, t) => a + Number(v(t) ?? 0), 0); }
function lastMonths(count: number): string[] {
  const d = new Date(); const out: string[] = [];
  for (let i = count - 1; i >= 0; i--) { const x = new Date(d.getFullYear(), d.getMonth() - i, 1); out.push(`${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}`); }
  return out;
}
