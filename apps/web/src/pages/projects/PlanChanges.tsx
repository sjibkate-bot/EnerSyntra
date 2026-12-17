import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Dialog } from "../../components/Dialog";
import { ApiError, api } from "../../lib/api";
import { DELAY_LABEL, type DelayReason, type Plan, type Revision, type RevisionPreview } from "../../lib/execution";
import { ago, date, todayIso } from "../../lib/format";

const days = (n: number) => `${Math.abs(n)} day${Math.abs(n) === 1 ? "" : "s"}`;
export const shift = (n: number) => (n === 0 ? "no change to the finish" : n > 0 ? `${days(n)} later` : `${days(n)} earlier`);

function useSave(code: string) {
  const qc = useQueryClient();
  return (d: Plan) => {
    qc.setQueryData(["exec", "plan", code], (old: Plan | undefined) => ({ ...old, ...d }));
    for (const k of [["approvals"], ["projects"]]) qc.invalidateQueries({ queryKey: k });
  };
}

/** Propose a change to an approved plan: new durations (and start date, before work starts), with a reason. Previewed first. */
export function ProposeChange({ plan, onClose, onDone }: { plan: Plan; onClose: () => void; onDone: (m: string) => void }) {
  const save = useSave(plan.project);
  const started = plan.tasks.some((t) => t.actual_start);
  const open = plan.tasks.filter((t) => t.status !== "done");
  const [durations, setDurations] = useState<Record<string, string>>({});
  const [start, setStart] = useState(plan.plan!.start_date);
  const [reasonCode, setReasonCode] = useState<DelayReason | "">("");
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState<RevisionPreview | null>(null);
  const [error, setError] = useState<string | null>(null);

  const body = () => ({
    start_date: !started && start !== plan.plan!.start_date ? start : null,
    tasks: Object.fromEntries(Object.entries(durations).filter(([id, v]) => v !== "" && Number(v) !== plan.tasks.find((t) => t.id === id)?.duration)
      .map(([id, v]) => [id, { duration: Number(v) }])),
    reason_code: reasonCode || null, reason,
  });
  const changed = Object.keys(body().tasks).length > 0 || !!body().start_date;

  // Preview whenever the change itself changes (not the reason).
  const key = JSON.stringify([durations, start]);
  useEffect(() => {
    if (!changed) { setPreview(null); return; }
    const h = setTimeout(() => {
      api<RevisionPreview>(`/api/execution/projects/${plan.project}/revisions/preview`, { method: "POST", body: JSON.stringify(body()) })
        .then((p) => { setPreview(p); setError(null); })
        .catch((e) => { setPreview(null); setError(e instanceof ApiError ? e.message : "The preview could not be worked out."); });
    }, 350);
    return () => clearTimeout(h);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  const send = useMutation({
    mutationFn: () => api<Plan>(`/api/execution/projects/${plan.project}/revisions`, { method: "POST", body: JSON.stringify(body()) }),
    onSuccess: (d) => { save(d); onDone(`Change ${d.pending_revision?.number ?? ""} sent to the ${plan.plan!.approver}. The plan stays as it is until it is approved.`); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The change could not be sent. Try again."),
  });

  return (
    <Dialog title={`Propose a change to the plan for ${plan.project}`} onClose={onClose} wide>
      <form onSubmit={(e) => { e.preventDefault(); if (!reasonCode) { setError("Choose the reason for the change."); return; } send.mutate(); }} noValidate>
        <p className="muted" style={{ fontSize: "var(--t-s)" }}>
          The approved plan stays as it is until the {plan.plan!.approver} approves the change. Its original dates are kept as the baseline. Finished tasks keep their plan.
        </p>
        {!started && (
          <label className="field" style={{ maxWidth: 220 }}><span className="field-label">Plan starts on</span>
            <input type="date" value={start} min={todayIso()} onChange={(e) => setStart(e.target.value)} /></label>
        )}
        <div className="table-wrap change-table">
          <table className="data">
            <thead><tr><th>Task</th><th>Planned</th><th className="r">Working days</th></tr></thead>
            <tbody>
              {open.map((t) => (
                <tr key={t.id}>
                  <td>{t.name}<span className="sub">{t.status_label}{t.pct ? `, ${t.pct}%` : ""}{t.late ? " · late" : ""}</span></td>
                  <td className="nowrap">{date(t.start)} to {date(t.finish)}</td>
                  <td className="r"><input inputMode="numeric" className="dur-input" aria-label={`${t.name}: working days`}
                                           value={durations[t.id] ?? String(t.duration)}
                                           onChange={(e) => setDurations((d) => ({ ...d, [t.id]: e.target.value.replace(/\D/g, "").slice(0, 3) }))} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {preview && (
          <div className={`change-preview${preview.days > 0 ? " later" : ""}`} aria-live="polite">
            <strong>Finish moves from {date(preview.finish_before)} to {date(preview.finish_after)}: {shift(preview.days)}.</strong>
            <span> {preview.moved.length} task{preview.moved.length === 1 ? "" : "s"} move.</span>
          </div>
        )}
        <div className="form-grid">
          <label className="field"><span className="field-label">Reason <span className="req" aria-label="required">*</span></span>
            <select value={reasonCode} onChange={(e) => setReasonCode(e.target.value as DelayReason)}>
              <option value="">Choose the reason</option>
              {(Object.keys(DELAY_LABEL) as DelayReason[]).map((k) => <option key={k} value={k}>{DELAY_LABEL[k]}</option>)}
            </select></label>
          <label className="field"><span className="field-label">What happened <span className="req" aria-label="required">*</span></span>
            <input value={reason} maxLength={500} placeholder="For example: inverters held at the distributor's warehouse" onChange={(e) => setReason(e.target.value)} /></label>
        </div>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={!changed || !preview || reason.trim().length < 5 || send.isPending}>
            Send to the {plan.plan!.approver}
          </button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}

/** A change waiting for approval: what it does and why, with the approver's decision or the proposer's withdrawal. */
export function PendingChange({ plan, onDone }: { plan: Plan; onDone: (m: string) => void }) {
  const r = plan.pending_revision!;
  const save = useSave(plan.project);
  const [returning, setReturning] = useState(false);
  const [note, setNote] = useState("");
  const [showAll, setShowAll] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const act = useMutation({
    mutationFn: (kind: "approve" | "return" | "withdraw") => kind === "withdraw"
      ? api<Plan>(`/api/execution/projects/${plan.project}/revisions/${r.id}/withdraw`, { method: "POST" })
      : api<Plan>(`/api/execution/projects/${plan.project}/revisions/${r.id}/decision`, { method: "POST", body: JSON.stringify({ approve: kind === "approve", note }) }),
    onSuccess: (d, kind) => {
      save(d);
      onDone(kind === "approve" ? `Change ${r.number} approved and applied. The plan now finishes on ${date(d.finish)}; the baseline is kept.`
        : kind === "return" ? `Change ${r.number} returned to ${r.requested_by}.` : `Change ${r.number} withdrawn.`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "That could not be done. Try again."),
  });
  const moved = showAll ? r.preview.moved : r.preview.moved.slice(0, 5);
  return (
    <section className="pending-change" aria-label={`Change ${r.number} waiting for approval`}>
      <div className="pc-head">
        <span className="pill pill-warning">Change {r.number} waiting for the {plan.plan!.approver}</span>
        <span className="muted">Proposed by {r.requested_by}, {ago(r.requested_at)}</span>
      </div>
      <p><strong>{r.reason_label}:</strong> {r.reason}</p>
      <p className={r.preview.days > 0 ? "warn-text" : ""}>Finish moves from {date(r.preview.finish_before)} to {date(r.preview.finish_after)}: {shift(r.preview.days)}.
        {r.preview.start_after !== r.preview.start_before && ` Start moves to ${date(r.preview.start_after)}.`}</p>
      <ul className="pc-moved">
        {moved.map((m) => (
          <li key={m.task}><span>{m.task}</span>
            <span className="muted">{m.duration_after !== m.duration_before ? `${m.duration_before} → ${m.duration_after} days · ` : ""}
              {date(m.finish_before)} → {date(m.finish_after)}</span></li>
        ))}
      </ul>
      {r.preview.moved.length > 5 && <button className="link-btn" onClick={() => setShowAll(!showAll)}>{showAll ? "Show fewer" : `Show all ${r.preview.moved.length} tasks that move`}</button>}
      {returning && (
        <label className="field"><span className="field-label">Why it is returned <span className="req" aria-label="required">*</span></span>
          <input value={note} maxLength={500} autoFocus onChange={(e) => setNote(e.target.value)} placeholder="So the team knows what to do next" /></label>
      )}
      {error && <div className="form-error" role="alert">{error}</div>}
      <div className="form-actions">
        {plan.can_decide_revision && !returning && <>
          <button className="btn btn-primary" disabled={act.isPending} onClick={() => act.mutate("approve")}>Approve change</button>
          <button className="btn btn-ghost" disabled={act.isPending} onClick={() => setReturning(true)}>Return</button>
        </>}
        {plan.can_decide_revision && returning && <>
          <button className="btn btn-primary" disabled={act.isPending || note.trim().length < 5} onClick={() => act.mutate("return")}>Return change</button>
          <button className="btn btn-ghost" onClick={() => { setReturning(false); setNote(""); }}>Cancel</button>
        </>}
        {plan.can_withdraw_revision && <button className="btn btn-ghost" disabled={act.isPending} onClick={() => act.mutate("withdraw")}>Withdraw change</button>}
        {!plan.can_decide_revision && !plan.can_withdraw_revision && <span className="muted">Waiting for the {plan.plan!.approver}.</span>}
      </div>
    </section>
  );
}

/** Every change to the plan since approval, newest first. */
export function ChangeHistory({ revisions, baselineFinish, finish }: { revisions: Revision[]; baselineFinish?: string | null; finish: string }) {
  const done = revisions.filter((r) => r.status !== "pending");
  if (!done.length) return null;
  return (
    <section className="panel" aria-labelledby="ch-h" style={{ marginTop: 20 }}>
      <div className="panel-head"><h2 id="ch-h">Changes to this plan</h2>
        {baselineFinish && <span className="aside">Baseline finish {date(baselineFinish)} · now {date(finish)}</span>}</div>
      <div className="panel-body">
        <ul className="change-log">
          {done.map((r) => (
            <li key={r.id}>
              <span className={`pill ${r.status === "approved" ? "pill-good" : r.status === "rejected" ? "pill-critical" : ""}`}>{r.status_label}</span>
              <div>
                <strong>Change {r.number}: {r.reason_label}</strong> · {r.reason}
                <span className="sub">{r.preview.days !== 0 ? `Finish ${shift(r.preview.days)}` : "Finish unchanged"} · proposed by {r.requested_by}, {date(r.requested_at.slice(0, 10))}
                  {r.decided_by && ` · ${r.status === "withdrawn" ? "withdrawn" : "decided"} by ${r.decided_by}${r.decided_as === "delegate" ? " (standing in)" : ""}`}
                  {r.decision_note && `: “${r.decision_note}”`}</span>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
