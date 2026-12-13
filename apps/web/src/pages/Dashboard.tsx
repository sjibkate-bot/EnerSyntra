import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { CheckIcon, SeverityIcon } from "../components/Brand";
import { MarginDumbbell, PipelineBars } from "../components/Charts";
import { api, session } from "../lib/api";
import { ago, eventLabel, inrCompact, dayMonth, kwp, pct } from "../lib/format";
import type { Dashboard as DashboardData } from "../lib/types";

const MARGIN_FLOOR = 12;

function greeting(): string {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export function Loading() {
  return (
    <div className="page" aria-busy="true">
      <div className="skeleton" style={{ height: 28, width: 260 }} />
      <div className="skeleton" style={{ height: 112, marginTop: 24 }} />
      <div className="skeleton" style={{ height: 320, marginTop: 20 }} />
    </div>
  );
}

export function LoadError({ message }: { message: string }) {
  return (
    <div className="page">
      <div className="panel empty" role="alert">
        <p><strong>This page could not load.</strong></p>
        <p style={{ marginTop: 6 }}>{message} Refresh the page to try again.</p>
      </div>
    </div>
  );
}

export default function Dashboard() {
  const { data, isLoading, error } = useQuery({ queryKey: ["dashboard"], queryFn: () => api<DashboardData>("/api/dashboard") });
  if (isLoading) return <Loading />;
  if (error || !data) return <LoadError message={(error as Error)?.message ?? ""} />;

  const k = data.kpis;
  const firstName = (session.user()?.name ?? data.user.name).split(" ")[0];
  const active = data.projects.filter((p) => p.stage !== "handed_over");
  const marginDrop = Number(k.forecast_margin_pct) - Number(k.budget_margin_pct);
  const today = new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long" }).format(new Date());

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{greeting()}, {firstName}</h1>
          <p>{today}. {k.projects_at_risk} {k.projects_at_risk === 1 ? "project is" : "projects are"} below the {MARGIN_FLOOR}% margin floor; {k.open_alerts} plant {k.open_alerts === 1 ? "alert is" : "alerts are"} open.</p>
        </div>
      </div>

      <section className="panel kpis" aria-label="Key figures">
        <div className="kpi">
          <div className="kpi-label">Open pipeline</div>
          <div className="kpi-value">{inrCompact(k.pipeline_value)}</div>
          <div className="kpi-sub">{inrCompact(k.pipeline_weighted)} weighted · {k.pipeline_count} opportunities</div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Projects in progress</div>
          <div className="kpi-value">{k.active_projects}</div>
          <div className="kpi-sub">{kwp(k.active_capacity_kwp)} under construction</div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Forecast gross margin</div>
          <div className="kpi-value">{pct(k.forecast_margin_pct)}</div>
          <div className="kpi-sub">
            <span className={marginDrop < 0 ? "delta-down" : undefined}>{marginDrop < 0 ? "▼" : "▲"} {Math.abs(marginDrop).toFixed(1)} pts</span>{" "}
            vs {pct(k.budget_margin_pct)} budget
          </div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Receivables outstanding</div>
          <div className="kpi-value">{inrCompact(k.receivables)}</div>
          <div className="kpi-sub">Bank balance {inrCompact(k.bank_balance)}</div>
        </div>
      </section>

      <div className="grid-2">
        <section className="panel" aria-labelledby="margins-h">
          <div className="panel-head">
            <h2 id="margins-h">Project margins, budget against forecast</h2>
            <Link to="/app/projects" className="aside">All projects</Link>
          </div>
          <div className="panel-body">
            <MarginDumbbell projects={active} floor={MARGIN_FLOOR} />
          </div>
        </section>

        <section className="panel" aria-labelledby="alerts-h">
          <div className="panel-head">
            <h2 id="alerts-h">Plant alerts</h2>
            <span className="aside">{Number(k.lost_kwh_today).toLocaleString("en-IN")} kWh lost today</span>
          </div>
          <div className="panel-body">
            <ul className="alert-list">
              {data.alerts.map((a) => (
                <li key={a.raised_at + a.device}>
                  <span className={`pill pill-${a.severity}`}><SeverityIcon severity={a.severity} />{a.severity === "critical" ? "Critical" : a.severity === "warning" ? "Warning" : "Info"}</span>
                  <span className="msg">{a.message}</span>
                  <span className="meta">{a.plant} · {a.device} · {ago(a.raised_at)}</span>
                </li>
              ))}
            </ul>
            <p style={{ marginTop: 12 }}><Link to="/app/energy" className="aside" style={{ fontSize: 13 }}>Open energy intelligence</Link></p>
          </div>
        </section>
      </div>

      <div className="grid-2 even">
        <section className="panel" aria-labelledby="pipe-h">
          <div className="panel-head">
            <h2 id="pipe-h">Open pipeline by stage</h2>
            <Link to="/app/crm" className="aside">All opportunities</Link>
          </div>
          <div className="panel-body">
            <PipelineBars stages={data.pipeline} />
          </div>
        </section>

        <section className="panel" aria-labelledby="ledger-h">
          <div className="panel-head">
            <h2 id="ledger-h">Latest ledger postings</h2>
            {data.ledger_balanced && <span className="status-ok"><CheckIcon />Ledger balanced</span>}
          </div>
          <div className="panel-body">
            <ul className="journal-list">
              {data.recent_journals.map((j) => (
                <li key={j.journal_id}>
                  <span className="jt">{eventLabel(j.event_type)}</span>
                  <span className="ja">{inrCompact(j.total)}</span>
                  <span className="jm">{j.journal_id} · {j.source_document} · {dayMonth(j.date)}</span>
                  <span className="jm" style={{ textAlign: "right" }}>{j.rule}</span>
                </li>
              ))}
            </ul>
            <p style={{ marginTop: 12 }}><Link to="/app/finance" className="aside" style={{ fontSize: 13 }}>Open the ledger</Link></p>
          </div>
        </section>
      </div>
    </div>
  );
}
