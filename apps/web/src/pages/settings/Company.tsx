import { FormEvent, useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { Field } from "../../components/LeadFields";
import { ApiError, api } from "../../lib/api";
import { Company as CompanyData } from "../../lib/settings";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

const GSTIN = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

export default function Company() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings", "company"], queryFn: () => api<CompanyData>("/api/settings/company") });
  const [f, setF] = useState<CompanyData | null>(null);
  const [tried, setTried] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (q.data && !f) setF(q.data); }, [q.data, f]);

  const save = useMutation({
    mutationFn: (body: CompanyData) => api<CompanyData>("/api/settings/company", { method: "PUT", body: JSON.stringify(body) }),
    onSuccess: (c) => {
      qc.setQueryData(["settings", "company"], c);
      qc.invalidateQueries({ queryKey: ["me"] });
      qc.invalidateQueries({ queryKey: ["settings", "audit"] });
      setF(c);
      setSaved(true);
      setTried(false);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The company details could not be saved. Try again."),
  });

  if (q.isLoading || !f) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const errs = {
    name: f.name.trim().length < 2 ? "Enter the company name." : undefined,
    gstin: f.gstin && !GSTIN.test(f.gstin.trim().toUpperCase()) ? "Enter a valid 15-character GSTIN, or leave it blank." : undefined,
  };
  const dirty = JSON.stringify(f) !== JSON.stringify(q.data);
  const set = (k: keyof CompanyData) => (e: { target: { value: string } }) => { setSaved(false); setF({ ...f, [k]: e.target.value }); };

  function submit(e: FormEvent) {
    e.preventDefault();
    setTried(true);
    setError(null);
    if (errs.name || errs.gstin) return;
    save.mutate(f!);
  }

  return (
    <div className="page">
      <SettingsHeader title="Settings" summary="Your company's name and registration details, used on documents and in the menu." />
      {saved && <div className="notice" role="status"><CheckIcon />Company details saved.</div>}
      <form className="panel narrow-panel" onSubmit={submit} noValidate>
        <div className="panel-body">
          <div className="form-grid">
            <Field label="Company name" required wide error={tried ? errs.name : undefined} k="co-name" hint="Shown in the menu and on screens.">
              <input value={f.name} onChange={set("name")} />
            </Field>
            <Field label="Legal name" wide hint="As registered; used on invoices. Leave blank to use the company name.">
              <input value={f.legal_name} onChange={set("legal_name")} />
            </Field>
            <Field label="GSTIN" error={tried ? errs.gstin : undefined} k="co-gstin">
              <input value={f.gstin} onChange={set("gstin")} maxLength={15} style={{ textTransform: "uppercase" }} />
            </Field>
            <Field label="State" required>
              <select value={f.state} onChange={set("state")}>{f.states.map((s) => <option key={s}>{s}</option>)}</select>
            </Field>
            <Field label="Financial year starts in" hint="April for most Indian companies.">
              <select value={f.financial_year_start} onChange={set("financial_year_start")}>{f.months.map((m) => <option key={m}>{m}</option>)}</select>
            </Field>
          </div>
          {error && <div className="form-error" role="alert">{error}</div>}
          <div className="form-actions">
            <button className="btn btn-primary" type="submit" disabled={!dirty || save.isPending}>{save.isPending ? "Saving…" : "Save company details"}</button>
            {dirty && <button className="btn btn-ghost" type="button" onClick={() => { setF(q.data!); setTried(false); }}>Discard</button>}
          </div>
        </div>
      </form>
    </div>
  );
}
