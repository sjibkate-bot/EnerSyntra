import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import { ago } from "../../lib/format";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

type Item = { id: string; by: string; email: string; kind: "problem" | "idea" | "question"; message: string; page: string; screen: string; status: "new" | "seen" | "done"; at: string };
const KIND = { problem: "Problem", idea: "Idea", question: "Question" } as const;
const PILL = { problem: "pill-critical", idea: "pill-info", question: "" } as const;

/** What people in this company sent with Send feedback. */
export default function FeedbackList() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings", "feedback"], queryFn: () => api<Item[]>("/api/settings/feedback") });
  const set = useMutation({
    mutationFn: ({ id, status }: { id: string; status: Item["status"] }) => api(`/api/settings/feedback/${id}`, { method: "PUT", body: JSON.stringify({ status }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["settings", "feedback"] }),
  });
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const fresh = q.data.filter((f) => f.status === "new").length;
  return (
    <div className="page">
      <SettingsHeader title="Settings" summary="Feedback people sent from Send feedback, newest first, with the page they were on." />
      <section className="panel" aria-labelledby="fb-h">
        <div className="panel-head"><h2 id="fb-h">Feedback</h2><span className="aside">{fresh} new of {q.data.length}</span></div>
        {q.data.length === 0 ? <p className="empty">Nothing yet. Anyone can send feedback from the button at the bottom of the menu.</p> : (
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Feedback</th><th>From</th><th>Page</th><th>Status</th></tr></thead>
              <tbody>
                {q.data.map((f) => (
                  <tr key={f.id} className={f.status === "done" ? "row-muted" : undefined}>
                    <td className="wrap-text"><span className={`pill ${PILL[f.kind]}`}>{KIND[f.kind]}</span> {f.message}</td>
                    <td className="nowrap">{f.by}<span className="sub">{ago(f.at)}</span></td>
                    <td>{f.page ? <Link to={f.page}>{f.page}</Link> : "–"}<span className="sub">{f.screen}</span></td>
                    <td>
                      <select aria-label="Status" value={f.status} onChange={(e) => set.mutate({ id: f.id, status: e.target.value as Item["status"] })}>
                        <option value="new">New</option><option value="seen">Seen</option><option value="done">Done</option>
                      </select>
                    </td>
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
