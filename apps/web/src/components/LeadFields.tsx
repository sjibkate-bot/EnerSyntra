import type { ReactNode } from "react";
import type { CrmMeta, Lead } from "../lib/crm";

/** Lead form values, as strings while being edited. */
export type LeadForm = {
  company_name: string; contact_name: string; designation: string; phone: string; email: string; gstin: string;
  city: string; state: string; industry: string; source: string; tariff_category: string;
  monthly_bill_inr: string; sanctioned_load_kva: string; roof_area_sqm: string; owner: string; notes: string;
};

export const EMPTY_LEAD: LeadForm = {
  company_name: "", contact_name: "", designation: "", phone: "", email: "", gstin: "", city: "", state: "Maharashtra",
  industry: "", source: "website", tariff_category: "HT", monthly_bill_inr: "", sanctioned_load_kva: "", roof_area_sqm: "",
  owner: "", notes: "",
};

export const num = (v: string) => (v.trim() === "" ? null : v.replace(/,/g, ""));

export function leadToForm(l: Lead): LeadForm {
  const n = (v: string | null) => (v === null ? "" : String(Number(v)));
  return {
    company_name: l.company_name, contact_name: l.contact_name, designation: l.designation ?? "", phone: l.phone ?? "",
    email: l.email ?? "", gstin: l.gstin ?? "", city: l.city, state: l.state, industry: l.industry, source: l.source,
    tariff_category: l.tariff_category ?? "", monthly_bill_inr: n(l.monthly_bill_inr), sanctioned_load_kva: n(l.sanctioned_load_kva),
    roof_area_sqm: n(l.roof_area_sqm), owner: l.owner, notes: l.notes,
  };
}

/** The request body for creating or updating a lead. */
export function leadBody(f: LeadForm) {
  return {
    ...f,
    designation: f.designation || null, phone: f.phone || null, email: f.email || null, gstin: f.gstin || null,
    tariff_category: f.tariff_category || null, monthly_bill_inr: num(f.monthly_bill_inr),
    sanctioned_load_kva: num(f.sanctioned_load_kva), roof_area_sqm: num(f.roof_area_sqm),
  };
}

/** The four sections of the lead form, shared by capture and edit. */
export function LeadFields({ f, setF, meta, autoFocus = false }: {
  f: LeadForm; setF: (u: (p: LeadForm) => LeadForm) => void; meta: CrmMeta | undefined; autoFocus?: boolean;
}) {
  const set = (k: keyof LeadForm) => (e: { target: { value: string } }) => setF((p) => ({ ...p, [k]: e.target.value }));
  const m = meta;
  return (
    <>
          <fieldset className="panel form-section">
            <legend>Company</legend>
            <div className="form-grid">
              <Field label="Company name" wide><input value={f.company_name} onChange={set("company_name")} required autoFocus={autoFocus} /></Field>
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

    </>
  );
}

export function Field({ label, hint, wide, group, children }: {
  label: string; hint?: string; wide?: boolean; group?: boolean; children: ReactNode;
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

