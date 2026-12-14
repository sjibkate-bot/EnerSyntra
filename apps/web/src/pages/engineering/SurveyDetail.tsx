import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { RecordActivity } from "../../components/RecordActivity";
import { RecordFiles } from "../../components/RecordFiles";
import { ApiError, api, session } from "../../lib/api";
import { useCan } from "../../lib/access";
import { Design, FieldSpec, Survey, designPill, surveyPill, useEngMeta } from "../../lib/engineering";
import { ago, date, kwp } from "../../lib/format";
import { LoadError, Loading } from "../Dashboard";
import { Fact } from "../crm/LeadDetail";

type Answer = boolean | "na" | null;
type Form = { data: Record<string, string>; checklist: Record<string, Answer>; checklist_notes: Record<string, string>; notes: string };

export default function SurveyDetail() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const meta = useEngMeta();
  const q = useQuery({ queryKey: ["eng", "survey", id], queryFn: () => api<Survey>(`/api/engineering/surveys/${id}`) });
  const canEdit = useCan("engineering", "edit");
  const canSeeSales = useCan("acquisition", "view");
  const me = session.user();
  const [form, setForm] = useState<Form | null>(null);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState<{ message: string; missing: string[] } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [locating, setLocating] = useState(false);

  useEffect(() => {
    if (q.data && !dirty) setForm({ data: { ...q.data.data }, checklist: { ...q.data.checklist }, checklist_notes: { ...q.data.checklist_notes }, notes: q.data.notes });
  }, [q.data, dirty]);

  const refresh = (s: Survey) => {
    qc.setQueryData(["eng", "survey", id], s);
    qc.invalidateQueries({ queryKey: ["eng"] });
    qc.invalidateQueries({ queryKey: ["activity", "survey", id] });
    qc.invalidateQueries({ queryKey: ["opp", s.opportunity_id] });
    qc.invalidateQueries({ queryKey: ["opps"] });
  };
  const fail = (fallback: string) => (e: unknown) => {
    setNotice(null);
    setError(e instanceof ApiError ? { message: e.message, missing: e.missing } : { message: fallback, missing: [] });
  };
  const put = () => api<Survey>(`/api/engineering/surveys/${id}`, { method: "PUT", body: JSON.stringify(form) });

  const save = useMutation({
    mutationFn: put,
    onSuccess: (s) => { setDirty(false); refresh(s); setError(null); setNotice("Survey saved."); },
    onError: fail("The survey could not be saved. Try again."),
  });
  const submit = useMutation({
    mutationFn: async () => {
      if (dirty) { await put(); setDirty(false); }
      return api<Survey>(`/api/engineering/surveys/${id}/submit`, { method: "POST" });
    },
    onSuccess: (s) => { refresh(s); setError(null); setNotice("Submitted. Someone else now checks and approves it."); },
    onError: (e) => { q.refetch(); fail("The survey could not be submitted. Try again.")(e); },
  });
  const decide = useMutation({
    mutationFn: (action: "approve" | "return") => api<Survey>(`/api/engineering/surveys/${id}/${action}`, { method: "POST" }),
    onSuccess: (s, action) => {
      refresh(s); setError(null);
      setNotice(action === "approve" ? "Survey approved. The opportunity has moved to Design, and the design can start." : "Sent back to the surveyor for corrections.");
    },
    onError: fail("That did not work. Try again."),
  });
  const start = useMutation({
    mutationFn: () => api<Design>("/api/engineering/designs", { method: "POST", body: JSON.stringify({ survey_id: id }) }),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ["eng"] }); navigate(`/app/engineering/designs/${d.id}`); },
    onError: fail("The design could not be started. Try again."),
  });

  if (q.isLoading || meta.isLoading || !form) return q.error ? <LoadError message={(q.error as Error).message} /> : <Loading />;
  if (!q.data || !meta.data) return <LoadError message="Site survey not found." />;
  const s = q.data;
  const m = meta.data;
  const editable = canEdit && s.status === "scheduled";
  const ownSubmission = s.submitted_by === me?.email;

  const setField = (k: string, v: string) => { setDirty(true); setNotice(null); setForm((f) => f && { ...f, data: { ...f.data, [k]: v } }); };
  const setCheck = (k: string, v: Answer) => { setDirty(true); setNotice(null); setForm((f) => f && { ...f, checklist: { ...f.checklist, [k]: v } }); };
  const setCheckNote = (k: string, v: string) => { setDirty(true); setNotice(null); setForm((f) => f && { ...f, checklist_notes: { ...f.checklist_notes, [k]: v } }); };
  const missing = new Set(error?.missing ?? []);

  function locate() {
    if (!navigator.geolocation) { setError({ message: "This device cannot share its location. Type the coordinates instead.", missing: [] }); return; }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) => { setLocating(false); setField("gps", `${p.coords.latitude.toFixed(5)}, ${p.coords.longitude.toFixed(5)}`); },
      () => { setLocating(false); setError({ message: "Location was not shared. Allow location access, or type the coordinates.", missing: [] }); },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  }

  return (
    <div className="page">
      <nav className="crumbs" aria-label="Breadcrumb"><Link to="/app/engineering">Site surveys</Link> / {s.number}</nav>
      <div className="page-head">
        <div>
          <h1>{s.customer} <span className={`pill ${surveyPill(s.status)}`}>{s.status_label}</span></h1>
          <p>{s.number} · {s.opportunity} · {s.city} · target {kwp(s.target_kwp)}</p>
        </div>
        {canEdit && (
          <div className="head-actions">
            {s.status === "scheduled" && (
              <button className="btn btn-primary" onClick={() => submit.mutate()} disabled={submit.isPending}>
                {submit.isPending ? "Submitting…" : "Submit for approval"}
              </button>
            )}
            {s.status === "submitted" && !ownSubmission && (
              <>
                <button className="btn btn-ghost" onClick={() => decide.mutate("return")} disabled={decide.isPending}>Send back</button>
                <button className="btn btn-primary" onClick={() => decide.mutate("approve")} disabled={decide.isPending}>Approve survey</button>
              </>
            )}
            {s.status === "approved" && (s.designs?.length ?? 0) === 0 && (
              <button className="btn btn-primary" onClick={() => start.mutate()} disabled={start.isPending}>{start.isPending ? "Starting…" : "Start design"}</button>
            )}
          </div>
        )}
      </div>

      {notice && <div className="notice" role="status"><CheckIcon />{notice}<button className="link-btn" onClick={() => setNotice(null)}>Dismiss</button></div>}
      {error && (
        <div className="form-error" role="alert" style={{ marginBottom: 16 }}>
          {error.message}
          {error.missing.length > 0 && (
            <> {error.missing.length === 1 ? `Still needed: ${error.missing[0]}.` : `${error.missing.length} answers are still needed; they are marked in red below.`}
              {error.missing.includes("At least one site photo") && error.missing.length > 1 && " Add at least one site photo too."}</>
          )}
        </div>
      )}
      {s.status === "submitted" && (
        <div className="callout" role="note">
          Submitted by {s.submitted_name} {s.submitted_at && ago(s.submitted_at)}.{" "}
          {ownSubmission ? "Someone other than you must check and approve it." : canEdit ? "Check the answers and photos, then approve it or send it back." : "Waiting for approval."}
        </div>
      )}

      <div className="record">
        <div className="record-main">
          {m.sections.map((sec) => (
            <section key={sec.key} className="panel" aria-labelledby={`sec-${sec.key}`}>
              <div className="panel-head"><h2 id={`sec-${sec.key}`}>{sec.label}</h2></div>
              <div className="panel-body">
                {editable ? (
                  <div className="form-grid">
                    {sec.fields.map((f) => (
                      <SurveyField key={f.key} f={f} value={form.data[f.key] ?? ""} onChange={(v) => setField(f.key, v)} invalid={missing.has(f.label)}
                                   onLocate={f.type === "gps" ? locate : undefined} locating={locating} />
                    ))}
                  </div>
                ) : (
                  <dl className="facts facts-3">
                    {sec.fields.map((f) => <Fact key={f.key} k={f.label} v={display(f, s.data[f.key])} />)}
                  </dl>
                )}
              </div>
            </section>
          ))}

          <section className="panel" aria-labelledby="sec-checks">
            <div className="panel-head"><h2 id="sec-checks">Site checklist</h2><span className="aside">{s.progress.checklist} of {s.progress.checklist_total} answered</span></div>
            <div className="panel-body">
              <ul className="checklist">
                {s.checklist_spec.map((c) => {
                  const v = form.checklist[c.key];
                  const note = form.checklist_notes[c.key] ?? "";
                  const noteMissing = missing.has(`Note for "No": ${c.label}`);
                  return (
                    <li key={c.key} className={missing.has(c.label) || noteMissing ? "has-error" : ""}>
                      <div className="check-row">
                        <span>{c.label}{!c.required && <span className="muted"> (optional)</span>}</span>
                        {editable ? (
                          <span className="yesno" role="radiogroup" aria-label={c.label}>
                            <button type="button" role="radio" aria-checked={v === true} className={v === true ? "on yes" : ""} onClick={() => setCheck(c.key, true)}>Yes</button>
                            <button type="button" role="radio" aria-checked={v === false} className={v === false ? "on no" : ""} onClick={() => setCheck(c.key, false)}>No</button>
                            {c.allow_na && <button type="button" role="radio" aria-checked={v === "na"} className={v === "na" ? "on na" : ""} onClick={() => setCheck(c.key, "na")}>N/A</button>}
                          </span>
                        ) : (
                          <span className={v === true ? "good-text" : v === false ? "bad-text" : "muted"}>
                            {v === true ? "Yes" : v === false ? "No" : v === "na" ? "Not applicable" : "Not answered"}
                          </span>
                        )}
                      </div>
                      {v === false && (editable ? (
                        <input className={`check-note${noteMissing ? " has-error-input" : ""}`} aria-label={`Why: ${c.label}`} value={note}
                               placeholder={c.note_on_no ? "Needed: what is wrong and what must happen first" : "Optional: what is wrong"}
                               onChange={(e) => setCheckNote(c.key, e.target.value)} />
                      ) : note && <p className="chain-note">{note}</p>)}
                    </li>
                  );
                })}
              </ul>
              {editable ? (
                <label className="field" style={{ marginTop: 16 }}><span className="field-label">Notes for the design engineer</span>
                  <textarea rows={3} value={form.notes} onChange={(e) => { setDirty(true); setForm((f) => f && { ...f, notes: e.target.value }); }}
                            placeholder="Anything the photos do not show: obstructions, access limits, the customer's wishes." />
                </label>
              ) : s.notes && <p className="record-notes">{s.notes}</p>}
            </div>
          </section>

          {editable && (
            <div className="save-bar">
              <span className="muted">{dirty ? "You have unsaved changes." : `Last saved ${ago(s.updated_at)}.`}</span>
              <button className="btn btn-ghost" onClick={() => save.mutate()} disabled={!dirty || save.isPending}>{save.isPending ? "Saving…" : "Save survey"}</button>
            </div>
          )}

          <RecordFiles entity="survey" id={s.id} canEdit={canEdit && s.status !== "approved"} />
        </div>

        <aside className="record-side">
          <section className="panel" aria-labelledby="sv-about">
            <div className="panel-head"><h2 id="sv-about">About this survey</h2></div>
            <div className="panel-body">
              <dl className="facts">
                <Fact k="Opportunity" v={s.opportunity} />
                <Fact k="Surveyor" v={s.surveyor} />
                <Fact k="Date" v={date(s.scheduled_on)} />
                {s.approved_by && <Fact k="Approved by" v={`${s.approved_name}, ${s.approved_at ? date(s.approved_at) : ""}`} />}
              </dl>
              {canSeeSales && <Link className="aside" to={`/app/crm/opportunities/${s.opportunity_id}`}>Open the opportunity</Link>}
              {s.designs && s.designs.length > 0 && (
                <ul className="mini-list">
                  {s.designs.map((d) => (
                    <li key={d.id}>
                      <Link to={`/app/engineering/designs/${d.id}`}>{d.number} revision {d.revision}</Link>
                      <span className={`pill ${designPill(d.status)}`}>{d.status_label}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </section>
          <RecordActivity entity="survey" id={s.id} />
        </aside>
      </div>
    </div>
  );
}

function display(f: FieldSpec, v: string | undefined): string | null {
  if (!v) return null;
  if (f.type === "select") return f.options?.find((o) => o[0] === v)?.[1] ?? v;
  if (f.key === "usable_area_m2") return `${Number(v).toLocaleString("en-IN")} m²`;
  if (f.key === "azimuth") return `${v}°${Number(v) === 180 ? " (south)" : ""}`;
  if (f.key === "tilt") return `${v}°`;
  if (f.key.endsWith("_kva")) return `${Number(v).toLocaleString("en-IN")} kVA`;
  if (f.key.endsWith("_m")) return `${v} m`;
  return v;
}

function SurveyField({ f, value, onChange, invalid, onLocate, locating }: {
  f: FieldSpec; value: string; onChange: (v: string) => void; invalid: boolean; onLocate?: () => void; locating: boolean;
}) {
  const label = <span className="field-label">{f.label}{f.required && <span className="req" aria-label="required"> *</span>}</span>;
  return (
    <label className={`field${f.wide ? " field-wide" : ""}${invalid ? " has-error" : ""}`}>
      {label}
      {f.type === "select" ? (
        <select value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">Choose…</option>
          {f.options?.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      ) : f.type === "gps" ? (
        <span className="input-with-action">
          <input value={value} onChange={(e) => onChange(e.target.value)} placeholder="18.52040, 73.85670" />
          <button type="button" className="btn btn-small btn-ghost" onClick={onLocate} disabled={locating}>{locating ? "Locating…" : "Use my location"}</button>
        </span>
      ) : (
        <input value={value} inputMode={f.type === "number" ? "decimal" : undefined} onChange={(e) => onChange(e.target.value)} />
      )}
      {invalid ? <span className="field-error">Needed before submitting</span> : f.hint && <span className="field-hint">{f.hint}</span>}
    </label>
  );
}
