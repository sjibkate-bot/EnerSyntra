import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { AuditEntry } from "../../lib/settings";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

const AREAS = [
  { key: "all", label: "All" },
  { key: "users", label: "Users and access" },
  { key: "roles", label: "Roles" },
  { key: "company", label: "Company" },
  { key: "sales", label: "Sales setup" },
] as const;

const when = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });

export default function History() {
  const q = useQuery({ queryKey: ["settings", "audit"], queryFn: () => api<AuditEntry[]>("/api/settings/audit") });
  const [area, setArea] = useState<(typeof AREAS)[number]["key"]>("all");
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const rows = q.data.filter((a) => area === "all" || a.area === area);

  return (
    <div className="page">
      <SettingsHeader title="Settings" summary="Every change made in Settings: who made it and when. Entries cannot be edited or deleted." />
      <div className="chips" role="tablist" aria-label="Area">
        {AREAS.map((a) => (
          <button key={a.key} role="tab" aria-selected={area === a.key} className={`chip${area === a.key ? " on" : ""}`} onClick={() => setArea(a.key)}>
            {a.label} <span className="chip-count">{a.key === "all" ? q.data.length : q.data.filter((x) => x.area === a.key).length}</span>
          </button>
        ))}
      </div>
      <section className="panel">
        {rows.length === 0 ? <div className="empty">No changes recorded yet.</div> : (
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>When</th><th>Changed by</th><th>What</th><th>Change</th></tr></thead>
              <tbody>
                {rows.map((a) => (
                  <tr key={a.id}>
                    <td className="nowrap">{when.format(new Date(a.at))}</td>
                    <td>{a.actor_name}<span className="sub">{a.actor}</span></td>
                    <td>{a.subject}<span className="sub">{AREAS.find((x) => x.key === a.area)?.label}</span></td>
                    <td className="wrap-text">{a.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
