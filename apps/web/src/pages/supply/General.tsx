import { Fragment, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Dialog } from "../../components/Dialog";
import { api } from "../../lib/api";
import { inr2 } from "../../lib/format";
import { ChargeTo, Order, RequestDetail, useItems, useOverview, useVendors } from "../../lib/supply";
import { errorText } from "./ProcurementPages";

// Purchases that are not for a project: office and overheads charged to a cost centre, and company assets.

export type GLine = { material_id?: string; item_code: string | null; name: string; unit: string; qty: string; rate: string; gst_rate: string; hsn: string;
  make?: string; reason?: string };
const GST = ["0", "5", "12", "18", "28"];
const blank = (): GLine => ({ item_code: null, name: "", unit: "nos", qty: "1", rate: "", gst_rate: "18", hsn: "" });

/** Who and what a purchase is for: a project (linked) or the office or asset label. */
export function ForWhat({ x }: { x: { project: string | null; project_name?: string | null; charge_label?: string | null } }) {
  if (x.project) return <><Link to={`/app/procurement/projects/${x.project}`}>{x.project}</Link>{x.project_name ? ` ${x.project_name}` : ""}</>;
  return <>{x.charge_label ?? "Not for a project"}</>;
}
export const forText = (x: { project: string | null; project_name?: string | null; charge_label?: string | null }) =>
  x.project ? `${x.project}${x.project_name ? ` ${x.project_name}` : ""}` : x.charge_label ?? "not for a project";

