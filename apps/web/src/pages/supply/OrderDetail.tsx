import { Fragment, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Dialog } from "../../components/Dialog";
import { api } from "../../lib/api";
import { allows, useMe } from "../../lib/access";
import { ago, date, inr, inr2 } from "../../lib/format";
import { CATEGORY_LABEL, Charge, Order, useOrder, useReceiving } from "../../lib/supply";
import { LoadError, Loading } from "../Dashboard";
import { ChargesEditor, DraftLine, LineEditor, Notice, OrderStatusPill, errorText } from "./ProcurementPages";
import { ReceivingPanel } from "./Receiving";
import { ExtraLines, GLine, GeneralLines, extraBody } from "./General";

export default function OrderDetail() {
  const { id = "" } = useParams();
  const q = useOrder(id);
  const me = useMe().data;
  const [notice, setNotice] = useState<string | null>(null);
  const [deciding, setDeciding] = useState<boolean | null>(null);
  const [closing, setClosing] = useState(false);
  if (q.isLoading || !me) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const o = q.data;
  const canEdit = allows(me, "supply", "edit") && o.status === "draft";
  const b = o.budget;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <p className="crumbs"><Link to="/app/procurement">Procurement</Link> / {o.project ? <Link to={`/app/procurement/projects/${o.project}`}>{o.project}</Link> : "Not for a project"} / {o.number}</p>
          <h1>Purchase order {o.number}</h1>
          <p>{o.vendor.name} · for {o.project ? `${o.project} ${o.project_name} (${o.customer})` : o.charge_label}
            {o.request_id && <> · from <Link to={`/app/procurement/requests/${o.request_id}`}>its request</Link></>} · raised by {o.created_by}, {ago(o.created_at)}</p>
        </div>
        <div className="head-actions">
          <OrderStatusPill o={{ ...o, waiting_for: o.approval.current_label, returned: !!o.return_note }} />
          {o.status === "approved" && allows(me, "supply", "edit") && <button className="btn btn-ghost" onClick={() => setClosing(true)}>Close order</button>}
          {(o.status === "approved" || o.status === "closed") && <Link className="btn btn-primary" to={`/purchase-order/${o.id}`}>Print or save as PDF</Link>}
          {o.approval.can_act && <>
            <button className="btn btn-ghost" onClick={() => setDeciding(false)}>Send back</button>
            <button className="btn btn-primary" onClick={() => setDeciding(true)}>Approve as {o.approval.current_label}{o.approval.acting_as === "delegate" ? " (standing in)" : ""}</button>
          </>}
        </div>
      </div>
      <Notice text={notice} onClose={() => setNotice(null)} />
      {o.status === "draft" && o.return_note && <div className="notice notice-warn" role="status">Sent back. {o.return_note}</div>}
      {o.closed && (
        <div className="notice" role="status"><span>
          {o.closed.short ? "Closed short" : "Closed with nothing received"} by {o.closed.by}{o.closed.at ? `, ${date(o.closed.at)}` : ""}: “{o.closed.reason}”.
          {o.project ? <>{" "}{inr(o.closed.released)} went back to {o.project}'s budget and the open quantities to its <Link to={`/app/procurement/projects/${o.project}`}>materials list</Link>, ready to order from another vendor.</>
            : <>{" "}{inr(o.closed.released)} is no longer committed.</>}
        </span></div>
      )}

      <div className="grid-2 po-grid">
        {b.none ? (
        <section className="panel" aria-labelledby="bud-h">
          <div className="panel-head"><h2 id="bud-h">What it is for</h2></div>
          <div className="panel-body">
            <p><strong>{o.charge_label}</strong></p>
            <dl className="po-total">
              <dt>Goods on this order</dt><dd>{inr2(b.order_value)}</dd>
              {Number(b.charges) > 0 && <><dt>Freight and other charges</dt><dd>{inr2(b.charges)}</dd></>}
            </dl>
            <p className="fine">{o.charge_to === "asset" ? "Recorded as a company asset when received." : "Charged to the cost centre's office expenses when received."} Not part of any project's budget; delivered to the office.</p>
            {o.note && <p className="inbox-reason">Note for approvers: “{o.note}”</p>}
          </div>
        </section>
        ) : (
        <section className="panel" aria-labelledby="bud-h">
          <div className="panel-head"><h2 id="bud-h">Against the budget</h2></div>
          <div className="panel-body">
            <dl className="po-total">
              <dt>Budget for these lines</dt><dd>{inr2(b.budget_for_lines)}</dd>
              <dt>Goods on this order</dt><dd>{inr2(b.order_value)}</dd>
              <dt>Difference</dt><dd className={Number(b.difference) > 0 ? "bad-text" : "good-text"}>{Number(b.difference) > 0 ? "+" : Number(b.difference) < 0 ? "−" : ""}{inr2(Math.abs(Number(b.difference)))}</dd>
            </dl>
            {Number(b.charges) > 0 && <p className="fine">Plus {inr2(b.charges)} of freight and other charges, which are not in the materials budget.</p>}
            {(b.unbudgeted ?? []).length > 0 && (
              <ul className="change-list">{b.unbudgeted!.map((l) => <li key={l.name}><span className="bad-text">{l.name}</span>: not on the materials list, {inr(l.value)} unbudgeted. {l.reason}</li>)}</ul>
            )}
            {b.over_lines.length > 0 && (
              <ul className="change-list">{b.over_lines.map((l) => <li key={l.name}><span className="bad-text">{l.name}</span>: {inr(l.rate)} against a budget rate of {inr(l.budget_rate)}, {inr(l.over_by)} over</li>)}</ul>
            )}
            <p className={`fine${Number(b.project_over_by) > 0 ? " bad-text" : ""}`}>
              {Number(b.project_over_by) > 0
                ? `With this order and others waiting, ${o.project} would be ${inr(b.project_over_by)} over its budget of ${inr(b.project_budget)}.`
                : `${o.project} stays within its budget of ${inr(b.project_budget)}: ${inr(b.project_after)} spent, committed and waiting${o.status === "approved" ? "" : " including this order"}.`}
            </p>
            {o.note && <p className="inbox-reason">Note for approvers: “{o.note}”</p>}
          </div>
        </section>
        )}
        <section className="panel" aria-labelledby="ap-h">
          <div className="panel-head"><h2 id="ap-h">Approval</h2></div>
          <div className="panel-body">
            <p className="muted">{o.approval.policy}, each by a different person other than whoever sent it.</p>
            {o.approval.steps.length === 0 ? <p className="muted">Not sent for approval yet.</p> : (
              <ol className="steps-chain">
                {o.approval.steps.map((s) => (
                  <li key={s.seq}>
                    <span className={`dot${s.status === "approved" ? " done" : s.status === "returned" ? " back" : s.duty === o.approval.current ? " now" : ""}`} aria-hidden="true">{s.seq}</span>
                    <div>
                      <strong>{s.label}</strong> <span className="muted">{s.holder ?? ""}</span>
                      <div className="muted">
                        {s.status === "approved" && <>Approved by {s.acted_by}{s.acted_as === "delegate" ? " (standing in)" : ""}{s.acted_at ? `, ${ago(s.acted_at)}` : ""}{s.note ? `: “${s.note}”` : ""}</>}
                        {s.status === "returned" && <>Sent back by {s.acted_by}: “{s.note}”</>}
                        {s.status === "pending" && (s.duty === o.approval.current ? "Waiting now" : "Next")}
                        {s.status === "cancelled" && "Not reached"}
                      </div>
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </div>
        </section>
      </div>

      {(o.status === "approved" || o.status === "closed") && <ReceivingPanel order={o} />}
      {o.rating && (o.rating.given || o.rating.open) && <ScoreVendor o={o} canScore={allows(me, "supply", "edit")} />}
      {closing && <CloseOrder o={o} onClose={() => setClosing(false)} onDone={(m) => { setClosing(false); setNotice(m); }} />}
      {canEdit ? <DraftEditor o={o} onSaved={setNotice} /> : <OrderLines o={o} />}
      {deciding !== null && <Decision o={o} approve={deciding} onClose={() => setDeciding(null)}
                                      onDone={(m) => { setDeciding(null); setNotice(m); }} />}
    </div>
  );
}

function OrderLines({ o }: { o: Order }) {
  return (
    <section className="panel" aria-labelledby="ln-h">
      <div className="panel-head"><h2 id="ln-h">Lines</h2>
        <span className="aside">Deliver to the {o.deliver_to}{o.delivery_date ? ` by ${date(o.delivery_date)}` : ""}</span></div>
      <div className="panel-body table-wrap">
        <table className="data">
          <thead><tr><th>Item</th><th>Make</th><th className="r">Quantity</th><th className="r">Rate</th><th className="r">GST</th><th className="r">Amount</th></tr></thead>
          <tbody>
            {o.lines.map((l) => (
              <tr key={l.material_id}>
                <td>{l.name}<span className="sub">{l.category_label}{l.hsn ? ` · HSN ${l.hsn}` : ""}{l.promised_on ? ` · promised by ${date(l.promised_on)}` : ""}</span>
                  {l.extra && <span className="sub bad-text">Not on the materials list: {l.reason}</span>}</td>
                <td>{l.make || <span className="muted">Any</span>}</td>
                <td className="r num nowrap">{l.qty} {l.unit}</td>
                <td className={`r num${Number(l.rate) > Number(l.budget_rate) ? " bad-text" : ""}`}>{inr2(l.rate)}{o.project && <span className="sub">budget {inr(l.budget_rate)}</span>}</td>
                <td className="r num">{l.gst_rate}%</td>
                <td className="r num">{inr2(l.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <dl className="po-total">
          {o.charges.length > 0 && <><dt>Goods</dt><dd>{inr2(o.goods_value)}</dd></>}
          {o.charges.map((c) => <Fragment key={c.label}><dt>{c.label}{c.basis === "percent" ? ` (${c.value}%)` : ""}</dt>
            <dd>{c.basis === "amount" || c.basis === "percent" ? inr2(c.amount ?? "0") : <span className="muted">{c.basis_label}</span>}</dd></Fragment>)}
          <dt>Before GST</dt><dd>{inr2(o.taxable)}</dd>
          {o.gst_summary.map((g) => <Fragment key={g.rate}><dt>GST at {g.rate}% on {inr2(g.taxable)}</dt><dd>{inr2(g.gst)}</dd></Fragment>)}
          <dt className="grand">Total</dt><dd className="grand">{inr2(o.total)}</dd>
        </dl>
        <p className="fine">Payment: {o.payment_terms}{o.payment_days != null ? ` (${o.payment_days} days)` : ""}</p>
        {o.terms && <p className="fine">Terms: {o.terms}</p>}
      </div>
    </section>
  );
}

function DraftEditor({ o, onSaved }: { o: Order; onSaved: (m: string) => void }) {
  const qc = useQueryClient();
  const vendors = o.vendors ?? [];
  const [vendorId, setVendorId] = useState(o.vendor.id);
  const [lines, setLines] = useState<DraftLine[]>([]);
  const general = !o.project;
  const [extras, setExtras] = useState<GLine[]>(o.lines.filter((l) => l.extra).map((l) => ({ material_id: l.material_id, item_code: l.item_code ?? null,
    name: l.name, unit: l.unit, qty: l.qty, rate: l.rate, gst_rate: l.gst_rate, hsn: l.hsn ?? "", make: l.make, reason: l.reason ?? "" })));
  const [glines, setGlines] = useState<GLine[]>(o.lines.map((l) => ({ material_id: l.material_id, item_code: l.item_code ?? null, name: l.name, unit: l.unit,
    qty: l.qty, rate: l.rate, gst_rate: l.gst_rate, hsn: l.hsn ?? "" })));
  const [charges, setCharges] = useState<Charge[]>(o.charges.map((c) => ({ kind: c.kind, label: c.label, basis: c.basis, value: c.value })));
  const [promised, setPromised] = useState<Record<string, string>>(Object.fromEntries(o.lines.map((l) => [l.material_id, l.promised_on ?? ""])));
  // Only dates someone set count as agreed; untouched lines keep following the lead time.
  const [touched, setTouched] = useState<Set<string>>(new Set(o.lines.filter((l) => l.lead_from === "agreed").map((l) => l.material_id)));
  const [f, setF] = useState({ delivery_date: o.delivery_date ?? "", deliver_to: o.deliver_to, gst_rate: o.gst_rate, terms: o.terms, note: o.note,
    payment_terms: o.payment_terms, payment_days: String(o.payment_days ?? o.vendor.payment_days) });
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setLines(o.lines.filter((l) => !l.extra).map((l) => ({ material_id: l.material_id, qty: l.qty, rate: l.rate, make: l.make, on: true })));
  }, [o.id, o.lines]);
  const vendor = vendors.find((v) => v.id === vendorId) ?? (vendorId === o.vendor.id ? o.vendor : undefined);
  // Lines on this draft count as available to it again while editing.
  const materials = o.materials ?? [];
  const chosen = general
    ? glines.filter((l) => l.name.trim()).map((l) => ({ material_id: l.material_id ?? "", qty: l.qty, rate: l.rate, make: "", on: true }))
    : [...lines.filter((l) => l.on), ...extras.filter((l) => l.name.trim()).map((l) => ({ material_id: l.material_id ?? "", qty: l.qty, rate: l.rate, make: l.make ?? "", on: true }))];
  const body = () => JSON.stringify({ vendor_id: vendorId, ...f, delivery_date: f.delivery_date || null, charges,
    lines: general
      ? glines.filter((l) => l.name.trim()).map((l) => ({ ...l, item_code: l.item_code || undefined,
        promised_on: l.material_id && touched.has(l.material_id) ? promised[l.material_id] || null : null }))
      : [...lines.filter((l) => l.on).map((l) => ({ ...l, promised_on: touched.has(l.material_id) ? promised[l.material_id] || null : null })),
         ...extraBody(extras).map((l) => ({ ...l, promised_on: l.material_id && touched.has(l.material_id) ? promised[l.material_id] || null : null }))],
    payment_days: f.payment_days === "" ? null : Number(f.payment_days) });
  // Choosing another vendor brings that vendor's payment terms, which can then be changed for this order.
  const pickVendor = (id: string) => {
    setVendorId(id);
    const nv = vendors.find((v) => v.id === id);
    if (nv) {
      setF((x) => ({ ...x, payment_terms: nv.payment_terms, payment_days: String(nv.payment_days) }));
      setCharges(nv.charge_terms.map((c) => ({ kind: c.kind, label: c.label, basis: c.basis, value: c.value })));
      setPromised({});
      setTouched(new Set());
    }
  };
  const save = useMutation({
    mutationFn: () => api<Order>(`/api/supply/orders/${o.id}`, { method: "PUT", body: body() }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["supply"] }); setError(null); onSaved("Draft saved."); },
    onError: (e) => setError(errorText(e)),
  });
  const submit = useMutation({
    mutationFn: async () => {
      await api<Order>(`/api/supply/orders/${o.id}`, { method: "PUT", body: body() });
      return api<Order>(`/api/supply/orders/${o.id}/submit`, { method: "POST" });
    },
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["supply"] }); qc.invalidateQueries({ queryKey: ["approvals"] }); setError(null);
      onSaved(`Sent for approval. ${r.approval.current_label} first.`); },
    onError: (e) => { qc.invalidateQueries({ queryKey: ["supply"] }); setError(errorText(e)); },
  });
  const cancel = useMutation({
    mutationFn: () => api<Order>(`/api/supply/orders/${o.id}/cancel`, { method: "POST" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["supply"] }); onSaved(`${o.number} cancelled. Its quantities are free to order again.`); },
    onError: (e) => setError(errorText(e)),
  });
  const taxable = chosen.reduce((t, l) => t + Number(l.qty || 0) * Number(l.rate || 0), 0);
  const busy = save.isPending || submit.isPending || cancel.isPending;
  return (
    <section className="panel" aria-labelledby="ed-h">
      <div className="panel-head"><h2 id="ed-h">Draft</h2><span className="aside">Edit freely until it is sent for approval</span></div>
      <div className="panel-body">
        <div className="form-grid">
          <label className="field"><span className="field-label">Vendor</span>
            <select value={vendorId} onChange={(e) => pickVendor(e.target.value)}>
              {vendors.map((v) => <option key={v.id} value={v.id}>{v.name} ({v.supplies.map((s) => s.label ?? CATEGORY_LABEL[s.category] ?? s.category).join(", ")})</option>)}
            </select>
          </label>
          <label className="field"><span className="field-label">Deliver by</span>
            <input type="date" value={f.delivery_date} onChange={(e) => setF({ ...f, delivery_date: e.target.value })} /></label>
          {general ? <div className="field"><span className="field-label">Deliver to</span><span>The office</span></div> : (
          <label className="field"><span className="field-label">Deliver to</span>
            <select value={f.deliver_to} onChange={(e) => setF({ ...f, deliver_to: e.target.value as "site" | "store" })}>
              <option value="site">Project site</option><option value="store">Our store</option>
            </select></label>)}
          <div className="field"><span className="field-label">GST</span><span className="field-hint">Each line at its item's rate, from the item master.</span></div>
        </div>
        <div style={{ marginTop: 18 }}>{general ? <GeneralLines lines={glines} setLines={setGlines} />
          : <><LineEditor materials={materials} vendor={vendor} lines={lines} setLines={setLines} /><ExtraLines lines={extras} setLines={setExtras} /></>}</div>
        <p className="muted">{chosen.length} {chosen.length === 1 ? "line" : "lines"} · goods {inr2(taxable)} before GST · GST at each item's rate when saved</p>
        {chosen.length > 0 && (
          <div className="promised">
            <h3 className="vd-section">Promised delivery</h3>
            <p className="field-hint">Suggested from the vendor's lead time, or the item's. Change it to what the vendor has committed.</p>
            {chosen.filter((l) => l.material_id).map((l) => {
              const m = materials.find((x) => x.id === l.material_id);
              const line = o.lines.find((x) => x.material_id === l.material_id);
              return (
                <label key={l.material_id} className="promised-row"><span>{m?.name ?? line?.name}</span>
                  <input type="date" min={new Date().toISOString().slice(0, 10)} value={promised[l.material_id] ?? ""} onChange={(e) => { setPromised({ ...promised, [l.material_id]: e.target.value }); setTouched(new Set([...touched, l.material_id])); }} />
                  <span className="muted">{line?.lead_from === "vendor" ? "from the vendor's lead time" : line?.lead_from === "item" ? "from the item's lead time" : line?.lead_from === "agreed" ? "agreed" : ""}</span></label>
              );
            })}
          </div>
        )}
        <h3 className="vd-section">Charges</h3>
        <ChargesEditor charges={charges} setCharges={setCharges} goods={taxable} />
        <div className="form-grid">
          <label className="field"><span className="field-label">Payment days</span>
            <input inputMode="numeric" value={f.payment_days} onChange={(e) => setF({ ...f, payment_days: e.target.value })} />
            <span className="field-hint">{vendor?.msme_protected ? "MSME (micro or small): 45 days at most." : "From the vendor; change for this order if agreed."}</span></label>
          <label className="field"><span className="field-label">Payment terms</span>
            <textarea rows={2} value={f.payment_terms} onChange={(e) => setF({ ...f, payment_terms: e.target.value })} />
            <span className="field-hint">From {vendor?.name ?? "the vendor"}.</span></label>
          <label className="field field-wide"><span className="field-label">Terms printed on the order</span>
            <textarea rows={3} value={f.terms} onChange={(e) => setF({ ...f, terms: e.target.value })} /></label>
          <label className="field field-wide"><span className="field-label">Note for the approvers</span>
            <span className="field-hint">Not printed. Say why this vendor or rate, especially if a rate is above budget.</span>
            <textarea rows={2} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
        </div>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" disabled={busy || chosen.length === 0} onClick={() => submit.mutate()}>Send for approval</button>
          <button className="btn btn-ghost" disabled={busy || chosen.length === 0} onClick={() => save.mutate()}>Save draft</button>
          <button className="btn btn-ghost" disabled={busy} onClick={() => cancel.mutate()}>Cancel order</button>
        </div>
      </div>
    </section>
  );
}

function Decision({ o, approve, onClose, onDone }: { o: Order; approve: boolean; onClose: () => void; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => api<Order>(`/api/supply/orders/${o.id}/decision`, { method: "POST", body: JSON.stringify({ approve, note }) }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["supply"] }); qc.invalidateQueries({ queryKey: ["approvals"] });
      onDone(!approve ? `${o.number} sent back to Purchase.` : r.status === "approved" ? (o.project ? `${o.number} approved. It is now committed on ${o.project} and can be printed.` : `${o.number} approved. It can now be printed and sent to the vendor.`) : `Approved. Waiting for the ${r.approval.current_label} next.`);
    },
    onError: (e) => setError(errorText(e)),
  });
  const over = o.budget.over_lines.length > 0 || (o.budget.unbudgeted ?? []).length > 0 || Number(o.budget.project_over_by) > 0;
  return (
    <Dialog title={`${approve ? "Approve" : "Send back"} ${o.number}`} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); m.mutate(); }} noValidate>
        <p>{o.vendor.name}: {inr2(o.taxable)} before GST, {inr2(o.total)} with GST, for {o.project ?? o.charge_label}.</p>
        {over && approve && <p className="bad-text">Some rates are above budget{Number(o.budget.project_over_by) > 0 ? " and the project would go over its budget" : ""}.</p>}
        <label className="field"><span className="field-label">{approve ? "Note (optional)" : "What should change"}{!approve && <span className="req" aria-label="required"> *</span>}</span>
          <textarea className="full" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={m.isPending}>{approve ? `Approve as ${o.approval.current_label}` : "Send back to Purchase"}</button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}

