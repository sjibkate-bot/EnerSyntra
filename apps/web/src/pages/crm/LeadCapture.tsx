import { FormEvent, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { SeverityIcon } from "../../components/Brand";
import { ApiError, api, session } from "../../lib/api";
import { Duplicate, Estimate, Lead, limitLabel, useDebounced, useMeta } from "../../lib/crm";
import { inrCompact, kwp } from "../../lib/format";

type Form = {
  company_name: string; contact_name: string; designation: string; phone: string; email: string; gstin: string;
  city: string; state: string; industry: string; source: string; tariff_category: string;
  monthly_bill_inr: string; sanctioned_load_kva: string; roof_area_sqm: string; owner: string; notes: string;
};

const EMPTY: Form = {
  company_name: "", contact_name: "", designation: "", phone: "", email: "", gstin: "", city: "", state: "Maharashtra",
  industry: "", source: "website", tariff_category: "HT", monthly_bill_inr: "", sanctioned_load_kva: "", roof_area_sqm: "",
  owner: "", notes: "",
};

const num = (v: string) => (v.trim() === "" ? null : v.replace(/,/g, ""));

export default function LeadCapture() {
  const meta = useMeta();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const me = session.user();
  const [f, setF] = useState<Form>({ ...EMPTY, owner: me?.role === "sales" ? me.name : "" });
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof Form) => (e: { target: { value: string } }) => setF((p) => ({ ...p, [k]: e.target.value }));

  // Live size estimate from the energy profile.
  const energy = useDebounced({ b: num(f.monthly_bill_inr), l: num(f.sanctioned_load_kva), r: num(f.roof_area_sqm), t: f.tariff_category });
  const estimate = useQuery({
    queryKey: ["estimate", energy],
    queryFn: () => api<Estimate>("/api/crm/estimate", {
      method: "POST",
      body: JSON.stringify({ monthly_bill_inr: energy.b, sanctioned_load_kva: energy.l, roof_area_sqm: energy.r, tariff_category: energy.t || null }),
    }),
    enabled: Boolean(energy.b || energy.l || energy.r),
  });

  // Live duplicate check on identity fields.
  const identity = useDebounced({ gstin: f.gstin.trim(), phone: f.phone.trim(), email: f.email.trim(), company: f.company_name.trim() }, 500);
  const dupParams = useMemo(() => new URLSearchParams(Object.entries(identity).filter(([, v]) => v.length >= 3)).toString(), [identity]);
  const dups = useQuery({
    queryKey: ["dups", dupParams],
    queryFn: () => api<Duplicate[]>(`/api/crm/duplicates?${dupParams}`),
    enabled: dupParams.length > 0,
  });

  const save = useMutation({
    mutationFn: () => api<Lead>("/api/crm/leads", {
      method: "POST",
      body: JSON.stringify({
        ...f,
        designation: f.designation || null, phone: f.phone || null, email: f.email || null, gstin: f.gstin || null,
        tariff_category: f.tariff_category || null, monthly_bill_inr: num(f.monthly_bill_inr),
        sanctioned_load_kva: num(f.sanctioned_load_kva), roof_area_sqm: num(f.roof_area_sqm),
      }),
    }),
    onSuccess: (lead) => {
      qc.invalidateQueries({ queryKey: ["leads"] });
      navigate("/app/crm/leads", { state: { saved: lead.company_name } });
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The lead could not be saved. Try again."),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!f.phone.trim() && !f.email.trim()) return setError("Add a phone number or an email address so the lead can be contacted.");
    save.mutate();
  }

  const m = meta.data;
  const est = estimate.data;
  const canEstimate = Boolean(energy.b || energy.l || energy.r);

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Capture lead</h1>
          <p>Record an enquiry from any source. The size estimate and duplicate check update as you type.</p>
        </div>
        <Link to="/app/crm/leads" className="btn btn-ghost">Cancel</Link>
      </div>

      <form className="capture" onSubmit={submit} noValidate>
        <div className="capture-main">
          <fieldset className="panel form-section">
            <legend>Company</legend>
            <div className="form-grid">
              <Field label="Company name" wide><input value={f.company_name} onChange={set("company_name")} required autoFocus /></Field>
              <Field label="Industry">
                <select value={f.industry} onChange={set("industry")} required>
                  <option value="">Choose…</option>
                  {m?.industries.map((i) => <option key={i}>{i}</option>)}
                </select>
              </Field>
              <Field label="GSTIN" hint="Optional. Used to find existing customers.">
                <input value={f.gstin} onChange={set("gstin")} maxLength={15} placeholder="27AAACS4821K1Z2" style={{ textTransform: "uppercase" }} />
              </Field>
              <Field label="City"><input value={f.city} onChange={set("city")} required /></Field>
              <Field label="State">
                <select value={f.state} onChange={set("state")}>{m?.states.map((s) => <option key={s}>{s}</option>)}</select>
              </Field>
            </div>
          </fieldset>

          <fieldset className="panel form-section">
            <legend>Contact</legend>
            <div className="form-grid">
              <Field label="Contact person"><input value={f.contact_name} onChange={set("contact_name")} required /></Field>
              <Field label="Designation"><input value={f.designation} onChange={set("designation")} placeholder="Plant head" /></Field>
              <Field label="Phone"><input type="tel" value={f.phone} onChange={set("phone")} placeholder="98200 41122" /></Field>
              <Field label="Email"><input type="email" value={f.email} onChange={set("email")} placeholder="name@company.com" /></Field>
            </div>
            <p className="form-note">A phone number or an email is needed.</p>
          </fieldset>

          <fieldset className="panel form-section">
            <legend>Energy profile</legend>
            <div className="form-grid">
              <Field label="Connection" group>
                <div className="segmented" role="radiogroup" aria-label="Connection">
                  {["HT", "LT"].map((t) => (
                    <label key={t} className={f.tariff_category === t ? "on" : ""}>
                      <input type="radio" name="tariff" value={t} checked={f.tariff_category === t} onChange={set("tariff_category")} />
                      {t === "HT" ? "HT (high tension)" : "LT (low tension)"}
                    </label>
                  ))}
                </div>
              </Field>
              <Field label="Average monthly bill (₹)"><input inputMode="numeric" value={f.monthly_bill_inr} onChange={set("monthly_bill_inr")} placeholder="11,50,000" /></Field>
              <Field label="Sanctioned load (kVA)"><input inputMode="numeric" value={f.sanctioned_load_kva} onChange={set("sanctioned_load_kva")} placeholder="450" /></Field>
              <Field label="Usable roof area (m²)" hint="Shadow-free area the customer can offer."><input inputMode="numeric" value={f.roof_area_sqm} onChange={set("roof_area_sqm")} placeholder="3,800" /></Field>
            </div>
          </fieldset>

          <fieldset className="panel form-section">
            <legend>Source and ownership</legend>
            <div className="form-grid">
              <Field label="Lead source">
                <select value={f.source} onChange={set("source")}>{m?.sources.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}</select>
              </Field>
              <Field label="Owner">
                <select value={f.owner} onChange={set("owner")} required>
                  <option value="">Choose…</option>
                  {m?.owners.map((o) => <option key={o}>{o}</option>)}
                </select>
              </Field>
              <Field label="Notes" wide><textarea rows={3} value={f.notes} onChange={set("notes")} placeholder="What did the customer ask for? When to call back?" /></Field>
            </div>
          </fieldset>

          {error && <div className="form-error" role="alert">{error}</div>}
          <div className="form-actions">
            <button className="btn btn-primary" type="submit" disabled={save.isPending}>{save.isPending ? "Saving…" : "Save lead"}</button>
            <Link to="/app/crm/leads" className="btn btn-ghost">Cancel</Link>
          </div>
        </div>

        <aside className="capture-side">
          <section className="panel side-card" aria-live="polite">
            <h2>Indicative system size</h2>
            {!canEstimate && <p className="muted">Enter the monthly bill, sanctioned load or roof area to see an estimate.</p>}
            {canEstimate && est?.kwp && (
              <>
                <div className="big-figure">{kwp(est.kwp)}</div>
                <p className="muted">
                  Limited by {limitLabel[est.limited_by ?? "consumption"]}. Indicative value {inrCompact(est.indicative_value_inr ?? 0)}.
                </p>
                <table className="limits">
                  <tbody>
                    <Limit label="By electricity use" value={est.by_consumption} active={est.limited_by === "consumption"} />
                    <Limit label="By sanctioned load" value={est.by_sanctioned_load} active={est.limited_by === "sanctioned_load"} />
                    <Limit label="By roof area" value={est.by_roof_area} active={est.limited_by === "roof_area"} />
                  </tbody>
                </table>
                <p className="fine">
                  Assumes ₹{est.assumptions.tariff_inr_per_kwh}/kWh, {est.assumptions.specific_yield_kwh_per_kwp} kWh per kWp a year,
                  {" "}{Number(est.assumptions.self_consumption_target_pct).toFixed(0)}% of use covered and {est.assumptions.roof_sqm_per_kwp} m² per kWp.
                  The site survey replaces this with an engineered size.
                </p>
              </>
            )}
          </section>

          <section className="panel side-card" aria-live="polite">
            <h2>Possible duplicates</h2>
            {!dups.data?.length && <p className="muted">{dupParams ? "No matching customers or open leads." : "Checks GSTIN, phone, email and company name."}</p>}
            {dups.data && dups.data.length > 0 && (
              <ul className="dup-list">
                {dups.data.map((d) => (
                  <li key={d.kind + d.id}>
                    <span className="pill pill-warning"><SeverityIcon severity="warning" />{d.kind === "customer" ? "Existing customer" : "Open lead"}</span>
                    <strong>{d.name}</strong>
                    <span className="muted">{d.city}{d.owner ? ` · owned by ${d.owner}` : ""} · {d.reasons.join(", ")}</span>
                  </li>
                ))}
              </ul>
            )}
            {dups.data && dups.data.length > 0 && (
              <p className="fine">You can still save. When you qualify the lead, link it to the existing customer instead of creating a new one.</p>
            )}
          </section>
        </aside>
      </form>
    </div>
  );
}

function Field({ label, hint, wide, group, children }: {
  label: string; hint?: string; wide?: boolean; group?: boolean; children: React.ReactNode;
}) {
  const Tag = group ? "div" : "label"; // a radio group has its own labels, so it cannot sit inside one
  return (
    <Tag className={`field${wide ? " field-wide" : ""}`}>
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </Tag>
  );
}

function Limit({ label, value, active }: { label: string; value: string | null; active: boolean }) {
  return (
    <tr className={active ? "on" : ""}>
      <td>{label}</td>
      <td className="r">{value ? kwp(value) : "–"}</td>
    </tr>
  );
}
