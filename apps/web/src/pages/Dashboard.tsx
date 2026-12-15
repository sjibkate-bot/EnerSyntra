import { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { CheckIcon, SeverityIcon } from "../components/Brand";
import { MarginDumbbell, PipelineBars } from "../components/Charts";
import { api, session } from "../lib/api";
import { ago, eventLabel, followUp, inrCompact, dayMonth, kwp, pct, todayIso } from "../lib/format";
import type { Lead } from "../lib/crm";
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
  const sec = data.sections;
  const firstName = (session.user()?.name ?? data.user.name).split(" ")[0];
  const active = data.projects.filter((p) => p.stage !== "handed_over");
  const marginDrop = Number(k.forecast_margin_pct) - Number(k.budget_margin_pct);
  const today = new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long" }).format(new Date());
  const summary = [
    sec.projects && k.projects_at_risk != null && `${k.projects_at_risk} ${k.projects_at_risk === 1 ? "project is" : "projects are"} below the ${MARGIN_FLOOR}% margin floor`,
    sec.energy && `${k.open_alerts} plant ${k.open_alerts === 1 ? "alert is" : "alerts are"} open`,
  ].filter(Boolean).join("; ");

  const tiles: ReactNode[] = [];
  if (sec.pipeline) tiles.push(
    <div className="kpi" key="pipe">
      <div className="kpi-label">Open pipeline</div>
      <div className="kpi-value">{inrCompact(k.pipeline_value ?? 0)}</div>
      <div className="kpi-sub">{inrCompact(k.pipeline_weighted ?? 0)} weighted · {k.pipeline_count} opportunities</div>
    </div>);
  if (sec.projects) tiles.push(
    <div className="kpi" key="proj">
      <div className="kpi-label">Projects in progress</div>
      <div className="kpi-value">{k.active_projects}</div>
      <div className="kpi-sub">{kwp(k.active_capacity_kwp ?? 0)} under construction</div>
    </div>);
  if (sec.projects && k.forecast_margin_pct != null) tiles.push(
    <div className="kpi" key="margin">
      <div className="kpi-label">Forecast gross margin</div>
      <div className="kpi-value">{pct(k.forecast_margin_pct ?? 0)}</div>
      <div className="kpi-sub">
        <span className={marginDrop < 0 ? "delta-down" : undefined}>{marginDrop < 0 ? "▼" : "▲"} {Math.abs(marginDrop).toFixed(1)} pts</span>{" "}
        vs {pct(k.budget_margin_pct ?? 0)} budget
      </div>
    </div>);
  if (sec.finance) tiles.push(
    <div className="kpi" key="fin">
      <div className="kpi-label">Receivables outstanding</div>
      <div className="kpi-value">{inrCompact(k.receivables ?? 0)}</div>
      <div className="kpi-sub">Bank balance {inrCompact(k.bank_balance ?? 0)}</div>
    </div>);
  if (sec.energy && !sec.projects) tiles.push(
    <div className="kpi" key="energy">
      <div className="kpi-label">Open plant alerts</div>
      <div className="kpi-value">{k.open_alerts}</div>
      <div className="kpi-sub">{Number(k.lost_kwh_today).toLocaleString("en-IN")} kWh lost today</div>
    </div>);

  const panels: ReactNode[] = [];
  if (sec.pipeline) panels.push(<FollowUps key="follow" />);
  if (sec.pipeline) panels.push(
    <section className="panel" aria-labelledby="pipe-h" key="pipe">
      <div className="panel-head">
        <h2 id="pipe-h">Open pipeline by stage</h2>
        <Link to="/app/crm" className="aside">All opportunities</Link>
      </div>
      <div className="panel-body">
        <PipelineBars stages={data.pipeline} />
      </div>
    </section>);
  if (sec.projects) panels.push(
    <section className="panel" aria-labelledby="margins-h" key="margins">
      <div className="panel-head">
        <h2 id="margins-h">Project margins, budget against forecast</h2>
        <Link to="/app/projects" className="aside">All projects</Link>
      </div>
      <div className="panel-body">
        <MarginDumbbell projects={active} floor={MARGIN_FLOOR} />
      </div>
    </section>);
  if (sec.energy) panels.push(
    <section className="panel" aria-labelledby="alerts-h" key="alerts">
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
    </section>);
  if (sec.finance) panels.push(
    <section className="panel" aria-labelledby="ledger-h" key="ledger">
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
    </section>);

  const rows: ReactNode[][] = [];
  for (let i = 0; i < panels.length; i += 2) rows.push(panels.slice(i, i + 2));

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{greeting()}, {firstName}</h1>
          <p>{today}.{summary ? ` ${summary.charAt(0).toUpperCase()}${summary.slice(1)}.` : ""}</p>
        </div>
      </div>

      {tiles.length > 0 && <section className={`panel kpis kpis-${tiles.length}`} aria-label="Key figures">{tiles}</section>}

      {rows.map((r, i) => <div key={i} className={`grid-2 even${r.length === 1 ? " lone" : ""}`}>{r}</div>)}
      {tiles.length === 0 && panels.length === 0 && (
        <div className="panel empty">Your role does not include any modules with a home summary yet. Use the menu to open what you can see.</div>
      )}
    </div>
  );
}

/** Leads whose follow-up is due today or overdue: the salesperson's own, or everyone's for those who manage the team. */
function FollowUps() {
  const me = session.user();
  const q = useQuery({ queryKey: ["leads"], queryFn: () => api<Lead[]>("/api/crm/leads") });
  const mineOnly = !!me && !me.is_admin && me.access?.acquisition === "edit";
  const due = (q.data ?? [])
    .filter((l) => ["new", "contacted"].includes(l.status) && l.next_follow_up_on && l.next_follow_up_on <= todayIso())
    .filter((l) => !mineOnly || l.owner === me?.name)
    .sort((a, b) => (a.next_follow_up_on ?? "").localeCompare(b.next_follow_up_on ?? ""));
  const fresh = (q.data ?? []).filter((l) => l.status === "new" && (!mineOnly || l.owner === me?.name)).length;
  return (
    <section className="panel" aria-labelledby="follow-h">
      <div className="panel-head">
        <h2 id="follow-h">{mineOnly ? "Your follow-ups" : "Follow-ups due"}</h2>
        <Link to="/app/crm/leads" className="aside">All leads</Link>
      </div>
      <div className="panel-body">
        {q.isLoading ? <div className="skeleton" style={{ height: 80 }} /> : due.length === 0 ? (
          <p className="muted">Nothing due today.{fresh ? ` ${fresh} new ${fresh === 1 ? "lead is" : "leads are"} waiting for a first call.` : ""}</p>
        ) : (
          <ul className="follow-list">
            {due.map((l) => {
              const f = followUp(l.next_follow_up_on!);
              return (
                <li key={l.id}>
                  <Link to={`/app/crm/leads/${l.id}`} className="row-link">{l.company_name}</Link>
                  <span className={`follow-when${f.overdue ? " overdue" : ""}`}>{f.overdue ? f.text.replace("Follow-up overdue since", "Overdue since") : "Today"}</span>
                  <span className="meta">{l.phone ?? l.email}{mineOnly ? "" : ` · ${l.owner}`}</span>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}
