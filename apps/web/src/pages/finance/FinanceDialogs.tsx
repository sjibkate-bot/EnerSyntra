import { FormEvent, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Dialog, Drawer } from "../../components/Dialog";
import { Field } from "../../components/LeadFields";
import { ApiError, api } from "../../lib/api";
import { useNavigate } from "react-router-dom";
import { FIN_KEYS, FinDoc, GstTreatment, InvoicePreview, Proforma, statusPill, useFinanceSetup, useMilestones } from "../../lib/finance";
import { date, inr2, inrCompact, todayIso } from "../../lib/format";

const plusDays = (iso: string, n: number) => {
  const [y, m, d] = iso.split("-").map(Number);
  const t = new Date(y, m - 1, d + n);
  return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
};
const num = (s: string) => Number(s.replace(/,/g, ""));
const amountOk = (s: string) => /^\d+(\.\d{1,2})?$/.test(s.replace(/,/g, "")) && num(s) > 0;

function useSave<T>(url: string, onDone: (d: FinDoc) => void) {
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: (body: T) => api<FinDoc>(url, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (d) => { for (const k of FIN_KEYS) qc.invalidateQueries({ queryKey: k }); onDone(d); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "This could not be saved. Try again."),
  });
  return { m, error, setError };
}

export function RaiseInvoiceDialog({ onClose, onDone, project: initial, milestone: initialMilestone, proforma }: {
  onClose: () => void; onDone: (d: FinDoc) => void; project?: string; milestone?: string; proforma?: Proforma;
}) {
  const setup = useFinanceSetup();
  const [project, setProject] = useState(proforma?.project ?? initial ?? "");
  const plan = useMilestones(project);
  // milestone id, "other" or ""; an invoice for a proforma takes its milestone, or its amount and description
  const [milestone, setMilestone] = useState(proforma ? (proforma.milestone_id ?? "other") : (initialMilestone ?? ""));
  const [description, setDescription] = useState(proforma && !proforma.milestone_id ? proforma.description : "");
  const [taxable, setTaxable] = useState(proforma && !proforma.milestone_id ? proforma.amount : "");
  const tax = setup.data?.tax;
  const [treatment, setTreatment] = useState<"split" | "single" | "">("");
  const [rate, setRate] = useState("");
  const [on, setOn] = useState(todayIso());
  const [due, setDue] = useState(plusDays(todayIso(), 30));
  const [tried, setTried] = useState(false);
  const { m, error, setError } = useSave("/api/finance/invoices", onDone);
  const p = setup.data?.projects.find((x) => x.code === project);
  const items = plan.data?.items ?? [];
  const ms = items.find((x) => x.id === milestone);
  const isOther = milestone === "other";
  const mode = treatment || tax?.invoice_treatment || "split";
  const gstRate = rate || tax?.single.rate || "18";
  const amount = ms ? ms.amount : amountOk(taxable) ? taxable.replace(/,/g, "") : "";
  const lock = setup.data?.lock_date;
  const previewKey = ["fin", "preview", project, ms?.id ?? "", amount, mode, gstRate];
  const preview = useQuery({
    queryKey: previewKey,
    queryFn: () => api<InvoicePreview>("/api/finance/invoices/preview", { method: "POST", body: JSON.stringify(
      { project, milestone_id: ms?.id ?? null, taxable: ms ? null : amount, treatment: mode, gst_rate: mode === "single" ? gstRate : null }) }),
    enabled: !!project && !!amount,
  });
  const errs = {
    project: !project ? "Choose the project to bill." : undefined,
    milestone: project && !milestone ? "Choose the milestone you are billing, or Other." : undefined,
    description: isOther && description.trim().length < 3 ? "Say what this invoice is for, for example a variation." : undefined,
    taxable: isOther && !amountOk(taxable) ? "Enter the amount before GST." : undefined,
    date: lock && on <= lock ? `The books are closed up to ${date(lock)}.` : undefined,
    due: due < on ? "The due date cannot be before the invoice date." : undefined,
  };
  function submit(e: FormEvent) {
    e.preventDefault(); setTried(true); setError(null);
    if (Object.values(errs).some(Boolean)) return;
    const pf = proforma ? { proforma_id: proforma.id } : {};
    m.mutate(ms
      ? { ...pf, project, milestone_id: ms.id, treatment: mode, gst_rate: mode === "single" ? gstRate : null, date: on, due_date: due }
      : { ...pf, project, description: description.trim(), taxable: amount, treatment: mode, gst_rate: mode === "single" ? gstRate : null, date: on, due_date: due });
  }
  const pv = preview.data;
  return (
    <Dialog title={proforma ? `Tax invoice for ${proforma.number}` : "Raise an invoice"} onClose={onClose} wide>
      <form onSubmit={submit} noValidate>
        {proforma && <p className="muted">The tax invoice for proforma {proforma.number}: same {proforma.milestone_id ? "milestone" : "amount"}, now with GST. The proforma is then closed.</p>}
        <div className="form-grid">
          <Field label="Project" required error={tried ? errs.project : undefined} k="inv-project">
            <select value={project} onChange={(e) => { setProject(e.target.value); setMilestone(""); }} autoFocus={!initial && !proforma} disabled={!!proforma}>
              <option value="">Choose…</option>
              {setup.data?.projects.map((x) => <option key={x.code} value={x.code}>{x.code} · {x.customer}</option>)}
            </select>
          </Field>
          <Field label="Milestone" required error={tried ? errs.milestone : undefined} k="inv-milestone"
                 hint={project && plan.data && !items.length ? "This project has no milestones yet. Set them up under Billing." : undefined}>
            <select value={milestone} onChange={(e) => setMilestone(e.target.value)} disabled={!project || !!proforma}>
              <option value="">{project ? "Choose…" : "Choose the project first"}</option>
              {items.map((x) => (
                <option key={x.id} value={x.id} disabled={x.status !== "to_bill"}>
                  {x.name} · {Number(x.percent)}% · {x.status === "to_bill" ? inrCompact(x.amount) : x.status_label}
                </option>
              ))}
              {project && <option value="other">Other: a variation or extra work</option>}
            </select>
          </Field>
        </div>
        {p && <p className="fine" style={{ margin: "6px 0 14px" }}>
          Bills {p.customer} for {p.name}; contract {inrCompact(p.contract_value)} before GST
          {plan.data && items.length > 0 && <>, {inrCompact(plan.data.left_to_bill)} still to bill on milestones</>}.
          {ms && " A milestone is invoiced once; its amount comes from the plan."}
        </p>}
        {isOther && (
          <div className="form-grid">
            <Field label="What is being billed" required wide error={tried ? errs.description : undefined} k="inv-desc">
              <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Variation: additional string of 22 modules" />
            </Field>
            <Field label="Amount before GST (₹)" required error={tried ? errs.taxable : undefined} k="inv-amt">
              <input inputMode="decimal" value={taxable} onChange={(e) => setTaxable(e.target.value)} placeholder="2,50,000" />
            </Field>
          </div>
        )}
        <div className="form-grid">
          <Field label="GST" hint="Set in Finance setup; confirm the treatment with your CA.">
            <select value={mode} onChange={(e) => setTreatment(e.target.value as "split" | "single")}>
              {tax && <option value="split">{Number(tax.split.goods_pct)}:{100 - Number(tax.split.goods_pct)} split · goods {Number(tax.split.goods_rate)}%, services {Number(tax.split.service_rate)}%</option>}
              <option value="single">One rate</option>
            </select>
          </Field>
          {mode === "single" && (
            <Field label="GST rate">
              <select value={gstRate} onChange={(e) => setRate(e.target.value)}>{setup.data?.gst_rates.map((r) => <option key={r} value={r}>{Number(r)}%</option>)}</select>
            </Field>
          )}
          <Field label="Invoice date" required error={tried ? errs.date : undefined} k="inv-date">
            <input type="date" value={on} min={lock ? plusDays(lock, 1) : undefined} max={todayIso()} onChange={(e) => { setOn(e.target.value); setDue(plusDays(e.target.value, 30)); }} />
          </Field>
          <Field label="Due date" required error={tried ? errs.due : undefined} k="inv-due">
            <input type="date" value={due} min={on} onChange={(e) => setDue(e.target.value)} />
          </Field>
        </div>
        {pv && (
          <div className="table-wrap">
            <table className="data inv-lines">
              <thead><tr><th>Line</th><th>HSN/SAC</th><th className="r">Before GST</th><th className="r">Rate</th>
                {pv.supply_type === "intra" ? <><th className="r">CGST</th><th className="r">SGST</th></> : <th className="r">IGST</th>}</tr></thead>
              <tbody>{pv.lines.map((l) => (
                <tr key={l.hsn_sac + l.rate}><td>{l.description}</td><td>{l.hsn_sac}</td><td className="r">{inr2(l.taxable)}</td><td className="r">{Number(l.rate)}%</td>
                  {pv.supply_type === "intra" ? <><td className="r">{inr2(l.cgst)}</td><td className="r">{inr2(l.sgst)}</td></> : <td className="r">{inr2(l.igst)}</td>}</tr>
              ))}</tbody>
            </table>
          </div>
        )}
        <dl className="totals">
          <div><dt>Amount before GST</dt><dd>{pv ? inr2(pv.taxable) : "–"}</dd></div>
          <div><dt>GST{pv ? ` (${pv.supply_type === "intra" ? "CGST + SGST" : "IGST"}, place of supply ${pv.place_of_supply})` : ""}</dt><dd>{pv ? inr2(pv.gst) : "–"}</dd></div>
          <div className="grand"><dt>Invoice total</dt><dd>{pv ? inr2(pv.total) : "–"}</dd></div>
        </dl>
        <p className="fine">Saving posts the invoice to the books: receivable, revenue and output GST, through the approved account mapping.</p>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={m.isPending}>{m.isPending ? "Saving…" : "Raise invoice"}</button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}

/** Record money received against an invoice, or paid against a bill. */
export function PaymentDialog({ doc, onClose, onDone }: { doc: FinDoc; onClose: () => void; onDone: (d: FinDoc) => void }) {
  const incoming = doc.type === "customer_invoice";
  const [amount, setAmount] = useState(String(Number(doc.outstanding)));
  const [tds, setTds] = useState("");
  const [on, setOn] = useState(todayIso());
  const [reference, setReference] = useState("");
  const [tried, setTried] = useState(false);
  const url = incoming ? `/api/finance/invoices/${doc.id}/payments` : `/api/finance/bills/${doc.id}/payments`;
  const { m, error, setError } = useSave(url, onDone);
  const max = Number(doc.outstanding);
  const tdsN = tds && amountOk(tds) ? num(tds) : 0;
  const amtErr = !amountOk(amount) ? "Enter the amount." : num(amount) + tdsN > max + 0.001
    ? `Only ${inr2(max)} is outstanding${tdsN ? ", including the TDS" : ""}.` : undefined;
  const tdsErr = tds && !/^\d+(\.\d{1,2})?$/.test(tds.replace(/,/g, "")) ? "Enter TDS as an amount, or leave it blank." : undefined;
  function submit(e: FormEvent) {
    e.preventDefault(); setTried(true); setError(null);
    if (amtErr || tdsErr) return;
    m.mutate({ amount: amount.replace(/,/g, ""), tds: incoming ? tdsN : 0, date: on, reference: reference.trim() });
  }
  return (
    <Dialog title={incoming ? `Record payment from ${doc.counterparty}` : `Pay ${doc.counterparty}`} onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <p className="muted">{doc.number} · {doc.description} · {inr2(doc.outstanding)} outstanding</p>
        <div className="form-grid">
          <Field label={incoming ? "Amount received (₹)" : "Amount paid (₹)"} required error={tried ? amtErr : undefined} k="pay-amt">
            <input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} autoFocus />
          </Field>
          {incoming && (
            <Field label="TDS deducted by the customer (₹)" error={tried ? tdsErr : undefined} k="pay-tds"
                   hint="If the customer paid less because they deducted TDS, enter it here. It settles that part of the invoice.">
              <input inputMode="decimal" value={tds} onChange={(e) => { setTds(e.target.value); if (amountOk(e.target.value)) setAmount(String(Math.round((max - num(e.target.value)) * 100) / 100)); }} />
            </Field>
          )}
          <Field label={incoming ? "Received on" : "Paid on"} required>
            <input type="date" value={on} min={doc.date} max={todayIso()} onChange={(e) => setOn(e.target.value)} />
          </Field>
          <Field label="Bank reference" wide hint="UTR or cheque number, so the bank statement matches later.">
            <input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="UTR HDFC 6612078" />
          </Field>
        </div>
        {incoming && tdsN > 0 && amountOk(amount) && (
          <dl className="totals">
            <div><dt>Received in the bank</dt><dd>{inr2(num(amount))}</dd></div>
            <div><dt>TDS deducted by the customer</dt><dd>{inr2(tdsN)}</dd></div>
            <div className="grand"><dt>Settles on {doc.number}</dt><dd>{inr2(num(amount) + tdsN)}</dd></div>
          </dl>
        )}
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={m.isPending}>{m.isPending ? "Saving…" : incoming ? "Record payment" : "Record payment to supplier"}</button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}

export function RecordBillDialog({ onClose, onDone }: { onClose: () => void; onDone: (d: FinDoc) => void }) {
  const setup = useFinanceSetup();
  const [vendor, setVendor] = useState("");
  const [kind, setKind] = useState<"goods" | "service">("service");
  const [project, setProject] = useState("");
  const [description, setDescription] = useState("");
  const [reference, setReference] = useState("");
  const [taxable, setTaxable] = useState("");
  const [rate, setRate] = useState("18");
  const [treatment, setTreatment] = useState<GstTreatment>("itc");
  const noGst = treatment === "exempt" || treatment === "nil" || treatment === "non_gst";
  const [nature, setNature] = useState("");
  const [on, setOn] = useState(todayIso());
  const [tried, setTried] = useState(false);
  const { m, error, setError } = useSave("/api/finance/bills", onDone);
  const v = setup.data?.vendors.find((x) => x.id === vendor);
  const tdsType = setup.data?.tax.tds.find((x) => x.key === nature);
  const gst = amountOk(taxable) && !noGst ? Math.round(num(taxable) * Number(rate)) / 100 : 0;
  const tdsN = tdsType && amountOk(taxable) ? Math.round(num(taxable) * Number(tdsType.rate)) / 100 : 0;
  const lock = setup.data?.lock_date;
  const open = Number(setup.data?.goods_not_billed ?? 0);
  const errs = {
    vendor: !vendor ? "Choose the supplier." : undefined,
    project: kind === "service" && !project ? "A service bill is charged to a project." : undefined,
    description: description.trim().length < 3 ? "Say what the bill is for." : undefined,
    reference: !reference.trim() ? "Enter the supplier's invoice number." : undefined,
    taxable: !amountOk(taxable) ? "Enter the amount before GST."
      : kind === "goods" && num(taxable) > open ? `Only ${inr2(open)} of goods is received and not yet billed.` : undefined,
    date: lock && on <= lock ? `The books are closed up to ${date(lock)}.` : undefined,
  };
  function submit(e: FormEvent) {
    e.preventDefault(); setTried(true); setError(null);
    if (Object.values(errs).some(Boolean)) return;
    m.mutate({ vendor_id: vendor, kind, project: project || null, description: description.trim(), reference: reference.trim(),
               taxable: taxable.replace(/,/g, ""), gst_rate: noGst ? "0" : rate, gst_treatment: treatment, tds_nature: nature || null, date: on });
  }
  return (
    <Dialog title="Record a supplier bill" onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <Field label="What is the bill for?" group>
          <div className="segmented" role="radiogroup" aria-label="Bill type">
            {([["service", "Service or subcontract"], ["goods", "Goods already received"]] as const).map(([k, label]) => (
              <label key={k} className={kind === k ? "on" : ""}>
                <input type="radio" name="bill-kind" checked={kind === k} onChange={() => setKind(k)} />{label}
              </label>
            ))}
          </div>
        </Field>
        <p className="fine" style={{ margin: "-6px 0 12px" }}>{kind === "service"
          ? "Charged straight to the project's cost, for example an installation crew."
          : `Matched against goods received and not yet billed: ${inr2(open)} open now.`}</p>
        <div className="form-grid">
          <Field label="Supplier" required error={tried ? errs.vendor : undefined} k="bill-vendor">
            <select value={vendor} onChange={(e) => setVendor(e.target.value)}>
              <option value="">Choose…</option>
              {setup.data?.vendors.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
          </Field>
          <Field label="Supplier invoice number" required error={tried ? errs.reference : undefined} k="bill-ref">
            <input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="PE/26-27/130" />
          </Field>
          <Field label="Project" required={kind === "service"} error={tried ? errs.project : undefined} k="bill-project">
            <select value={project} onChange={(e) => setProject(e.target.value)}>
              <option value="">{kind === "service" ? "Choose…" : "Not linked"}</option>
              {setup.data?.projects.map((x) => <option key={x.code} value={x.code}>{x.code} · {x.customer}</option>)}
            </select>
          </Field>
          <Field label="Bill date" required error={tried ? errs.date : undefined} k="bill-date">
            <input type="date" value={on} min={lock ? plusDays(lock, 1) : undefined} max={todayIso()} onChange={(e) => setOn(e.target.value)} />
          </Field>
          <Field label="Description" required wide error={tried ? errs.description : undefined} k="bill-desc">
            <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Installation crew, weaving unit 1 roof" />
          </Field>
          <Field label="Amount before GST (₹)" required error={tried ? errs.taxable : undefined} k="bill-amt">
            <input inputMode="decimal" value={taxable} onChange={(e) => setTaxable(e.target.value)} />
          </Field>
          <Field label="GST on this bill" hint={treatment === "no_itc" ? (project ? "The GST is paid but not claimed; it is added to the project's cost."
                 : "The GST is paid but not claimed; it is booked as GST not claimable.") : undefined}>
            <select value={treatment} onChange={(e) => setTreatment(e.target.value as GstTreatment)}>
              {setup.data?.gst_treatments.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
            </select>
          </Field>
          <Field label="GST rate">
            <select value={noGst ? "0" : rate} disabled={noGst} onChange={(e) => setRate(e.target.value)}>
              {setup.data?.gst_rates.filter((r) => noGst || Number(r) > 0).map((r) => <option key={r} value={r}>{Number(r)}%</option>)}
            </select>
          </Field>
          <Field label="TDS to deduct" hint="Types and rates are set in Finance setup; your CA confirms them.">
            <select value={nature} onChange={(e) => setNature(e.target.value)}>
              <option value="">No TDS</option>
              {setup.data?.tax.tds.map((x) => <option key={x.key} value={x.key}>{x.label} · {Number(x.rate)}%{x.section && ` (${x.section})`}</option>)}
            </select>
          </Field>
        </div>
        <dl className="totals">
          {treatment === "no_itc" && gst > 0 && <div><dt>GST added to cost (no input credit)</dt><dd>{inr2(gst)}</dd></div>}
          <div><dt>{noGst ? "Bill total (no GST)" : "Bill total with GST"}</dt><dd>{amountOk(taxable) ? inr2(num(taxable) + gst) : "–"}</dd></div>
          <div><dt>Less TDS{tdsType ? ` at ${Number(tdsType.rate)}%` : ""}</dt><dd>{tdsN ? `− ${inr2(tdsN)}` : "–"}</dd></div>
          <div className="grand"><dt>To pay {v ? `in ${v.payment_days} days` : ""}</dt><dd>{amountOk(taxable) ? inr2(num(taxable) + gst - tdsN) : "–"}</dd></div>
        </dl>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={m.isPending}>{m.isPending ? "Saving…" : "Record bill"}</button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}

/** One invoice or bill: amounts, what has been paid against it, and its journal. */
export function DocumentDrawer({ id, onClose, canEdit, onPay }: { id: string; onClose: () => void; canEdit: boolean; onPay: (d: FinDoc) => void }) {
  const q = useQuery({ queryKey: ["fin", "doc", id], queryFn: () => api<FinDoc>(`/api/finance/documents/${id}`) });
  const navigate = useNavigate();
  const d = q.data;
  const isInv = d?.type === "customer_invoice" || d?.type === "customer_credit_note";
  const isNote = d?.type === "customer_credit_note" || d?.type === "supplier_debit_note";
  const [noteFor, setNoteFor] = useState<FinDoc | null>(null);
  const [noteDone, setNoteDone] = useState<string | null>(null);
  const gstRows: string[][] = d ? (Number(d.cgst) + Number(d.sgst) > 0
    ? [["CGST", inr2(d.cgst)], ["SGST", inr2(d.sgst)]] : Number(d.igst) > 0 ? [["IGST", inr2(d.igst)]] : [["GST", inr2(d.gst)]]) : [];
  const rows = useMemo(() => d ? (isNote ? [
    ["Amount before GST", inr2(d.taxable)], ...gstRows, ...(Number(d.tds) ? [["TDS reversed", `− ${inr2(d.tds)}`]] : []),
    [d.type === "customer_credit_note" ? "Credited to the customer" : "Reduced from what we owe", inr2(d.total)],
  ] : [
    ["Amount before GST", inr2(d.taxable)], ...gstRows, ...(Number(d.tds) ? [["TDS deducted", `− ${inr2(d.tds)}`]] : []),
    [isInv ? "Invoice total" : "Amount payable", inr2(d.total)], [isInv ? "Received and credited" : "Paid and debited", inr2(d.settled)],
    ["Outstanding", inr2(d.outstanding)],
  ]) : [], [d, isInv, isNote, gstRows]);
  return (
    <Drawer title={d ? `${d.number} · ${d.counterparty}` : "Loading…"} onClose={onClose}>
      {d && (
        <div className="drawer-body">
          <p><span className={`pill ${statusPill[d.status]}`}>{d.status_label}</span></p>
          <p className="drawer-desc">{d.description}</p>
          <dl className="facts">
            <div><dt>{isNote ? "Note date" : isInv ? "Invoice date" : "Bill date"}</dt><dd>{date(d.date)}</dd></div>
            {d.against_number && <div><dt>Against</dt><dd>{d.against_number}</dd></div>}
            {d.due_date && <div><dt>Due</dt><dd>{date(d.due_date)}</dd></div>}
            {d.project && <div><dt>Project</dt><dd>{d.project} · {d.project_name}</dd></div>}
            {d.milestone_name && <div><dt>Milestone</dt><dd>{d.milestone_name}</dd></div>}
            {d.place_of_supply && <div><dt>Place of supply</dt><dd>{d.place_of_supply}</dd></div>}
            {d.reference && <div><dt>{isInv ? "Reference" : "Supplier invoice"}</dt><dd>{d.reference}</dd></div>}
            {d.bill_kind && <div><dt>Type</dt><dd>{d.bill_kind === "goods" ? "Goods received" : "Service or subcontract"}</dd></div>}
            {d.gst_treatment && d.gst_treatment !== "itc" && <div><dt>GST</dt><dd>{{ no_itc: "No input credit (added to cost)", exempt: "Exempt", nil: "Nil rated", non_gst: "Non-GST" }[d.gst_treatment]}</dd></div>}
            <div><dt>Journal</dt><dd>{d.journal_id}</dd></div>
          </dl>
          <dl className="totals">{rows.map(([k, v], i) => <div key={k} className={i === rows.length - 1 ? "grand" : undefined}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
          {!isNote && <>
            <h3 className="drawer-h">{isInv ? "Payments and credit notes" : "Payments and debit notes"}</h3>
            {d.allocations && d.allocations.length ? (
              <ul className="alloc-list">
                {d.allocations.map((a) => (
                  <li key={a.number + a.date}><span>{a.type === "customer_advance" ? `Advance ${a.number} applied`
                    : a.type === "customer_credit_note" ? `Credit note ${a.number}` : a.type === "supplier_debit_note" ? `Debit note ${a.number}` : a.number} · {date(a.date)}</span><strong>{inr2(a.amount)}</strong></li>
                ))}
              </ul>
            ) : <p className="muted">Nothing yet.</p>}
          </>}
          {noteDone && <div className="notice" role="status">{noteDone}</div>}
          <div className="form-actions">
            {canEdit && !isNote && Number(d.outstanding) > 0 && <button className="btn btn-primary" onClick={() => onPay(d)}>{isInv ? "Record payment" : "Pay supplier"}</button>}
            {canEdit && !isNote && Number(d.outstanding) > 0 && <button className="btn btn-ghost" onClick={() => setNoteFor(d)}>{isInv ? "Credit note" : "Debit note"}</button>}
            {(isInv || d.type === "supplier_debit_note") && <button className="btn btn-ghost" onClick={() => navigate(`/tax-invoice/${d.id}`)}>
              {d.type === "supplier_debit_note" ? "Debit note" : isNote ? "Credit note" : "Tax invoice"}: preview and PDF</button>}
          </div>
          {noteFor && <NoteDialog doc={noteFor} onClose={() => setNoteFor(null)}
            onDone={(n) => { setNoteFor(null); setNoteDone(`${n.number} saved: ${inr2(n.total)} taken off ${d.number}. ${Number(n.tds) ? "Its GST and TDS are" : "Its GST is"} reversed in the books.`); }} />}
        </div>
      )}
    </Drawer>
  );
}

/** A proforma invoice: what the customer is asked to pay, without GST. It posts nothing to the books. */
export function ProformaDialog({ project, milestone: initial, onClose, onDone }: {
  project: string; milestone?: string; onClose: () => void; onDone: (p: Proforma) => void;
}) {
  const qc = useQueryClient();
  const setup = useFinanceSetup();
  const plan = useMilestones(project);
  const [milestone, setMilestone] = useState(initial ?? "");
  const [description, setDescription] = useState("");
  const [amount, setAmount] = useState("");
  const [on, setOn] = useState(todayIso());
  const [days, setDays] = useState("15");
  const [note, setNote] = useState("");
  const [tried, setTried] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const items = (plan.data?.items ?? []).filter((x) => x.status === "to_bill");
  const ms = items.find((x) => x.id === milestone);
  const p = setup.data?.projects.find((x) => x.code === project);
  const m = useMutation({
    mutationFn: (body: unknown) => api<Proforma>("/api/finance/proformas", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (pf) => { qc.invalidateQueries({ queryKey: ["fin"] }); onDone(pf); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "This could not be saved. Try again."),
  });
  const other = milestone === "other";
  const errs = {
    milestone: !milestone ? "Choose the milestone, or Other." : ms?.proforma_number ? `${ms.proforma_number} is already open for this milestone.` : undefined,
    description: other && description.trim().length < 3 ? "Say what the customer is paying for." : undefined,
    amount: other && !amountOk(amount) ? "Enter the amount." : undefined,
    days: !/^\d+$/.test(days) || Number(days) < 1 || Number(days) > 180 ? "Between 1 and 180 days." : undefined,
  };
  function submit(e: FormEvent) {
    e.preventDefault(); setTried(true); setError(null);
    if (Object.values(errs).some(Boolean)) return;
    m.mutate(ms ? { project, milestone_id: ms.id, date: on, valid_days: Number(days), note: note.trim() }
      : { project, description: description.trim(), amount: amount.replace(/,/g, ""), date: on, valid_days: Number(days), note: note.trim() });
  }
  const shown = ms ? Number(ms.amount) : amountOk(amount) ? num(amount) : 0;
  return (
    <Dialog title="Send a proforma invoice" onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <p className="muted">{p ? `${p.customer} · ${p.name}. ` : ""}A proforma asks for payment before the tax invoice. It carries no GST and posts nothing to the books.</p>
        <Field label="For" required error={tried ? errs.milestone : undefined} k="pf-ms">
          <select value={milestone} onChange={(e) => setMilestone(e.target.value)} autoFocus={!initial}>
            <option value="">Choose…</option>
            {items.map((x) => <option key={x.id} value={x.id} disabled={!!x.proforma_number}>{x.name} · {inrCompact(x.amount)}{x.proforma_number ? ` · ${x.proforma_number} open` : ""}</option>)}
            <option value="other">Other: a variation or extra work</option>
          </select>
        </Field>
        {other && (
          <div className="form-grid">
            <Field label="What is being charged" required wide error={tried ? errs.description : undefined} k="pf-desc">
              <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Additional string of 22 modules" />
            </Field>
            <Field label="Amount (₹)" required error={tried ? errs.amount : undefined} k="pf-amt">
              <input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
            </Field>
          </div>
        )}
        <div className="form-grid">
          <Field label="Date" required><input type="date" value={on} max={todayIso()} onChange={(e) => setOn(e.target.value)} /></Field>
          <Field label="Valid for (days)" required error={tried ? errs.days : undefined} k="pf-days"><input inputMode="numeric" value={days} onChange={(e) => setDays(e.target.value)} /></Field>
          <Field label="Note to the customer" wide><input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Please release payment on receipt; the tax invoice follows." /></Field>
        </div>
        <dl className="totals">
          <div className="grand"><dt>Amount requested (GST extra on the tax invoice)</dt><dd>{shown ? inr2(shown) : "–"}</dd></div>
        </dl>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={m.isPending}>{m.isPending ? "Saving…" : "Save proforma"}</button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}

/** A credit note to a customer, or a debit note to a supplier, against one invoice or bill. GST (and TDS) are reversed
 *  in the same proportion as the original, and the note reduces what is still unpaid. */
export function NoteDialog({ doc, onClose, onDone }: { doc: FinDoc; onClose: () => void; onDone: (n: FinDoc) => void }) {
  const qc = useQueryClient();
  const credit = doc.type === "customer_invoice";
  const reasons = useQuery({ queryKey: ["fin", "note-reasons"], queryFn: () => api<{ credit: { key: string; label: string }[]; debit: { key: string; label: string }[] }>("/api/finance/notes/reasons") });
  const setup = useFinanceSetup();
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [on, setOn] = useState(todayIso());
  const [tried, setTried] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: (body: unknown) => api<FinDoc>(credit ? `/api/finance/invoices/${doc.id}/credit-notes` : `/api/finance/bills/${doc.id}/debit-notes`,
                                               { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (n) => { qc.invalidateQueries({ queryKey: ["fin"] }); onDone(n); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "This could not be saved. Try again."),
  });
  const amt = amountOk(amount) ? num(amount) : 0;
  const ratio = Number(doc.taxable) ? amt / Number(doc.taxable) : 0;
  const gst = Math.round(Number(doc.gst) * ratio * 100) / 100;
  const tds = credit ? 0 : Math.round(Number(doc.tds) * ratio * 100) / 100;
  const total = amt + gst - tds;
  const lock = setup.data?.lock_date;
  const errs = {
    amount: !amountOk(amount) ? "Enter the amount before GST." : total > Number(doc.outstanding) + 0.01
      ? `Only ${inr2(doc.outstanding)} of ${doc.number} is unpaid.` : undefined,
    reason: !reason ? "Choose the reason." : reason === "other" && note.trim().length < 5 ? "Say what the note is for." : undefined,
    date: on < doc.date ? `It cannot be dated before ${doc.number}.` : lock && on <= lock ? `The books are closed up to ${date(lock)}.`
      : credit && doc.credit_note_by && on > doc.credit_note_by ? `A GST credit note against ${doc.number} had to be issued by ${date(doc.credit_note_by)}.` : undefined,
  };
  function submit(e: FormEvent) {
    e.preventDefault(); setTried(true); setError(null);
    if (Object.values(errs).some(Boolean)) return;
    m.mutate({ amount: amount.replace(/,/g, ""), reason, note: note.trim(), date: on });
  }
  return (
    <Dialog title={credit ? `Credit note against ${doc.number}` : `Debit note against ${doc.number}`} onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <p className="muted">{credit
          ? `Reduces what ${doc.counterparty} owes on ${doc.number}. Revenue and GST are reversed at the invoice's own rates.`
          : `Reduces what we owe ${doc.counterparty} on ${doc.number}. Cost, ${doc.gst_treatment === "no_itc" ? "GST" : "input GST"} and TDS are reversed in the bill's proportions.`}
          {" "}{inr2(doc.outstanding)} is unpaid.</p>
        <div className="form-grid">
          <Field label="Amount before GST (₹)" required error={tried ? errs.amount : undefined} k="note-amt">
            <input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} autoFocus />
          </Field>
          <Field label="Date" required error={tried ? errs.date : undefined} k="note-date"
                 hint={credit && doc.credit_note_by ? `GST credit notes against ${doc.number} can be issued until ${date(doc.credit_note_by)} (financial year ${doc.gst_year}).` : undefined}>
            <input type="date" value={on} min={doc.date} max={todayIso()} onChange={(e) => setOn(e.target.value)} />
          </Field>
          <Field label="Reason" required error={tried ? errs.reason : undefined} k="note-reason">
            <select value={reason} onChange={(e) => setReason(e.target.value)}>
              <option value="">Choose…</option>
              {(credit ? reasons.data?.credit : reasons.data?.debit)?.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}
            </select>
          </Field>
          <Field label="Details" wide hint="Printed on the note.">
            <input value={note} onChange={(e) => setNote(e.target.value)} placeholder={credit ? "Discount agreed on 12 Dec" : "50 m of cable relaid at their cost"} />
          </Field>
        </div>
        <dl className="totals">
          <div><dt>Amount before GST</dt><dd>{amt ? inr2(amt) : "–"}</dd></div>
          <div><dt>GST reversed</dt><dd>{amt ? inr2(gst) : "–"}</dd></div>
          {!credit && Number(doc.tds) > 0 && <div><dt>TDS reversed</dt><dd>{amt ? `− ${inr2(tds)}` : "–"}</dd></div>}
          <div className="grand"><dt>{credit ? "Credited to the customer" : "Taken off what we owe"}</dt><dd>{amt ? inr2(total) : "–"}</dd></div>
        </dl>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={m.isPending}>{m.isPending ? "Saving…" : credit ? "Save credit note" : "Save debit note"}</button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}
