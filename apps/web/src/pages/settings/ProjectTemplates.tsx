import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { CheckIcon } from "../../components/Brand";
import { ApiError, api } from "../../lib/api";
import { LINK_LABEL, OWNER_ROLES, useTemplates, type LinkType, type Template, type TemplateTask } from "../../lib/execution";
import { ago } from "../../lib/format";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

const SUMMARY = "Plan templates for project execution: phases, tasks, durations in working days, how tasks depend on each other, and which tasks trigger billing. Saving makes a new version; plans already drawn up keep the version they came from.";

export default function ProjectTemplates() {
  const { id } = useParams();
  return id ? <TemplateEditor id={id} /> : <TemplateList />;
}

function TemplateList() {
  const q = useTemplates();
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  return (
    <div className="page">
      <SettingsHeader title="Settings" summary={SUMMARY} action={<Link className="btn btn-primary" to="/app/settings/project-templates/new">New template</Link>} />
      <section className="panel" aria-labelledby="pt-h">
        <div className="panel-head"><h2 id="pt-h">Project templates</h2><span className="aside">{q.data.length}</span></div>
        <div className="panel-body">
          <ul className="tpl-list">
            {q.data.map((t) => (
              <li key={t.id}>
                <div>
                  <Link to={`/app/settings/project-templates/${t.id}`}><strong>{t.name}</strong></Link> <span className="muted">version {t.version}</span>
                  <div className="muted">{t.description}</div>
                  <div className="muted">{t.task_count} tasks in {t.phases.length} phases · {t.working_days} working days end to end · {t.billing_points} billing points · saved {ago(t.updated_at)}</div>
                </div>
                <Link className="btn btn-ghost btn-small" to={`/app/settings/project-templates/${t.id}`}>Edit</Link>
              </li>
            ))}
          </ul>
        </div>
      </section>
    </div>
  );
}

type Row = TemplateTask & { key: string };

