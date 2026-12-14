import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { ApiError, api } from "../../lib/api";
import { Term } from "../../lib/commercial";
import { PendingChange } from "../../lib/approvals";
import { inrCompact } from "../../lib/format";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

type Rule = { name: string; below_margin_pct: string | null; above_value_inr: string | null; below_cost: boolean; steps: string[]; describe?: string };
type Policy = {
  margin_floor_pct: string; default_margin_pct: string; gst_rate: string; validity_days: number; tariff_per_kwh: string;
  payment_terms: Term[]; customer_note: string; gst_rates: string[]; approval_rules: Rule[];
  duties: { key: string; label: string }[]; pending: PendingChange[]; ceo: string | null;
  visibility: { role: string; label: string; level: string }[]; visibility_levels: { key: string; label: string }[];
  freight_mode: string; freight_rate_per_kwp: string; freight_modes: { key: string; label: string }[];
  result?: { status: "applied" | "pending" | "unchanged"; message: string };
};
const EDITABLE = ["default_margin_pct", "gst_rate", "validity_days", "tariff_per_kwh", "payment_terms", "customer_note", "approval_rules",
  "freight_mode", "freight_rate_per_kwp"] as const;
const pick = (p: Policy) => ({
  ...Object.fromEntries(EDITABLE.map((k) => [k, k === "approval_rules"
    ? p.approval_rules.map(({ name, below_margin_pct, above_value_inr, below_cost, steps }) => ({ name, below_margin_pct, above_value_inr, below_cost, steps }))
    : p[k]])),
  cost_visibility: Object.fromEntries(p.visibility.map((v) => [v.role, v.level])),
});
const LEVEL_HELP: Record<string, string> = {
  full: "Item costs, design costs, margins",
  margin: "The overall margin %, and costs of lines they add",
  prices: "Selling prices only; told when approval is needed",
};

