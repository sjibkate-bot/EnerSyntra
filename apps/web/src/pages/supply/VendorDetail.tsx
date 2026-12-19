import { useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { allows, useMe } from "../../lib/access";
import { date, inr } from "../../lib/format";
import { fileLink, uploadFile } from "../../lib/records";
import { CATEGORY_LABEL, VendorDetail as VD, VendorDoc, useVendor } from "../../lib/supply";
import { RecordActivity } from "../../components/RecordActivity";
import { LoadError, Loading } from "../Dashboard";
import { Notice, OrderStatusPill, VendorDialog, errorText } from "./ProcurementPages";

export default function VendorDetail() {
  const { id = "" } = useParams();
  const q = useVendor(id);
  const me = useMe().data;
  const qc = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const approve = useMutation({
    mutationFn: () => api(`/api/supply/vendors/${id}/approve`, { method: "POST" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["supply"] }); setNotice("Approved. Purchase can now order from this vendor."); },
    onError: (e) => setNotice(errorText(e)),
  });
  if (q.isLoading || !me) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const v = q.data;
  const canEdit = allows(me, "supply", "edit");
  const required = v.documents.filter((d) => d.required);
  const have = required.filter((d) => d.files.length > 0).length;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <p className="crumbs"><Link to="/app/procurement/vendors">Vendors</Link> / {v.name}</p>
          <h1>{v.name}</h1>
          <p>{v.supplies.map((s) => s.label ?? CATEGORY_LABEL[s.category] ?? s.category).join(", ")}{v.city && ` · ${v.city}`}</p>
        </div>
        <div className="head-actions">
          {v.approved ? <span className="pill pill-good">Approved by {v.approved_by}</span> : <span className="pill pill-warning">Not approved</span>}
          {canEdit && <button className="btn btn-ghost" onClick={() => setEditing(true)}>Edit details</button>}
          {!v.approved && v.can_approve && (
            <button className="btn btn-primary" disabled={v.missing.length > 0 || approve.isPending}
                    title={v.missing.length ? `Still needed: ${v.missing.join(", ")}` : undefined} onClick={() => approve.mutate()}>Approve vendor</button>
          )}
        </div>
      </div>
      <Notice text={notice} onClose={() => setNotice(null)} />
      {!v.approved && (
        <div className={v.missing.length ? "callout" : "callout callout-good"} role="note">
          {v.missing.length
            ? <>Before the {v.approver} can approve: {v.missing.join(", ")}.</>
            : <>Everything is in. The {v.approver} can approve this vendor.</>}
        </div>
      )}

      <div className="grid-2">
        <section className="panel" aria-labelledby="docs-h">
          <div className="panel-head"><h2 id="docs-h">Documents</h2><span className="aside">{have} of {required.length} required</span></div>
          <div className="panel-body">
            <ul className="doc-list">
              {v.documents.map((d) => <DocRow key={d.category} vendorId={v.id} doc={d} canEdit={canEdit} onMessage={setNotice} />)}
            </ul>
            <p className="fine">PDF, PNG or JPEG, up to 15 MB. A GST certificate is needed when the vendor has a GSTIN, and a Udyam certificate when they are an MSME.</p>
          </div>
        </section>
        <section className="panel" aria-labelledby="det-h">
          <div className="panel-head"><h2 id="det-h">Details</h2></div>
          <div className="panel-body">
            <dl className="kv">
              <dt>GSTIN</dt><dd>{v.gstin || <span className="muted">Not registered</span>}</dd>
              <dt>PAN</dt><dd>{v.pan || <span className="bad-text">Missing</span>}</dd>
              <dt>MSME</dt><dd>{v.msme_label ? <>{v.msme_label} · {v.udyam_number}{v.msme_trader ? " · trader" : ""}</> : <span className="muted">Not registered</span>}</dd>
              <dt>Payment</dt><dd>{v.payment_terms}<span className="sub">{v.payment_days} days{v.msme_protected ? ", at most 45 for a micro or small enterprise" : ""}. Default on new orders.</span></dd>
              <dt>Usual charges</dt><dd>{v.charge_terms.length ? v.charge_terms.map((c) => `${c.label}: ${c.basis === "amount" ? inr(c.value) : c.basis === "percent" ? `${c.value}% of goods` : (c.basis_label ?? "").toLowerCase()}`).join("; ") : <span className="muted">None: included in rates</span>}</dd>
              <dt>Bank</dt><dd>{v.bank.account_number
                ? <>{v.bank.account_name}<span className="sub">{v.bank.bank_name}{v.bank.branch && `, ${v.bank.branch}`} · A/c {v.bank.account_number} · IFSC {v.bank.ifsc}</span>
                  {v.bank.masked && <span className="sub">Shown in full to Purchase and Finance.</span>}</>
                : <span className="bad-text">Missing</span>}</dd>
              <dt>Contact</dt><dd>{[v.contact_name, v.phone, v.email].filter(Boolean).join(" · ") || <span className="muted">Not set</span>}{v.address && <span className="sub">{v.address}</span>}</dd>
              <dt>Supplies</dt><dd>{v.supplies.map((s) => <div key={s.category}>{s.label ?? CATEGORY_LABEL[s.category] ?? s.category}: <span className="muted">{s.makes.length ? s.makes.join(", ") : "any make"}{s.lead_days ? ` · lead time ${s.lead_days} days` : ""}</span></div>)}</dd>
            </dl>
          </div>
        </section>
      </div>

      <Performance p={v.performance} />

      {v.orders_list.length > 0 && (
        <section className="panel" aria-labelledby="vo-h">
          <div className="panel-head"><h2 id="vo-h">Purchase orders</h2></div>
          <div className="panel-body table-wrap">
            <table className="data">
              <thead><tr><th>Order</th><th>Project</th><th>Status</th></tr></thead>
              <tbody>{v.orders_list.map((o) => (
                <tr key={o.id}><td><Link to={`/app/procurement/orders/${o.id}`}><strong>{o.number}</strong></Link><span className="sub">{o.summary}</span></td>
                  <td>{o.project ?? o.charge_label}</td><td><OrderStatusPill o={o} /></td></tr>
              ))}</tbody>
            </table>
          </div>
        </section>
      )}

      <section className="panel" aria-labelledby="act-h">
        <div className="panel-head"><h2 id="act-h">Activity</h2></div>
        <div className="panel-body"><RecordActivity entity="vendor" id={v.id} /></div>
      </section>

      {editing && <VendorDialog vendor={v} approver={v.approver} onClose={() => setEditing(false)}
                                onDone={(r) => { setEditing(false); setNotice(r.approval_reset ? `Saved. The ${r.reset_because?.join(" and ")} changed, so the ${v.approver} needs to approve this vendor again.` : "Saved."); }} />}
    </div>
  );
}

