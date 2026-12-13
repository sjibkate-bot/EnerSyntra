import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { Dialog } from "../../components/Dialog";
import { ApiError, Level, ModuleKey, api, session } from "../../lib/api";
import { AdminUser, AuditEntry, Role, useRoles, userStatus } from "../../lib/settings";
import { ago, date } from "../../lib/format";
import { LoadError, Loading } from "../Dashboard";
import { TemporaryPassword } from "./Users";

type Draft = { role: Role; access: Partial<Record<ModuleKey, Level>> };

export default function UserDetail() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const roles = useRoles();
  const q = useQuery({ queryKey: ["settings", "user", id], queryFn: () => api<AdminUser>(`/api/settings/users/${id}`) });
  const history = useQuery({ queryKey: ["settings", "audit"], queryFn: () => api<AuditEntry[]>("/api/settings/audit") });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<"deactivate" | "reset" | null>(null);
  const [temp, setTemp] = useState<string | null>(null);

  useEffect(() => {
    if (q.data && !draft) setDraft({ role: q.data.role, access: { ...q.data.overrides } });
  }, [q.data, draft]);

  const refresh = (u: AdminUser, msg: string) => {
    qc.setQueryData(["settings", "user", id], u);
    qc.invalidateQueries({ queryKey: ["settings", "users"] });
    qc.invalidateQueries({ queryKey: ["settings", "audit"] });
    setDraft({ role: u.role, access: { ...u.overrides } });
    setNotice(msg);
    setError(null);
  };
  const fail = (e: unknown) => setError(e instanceof ApiError ? e.message : "The change could not be saved. Try again.");

  const save = useMutation({
    mutationFn: (body: object) => api<AdminUser>(`/api/settings/users/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
    onError: fail,
  });
  const reset = useMutation({
    mutationFn: () => api<{ temporary_password: string }>(`/api/settings/users/${id}/reset-password`, { method: "POST" }),
    onSuccess: (r) => { setTemp(r.temporary_password); qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError: (e) => { setConfirm(null); fail(e); },
  });

  if (q.isLoading || roles.isLoading || !draft) return <Loading />;
  if (q.error || !q.data || !roles.data) return <LoadError message={(q.error as Error)?.message ?? "User not found."} />;
  const u = q.data;
  const R = roles.data;
  const st = userStatus(u);
  const isSelf = u.email === session.user()?.email;
  const defaults = R.roles.find((r) => r.key === draft.role)!.defaults;
  const levelOf = (m: ModuleKey): Level => draft.role === "admin" ? "manage" : (draft.access[m] ?? defaults[m]);
  const cleanAccess = Object.fromEntries(Object.entries(draft.access).filter(([m, l]) => l !== defaults[m as ModuleKey]));
  const dirty = draft.role !== u.role || JSON.stringify(sorted(cleanAccess)) !== JSON.stringify(sorted(u.overrides));
  const mine = (history.data ?? []).filter((a) => a.area === "users" && a.subject === u.full_name).slice(0, 8);

  function submit() {
    const access: Record<string, Level | null> = {};
    for (const m of R.modules) access[m.key] = cleanAccess[m.key] ?? null;
    save.mutate({ role: draft!.role, access: draft!.role === "admin" ? undefined : access }, {
      onSuccess: (nu) => refresh(nu, `Saved. ${nu.full_name}'s access has changed; it applies from their next click.`),
    });
  }

  function setLevel(m: ModuleKey, l: Level) {
    setNotice(null);
    setDraft((d) => d && ({ ...d, access: { ...d.access, [m]: l } }));
  }

  return (
    <div className="page">
      <nav className="crumbs" aria-label="Breadcrumb"><Link to="/app/settings">Users and access</Link> / {u.full_name}</nav>
      <div className="page-head">
        <div>
          <h1>{u.full_name} <span className={`pill ${st.pill}`}>{st.label}</span></h1>
          <p>{u.email} · added {date(u.created_at)} · {u.last_sign_in_at ? `last signed in ${ago(u.last_sign_in_at)}` : "has not signed in yet"}</p>
        </div>
        <div className="head-actions">
          {u.active && <button className="btn btn-ghost" onClick={() => { setTemp(null); setConfirm("reset"); }}>Reset password</button>}
          {!isSelf && (u.active
            ? <button className="btn btn-quiet" onClick={() => setConfirm("deactivate")}>Deactivate</button>
            : <button className="btn btn-ghost" onClick={() => save.mutate({ active: true }, { onSuccess: (nu) => refresh(nu, `${nu.full_name} can sign in again.`) })}>Reactivate</button>)}
        </div>
      </div>

      {notice && <div className="notice" role="status"><CheckIcon />{notice}<button className="link-btn" onClick={() => setNotice(null)}>Dismiss</button></div>}
      {error && <div className="form-error" role="alert" style={{ marginBottom: 16 }}>{error}</div>}
      {!u.active && <div className="panel empty" style={{ marginBottom: 16 }}>This user is deactivated and cannot sign in. Their records and history are kept.</div>}

      <div className="record">
        <div className="record-main">
          <section className="panel" aria-labelledby="role-h">
            <div className="panel-head"><h2 id="role-h">Role</h2><Link to="/app/settings/roles" className="aside">Manage roles</Link></div>
            <div className="panel-body">
              <div className="role-cards" role="radiogroup" aria-labelledby="role-h">
                {R.roles.filter((r) => r.active || r.key === u.role).map((r) => (
                  <label key={r.key} className={`role-card${draft.role === r.key ? " on" : ""}${isSelf && u.role === "admin" && r.key !== "admin" ? " disabled" : ""}`}>
                    <input type="radio" name="role" value={r.key} checked={draft.role === r.key} disabled={!u.active || (isSelf && u.role === "admin" && r.key !== "admin")}
                           onChange={() => { setNotice(null); setDraft({ role: r.key, access: {} }); }} />
                    <strong>{r.label}{!r.builtin && <em className="role-tag">{r.active ? "Custom" : "Archived"}</em>}</strong>
                    <span>{r.description}</span>
                  </label>
                ))}
              </div>
              {isSelf && u.role === "admin" && <p className="fine" style={{ marginTop: 10 }}>You cannot remove your own Admin role. Another administrator can.</p>}
            </div>
          </section>

          <section className="panel" aria-labelledby="access-h">
            <div className="panel-head">
              <h2 id="access-h">Access by module</h2>
              <span className="aside">{draft.role === "admin" ? "Admins have full access" : "Starts from the role; change a module only when needed"}</span>
            </div>
            <div className="panel-body">
              <table className="access-table">
                <tbody>
                  {R.modules.map((m) => {
                    const lvl = levelOf(m.key);
                    const changed = draft.role !== "admin" && lvl !== defaults[m.key];
                    return (
                      <tr key={m.key} className={changed ? "changed" : undefined}>
                        <th scope="row">
                          {m.label}
                          <span className="sub">{changed ? <>Changed for this person · <button type="button" className="link-btn" onClick={() => setLevel(m.key, defaults[m.key])}>use role default ({R.levels.find((l) => l.key === defaults[m.key])!.label})</button></> : `${R.roles.find((r) => r.key === draft.role)!.label} default`}</span>
                        </th>
                        <td>
                          <div className="segmented levels" role="radiogroup" aria-label={`${m.label} access`}>
                            {R.levels.map((l) => (
                              <label key={l.key} className={lvl === l.key ? "on" : ""} title={l.help}>
                                <input type="radio" name={`lvl-${m.key}`} value={l.key} checked={lvl === l.key}
                                       disabled={draft.role === "admin" || !u.active} onChange={() => setLevel(m.key, l.key)} />
                                {l.label}
                              </label>
                            ))}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <ul className="level-help">{R.levels.map((l) => <li key={l.key}><strong>{l.label}:</strong> {l.help}</li>)}</ul>
            </div>
          </section>

          {u.active && (
            <div className="sticky-actions">
              <button className="btn btn-primary" disabled={!dirty || save.isPending} onClick={submit}>{save.isPending ? "Saving…" : "Save changes"}</button>
              {dirty && <button className="btn btn-ghost" onClick={() => setDraft({ role: u.role, access: { ...u.overrides } })}>Discard</button>}
              <span className="fine">{dirty ? "You have unsaved changes." : "No unsaved changes."}</span>
            </div>
          )}
        </div>

        <aside className="record-side">
          <section className="panel" aria-labelledby="uh-h">
            <div className="panel-head"><h2 id="uh-h">Changes to this user</h2></div>
            <div className="panel-body">
              {mine.length === 0 ? <p className="muted">No changes recorded yet.</p> : (
                <ol className="activity">
                  {mine.map((a) => (
                    <li key={a.id} className="act-change">
                      <span className="act-avatar" aria-hidden="true">✎</span>
                      <div><div className="act-head"><strong>{a.actor_name}</strong><span className="muted">{ago(a.at)}</span></div><p className="act-body">{a.detail}</p></div>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          </section>
        </aside>
      </div>

      {confirm === "deactivate" && (
        <Dialog title={`Deactivate ${u.full_name}?`} onClose={() => setConfirm(null)}>
          <p>{u.full_name} will be signed out at once and cannot sign in again. Their leads, comments and history stay as they are. You can reactivate them later.</p>
          <div className="form-actions">
            <button className="btn btn-danger" disabled={save.isPending} onClick={() => save.mutate({ active: false }, {
              onSuccess: (nu) => { setConfirm(null); refresh(nu, `${nu.full_name} is deactivated and has been signed out.`); },
              onError: () => setConfirm(null),
            })}>Deactivate user</button>
            <button className="btn btn-ghost" onClick={() => setConfirm(null)}>Cancel</button>
          </div>
        </Dialog>
      )}
      {confirm === "reset" && (
        <Dialog title={temp ? "New temporary password" : `Reset ${u.full_name}'s password?`} onClose={() => { setConfirm(null); setTemp(null); }}>
          {temp ? (
            <>
              <TemporaryPassword email={u.email} password={temp} />
              <div className="form-actions"><button className="btn btn-primary" onClick={() => { setConfirm(null); setTemp(null); }}>Done</button></div>
            </>
          ) : (
            <>
              <p>Their current password stops working now. You will get a temporary password to give them; they choose their own when they next sign in.</p>
              <div className="form-actions">
                <button className="btn btn-primary" disabled={reset.isPending} onClick={() => reset.mutate()}>Reset password</button>
                <button className="btn btn-ghost" onClick={() => setConfirm(null)}>Cancel</button>
              </div>
            </>
          )}
        </Dialog>
      )}
    </div>
  );
}

function sorted(o: object): [string, unknown][] {
  return Object.entries(o).sort(([a], [b]) => a.localeCompare(b));
}
