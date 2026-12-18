import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { ApiError, api } from "../../lib/api";
import { PendingChange } from "../../lib/approvals";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

type Policy = { steps: string[]; gst_rate: string; terms: string; describe: string; pending: PendingChange[]; default_terms: string };
const DUTIES: [string, string, string][] = [
  ["purchase_head", "Purchase head", "Checks vendor, make, quantity and rate against the materials list."],
  ["finance_head", "Finance head", "Checks the budget, payment terms and cash flow."],
  ["ceo", "CEO", "Final approval."],
];

export default function PurchaseApprovals() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings", "purchase"], queryFn: () => api<Policy>("/api/supply/policy") });
  const [f, setF] = useState<{ steps: string[]; gst_rate: string; terms: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  useEffect(() => { if (q.data && !f) setF({ steps: q.data.steps, gst_rate: q.data.gst_rate, terms: q.data.terms }); }, [q.data, f]);
  const save = useMutation({
    mutationFn: () => api<{ status: string; message: string }>("/api/supply/policy", { method: "PUT", body: JSON.stringify(f) }),
    onSuccess: (r) => {
      for (const k of [["settings"], ["approvals"], ["supply"]]) qc.invalidateQueries({ queryKey: k });
      setF(null); setError(null); setNotice(r.message);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not save. Try again."),
  });
  const withdraw = useMutation({
    mutationFn: (id: string) => api(`/api/settings/changes/${id}/withdraw`, { method: "POST" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["settings"] }); qc.invalidateQueries({ queryKey: ["approvals"] }); setNotice("Change withdrawn."); },
  });
  if (q.isLoading || !f) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const pending = q.data.pending[0];
  const toggle = (d: string) => setF({ ...f, steps: f.steps.includes(d) ? f.steps.filter((x) => x !== d) : [...f.steps, d] });
  return (
    <div className="page">
      <SettingsHeader title="Settings" summary="Who approves purchase orders, and what every order says by default. Changes wait for the CEO once a CEO is assigned." />
      {notice && <div className="notice" role="status"><CheckIcon />{notice}</div>}
      {pending && (
        <div className="callout" role="note">
          Waiting for the CEO to approve: {pending.summary}. Proposed by {pending.proposed_by}.{" "}
          <button className="link-btn" onClick={() => withdraw.mutate(pending.id)}>Withdraw</button>
        </div>
      )}
      <section className="panel" aria-labelledby="pa-h">
        <div className="panel-head"><h2 id="pa-h">Purchase order approval</h2><span className="aside">{q.data.describe}</span></div>
        <div className="panel-body">
          <fieldset className="supplies" disabled={!!pending}>
            <legend className="field-label">Every purchase order is approved by, in this order</legend>
            {DUTIES.map(([d, label, what]) => (
              <label key={d} className="check-row">
                <input type="checkbox" checked={f.steps.includes(d)} onChange={() => toggle(d)} />
                <span><strong>{label}</strong><span className="sub">{what}</span></span>
              </label>
            ))}
            <p className="field-hint">Each step needs a different person, none of them whoever sent the order. Who holds each duty, and stand-ins, are set in Approvers.</p>
          </fieldset>
          <div className="form-grid" style={{ marginTop: 18 }}>
            <label className="field"><span className="field-label">GST rate on new orders (%)</span>
              <input inputMode="decimal" value={f.gst_rate} disabled={!!pending} onChange={(e) => setF({ ...f, gst_rate: e.target.value })} /></label>
            <label className="field field-wide"><span className="field-label">Terms printed on new orders</span>
              <textarea rows={4} value={f.terms} disabled={!!pending} onChange={(e) => setF({ ...f, terms: e.target.value })} />
              <button type="button" className="link-btn" style={{ justifySelf: "start" }} onClick={() => setF({ ...f, terms: q.data.default_terms })}>Use the standard terms</button></label>
          </div>
          {error && <div className="form-error" role="alert">{error}</div>}
          <div className="form-actions">
            <button className="btn btn-primary" disabled={save.isPending || !!pending} onClick={() => save.mutate()}>Save</button>
          </div>
        </div>
      </section>
    </div>
  );
}
