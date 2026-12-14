import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { ApiError, api } from "../../lib/api";
import { Term } from "../../lib/commercial";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

type Policy = {
  margin_floor_pct: string; default_margin_pct: string; gst_rate: string; validity_days: number; tariff_per_kwh: string;
  payment_terms: Term[]; customer_note: string; gst_rates: string[];
};

export default function QuotePolicy() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings", "quotations"], queryFn: () => api<Policy>("/api/settings/quotations") });
  const [f, setF] = useState<Policy | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (q.data && !f) setF(structuredClone(q.data)); }, [q.data, f]);

  const save = useMutation({
    mutationFn: (body: Policy) => api<Policy>("/api/settings/quotations", { method: "PUT", body: JSON.stringify(body) }),
    onSuccess: (p) => {
      qc.setQueryData(["settings", "quotations"], p);
      qc.invalidateQueries({ queryKey: ["com"] });
      qc.invalidateQueries({ queryKey: ["settings", "audit"] });
      setF(structuredClone(p)); setSaved(true); setError(null);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The quotation policy could not be saved. Try again."),
  });

  if (q.isLoading || !f) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const dirty = JSON.stringify(f) !== JSON.stringify(q.data);
  const edit = (fn: (d: Policy) => void) => { setSaved(false); setF((d) => { const c = structuredClone(d!); fn(c); return c; }); };
  const termsTotal = f.payment_terms.reduce((a, t) => a + (Number(t.percent) || 0), 0);
  const floor = Number(f.margin_floor_pct), start = Number(f.default_margin_pct);
  const marginError = !(floor >= 0 && floor < 60) ? "Set the floor between 0 and 60%."
    : !(start >= floor && start < 90) ? "The starting margin should be at or above the floor." : undefined;

  return (
    <div className="page">
      <SettingsHeader title="Settings" summary="How quotations are priced: the lowest margin a salesperson can offer alone, and the standard terms." />
      {saved && <div className="notice" role="status"><CheckIcon />Quotation policy saved. It applies to quotations finalised from now on.</div>}
      <div className="setup-grid">
        <section className="panel" aria-labelledby="qp-m">
          <div className="panel-head"><h2 id="qp-m">Margin</h2></div>
          <div className="panel-body">
            <div className="form-grid">
              <label className="field"><span className="field-label">Margin floor (%)</span>
                <input inputMode="decimal" value={f.margin_floor_pct} onChange={(e) => edit((d) => { d.margin_floor_pct = e.target.value; })} />
                <span className="field-hint">Under this, a quotation needs approval from someone with Manage access to Commercial.</span>
              </label>
              <label className="field"><span className="field-label">Starting margin (%)</span>
                <input inputMode="decimal" value={f.default_margin_pct} onChange={(e) => edit((d) => { d.default_margin_pct = e.target.value; })} />
                <span className="field-hint">New quotations are priced at this margin on every line.</span>
              </label>
            </div>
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
              <label className="field"><span className="field-label">Typical tariff (₹ per kWh)</span>
                <input inputMode="decimal" value={f.tariff_per_kwh} onChange={(e) => edit((d) => { d.tariff_per_kwh = e.target.value; })} />
                <span className="field-hint">Used for savings until the salesperson enters the customer's own tariff.</span>
              </label>
            </div>
          </div>
        </section>
        <section className="panel" aria-labelledby="qp-t">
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
        <span className="muted">{dirty ? "You have unsaved changes." : "Saved."}</span>
        <button className="btn btn-ghost" disabled={!dirty} onClick={() => { setF(structuredClone(q.data!)); setSaved(false); }}>Discard</button>
        <button className="btn btn-primary" disabled={!dirty || !!marginError || termsTotal !== 100 || save.isPending} onClick={() => save.mutate(f)}>
          {save.isPending ? "Saving…" : "Save quotation policy"}
        </button>
      </div>
    </div>
  );
}