export function GeneralLines({ lines, setLines, estimate, extra }: { lines: GLine[]; setLines: (l: GLine[]) => void; estimate?: boolean; extra?: boolean }) {
  const items = useItems().data ?? [];
  const byName = new Map(items.map((i) => [i.name.toLowerCase(), i]));
  const put = (i: number, n: GLine) => setLines(lines.map((l, j) => (j === i ? n : l)));
  // Typing an item master name fills its code, unit, HSN, GST and usual rate; anything else is a typed line.
  const name = (i: number, v: string) => {
    const it = byName.get(v.trim().toLowerCase());
    const l = lines[i];
    put(i, it ? { ...l, name: it.name, item_code: it.code, unit: it.unit, hsn: it.hsn, gst_rate: it.gst_rate,
      rate: l.rate || (Number(it.unit_cost) > 0 ? it.unit_cost : "") } : { ...l, name: v, item_code: null });
  };
  const total = lines.reduce((t, l) => t + Number(l.qty || 0) * Number(l.rate || 0), 0);
  return (
    <div>
      <datalist id="item-names">{items.map((i) => <option key={i.code} value={i.name} />)}</datalist>
      <div className="table-wrap">
        <table className="data order-lines">
          <thead><tr><th>What to buy</th><th>Unit</th><th className="r">Quantity</th><th className="r">{estimate ? "Estimated rate" : "Rate before GST"}</th>
            <th className="r">GST</th><th>HSN or SAC</th><th><span className="sr-only">Remove</span></th></tr></thead>
          <tbody>
            {lines.map((l, i) => (
              <Fragment key={i}>
              <tr className={extra ? "extra-line" : undefined}>
                <td><input className="full" list="item-names" aria-label={`Line ${i + 1}: what to buy`} placeholder="Type, or pick from the item master"
                  value={l.name} onChange={(e) => name(i, e.target.value)} />
                  {l.item_code && <span className="sub">Item {l.item_code}</span>}</td>
                <td><input className="unit-in" aria-label={`Line ${i + 1}: unit`} value={l.unit} onChange={(e) => put(i, { ...l, unit: e.target.value })} /></td>
                <td className="r"><input className="num-in" inputMode="decimal" aria-label={`Line ${i + 1}: quantity`} value={l.qty} onChange={(e) => put(i, { ...l, qty: e.target.value })} /></td>
                <td className="r"><input className="num-in" inputMode="decimal" aria-label={`Line ${i + 1}: rate`} value={l.rate} onChange={(e) => put(i, { ...l, rate: e.target.value })} /></td>
                <td className="r"><select aria-label={`Line ${i + 1}: GST`} value={l.gst_rate} onChange={(e) => put(i, { ...l, gst_rate: e.target.value })}>
                  {[...new Set([...GST, l.gst_rate])].map((g) => <option key={g} value={g}>{g}%</option>)}</select></td>
                <td><input className="unit-in" aria-label={`Line ${i + 1}: HSN or SAC`} value={l.hsn} onChange={(e) => put(i, { ...l, hsn: e.target.value })} /></td>
                <td>{(lines.length > 1 || extra) && <button type="button" className="link-btn" onClick={() => setLines(lines.filter((_, j) => j !== i))}>Remove</button>}</td>
              </tr>
              {extra && (
                <tr className="extra-why">
                  <td colSpan={7}>
                    <span className="extra-fields">
                      <input className="full" aria-label={`Line ${i + 1}: why it is needed`} placeholder="Why it is needed (required: it is not on the materials list)"
                             value={l.reason ?? ""} onChange={(e) => put(i, { ...l, reason: e.target.value })} />
                      <input className="make-in" aria-label={`Line ${i + 1}: make`} placeholder="Make" value={l.make ?? ""} onChange={(e) => put(i, { ...l, make: e.target.value })} />
                    </span>
                  </td>
                </tr>
              )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      <div className="lines-foot">
        <button type="button" className="btn btn-small btn-ghost" onClick={() => setLines([...lines, blank()])}>{extra ? "Add a line not on the list" : "Add a line"}</button>
        <span className="muted">{estimate ? "About " : ""}{inr2(total)} before GST</span>
      </div>
    </div>
  );
}

function ChargeFields({ to, setTo, cc, setCc, fixed }: { to: "overhead" | "asset"; setTo: (t: "overhead" | "asset") => void; cc: string; setCc: (c: string) => void; fixed?: boolean }) {
  const ov = useOverview().data;
  const centres = ov?.general.cost_centres ?? [];
  return (
    <div className="form-grid">
      {!fixed && (
        <div className="field"><span className="field-label">For</span>
          <div className="segmented" role="radiogroup" aria-label="What it is for">
            {(["overhead", "asset"] as const).map((k) => (
              <label key={k} className={to === k ? "on" : ""}><input type="radio" name="charge-to" checked={to === k} onChange={() => setTo(k)} />
                {k === "overhead" ? "Office and overheads" : "Company asset"}</label>
            ))}
          </div>
          <span className="field-hint">{to === "overhead" ? "Water, stationery, repairs, housekeeping: an expense of the cost centre." : ov?.general.asset_hint ?? ""}</span>
        </div>
      )}
      <label className="field"><span className="field-label">Cost centre{to === "overhead" && <span className="req" aria-label="required"> *</span>}</span>
        <input list="cost-centres" value={cc} onChange={(e) => setCc(e.target.value)} placeholder={to === "overhead" ? "Choose or type one" : "Optional: who will use it"} />
        <datalist id="cost-centres">{centres.map((c) => <option key={c} value={c} />)}</datalist>
      </label>
    </div>
  );
}

const linesBody = (lines: GLine[]) => lines.filter((l) => l.name.trim()).map((l) => ({ ...l, item_code: l.item_code || undefined }));

export function GeneralRequestDialog({ initial, onClose }: { initial: "overhead" | "asset"; onClose: () => void }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [to, setTo] = useState(initial);
  const [cc, setCc] = useState("");
  const [reason, setReason] = useState("");
  const [lines, setLines] = useState<GLine[]>([blank()]);
  const [error, setError] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => api<RequestDetail>("/api/supply/general/requests", { method: "POST",
      body: JSON.stringify({ charge_to: to, cost_centre: cc, reason, lines: linesBody(lines) }) }),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["supply"] }); qc.invalidateQueries({ queryKey: ["approvals"] }); nav(`/app/procurement/requests/${r.id}`); },
    onError: (e) => setError(errorText(e)),
  });
  return (
    <Dialog title="Request a purchase" onClose={onClose} wide>
      <form onSubmit={(e) => { e.preventDefault(); m.mutate(); }} noValidate>
        <p className="muted">For anything not bought for a project. The Purchase head approves it, then Purchase orders it.</p>
        <ChargeFields to={to} setTo={setTo} cc={cc} setCc={setCc} />
        <GeneralLines lines={lines} setLines={setLines} estimate />
        <label className="field"><span className="field-label">Why it is needed<span className="req" aria-label="required"> *</span></span>
          <textarea className="full" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: drinking water and paper for the head office in January" />
        </label>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={m.isPending}>Send to the Purchase head</button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}

