import { FormEvent, useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { Dialog } from "../../components/Dialog";
import { Field } from "../../components/LeadFields";
import { ApiError, Level, ModuleKey, api } from "../../lib/api";
import { AdminUser, AuditEntry, RoleDef, useRoles } from "../../lib/settings";
import { ago } from "../../lib/format";
import { LoadError, Loading } from "../Dashboard";

type Form = { label: string; description: string; defaults: Record<ModuleKey, Level> };

/** A fresh editor for each role, so moving from New to the saved role starts clean. */
export default function RoleEditorRoute() {
  const { key = "new" } = useParams();
  const from = useSearchParams()[0].get("from") ?? "";
  return <RoleEditor key={`${key}:${from}`} roleKey={key} />;
}

/** Create a custom role, edit one, or look at a built-in role (read-only, can be duplicated). */
function RoleEditor({ roleKey: key }: { roleKey: string }) {
  const created = (useLocation().state as { created?: string } | null)?.created;
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const roles = useRoles();
  const users = useQuery({ queryKey: ["settings", "users"], queryFn: () => api<AdminUser[]>("/api/settings/users") });
  const history = useQuery({ queryKey: ["settings", "audit"], queryFn: () => api<AuditEntry[]>("/api/settings/audit") });
  const isNew = key === "new";
  const role: RoleDef | undefined = roles.data?.roles.find((r) => r.key === key);
  const from = roles.data?.roles.find((r) => r.key === params.get("from"));
  const [f, setF] = useState<Form | null>(null);
  const [tried, setTried] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(created ? `Role created: ${created}. Give it to people on their page under Users and access.` : null);
  const [confirmArchive, setConfirmArchive] = useState(false);

  useEffect(() => {
    if (!roles.data || f) return;
    if (isNew) {
      const none = Object.fromEntries(roles.data.modules.map((m) => [m.key, "none"])) as Record<ModuleKey, Level>;
      setF(from ? { label: `${from.label} (copy)`, description: from.description, defaults: { ...from.defaults } }
                : { label: "", description: "", defaults: none });
    } else if (role) {
      setF({ label: role.label, description: role.description, defaults: { ...role.defaults } });
    }
  }, [roles.data, f, isNew, role, from]);

  const after = (r: RoleDef, msg: string) => {
    qc.invalidateQueries({ queryKey: ["settings"] });
    qc.invalidateQueries({ queryKey: ["me"] });
    setF({ label: r.label, description: r.description, defaults: { ...r.defaults } });
    setNotice(msg);
    setError(null);
    setTried(false);
  };
  const fail = (e: unknown) => setError(e instanceof ApiError ? e.message : "The role could not be saved. Try again.");

  const save = useMutation({
    mutationFn: (body: Form) => isNew
      ? api<RoleDef>("/api/settings/roles", { method: "POST", body: JSON.stringify(body) })
      : api<RoleDef>(`/api/settings/roles/${key}`, { method: "PUT", body: JSON.stringify(body) }),
    onSuccess: (r) => {
      if (isNew) {
        qc.invalidateQueries({ queryKey: ["settings"] });
        navigate(`/app/settings/roles/${r.key}`, { replace: true, state: { created: r.label } });
      } else after(r, r.users ? `Saved. The change applies now to the ${r.users} ${r.users === 1 ? "person" : "people"} with this role.` : "Saved.");
    },
    onError: fail,
  });
  const archive = useMutation({
    mutationFn: (op: "archive" | "restore") => api<RoleDef>(`/api/settings/roles/${key}/${op}`, { method: "POST" }),
    onSuccess: (r) => { setConfirmArchive(false); after(r, r.active ? "Role restored. It can be given to people again." : "Role archived. It can no longer be given to anyone."); },
    onError: (e) => { setConfirmArchive(false); fail(e); },
  });

  if (roles.isLoading || (!f && (isNew || role))) return <Loading />;
  if (roles.error || !roles.data) return <LoadError message={(roles.error as Error)?.message ?? ""} />;
  if (!isNew && !role) return <LoadError message="Role not found." />;
  const R = roles.data;
  const readOnly = !isNew && !!role?.builtin;
  const form = f!;
  const holders = (users.data ?? []).filter((u) => u.role === key && u.active);
  const changes = (history.data ?? []).filter((a) => a.area === "roles" && role && a.subject === role.label).slice(0, 6);

  const labelTaken = R.roles.some((r) => r.key !== key && r.label.toLowerCase() === form.label.trim().toLowerCase());
  const errs = {
    label: form.label.trim().length < 2 ? "Give the role a name." : labelTaken ? "There is already a role with this name." : undefined,
    defaults: Object.values(form.defaults).every((l) => l === "none") ? "Give the role access to at least one module." : undefined,
  };
  const dirty = isNew || (!!role && JSON.stringify({ l: form.label.trim(), d: form.description.trim(), x: form.defaults })
    !== JSON.stringify({ l: role.label, d: role.description, x: role.defaults }));

  function submit(e: FormEvent) {
    e.preventDefault();
    setTried(true);
    setError(null);
    if (errs.label || errs.defaults) return;
    save.mutate({ ...form, label: form.label.trim(), description: form.description.trim() });
  }
  const set = (patch: Partial<Form>) => { setNotice(null); setF({ ...form, ...patch }); };

  return (
    <div className="page">
      <nav className="crumbs" aria-label="Breadcrumb"><Link to="/app/settings/roles">Roles</Link> / {isNew ? "New role" : role!.label}</nav>
      <div className="page-head">
        <div>
          <h1>{isNew ? "New role" : role!.label} {!isNew && !role!.active && <span className="pill pill-muted">Archived</span>}</h1>
          <p>{readOnly ? "A built-in role. It cannot be changed; duplicate it to make a version for your company."
            : isNew ? (from ? `Starting from ${from.label}. Change the name and any module, then save.` : "Name the role and set what it can do in each module.")
            : `${role!.users} ${role!.users === 1 ? "person has" : "people have"} this role. Changes apply to them straight away.`}</p>
        </div>
        <div className="head-actions">
          {readOnly && !role!.is_admin && <Link className="btn btn-primary" to={`/app/settings/roles/new?from=${role!.key}`}>Duplicate as a custom role</Link>}
          {!isNew && !readOnly && (role!.active
            ? <button className="btn btn-quiet" onClick={() => setConfirmArchive(true)}>Archive</button>
            : <button className="btn btn-ghost" onClick={() => archive.mutate("restore")}>Restore</button>)}
        </div>
      </div>

      {notice && <div className="notice" role="status"><CheckIcon />{notice}<button className="link-btn" onClick={() => setNotice(null)}>Dismiss</button></div>}
      {error && <div className="form-error" role="alert" style={{ marginBottom: 16 }}>{error}</div>}

      <div className="record">
        <form className="record-main" onSubmit={submit} noValidate>
          <section className="panel">
            <div className="panel-body form-grid">
              <Field label="Role name" required wide error={tried ? errs.label : undefined} k="role-label" hint={readOnly ? undefined : "What people call this job, for example Branch manager or Estimator."}>
                <input value={form.label} onChange={(e) => set({ label: e.target.value })} readOnly={readOnly} autoFocus={isNew} maxLength={60} />
              </Field>
              <Field label="Description" wide hint={readOnly ? undefined : "One line, shown when choosing a role for someone."}>
                <input value={form.description} onChange={(e) => set({ description: e.target.value })} readOnly={readOnly} maxLength={240} />
              </Field>
            </div>
          </section>

          <section className="panel" aria-labelledby="ra-h">
            <div className="panel-head"><h2 id="ra-h">Access by module</h2>
              {role?.is_admin && <span className="aside">Admin has everything, plus Settings</span>}</div>
            <div className="panel-body">
              <table className="access-table">
                <tbody>
                  {R.modules.map((m) => (
                    <tr key={m.key}>
                      <th scope="row">{m.label}</th>
                      <td>
                        <div className="segmented levels" role="radiogroup" aria-label={`${m.label} access`}>
                          {R.levels.map((l) => (
                            <label key={l.key} className={form.defaults[m.key] === l.key ? "on" : ""} title={l.help}>
                              <input type="radio" name={`r-${m.key}`} value={l.key} checked={form.defaults[m.key] === l.key} disabled={readOnly}
                                     onChange={() => set({ defaults: { ...form.defaults, [m.key]: l.key } })} />
                              {l.label}
                            </label>
                          ))}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {tried && errs.defaults && <div className="field-error" role="alert">{errs.defaults}</div>}
              <ul className="level-help">{R.levels.map((l) => <li key={l.key}><strong>{l.label}:</strong> {l.help}</li>)}</ul>
              {!role?.is_admin && <p className="fine" style={{ marginTop: 8 }}>Settings is never part of a custom role; only Admins can open it.</p>}
            </div>
          </section>

          {!readOnly && (
            <div className="sticky-actions">
              <button className="btn btn-primary" type="submit" disabled={!dirty || save.isPending}>{save.isPending ? "Saving…" : isNew ? "Create role" : "Save changes"}</button>
              {isNew ? <Link className="btn btn-ghost" to="/app/settings/roles">Cancel</Link>
                : dirty && <button className="btn btn-ghost" type="button" onClick={() => setF({ label: role!.label, description: role!.description, defaults: { ...role!.defaults } })}>Discard</button>}
            </div>
          )}
        </form>

        {!isNew && (
          <aside className="record-side">
            <section className="panel" aria-labelledby="who-h">
              <div className="panel-head"><h2 id="who-h">People with this role</h2></div>
              <div className="panel-body">
                {holders.length === 0 ? <p className="muted">Nobody yet. Give this role to someone on their page under Users and access.</p> : (
                  <ul className="people-list">
                    {holders.map((u) => (
                      <li key={u.id}><Link to={`/app/settings/users/${u.id}`} className="row-link">{u.full_name}</Link>
                        <span className="sub">{Object.keys(u.overrides).length ? `${Object.keys(u.overrides).length} personal change${Object.keys(u.overrides).length > 1 ? "s" : ""}` : u.email}</span></li>
                    ))}
                  </ul>
                )}
              </div>
            </section>
            {!readOnly && changes.length > 0 && (
              <section className="panel" aria-labelledby="rh-h" style={{ marginTop: 20 }}>
                <div className="panel-head"><h2 id="rh-h">Changes to this role</h2></div>
                <div className="panel-body">
                  <ol className="activity">
                    {changes.map((a) => (
                      <li key={a.id} className="act-change"><span className="act-avatar" aria-hidden="true">✎</span>
                        <div><div className="act-head"><strong>{a.actor_name}</strong><span className="muted">{ago(a.at)}</span></div><p className="act-body">{a.detail}</p></div></li>
                    ))}
                  </ol>
                </div>
              </section>
            )}
          </aside>
        )}
      </div>

      {confirmArchive && role && (
        <Dialog title={`Archive ${role.label}?`} onClose={() => setConfirmArchive(false)}>
          <p>{role.users ? `${role.users} active ${role.users === 1 ? "person has" : "people have"} this role. Give them another role first, then archive it.`
            : "Nobody active has this role. Once archived it cannot be given to anyone; you can restore it later."}</p>
          <div className="form-actions">
            {!role.users && <button className="btn btn-danger" disabled={archive.isPending} onClick={() => archive.mutate("archive")}>Archive role</button>}
            <button className="btn btn-ghost" onClick={() => setConfirmArchive(false)}>{role.users ? "Close" : "Cancel"}</button>
          </div>
        </Dialog>
      )}
    </div>
  );
}
