import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, api } from "../lib/api";
import { useCan } from "../lib/access";
import { ActivityEntry, EntityType } from "../lib/records";
import { ago, calendarDate } from "../lib/format";

const KIND_LABEL = { comment: "Comment", change: "Edited", file: "File", stage: "Stage", contact: "Contact" } as const;
const initials = (name: string) => name.split(" ").map((p) => p[0]).slice(0, 2).join("");

/** Comments plus the automatic log of edits and files, newest first. */
export function RecordActivity({ entity, id, extra }: { entity: EntityType; id: string; extra?: ActivityEntry[] }) {
  const qc = useQueryClient();
  const key = ["activity", entity, id];
  const q = useQuery({ queryKey: key, queryFn: () => api<ActivityEntry[]>(`/api/records/${entity}/${id}/activity`) });
  const [body, setBody] = useState("");
  const [error, setError] = useState<string | null>(null);
  const canComment = useCan("acquisition", "view");

  const add = useMutation({
    mutationFn: () => api(`/api/records/${entity}/${id}/comments`, { method: "POST", body: JSON.stringify({ body }) }),
    onSuccess: () => {
      setBody("");
      qc.invalidateQueries({ queryKey: key });
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The comment could not be saved. Try again."),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (body.trim()) add.mutate();
  }

  const entries = [...(q.data ?? []), ...(extra ?? [])].sort((a, b) => b.created_at.localeCompare(a.created_at));

  return (
    <section className="panel" aria-labelledby={`act-${id}`}>
      <div className="panel-head"><h2 id={`act-${id}`}>Activity and comments</h2></div>
      <div className="panel-body">
        {canComment && (
          <form onSubmit={submit} className="comment-form">
            <label className="sr-only" htmlFor={`c-${id}`}>Add a comment</label>
            <textarea id={`c-${id}`} rows={3} value={body} onChange={(e) => setBody(e.target.value)}
                      placeholder={entity === "lead" ? "Add a note for the team. To record a call, visit or meeting, use Log contact." : "Add a comment: a call, a site visit, what the customer asked for…"}
                      onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit(e); }} />
            {error && <div className="form-error" role="alert">{error}</div>}
            <div className="comment-actions">
              <span className="fine">Comments cannot be edited or deleted once added. Ctrl+Enter to send.</span>
              <button className="btn btn-small btn-primary" type="submit" disabled={add.isPending || !body.trim()}>
                {add.isPending ? "Adding…" : "Add comment"}
              </button>
            </div>
          </form>
        )}
        {q.isLoading && <div className="skeleton" style={{ height: 80, marginTop: 12 }} />}
        <ol className="activity">
          {entries.map((a) => (
            <li key={a.id} className={`act-${a.kind}`}>
              <span className="act-avatar" aria-hidden="true">
                {a.kind === "comment" || a.kind === "contact" ? initials(a.author_name) : a.kind === "file" ? "⎘" : a.kind === "stage" ? "→" : "✎"}
              </span>
              <div>
                <div className="act-head">
                  <strong>{a.author_name}</strong>
                  {a.kind === "contact" && <span className="act-tag">{a.channel_label ?? "Contact"}</span>}
                  <span className="muted">{a.kind === "comment" || a.kind === "contact" ? "" : `${KIND_LABEL[a.kind]} · `}{ago(a.created_at)}{a.from_lead ? " · on the lead" : ""}</span>
                </div>
                <p className="act-body">{a.body}</p>
                {a.follow_up_on && <p className="act-follow">Next follow-up: {calendarDate(a.follow_up_on)}</p>}
              </div>
            </li>
          ))}
          {!q.isLoading && entries.length === 0 && <li className="muted">No activity yet.</li>}
        </ol>
      </div>
    </section>
  );
}