function TemplateEditor({ id }: { id: string }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const isNew = id === "new";
  const q = useQuery({ queryKey: ["exec", "template", id], queryFn: () => api<Template>(`/api/execution/templates/${id}`), enabled: !isNew });
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  useEffect(() => {
    if (isNew && !rows) setRows([{ key: "n1", phase: "Engineering", name: "", duration: 5, links: [], owner_role: "Projects", billing: false }]);
    if (q.data && !rows) {
      setName(q.data.name); setDesc(q.data.description);
      setRows(q.data.tasks.map((t, i) => ({ ...t, key: t.key ?? `t${i + 1}`, links: t.links.map((l) => ({ ...l })) })));
    }
  }, [q.data, rows, isNew]);

  const save = useMutation({
    mutationFn: () => api<Template>("/api/execution/templates", {
      method: "POST", body: JSON.stringify({ key: isNew ? undefined : q.data!.key, name, description: desc, tasks: rows }),
    }),
    onSuccess: (d) => {
      qc.invalidateQueries({ queryKey: ["exec"] });
      qc.invalidateQueries({ queryKey: ["settings", "audit"] });
      setSaved(`Saved as version ${d.version}. New plans use it; plans already drawn up keep their version.`);
      setRows(null);
      navigate(`/app/settings/project-templates/${d.id}`, { replace: true });
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The template could not be saved. Try again."),
  });

  if ((!isNew && q.isLoading) || !rows) return <Loading />;
  if (!isNew && (q.error || !q.data)) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const edit = (fn: (r: Row[]) => void) => { setSaved(null); setError(null); setRows((x) => { const c = structuredClone(x!); fn(c); return c; }); };
  const nextKey = () => { let n = rows.length + 1; while (rows.some((r) => r.key === `n${n}`)) n++; return `n${n}`; };
  const phases = [...new Set(rows.map((r) => r.phase).filter(Boolean))];
  const label = (k: string) => rows.find((r) => r.key === k)?.name || "(unnamed task)";

  return (
    <div className="page">
      <SettingsHeader title="Settings" summary={SUMMARY} />
      <Link to="/app/settings/project-templates" className="back-link">← All templates</Link>
      {saved && <div className="notice" role="status"><CheckIcon />{saved}</div>}
      <section className="panel">
        <div className="panel-body form-grid">
          <label className="field"><span className="field-label">Template name</span><input value={name} onChange={(e) => { setName(e.target.value); setSaved(null); }} /></label>
          <label className="field"><span className="field-label">When to use it</span><input value={desc} placeholder="For example: Factory rooftop with net metering" onChange={(e) => { setDesc(e.target.value); setSaved(null); }} /></label>
        </div>
      </section>
      <section className="panel" aria-labelledby="te-h">
        <div className="panel-head"><h2 id="te-h">Tasks</h2><span className="aside">{rows.length} tasks · {rows.filter((r) => r.billing).length} billing points</span></div>
        <div className="panel-body">
          <p className="muted" style={{ fontSize: "var(--t-s)", marginBottom: 10 }}>
            Durations are working days; 0 makes a milestone. Links: finish to start is the usual one; start to start with a lag lets work overlap. Billing points are tied to the project's billing milestones in order.
          </p>
          <datalist id="phase-list">{phases.map((p) => <option key={p} value={p} />)}</datalist>
          <div className="table-wrap">
            <table className="data tpl-edit">
              <thead><tr><th aria-label="Order" /><th>Phase</th><th>Task</th><th>Days</th><th>Owner</th><th>Depends on</th><th>Bills</th><th aria-label="Remove" /></tr></thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={r.key}>
                    <td className="nowrap">
                      <button className="icon-btn" aria-label={`Move ${r.name || "task"} up`} disabled={i === 0} onClick={() => edit((x) => { const [t] = x.splice(i, 1); x.splice(i - 1, 0, t); })}>↑</button>
                      <button className="icon-btn" aria-label={`Move ${r.name || "task"} down`} disabled={i === rows.length - 1} onClick={() => edit((x) => { const [t] = x.splice(i, 1); x.splice(i + 1, 0, t); })}>↓</button>
                    </td>
                    <td><input list="phase-list" aria-label="Phase" value={r.phase} onChange={(e) => edit((x) => { x[i].phase = e.target.value; })} /></td>
                    <td><input aria-label="Task" value={r.name} placeholder="For example: Module mounting" onChange={(e) => edit((x) => { x[i].name = e.target.value; })} /></td>
                    <td><input className="dur" inputMode="numeric" aria-label={`${r.name}: working days`} value={String(r.duration)}
                               onChange={(e) => edit((x) => { x[i].duration = Number(e.target.value.replace(/\D/g, "") || 0); })} /></td>
                    <td><select aria-label={`${r.name}: owner`} value={r.owner_role} onChange={(e) => edit((x) => { x[i].owner_role = e.target.value; })}>
                      {OWNER_ROLES.map((o) => <option key={o}>{o}</option>)}</select></td>
                    <td>
                      <div className="links-cell">
                        {r.links.map((l, j) => (
                          <div className="mini-link" key={j}>
                            <select aria-label="Depends on task" value={l.task} onChange={(e) => edit((x) => { x[i].links[j].task = e.target.value; })}>
                              {rows.filter((o) => o.key !== r.key).map((o) => <option key={o.key} value={o.key}>{label(o.key)}</option>)}
                            </select>
                            <select aria-label="Link type" value={l.type} title={LINK_LABEL[l.type]} onChange={(e) => edit((x) => { x[i].links[j].type = e.target.value as LinkType; })}>
                              {(Object.keys(LINK_LABEL) as LinkType[]).map((k) => <option key={k} value={k} title={LINK_LABEL[k]}>{k}</option>)}
                            </select>
                            <input aria-label="Lag in working days" inputMode="numeric" value={String(l.lag)} title="Lag in working days; negative overlaps"
                                   onChange={(e) => { const v = e.target.value.replace(/[^\d-]/g, ""); edit((x) => { x[i].links[j].lag = v === "" || v === "-" ? 0 : Number(v); }); }} />
                            <button className="icon-btn" aria-label="Remove link" onClick={() => edit((x) => { x[i].links.splice(j, 1); })}>×</button>
                          </div>
                        ))}
                        {rows.length > 1 && <button className="link-btn" style={{ justifySelf: "start", fontSize: "var(--t-xs)" }}
                                                    onClick={() => edit((x) => { x[i].links.push({ task: rows[i === 0 ? 1 : i - 1].key, type: "FS", lag: 0 }); })}>Add link</button>}
                      </div>
                    </td>
                    <td><input type="checkbox" aria-label={`${r.name}: triggers billing`} checked={r.billing} onChange={(e) => edit((x) => { x[i].billing = e.target.checked; })} /></td>
                    <td><button className="icon-btn" aria-label={`Remove ${r.name || "task"}`} disabled={rows.length === 1}
                                onClick={() => edit((x) => { const k = x[i].key; x.splice(i, 1); x.forEach((t) => { t.links = t.links.filter((l) => l.task !== k); }); })}>×</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <button className="btn btn-ghost btn-small" style={{ marginTop: 10 }}
                  onClick={() => edit((x) => { const last = x[x.length - 1]; x.push({ key: nextKey(), phase: last?.phase ?? "", name: "", duration: 1, owner_role: "Projects", billing: false, links: last ? [{ task: last.key, type: "FS", lag: 0 }] : [] }); })}>
            Add a task
          </button>
        </div>
      </section>
      {error && <div className="form-error" role="alert">{error}</div>}
      <div className="form-actions">
        <button className="btn btn-primary" disabled={save.isPending} onClick={() => save.mutate()}>{save.isPending ? "Saving…" : isNew ? "Save template" : "Save as a new version"}</button>
        <Link className="btn btn-ghost" to="/app/settings/project-templates">Cancel</Link>
      </div>
    </div>
  );
}