function CloseOrder({ o, onClose, onDone }: { o: Order; onClose: () => void; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const rcv = useReceiving(o.id);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => api<Order>(`/api/supply/orders/${o.id}/close`, { method: "POST", body: JSON.stringify({ reason }) }),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["supply"] });
      onDone(`${o.number} closed. ${inr(r.closed?.released ?? "0")} released; the open quantities can now be ordered from another vendor.`); },
    onError: (e) => setError(errorText(e)),
  });
  const lines = rcv.data?.lines ?? [];
  const received = lines.some((l) => Number(l.accepted) > 0);
  return (
    <Dialog title={`Close ${o.number}`} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); m.mutate(); }} noValidate>
        <p>{received
          ? "Part of this order has arrived. What was received stays on the order and can still be billed; the rest is closed."
          : "Nothing has been received on this order, so all of it is closed."}{o.project ? ` The open quantities go back to ${o.project}'s materials list and their value back to its budget, so they can be ordered from another vendor.` : " The rest is no longer committed and can be ordered from another vendor."}</p>
        {lines.length > 0 && (
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Item</th><th className="r">Ordered</th><th className="r">Received</th><th className="r">Closed</th></tr></thead>
              <tbody>{lines.map((l) => (
                <tr key={l.material_id}><td>{l.name}</td><td className="r num nowrap">{l.ordered} {l.unit}</td>
                  <td className="r num">{Number(l.accepted) ? l.accepted : "–"}</td><td className="r num"><strong>{l.to_receive}</strong></td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
        <label className="field"><span className="field-label">Why it is closed<span className="req" aria-label="required"> *</span></span>
          <textarea className="full" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: vendor cannot supply before the site deadline" />
        </label>
        <p className="fine">Tell the vendor yourself; closing does not send them anything. A closed order cannot be reopened.</p>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={m.isPending}>Close order</button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Keep it open</button>
        </div>
      </form>
    </Dialog>
  );
}

function ScoreVendor({ o, canScore }: { o: Order; canScore: boolean }) {
  const qc = useQueryClient();
  const [score, setScore] = useState(0);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => api<Order>(`/api/supply/orders/${o.id}/rating`, { method: "POST", body: JSON.stringify({ score, note }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["supply"] }); setError(null); },
    onError: (e) => setError(errorText(e)),
  });
  const given = o.rating?.given;
  return (
    <section className="panel" aria-labelledby="sc-h">
      <div className="panel-head"><h2 id="sc-h">Score {o.vendor.name}</h2>
        <span className="aside"><Link to={`/app/procurement/vendors/${o.vendor.id}`}>Vendor rating</Link></span></div>
      <div className="panel-body">
        {given ? <p><strong>{given.score} / 5</strong> by {given.by}, {date(given.at)}{given.note ? `: “${given.note}”` : ""}</p>
          : !canScore ? <p className="muted">Not scored yet. Purchase scores the vendor once the order is complete.</p> : (
          <form className="score-form" onSubmit={(e) => { e.preventDefault(); m.mutate(); }} noValidate>
            <div className="segmented" role="radiogroup" aria-label="Score from 1 to 5">
              {[1, 2, 3, 4, 5].map((n) => (
                <label key={n} className={score === n ? "on" : ""}>
                  <input type="radio" name="vendor-score" value={n} checked={score === n} onChange={() => setScore(n)} />{n}
                </label>
              ))}
            </div>
            <p className="fine">1 poor · 3 as agreed · 5 better than agreed: quality, delivery, paperwork and how they handled problems.</p>
            <label className="field"><span className="field-label">Note{score > 0 && score <= 2 && <span className="req" aria-label="required"> *</span>}</span>
              <textarea className="full" rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What went well or badly on this order" />
            </label>
            {error && <div className="form-error" role="alert">{error}</div>}
            <div className="form-actions"><button className="btn btn-primary" type="submit" disabled={!score || m.isPending}>Save score</button></div>
          </form>
        )}
      </div>
    </section>
  );
}
