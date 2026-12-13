import { Link } from "react-router-dom";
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
    </div>
  );
}