function DocRow({ vendorId, doc, canEdit, onMessage }: { vendorId: string; doc: VendorDoc; canEdit: boolean; onMessage: (m: string) => void }) {
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const ok = doc.files.length > 0;
  async function send(file: File) {
    setBusy(0);
    try {
      await uploadFile("vendor", vendorId, doc.category, file, (p) => setBusy(p));
      qc.invalidateQueries({ queryKey: ["supply"] }); qc.invalidateQueries({ queryKey: ["activity", "vendor", vendorId] });
      onMessage(`${doc.label} attached.`);
    } catch (e) {
      onMessage(e instanceof Error ? e.message : "The upload failed.");
    } finally {
      setBusy(null);
      if (input.current) input.current.value = "";
    }
  }
  async function open(fid: string) {
    window.open(await fileLink(fid), "_blank", "noopener");
  }
  return (
    <li>
      <span className={`doc-tick${ok ? " ok" : doc.required ? " need" : ""}`} aria-hidden="true">{ok ? "✓" : doc.required ? "!" : ""}</span>
      <div>
        <strong>{doc.label}</strong>{doc.required ? "" : <span className="muted"> (optional)</span>}
        {ok ? (
          <div className="doc-files">{doc.files.map((f) => (
            <button key={f.id} className="link-btn" onClick={() => open(f.id)}>{f.filename}</button>
          ))}<span className="muted">{date(doc.files[0].uploaded_at)}</span></div>
        ) : <div className="muted">{doc.required ? "Needed before approval" : "Anything else, such as a quality certificate"}</div>}
      </div>
      {canEdit && <>
        <input ref={input} type="file" accept="application/pdf,image/png,image/jpeg" hidden aria-label={`Upload ${doc.label}`}
               onChange={(e) => e.target.files?.[0] && send(e.target.files[0])} />
        <button className="btn btn-small btn-ghost" disabled={busy !== null} onClick={() => input.current?.click()}>
          {busy !== null ? `${busy}%` : ok ? "Add another" : "Upload"}</button>
      </>}
    </li>
  );
}

export type { VD };

function Performance({ p }: { p: VD["performance"] }) {
  const fig = (v: string | null, unit = "%") => (v === null ? <span className="muted">No data yet</span> : <strong>{v}{unit}</strong>);
  return (
    <section className="panel" aria-labelledby="perf-h">
      <div className="panel-head"><h2 id="perf-h">Rating</h2>
        <span className="aside">{p.score ? `${p.score} / 5 from ${p.scored} scored ${p.scored === 1 ? "order" : "orders"}` : "No scores yet"}</span></div>
      <div className="panel-body">
        <div className="kpis-inline">
          <div><span className="muted">On time</span>{fig(p.on_time_pct)}<span className="sub">{p.deliveries} deliveries with a promised date</span></div>
          <div><span className="muted">Rejected at receipt</span>{fig(p.rejected_pct)}<span className="sub">by value received</span></div>
          <div><span className="muted">Price against budget</span>{p.price_vs_budget_pct === null ? fig(null) : <strong>{Number(p.price_vs_budget_pct) > 0 ? "+" : ""}{p.price_vs_budget_pct}%</strong>}<span className="sub">on {p.orders} approved {p.orders === 1 ? "order" : "orders"}</span></div>
          <div><span className="muted">Bills held</span>{fig(p.bills_held_pct)}<span className="sub">of {p.bills} {p.bills === 1 ? "bill" : "bills"} did not match</span></div>
          <div><span className="muted">Closed before delivery</span><strong>{p.closed_orders}</strong><span className="sub">{p.closed_orders === 1 ? "order" : "orders"}</span></div>
        </div>
        {p.recent_scores.length > 0 && (
          <ul className="change-list">{p.recent_scores.map((x) => (
            <li key={x.order + x.at}><strong>{x.score} / 5</strong> on {x.order} by {x.by}, {date(x.at)}{x.note ? `: “${x.note}”` : ""}</li>
          ))}</ul>
        )}
        <p className="fine">Purchase scores each order from 1 to 5 once everything has arrived or the order is closed. The other figures come from orders, receipts and bills.</p>
      </div>
    </section>
  );
}