export function GeneralOrderDialog({ initial, request, onClose }: { initial: "overhead" | "asset"; request?: RequestDetail; onClose: () => void }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const vendors = (useVendors().data?.vendors ?? []).filter((v) => v.approved);
  const [vendorId, setVendorId] = useState("");
  const [to, setTo] = useState<"overhead" | "asset">(request ? (request.charge_to as "overhead" | "asset") : initial);
  const [cc, setCc] = useState(request?.cost_centre ?? "");
  const [lines, setLines] = useState<GLine[]>(request
    ? request.lines.map((l) => ({ item_code: l.item_code, name: l.name, unit: l.unit, qty: l.qty, rate: Number(l.budget_rate) ? l.budget_rate : "",
      gst_rate: l.gst_rate ?? "18", hsn: l.hsn ?? "" }))
    : [blank()]);
  const [deliverBy, setDeliverBy] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => api<Order>("/api/supply/general/orders", { method: "POST", body: JSON.stringify({
      request_id: request?.id, charge_to: to, cost_centre: cc, vendor_id: vendorId, lines: linesBody(lines),
      delivery_date: deliverBy || null, note }) }),
    onSuccess: (o) => { qc.invalidateQueries({ queryKey: ["supply"] }); nav(`/app/procurement/orders/${o.id}`); },
    onError: (e) => setError(errorText(e)),
  });
  return (
    <Dialog title={request ? `Order ${request.number}` : "New purchase order, not for a project"} onClose={onClose} wide>
      <form onSubmit={(e) => { e.preventDefault(); m.mutate(); }} noValidate>
        {request ? <p className="muted">{request.charge_label}. Lines from the approved request; set the vendor's rates.</p>
          : <ChargeFields to={to} setTo={setTo} cc={cc} setCc={setCc} />}
        <div className="form-grid">
          <label className="field"><span className="field-label">Vendor<span className="req" aria-label="required"> *</span></span>
            <select value={vendorId} onChange={(e) => setVendorId(e.target.value)}>
              <option value="">Choose an approved vendor…</option>
              {vendors.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
            </select>
            {vendors.length === 0 && <span className="field-hint">No approved vendors yet: add one in Vendors.</span>}
          </label>
          <label className="field"><span className="field-label">Deliver by</span>
            <input type="date" min={new Date().toISOString().slice(0, 10)} value={deliverBy} onChange={(e) => setDeliverBy(e.target.value)} />
            <span className="field-hint">Delivered to the office.</span></label>
        </div>
        <GeneralLines lines={lines} setLines={setLines} />
        <label className="field"><span className="field-label">Note for the approvers</span>
          <textarea className="full" rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Why this vendor or rate" /></label>
        <p className="fine">Saved as a draft. Payment terms and usual charges come from the vendor; check them on the next page, then send it for approval.</p>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={m.isPending || !vendorId}>Save draft</button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}

/** "What is it for?": a project (its materials list) or something not for a project. */
export function NewPurchase({ kind, canOrder, onClose }: { kind: "order" | "request"; canOrder: boolean; onClose: () => void }) {
  const ov = useOverview().data;
  const nav = useNavigate();
  const [choice, setChoice] = useState<ChargeTo | null>(null);
  const [project, setProject] = useState("");
  if (choice === "overhead" || choice === "asset") {
    return kind === "order" && canOrder ? <GeneralOrderDialog initial={choice} onClose={onClose} /> : <GeneralRequestDialog initial={choice} onClose={onClose} />;
  }
  const open = (ov?.projects ?? []).filter((p) => p.stage !== "handed_over");
  return (
    <Dialog title={kind === "order" ? "New purchase order" : "New request"} onClose={onClose}>
      <p>What is it for?</p>
      <ul className="choice-list">
        <li><button type="button" className="choice" onClick={() => setChoice("overhead")}><strong>Office and overheads</strong>
          <span className="muted">Drinking water, stationery, housekeeping, repairs: charged to a cost centre</span></button></li>
        <li><button type="button" className="choice" onClick={() => setChoice("asset")}><strong>A company asset</strong>
          <span className="muted">Tools, test equipment, computers, vehicles, furniture</span></button></li>
        <li><div className="choice choice-static"><strong>A project</strong>
          <span className="muted">{kind === "order" ? "Ordered from the project's materials list" : "Material beyond the project's bill of materials"}</span>
          <div className="filter-row">
            <select aria-label="Project" value={project} onChange={(e) => setProject(e.target.value)}>
              <option value="">Choose a project…</option>{open.map((p) => <option key={p.code} value={p.code}>{p.code} {p.name}</option>)}
            </select>
            <button type="button" className="btn btn-small btn-primary" disabled={!project} onClick={() => nav(`/app/procurement/projects/${project}`)}>Open its materials</button>
          </div></div></li>
      </ul>
    </Dialog>
  );
}

/** Lines on a project order that are not on the project's materials list: they carry no budget and need a reason. */
export function ExtraLines({ lines, setLines }: { lines: GLine[]; setLines: (l: GLine[]) => void }) {
  return (
    <div className="extra-lines">
      <h3 className="vd-section">Lines not on the materials list</h3>
      <p className="field-hint">For something the list missed. Type it, or pick it from the item master. It has no budget, so approvers see it as unbudgeted;
        once the order is approved it joins the project's list.</p>
      {lines.length > 0 ? <GeneralLines lines={lines} setLines={setLines} extra />
        : <button type="button" className="btn btn-small btn-ghost" onClick={() => setLines([blank()])}>Add a line not on the list</button>}
    </div>
  );
}

export const extraBody = (lines: GLine[]) => lines.filter((l) => l.name.trim()).map((l) => ({
  extra: true, material_id: l.material_id, item_code: l.item_code || undefined, name: l.name, unit: l.unit, qty: l.qty, rate: l.rate,
  gst_rate: l.gst_rate, hsn: l.hsn, make: l.make ?? "", reason: l.reason ?? "" }));