export default function QuotePolicy() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings", "quotations"], queryFn: () => api<Policy>("/api/settings/quotations") });
  const [f, setF] = useState<Policy | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  useEffect(() => { if (q.data && !f) setF(structuredClone(q.data)); }, [q.data, f]);

  const save = useMutation({
    mutationFn: (body: Policy) => api<Policy>("/api/settings/quotations", { method: "PUT", body: JSON.stringify(pick(body)) }),
    onSuccess: (p) => {
      qc.setQueryData(["settings", "quotations"], p);
      for (const k of [["com"], ["settings", "audit"], ["approvals"]]) qc.invalidateQueries({ queryKey: k });
      setF(structuredClone(p)); setSaved(p.result?.message ?? "Saved."); setError(null);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The quotation policy could not be saved. Try again."),
  });
  const withdraw = useMutation({
    mutationFn: (id: string) => api(`/api/settings/changes/${id}/withdraw`, { method: "POST" }),
    onSuccess: () => { q.refetch().then((r) => r.data && setF(structuredClone(r.data))); qc.invalidateQueries({ queryKey: ["approvals"] }); setSaved("Change withdrawn."); },
  });

  if (q.isLoading || !f) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const dirty = JSON.stringify(pick(f)) !== JSON.stringify(pick(q.data));
  const edit = (fn: (d: Policy) => void) => { setSaved(null); setF((d) => { const c = structuredClone(d!); fn(c); return c; }); };
  const termsTotal = f.payment_terms.reduce((a, t) => a + (Number(t.percent) || 0), 0);
  const floor = Math.max(0, ...f.approval_rules.map((r) => Number(r.below_margin_pct) || 0)), start = Number(f.default_margin_pct);
  const marginError = !(start >= floor && start < 90) ? `The starting margin should be at or above ${floor}%, the highest margin in the rules.` : undefined;
  const ruleError = f.approval_rules.some((r) => !r.name.trim()) ? "Give every rule a name."
    : f.approval_rules.some((r) => !r.below_margin_pct && !r.above_value_inr && !r.below_cost) ? "Every rule needs at least one condition."
    : f.approval_rules.some((r) => r.steps.length === 0) ? "Every rule needs at least one approver." : undefined;
  const pending = q.data.pending[0];
  const setRule = (i: number, fn: (r: Rule) => void) => edit((d) => fn(d.approval_rules[i]));

  return (
    <div className="page">
      <SettingsHeader title="Settings" summary="How quotations are priced: the lowest margin a salesperson can offer alone, and the standard terms." />
      {saved && <div className="notice" role="status"><CheckIcon />{saved}</div>}
      {pending && (
        <div className="callout" role="note">
          Waiting for {q.data.ceo ?? "the CEO"} to approve: {pending.summary}. Proposed by {pending.proposed_by}. The rules below are the ones in force.{" "}
          <button className="link-btn" onClick={() => withdraw.mutate(pending.id)}>Withdraw</button>
        </div>
      )}
      <section className="panel" aria-labelledby="qp-r">
        <div className="panel-head"><h2 id="qp-r">Approval rules</h2><span className="aside">A quotation that meets any rule needs approval; steps from all matching rules run in order</span></div>
        <div className="panel-body table-wrap">
          <table className="data rules">
            <thead><tr><th>Rule</th><th>Margin under</th><th>Price before GST above</th><th>A line below cost</th><th>Who approves, in order</th><th aria-label="Remove" /></tr></thead>
            <tbody>
              {f.approval_rules.map((r, i) => (
                <tr key={i}>
                  <td><input aria-label="Rule name" value={r.name} disabled={!!pending} onChange={(e) => setRule(i, (x) => { x.name = e.target.value; })} /></td>
                  <td className="nowrap"><input className="num-in" aria-label={`${r.name}: margin under`} inputMode="decimal" placeholder="Any" disabled={!!pending}
                                                value={r.below_margin_pct ?? ""} onChange={(e) => setRule(i, (x) => { x.below_margin_pct = e.target.value || null; })} /> %</td>
                  <td className="nowrap">₹ <input className="num-in wide" aria-label={`${r.name}: price above`} inputMode="decimal" placeholder="Any" disabled={!!pending}
                                                  value={r.above_value_inr ?? ""} onChange={(e) => setRule(i, (x) => { x.above_value_inr = e.target.value || null; })} />
                    {r.above_value_inr && Number(r.above_value_inr) > 0 && <span className="sub">{inrCompact(r.above_value_inr)}</span>}</td>
                  <td><input type="checkbox" aria-label={`${r.name}: a line below cost`} checked={r.below_cost} disabled={!!pending}
                             onChange={(e) => setRule(i, (x) => { x.below_cost = e.target.checked; })} /></td>
                  <td>
                    <span className="step-picks">
                      {f.duties.map((du) => (
                        <label key={du.key} className={r.steps.includes(du.key) ? "on" : ""}>
                          <input type="checkbox" checked={r.steps.includes(du.key)} disabled={!!pending}
                                 onChange={(e) => setRule(i, (x) => { x.steps = f.duties.map((y) => y.key).filter((k) => k === du.key ? e.target.checked : x.steps.includes(k)); })} />
                          {du.label}
                        </label>
                      ))}
                    </span>
                  </td>
                  <td><button className="link-btn" disabled={!!pending} onClick={() => edit((d) => { d.approval_rules.splice(i, 1); })}>Remove</button></td>
                </tr>
              ))}
            </tbody>
          </table>
          <div style={{ padding: "10px 16px 14px" }}>
            <button className="btn btn-small btn-ghost" disabled={!!pending}
                    onClick={() => edit((d) => d.approval_rules.push({ name: "", below_margin_pct: null, above_value_inr: null, below_cost: false, steps: ["ceo"] }))}>Add a rule</button>
            {ruleError && <p className="field-error">{ruleError}</p>}
            <p className="fine">When conditions are combined in one rule, all of them must hold. Quotations meeting no rule are approved when the salesperson finalises them.</p>
          </div>
        </div>
      </section>
      <section className="panel" aria-labelledby="qp-v">
        <div className="panel-head"><h2 id="qp-v">Who sees costs and margins</h2><span className="aside">Anyone holding an approval duty always sees everything</span></div>
        <div className="panel-body table-wrap">
          <table className="data visibility">
            <thead><tr><th>Role</th>{f.visibility_levels.map((l) => <th key={l.key}>{l.label}<span className="sub">{LEVEL_HELP[l.key]}</span></th>)}</tr></thead>
            <tbody>
              {f.visibility.map((v, i) => (
                <tr key={v.role}>
                  <td><strong>{v.label}</strong></td>
                  {f.visibility_levels.map((l) => (
                    <td key={l.key}>
                      <input type="radio" name={`vis-${v.role}`} aria-label={`${v.label}: ${l.label}`} checked={v.level === l.key} disabled={!!pending}
                             onChange={() => edit((d) => { d.visibility[i].level = l.key; })} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="fine" style={{ padding: "8px 16px 14px", margin: 0 }}>Hidden figures are removed before they leave the server, so they cannot be read from the browser either. Applies to quotations, designs and the item list.</p>
        </div>
      </section>
      <div className="setup-grid">
        <section className="panel" aria-labelledby="qp-m">
          <div className="panel-head"><h2 id="qp-m">Margin</h2></div>
          <div className="panel-body">
            <label className="field"><span className="field-label">Starting margin (%)</span>
              <input inputMode="decimal" value={f.default_margin_pct} disabled={!!pending} onChange={(e) => edit((d) => { d.default_margin_pct = e.target.value; })} />
              <span className="field-hint">New quotations are priced at this margin on every line. The floor shown to salespeople is {floor}%, the highest margin in the rules.</span>
            </label>
            {marginError && <p className="field-error">{marginError}</p>}
            <p className="fine">Margin is on the selling price: a ₹100 price with ₹82 cost is an 18% margin.</p>
          </div>
        </section>
        <section className="panel" aria-labelledby="qp-d">
          <div className="panel-head"><h2 id="qp-d">Defaults for new quotations</h2></div>
          <div className="panel-body">
            <div className="form-grid">
              <label className="field"><span className="field-label">GST rate</span>
                <select value={f.gst_rate} onChange={(e) => edit((d) => { d.gst_rate = e.target.value; })}>
                  {f.gst_rates.map((r) => <option key={r} value={r}>{r}%</option>)}
                </select>
                <span className="field-hint">The rate your CA has confirmed for your usual supply.</span>
              </label>
              <label className="field"><span className="field-label">Valid for (days)</span>
                <input inputMode="numeric" value={f.validity_days} onChange={(e) => edit((d) => { d.validity_days = Number(e.target.value) || 0; })} />
              </label>
              <label className="field"><span className="field-label">Freight, by default</span>
                <select value={f.freight_mode} disabled={!!pending} onChange={(e) => edit((d) => { d.freight_mode = e.target.value; })}>
                  {f.freight_modes.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
                </select>
                <span className="field-hint">Salespeople can change it on each quotation.</span>
              </label>
              <label className="field"><span className="field-label">Freight estimate (₹ per kWp)</span>
                <input inputMode="decimal" value={f.freight_rate_per_kwp} disabled={!!pending} onChange={(e) => edit((d) => { d.freight_rate_per_kwp = e.target.value; })} />
                <span className="field-hint">{Number(f.freight_rate_per_kwp) > 0 ? `About ₹${(Number(f.freight_rate_per_kwp) * 500 / 100000).toFixed(2)} L for a 500 kWp plant.` : "Set it from your recent transporter bills; 0 means no freight is counted."}</span>
              </label>
              <label className="field"><span className="field-label">Typical tariff (₹ per kWh)</span>
                <input inputMode="decimal" value={f.tariff_per_kwh} onChange={(e) => edit((d) => { d.tariff_per_kwh = e.target.value; })} />
                <span className="field-hint">Used for savings until the salesperson enters the customer's own tariff.</span>
              </label>
            </div>
          </div>
        </section>
        <section className="panel span-2" aria-labelledby="qp-t">
          <div className="panel-head"><h2 id="qp-t">Standard payment milestones</h2><span className={`aside${termsTotal !== 100 ? " bad-text" : ""}`}>{termsTotal}% of 100%</span></div>
          <div className="panel-body">
            <table className="data terms">
              <tbody>
                {f.payment_terms.map((t, i) => (
                  <tr key={i}>
                    <td><input aria-label="Milestone" value={t.label} onChange={(e) => edit((d) => { d.payment_terms[i].label = e.target.value; })} /></td>
                    <td className="r nowrap"><input className="num-in" aria-label={`Percent for ${t.label}`} inputMode="decimal" value={t.percent}
                                                    onChange={(e) => edit((d) => { d.payment_terms[i].percent = e.target.value; })} /> %</td>
                    <td><button className="link-btn" onClick={() => edit((d) => { d.payment_terms.splice(i, 1); })} aria-label={`Remove ${t.label}`}>Remove</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
            <button className="btn btn-small btn-ghost" style={{ marginTop: 10 }} onClick={() => edit((d) => d.payment_terms.push({ label: "", percent: "0" }))}>Add a milestone</button>
          </div>
        </section>
        <section className="panel" aria-labelledby="qp-n">
          <div className="panel-head"><h2 id="qp-n">Standard terms on the proposal</h2></div>
          <div className="panel-body">
            <textarea className="full" rows={5} aria-labelledby="qp-n" value={f.customer_note} onChange={(e) => edit((d) => { d.customer_note = e.target.value; })} />
          </div>
        </section>
      </div>
      {error && <div className="form-error" role="alert">{error}</div>}
      <div className="save-bar">
        <span className="muted">{pending ? "A change is waiting for the CEO." : dirty ? "You have unsaved changes." : "Saved."}</span>
        <button className="btn btn-ghost" disabled={!dirty} onClick={() => { setF(structuredClone(q.data!)); setSaved(null); }}>Discard</button>
        <button className="btn btn-primary" disabled={!dirty || !!pending || !!marginError || !!ruleError || termsTotal !== 100 || save.isPending} onClick={() => save.mutate(f)}>
          {save.isPending ? "Saving…" : q.data.ceo ? "Send to the CEO for approval" : "Save quotation policy"}
        </button>
      </div>
    </div>
  );
}
