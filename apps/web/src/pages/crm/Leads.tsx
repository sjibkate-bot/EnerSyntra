import { FormEvent, useMemo, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { ContactDialog } from "../../components/ContactDialog";
import { Dialog } from "../../components/Dialog";
import { ApiError, api, session } from "../../lib/api";
import { Duplicate, Lead, statusLabel, useMeta } from "../../lib/crm";
import { ago, followUp, inrCompact, kwp } from "../../lib/format";
import { LoadError, Loading } from "../Dashboard";
import { CrmHeader } from "./CrmTabs";

const FILTERS = [
  { key: "open", label: "Open", statuses: ["new", "contacted"] },
  { key: "qualified", label: "Qualified", statuses: ["qualified"] },
  { key: "disqualified", label: "Disqualified", statuses: ["disqualified"] },
  { key: "all", label: "All", statuses: ["new", "contacted", "qualified", "disqualified"] },
];

const statusPill: Record<Lead["status"], string> = { new: "pill-info", contacted: "", qualified: "pill-good", disqualified: "pill-critical" };

export default function Leads() {
  const location = useLocation();
  const saved = (location.state as { saved?: string } | null)?.saved;
  const [filter, setFilter] = useState("open");
  const [qualifying, setQualifying] = useState<Lead | null>(null);
  const [disqualifying, setDisqualifying] = useState<Lead | null>(null);
  const [contacting, setContacting] = useState<Lead | null>(null);
  const [notice, setNotice] = useState<string | null>(saved ? `Lead saved: ${saved}.` : null);
  const canEdit = ["admin", "sales"].includes(session.user()?.role ?? "");

  const leads = useQuery({ queryKey: ["leads"], queryFn: () => api<Lead[]>("/api/crm/leads") });

  const rows = useMemo(() => {
    const st = FILTERS.find((x) => x.key === filter)!.statuses;
    return (leads.data ?? []).filter((l) => st.includes(l.status));
  }, [leads.data, filter]);

  if (leads.isLoading) return <Loading />;
  if (leads.error || !leads.data) return <LoadError message={(leads.error as Error)?.message ?? ""} />;

  const counts = Object.fromEntries(FILTERS.map((x) => [x.key, leads.data.filter((l) => x.statuses.includes(l.status)).length]));
  const openKwp = leads.data.filter((l) => ["new", "contacted"].includes(l.status)).reduce((s, l) => s + Number(l.estimated_kwp ?? 0), 0);

  return (
    <div className="page">
      <CrmHeader title="Customer acquisition"
                 summary={`${counts.open} open leads, about ${kwp(openKwp)} of estimated capacity waiting to be qualified.`} />

      {notice && <div className="notice" role="status"><CheckIcon />{notice}<button className="link-btn" onClick={() => setNotice(null)}>Dismiss</button></div>}

      <div className="chips" role="tablist" aria-label="Lead status">
        {FILTERS.map((x) => (
          <button key={x.key} role="tab" aria-selected={filter === x.key} className={`chip${filter === x.key ? " on" : ""}`} onClick={() => setFilter(x.key)}>
            {x.label} <span className="chip-count">{counts[x.key]}</span>
          </button>
        ))}
      </div>

      <section className="panel">
        {rows.length === 0 ? (
          <div className="empty">No leads here. Capture a lead to start the pipeline.</div>
        ) : (
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>Customer and contact</th><th>Type and location</th><th>Source</th><th className="r">Estimated size</th>
                  <th>Owner</th><th>Received</th><th>Status</th>{canEdit && <th><span className="sr-only">Actions</span></th>}
                </tr>
              </thead>
              <tbody>
                {rows.map((l) => (
                  <tr key={l.id}>
                    <td>
                      <Link to={`/app/crm/leads/${l.id}`} className="row-link">{l.company_name}</Link>
                      <span className="sub">{l.customer_type === "individual" ? "Individual" : `${l.contact_name}${l.designation ? `, ${l.designation}` : ""}`} · {l.phone ?? l.email}</span>
                      {l.notes && <span className="sub note">{l.notes}</span>}
                    </td>
                    <td>{l.customer_type === "individual" ? l.property_label : l.industry}<span className="sub">{l.city}, {l.state}{l.tariff_category ? ` · ${l.tariff_category}` : ""}</span></td>
                    <td>{l.source_label}</td>
                    <td className="r">{l.estimated_kwp ? kwp(l.estimated_kwp) : "–"}</td>
                    <td>{l.owner}</td>
                    <td className="nowrap">{ago(l.created_at)}</td>
                    <td>
                      <span className={`pill ${statusPill[l.status]}`}>{statusLabel[l.status]}</span>
                      {l.disqualify_reason && <span className="sub">{l.disqualify_reason}</span>}
                      <ContactStatus lead={l} />
                    </td>
                    {canEdit && (
                      <td className="row-actions"><div className="row-actions-inner">
                        {["new", "contacted"].includes(l.status) && (
                          <button className="btn btn-small btn-ghost" onClick={() => setContacting(l)}>{l.status === "new" ? "Mark contacted" : "Log contact"}</button>
                        )}
                        {["new", "contacted"].includes(l.status) && (
                          <>
                            <button className="btn btn-small btn-primary" onClick={() => setQualifying(l)}>Qualify</button>
                            <button className="btn btn-small btn-quiet" onClick={() => setDisqualifying(l)}>Disqualify</button>
                          </>
                        )}
                      </div></td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {qualifying && <QualifyDialog lead={qualifying} onClose={() => setQualifying(null)}
                                    onDone={(msg) => { setQualifying(null); setNotice(msg); }} />}
      {contacting && <ContactDialog lead={contacting} onClose={() => setContacting(null)}
                                    onDone={(msg) => { setContacting(null); setNotice(msg); }} />}
      {disqualifying && <DisqualifyDialog lead={disqualifying} onClose={() => setDisqualifying(null)}
                                          onDone={(msg) => { setDisqualifying(null); setNotice(msg); }} />}
    </div>
  );
}

/** Last contact and the next follow-up, under the status of an open lead. */
export function ContactStatus({ lead }: { lead: Lead }) {
  if (!["new", "contacted"].includes(lead.status)) return null;
  if (lead.next_follow_up_on) {
    const f = followUp(lead.next_follow_up_on);
    return <span className={`sub follow${f.overdue ? " overdue" : ""}`}>{f.text}</span>;
  }
  return lead.last_contacted_at ? <span className="sub">Last contact {ago(lead.last_contacted_at)}</span> : null;
}

export function QualifyDialog({ lead, onClose, onDone }: { lead: Lead; onClose: () => void; onDone: (msg: string) => void }) {
  const meta = useMeta();
  const qc = useQueryClient();
  const [title, setTitle] = useState(lead.customer_type === "individual" ? `${lead.property_label ?? "Home"} rooftop solar` : "Rooftop solar");
  const [capacity, setCapacity] = useState(lead.estimated_kwp ? String(Number(lead.estimated_kwp)) : "");
  const [value, setValue] = useState("");
  const [close, setClose] = useState("");
  const [owner, setOwner] = useState(lead.owner);
  const [link, setLink] = useState<string>("");
  const [error, setError] = useState<string | null>(null);

  const params = new URLSearchParams(Object.entries({ gstin: lead.gstin ?? "", phone: lead.phone ?? "", email: lead.email ?? "", company: lead.company_name })
    .filter(([, v]) => v)).toString();
  const dups = useQuery({ queryKey: ["dups", params], queryFn: () => api<Duplicate[]>(`/api/crm/duplicates?${params}`) });
  const customers = (dups.data ?? []).filter((d) => d.kind === "customer");
  const indicative = Number(capacity || 0) * 42000;

  const go = useMutation({
    mutationFn: () => api(`/api/crm/leads/${lead.id}/qualify`, {
      method: "POST",
      body: JSON.stringify({ title, capacity_kwp: capacity, value_inr: value || null, expected_close: close || null, owner,
                             existing_customer_id: link || null }),
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["opps"] });
      qc.invalidateQueries({ queryKey: ["segments"] });
      onDone(`${lead.company_name} qualified. The opportunity is in the pipeline under Qualified.`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The lead could not be qualified. Try again."),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    go.mutate();
  }

  return (
    <Dialog title={`Qualify ${lead.company_name}`} onClose={onClose}>
      <form onSubmit={submit}>
        <p className="muted">This creates the opportunity{link ? "" : " and the customer record"} and moves it into the sales pipeline.</p>
        <label className="field"><span className="field-label">Opportunity title</span><input value={title} onChange={(e) => setTitle(e.target.value)} required minLength={3} /></label>
        <div className="form-grid">
          <label className="field"><span className="field-label">Capacity (kWp)</span><input inputMode="decimal" value={capacity} onChange={(e) => setCapacity(e.target.value)} required /></label>
          <label className="field"><span className="field-label">Deal value (₹)</span>
            <input inputMode="numeric" value={value} onChange={(e) => setValue(e.target.value)} placeholder="Leave blank for indicative" />
            <span className="field-hint">{indicative ? `Indicative: ${inrCompact(indicative)} at ₹42,000 per kWp.` : "Indicative: ₹42,000 per kWp."}</span>
          </label>
          <label className="field"><span className="field-label">Expected close</span><input type="date" value={close} onChange={(e) => setClose(e.target.value)} /></label>
          <label className="field"><span className="field-label">Owner</span>
            <select value={owner} onChange={(e) => setOwner(e.target.value)}>{meta.data?.owners.map((o) => <option key={o}>{o}</option>)}</select>
          </label>
        </div>
        {customers.length > 0 && (
          <fieldset className="link-choice">
            <legend>This company may already be a customer</legend>
            <label><input type="radio" name="link" checked={link === ""} onChange={() => setLink("")} /> Create a new customer</label>
            {customers.map((c) => (
              <label key={c.id}><input type="radio" name="link" checked={link === c.id} onChange={() => setLink(c.id)} />
                Link to {c.name}, {c.city} <span className="muted">({c.reasons.join(", ")})</span></label>
            ))}
          </fieldset>
        )}
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={go.isPending || !capacity}>{go.isPending ? "Qualifying…" : "Qualify lead"}</button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}

export function DisqualifyDialog({ lead, onClose, onDone }: { lead: Lead; onClose: () => void; onDone: (msg: string) => void }) {
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const go = useMutation({
    mutationFn: () => api(`/api/crm/leads/${lead.id}/disqualify`, { method: "POST", body: JSON.stringify({ reason }) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["leads"] });
      onDone(`${lead.company_name} disqualified.`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The lead could not be disqualified. Try again."),
  });
  return (
    <Dialog title={`Disqualify ${lead.company_name}`} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); go.mutate(); }}>
        <label className="field"><span className="field-label">Reason</span>
          <textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: load too small, no roof rights, duplicate enquiry" required />
        </label>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-danger" type="submit" disabled={go.isPending || reason.trim().length < 3}>Disqualify lead</button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}
