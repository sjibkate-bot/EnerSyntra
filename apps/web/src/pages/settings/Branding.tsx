import { CSSProperties, ChangeEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { BankDetails, DocFooter, DocHeader, Letterhead } from "../../components/Letterhead";
import { ApiError, api, session } from "../../lib/api";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

type Field = { key: keyof Letterhead; label: string; hint?: string; wide?: boolean; area?: boolean; placeholder?: string };
const GROUPS: { title: string; fields: Field[] }[] = [
  { title: "Letterhead", fields: [
    { key: "address", label: "Registered address", area: true, wide: true, placeholder: "Office, street\nArea\nCity, State PIN" },
    { key: "phone", label: "Phone" }, { key: "email", label: "Email" }, { key: "website", label: "Website" },
    { key: "pan", label: "PAN", placeholder: "AAGCI5501N" }, { key: "cin", label: "CIN", hint: "Companies only; leave blank otherwise." },
  ] },
  { title: "Bank details, printed on invoices", fields: [
    { key: "bank_account_name", label: "Account name" }, { key: "bank_name", label: "Bank" }, { key: "bank_branch", label: "Branch" },
    { key: "bank_account_number", label: "Account number" }, { key: "bank_ifsc", label: "IFSC", placeholder: "HDFC0001234" },
  ] },
  { title: "Signature and footer", fields: [
    { key: "signatory_name", label: "Authorised signatory" }, { key: "signatory_title", label: "Title", placeholder: "Director" },
    { key: "footer", label: "Footer on every page", wide: true, placeholder: "Subject to Pune jurisdiction. This is a computer-generated document." },
  ] },
];
const EDITABLE = GROUPS.flatMap((g) => g.fields.map((f) => f.key)).concat(["colour"]);
const pick = (b: Letterhead) => Object.fromEntries(EDITABLE.map((k) => [k, b[k] ?? ""]));

export default function Branding() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings", "branding"], queryFn: () => api<Letterhead>("/api/settings/branding") });
  const [f, setF] = useState<Letterhead | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (q.data && !f) setF(structuredClone(q.data)); }, [q.data, f]);

  const done = (b: Letterhead, msg: string) => {
    qc.setQueryData(["settings", "branding"], b);
    qc.setQueryData(["branding"], b);
    qc.invalidateQueries({ queryKey: ["settings", "audit"] });
    setF(structuredClone(b)); setError(null); setNotice(msg);
  };
  const fail = (e: unknown) => { setNotice(null); setError(e instanceof ApiError ? e.message : "That did not work. Try again."); };
  const save = useMutation({
    mutationFn: () => api<Letterhead>("/api/settings/branding", { method: "PUT", body: JSON.stringify(pick(f!)) }),
    onSuccess: (b) => done(b, "Branding saved. Every printed document uses it from now on."), onError: fail,
  });
  const upload = useMutation({
    mutationFn: async (file: File) => {
      const body = new FormData();
      body.append("file", file);
      const res = await fetch("/api/settings/branding/logo", { method: "POST", body, headers: { Authorization: `Bearer ${session.token()}` } });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new ApiError(res.status, typeof data.detail === "string" ? data.detail : "The logo could not be uploaded.");
      return data as Letterhead;
    },
    onSuccess: (b) => done({ ...f!, logo: b.logo }, "Logo updated."), onError: fail,
  });
  const removeLogo = useMutation({
    mutationFn: () => api<Letterhead>("/api/settings/branding/logo", { method: "DELETE" }),
    onSuccess: (b) => done({ ...f!, logo: b.logo }, "Logo removed. Documents show the company name instead."), onError: fail,
  });

  if (q.isLoading || !f) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const dirty = JSON.stringify(pick(f)) !== JSON.stringify(pick(q.data));
  const set = (k: keyof Letterhead, v: string) => { setNotice(null); setF((x) => x && { ...x, [k]: v }); };
  const pickFile = (e: ChangeEvent<HTMLInputElement>) => { const file = e.target.files?.[0]; if (file) upload.mutate(file); e.target.value = ""; };

  return (
    <div className="page">
      <SettingsHeader title="Settings" summary="How your documents look: proposals today, and purchase orders, invoices, delivery challans, GRNs and reports as they are added." />
      {notice && <div className="notice" role="status"><CheckIcon />{notice}</div>}
      <div className="brand-layout">
        <div>
          <section className="panel" aria-labelledby="br-logo">
            <div className="panel-head"><h2 id="br-logo">Logo and colour</h2></div>
            <div className="panel-body brand-logo-row">
              <div className="brand-logo-box">{f.logo ? <img src={f.logo} alt="Current logo" /> : <span className="muted">No logo: documents show “{f.name}”.</span>}</div>
              <div className="brand-logo-actions">
                <input ref={fileRef} type="file" accept="image/png,image/jpeg" hidden onChange={pickFile} />
                <button className="btn btn-small btn-ghost" onClick={() => fileRef.current?.click()} disabled={upload.isPending}>{upload.isPending ? "Uploading…" : f.logo ? "Replace logo" : "Upload logo"}</button>
                {f.logo && <button className="link-btn" onClick={() => removeLogo.mutate()}>Remove</button>}
                <span className="field-hint">PNG or JPEG, up to 300 KB. A wide logo on a white background prints best.</span>
              </div>
              <label className="field brand-colour"><span className="field-label">Brand colour</span>
                <span className="input-with-action">
                  <input type="color" aria-label="Pick a colour" value={f.colour} onChange={(e) => set("colour", e.target.value)} />
                  <input value={f.colour} onChange={(e) => set("colour", e.target.value)} />
                </span>
                <span className="field-hint">Used for headings and rules. It must be dark enough to read on white paper.</span>
              </label>
            </div>
          </section>
          <section className="panel">
            <div className="panel-body fine">
              Company name, legal name, GSTIN and state come from <Link to="/app/settings/company">Company</Link>: {f.legal_name || f.name}{f.gstin && `, GSTIN ${f.gstin}`}, {f.state}.
            </div>
          </section>
          {GROUPS.map((g) => (
            <section className="panel" key={g.title} aria-label={g.title}>
              <div className="panel-head"><h2>{g.title}</h2></div>
              <div className="panel-body">
                <div className="form-grid">
                  {g.fields.map((fl) => (
                    <label key={fl.key} className={`field${fl.wide ? " field-wide" : ""}`}><span className="field-label">{fl.label}</span>
                      {fl.area ? <textarea className="full" rows={3} value={String(f[fl.key] ?? "")} placeholder={fl.placeholder} onChange={(e) => set(fl.key, e.target.value)} />
                        : <input value={String(f[fl.key] ?? "")} placeholder={fl.placeholder} onChange={(e) => set(fl.key, e.target.value)} />}
                      {fl.hint && <span className="field-hint">{fl.hint}</span>}
                      {f.bank_masked && (fl.key === "bank_account_number" || fl.key === "bank_ifsc") &&
                        <span className="field-hint">Masked: only Finance and Purchase see it in full. To change it, clear the box and type the new value.</span>}
                    </label>
                  ))}
                </div>
              </div>
            </section>
          ))}
          {error && <div className="form-error" role="alert">{error}</div>}
          <div className="save-bar">
            <span className="muted">{dirty ? "You have unsaved changes." : "Saved."}</span>
            <button className="btn btn-ghost" disabled={!dirty} onClick={() => { setF(structuredClone(q.data!)); setNotice(null); }}>Discard</button>
            <button className="btn btn-primary" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>{save.isPending ? "Saving…" : "Save branding"}</button>
          </div>
        </div>
        <aside className="brand-preview" aria-label="Preview">
          <div className="brand-preview-label">Preview: top and bottom of a printed page</div>
          <div className="proposal brand-sheet" style={{ "--doc-accent": /^#[0-9a-f]{6}$/i.test(f.colour) ? f.colour : "#007a32" } as CSSProperties}>
            <DocHeader brand={f} refs={[["Invoice", "INV-0053"], ["Date", "14 Dec 2026"], ["Due", "13 Jan 2027"]]} />
            <h2>Amount due</h2>
            <table className="pp-table"><tbody><tr><td>Milestone 2: supply of modules and inverters</td><td className="r">₹12,00,000</td></tr></tbody></table>
            <BankDetails brand={f} />
            <DocFooter brand={f} />
          </div>
        </aside>
      </div>
    </div>
  );
}
