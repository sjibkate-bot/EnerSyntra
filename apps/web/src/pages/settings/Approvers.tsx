import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { ApiError, api } from "../../lib/api";
import { PendingChange } from "../../lib/approvals";
import { todayIso } from "../../lib/format";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

type HolderRow = { duty: string; label: string; user_id: string | null; delegate_user_id: string | null; delegate_until: string | null };
type Data = {
  holders: (HolderRow & { user_name: string | null; delegate_name: string | null })[];
  users: { id: string; name: string; email: string; role: string }[];
  pending: PendingChange[]; ceo: string | null;
  result?: { status: "applied" | "pending" | "unchanged"; message: string };
};

const WHAT: Record<string, string> = {
  purchase_head: "Confirms the costs behind a discount. First in the chain.",
  finance_head: "Checks margin, cash flow and payment terms. Second.",
  ceo: "Makes the final commercial call. Last. Also approves changes to business rules, and takes any step whose duty has no holder.",
};

export default function Approvers() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings", "approvers"], queryFn: () => api<Data>("/api/settings/approvers") });
  const [rows, setRows] = useState<HolderRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const reset = (d: Data) => setRows(d.holders.map(({ duty, label, user_id, delegate_user_id, delegate_until }) => ({ duty, label, user_id, delegate_user_id, delegate_until })));
  useEffect(() => { if (q.data && !rows) reset(q.data); }, [q.data, rows]);

  const save = useMutation({
    mutationFn: () => api<Data>("/api/settings/approvers", { method: "PUT", body: JSON.stringify({ holders: rows }) }),
    onSuccess: (d) => {
      qc.setQueryData(["settings", "approvers"], d);
      for (const k of [["approvals"], ["settings", "audit"]]) qc.invalidateQueries({ queryKey: k });
      reset(d); setError(null); setNotice(d.result?.message ?? "Saved.");
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The approvers could not be saved. Try again."),
  });
  const withdraw = useMutation({
    mutationFn: (id: string) => api(`/api/settings/changes/${id}/withdraw`, { method: "POST" }),
    onSuccess: () => { q.refetch(); qc.invalidateQueries({ queryKey: ["approvals"] }); setNotice("Change withdrawn."); },
  });

  if (q.isLoading || !rows) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const d = q.data;
  const original = d.holders.map(({ duty, label, user_id, delegate_user_id, delegate_until }) => ({ duty, label, user_id, delegate_user_id, delegate_until }));
  const dirty = JSON.stringify(rows) !== JSON.stringify(original);
  const set = (i: number, k: keyof HolderRow, v: string | null) => { setNotice(null); setRows((r) => r!.map((x, j) => j === i ? { ...x, [k]: v } : x)); };
  const pending = d.pending[0];

  return (
    <div className="page">
      <SettingsHeader title="Settings" summary="Who approves quotations that break the rules. Approval is a duty given to a person, separate from what their role can open." />
      {notice && <div className="notice" role="status"><CheckIcon />{notice}</div>}
      {pending && (
        <div className="callout" role="note">
          Waiting for {d.ceo ?? "the CEO"} to approve: {pending.summary}. Proposed by {pending.proposed_by}.{" "}
          <button className="link-btn" onClick={() => withdraw.mutate(pending.id)}>Withdraw</button>
        </div>
      )}
      <section className="panel" aria-labelledby="apv-h">
        <div className="panel-head"><h2 id="apv-h">Approval duties</h2></div>
        <div className="panel-body table-wrap">
          <table className="data duties">
            <thead><tr><th>Duty</th><th>Held by</th><th>Stand-in while away</th><th>Stand-in until</th></tr></thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={r.duty}>
                  <td><strong>{r.label}</strong><span className="sub">{WHAT[r.duty]}</span></td>
                  <td>
                    <select aria-label={`${r.label} held by`} value={r.user_id ?? ""} disabled={!!pending}
                            onChange={(e) => set(i, "user_id", e.target.value || null)}>
                      <option value="">Nobody{r.duty !== "ceo" ? " (the CEO takes this step)" : ""}</option>
                      {d.users.map((u) => <option key={u.id} value={u.id}>{u.name} ({u.role})</option>)}
                    </select>
                  </td>
                  <td>
                    <select aria-label={`${r.label} stand-in`} value={r.delegate_user_id ?? ""} disabled={!!pending || !r.user_id}
                            onChange={(e) => { set(i, "delegate_user_id", e.target.value || null); if (!e.target.value) set(i, "delegate_until", null); }}>
                      <option value="">None</option>
                      {d.users.filter((u) => u.id !== r.user_id).map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
                    </select>
                  </td>
                  <td>
                    <input type="date" aria-label={`${r.label} stand-in until`} min={todayIso()} value={r.delegate_until ?? ""}
                           disabled={!!pending || !r.delegate_user_id} onChange={(e) => set(i, "delegate_until", e.target.value || null)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="panel">
        <div className="panel-body">
          <ul className="plain-list">
            <li>Steps run in order. Each needs a different person, and never the person who submitted the quotation.</li>
            <li>A stand-in can approve for the duty until the end of the date shown, then the duty returns to its holder.</li>
            <li>{d.ceo ? <>Changes here and to the quotation rules take effect once <strong>{d.ceo}</strong> (CEO) approves them, unless the CEO makes them.</>
              : "No CEO is assigned yet, so changes apply at once. Once a CEO is assigned, later changes wait for the CEO."}</li>
          </ul>
        </div>
      </section>
      {error && <div className="form-error" role="alert">{error}</div>}
      <div className="save-bar">
        <span className="muted">{pending ? "A change is waiting for the CEO." : dirty ? "You have unsaved changes." : "Saved."}</span>
        <button className="btn btn-ghost" disabled={!dirty} onClick={() => reset(d)}>Discard</button>
        <button className="btn btn-primary" disabled={!dirty || !!pending || save.isPending} onClick={() => save.mutate()}>
          {d.ceo ? "Send to the CEO for approval" : "Save approvers"}
        </button>
      </div>
    </div>
  );
}
