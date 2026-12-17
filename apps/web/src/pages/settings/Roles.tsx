import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { ApiError, api } from "../../lib/api";
import { RoleDef, accessSummary, useRoles } from "../../lib/settings";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

const LEVEL_WORD = { manage: "Manage", edit: "Edit", view: "View", none: "" } as const;

export default function Roles() {
  const q = useRoles();
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const custom = q.data.roles.filter((r) => !r.builtin);
  const builtin = q.data.roles.filter((r) => r.builtin);
  const active = custom.filter((r) => r.active);
  const archived = custom.filter((r) => !r.active);

  const table = (rows: RoleDef[], kind: "custom" | "builtin") => (
    <div className="table-wrap">
      <table className="data roles-table">
        <thead><tr><th>Role</th><th className="r">People</th><th>Access</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} className={r.active ? undefined : "row-muted"}>
              <td>
                <Link to={`/app/settings/roles/${r.key}`} className="row-link">{r.label}</Link>
                {!r.active && <span className="pill pill-muted" style={{ marginLeft: 8 }}>Archived</span>}
                {r.description && <span className="sub">{r.description}</span>}
              </td>
              <td className="r">{r.users}</td>
              <td>
                {r.is_admin ? "Everything, plus Settings" : accessSummary(r.defaults, q.data!.modules).map((g) => (
                  <span key={g.level} className="sub access-line"><strong>{LEVEL_WORD[g.level]}:</strong> {g.names.join(", ")}</span>
                ))}
              </td>
              <td className="row-actions">
                {kind === "builtin"
                  ? !r.is_admin && <Link className="btn btn-small btn-ghost" to={`/app/settings/roles/new?from=${r.key}`}>Duplicate</Link>
                  : <Link className="btn btn-small btn-ghost" to={`/app/settings/roles/${r.key}`}>Edit</Link>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  return (
    <div className="page">
      <SettingsHeader title="Settings"
                      summary="A role is a set of access levels you define once and give to many people. Each person has one role."
                      action={<Link className="btn btn-primary" to="/app/settings/roles/new">New role</Link>} />

      <section className="panel" aria-labelledby="custom-h">
        <div className="panel-head"><h2 id="custom-h">Your company's roles</h2><span className="aside">{active.length} in use</span></div>
        {custom.length === 0 ? (
          <div className="empty">
            <p>No custom roles yet. Create one when several people share the same mix of work, for example a branch manager who sells and delivers projects.</p>
            <p style={{ marginTop: 12 }}><Link className="btn btn-ghost" to="/app/settings/roles/new">New role</Link></p>
          </div>
        ) : table([...active, ...archived], "custom")}
      </section>

      <section className="panel" aria-labelledby="builtin-h" style={{ marginTop: 20 }}>
        <div className="panel-head"><h2 id="builtin-h">Built-in roles</h2><span className="aside">Fixed; duplicate one to start a custom role</span></div>
        {table(builtin, "builtin")}
      </section>

      <ExportRoles roles={q.data.roles.filter((r) => r.active)} />
    </div>
  );
}

/** Which roles may export Business intelligence to Excel or PDF. Admin always may. */
function ExportRoles({ roles }: { roles: RoleDef[] }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings", "export-roles"], queryFn: () => api<{ roles: string[] }>("/api/settings/export-roles") });
  const [picked, setPicked] = useState<string[] | null>(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (q.data && picked === null) setPicked(q.data.roles); }, [q.data, picked]);
  const save = useMutation({
    mutationFn: () => api<{ roles: string[] }>("/api/settings/export-roles", { method: "PUT", body: JSON.stringify({ roles: picked }) }),
    onSuccess: (d) => {
      qc.setQueryData(["settings", "export-roles"], d);
      for (const k of [["me"], ["settings", "audit"]]) qc.invalidateQueries({ queryKey: k });
      setPicked(d.roles); setSaved(true); setError(null);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The change could not be saved. Try again."),
  });
  if (!picked) return null;
  const dirty = JSON.stringify([...picked].sort()) !== JSON.stringify([...(q.data?.roles ?? [])].sort());
  return (
    <section className="panel" aria-labelledby="export-h" style={{ marginTop: 20 }}>
      <div className="panel-head"><h2 id="export-h">Export from Business intelligence</h2><span className="aside">Excel and PDF</span></div>
      <div className="panel-body">
        <p className="muted" style={{ fontSize: "var(--t-s)", marginBottom: 12 }}>
          People in these roles see Export to Excel and Save as PDF. An export holds only what they can already see: their modules, with costs hidden where their role hides them.
        </p>
        {saved && <div className="notice" role="status"><CheckIcon />Saved. The change applies the next time each person opens a page.</div>}
        <div className="weekday-picks" role="group" aria-labelledby="export-h">
          {roles.map((r) => {
            const on = r.is_admin || picked.includes(r.key);
            return (
              <label key={r.key} className={on ? "on" : ""}>
                <input type="checkbox" checked={on} disabled={r.is_admin}
                       onChange={() => { setSaved(false); setPicked(on ? picked.filter((k) => k !== r.key) : [...picked, r.key]); }} />
                {r.label}{r.is_admin && " (always)"}
              </label>
            );
          })}
        </div>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions"><button className="btn btn-primary" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>Save export permissions</button></div>
      </div>
    </section>
  );
}
