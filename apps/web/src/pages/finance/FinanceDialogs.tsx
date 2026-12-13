import { FormEvent, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Dialog, Drawer } from "../../components/Dialog";
import { Field } from "../../components/LeadFields";
import { ApiError, api } from "../../lib/api";
import { FIN_KEYS, FinDoc, statusPill, useFinanceSetup } from "../../lib/finance";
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

export function RaiseInvoiceDialog({ onClose, onDone, project: initial }: { onClose: () => void; onDone: (d: FinDoc) => void; project?: string }) {
  const setup = useFinanceSetup();
  const [project, setProject] = useState(initial ?? "");
  const [description, setDescription] = useState("");
  const [taxable, setTaxable] = useState("");
  const [rate, setRate] = useState("18");
  const [on, setOn] = useState(todayIso());
  const [due, setDue] = useState(plusDays(todayIso(), 30));
  const [tried, setTried] = useState(false);
  const { m, error, setError } = useSave("/api/finance/invoices", onDone);
  const p = setup.data?.projects.find((x) => x.code === project);
  const gst = amountOk(taxable) ? Math.round(num(taxable) * Number(rate)) / 100 : 0;
  const errs = {
    project: !project ? "Choose the project to bill." : undefined,
    description: description.trim().length < 3 ? "Say what this invoice is for, for example the milestone." : undefined,
    taxable: !amountOk(taxable) ? "Enter the amount before GST." : undefined,
    due: due < on ? "The due date cannot be before the invoice date." : undefined,
  };
  function submit(e: FormEvent) {
    e.preventDefault(); setTried(true); setError(null);
    if (Object.values(errs).some(Boolean)) return;
    m.mutate({ project, description: description.trim(), taxable: taxable.replace(/,/g, ""), gst_rate: rate, date: on, due_date: due });
  }
  return (
    <Dialog title="Raise an invoice" onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <Field label="Project" required error={tried ? errs.project : undefined} k="inv-project">
          <select value={project} onChange={(e) => setProject(e.target.value)} autoFocus>
            <option value="">Choose…</option>
            {setup.data?.projects.map((x) => <option key={x.code} value={x.code}>{x.code} · {x.customer}</option>)}
          </select>
        </Field>
        {p && <p className="fine" style={{ margin: "-6px 0 12px" }}>Bills {p.customer} for {p.name}; contract {inrCompact(p.contract_value)} before GST.</p>}
        <Field label="What is being billed" required error={tried ? errs.description : undefined} k="inv-desc">
          <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Milestone 3: structure and modules installed (20%)" />
        </Field>
        <div className="form-grid">
          <Field label="Amount before GST (₹)" required error={tried ? errs.taxable : undefined} k="inv-amt">
            <input inputMode="decimal" value={taxable} onChange={(e) => setTaxable(e.target.value)} placeholder="22,50,000" />
          </Field>
          <Field label="GST rate" hint="Use the rate your CA has confirmed for this supply.">
            <select value={rate} onChange={(e) => setRate(e.target.value)}>{setup.data?.gst_rates.map((r) => <option key={r} value={r}>{Number(r)}%</option>)}</select>
          </Field>
          <Field label="Invoice date" required>
            <input type="date" value={on} max={todayIso()} onChange={(e) => { setOn(e.target.value); setDue(plusDays(e.target.value, 30)); }} />
          </Field>
          <Field label="Due date" required error={tried ? errs.due : undefined} k="inv-due">
            <input type="date" value={due} min={on} onChange={(e) => setDue(e.target.value)} />
          </Field>
        </div>
        <dl className="totals">
          <div><dt>Amount before GST</dt><dd>{amountOk(taxable) ? inr2(num(taxable)) : "–"}</dd></div>
          <div><dt>GST at {Number(rate)}%</dt><dd>{amountOk(taxable) ? inr2(gst) : "–"}</dd></div>
          <div className="grand"><dt>Invoice total</dt><dd>{amountOk(taxable) ? inr2(num(taxable) + gst) : "–"}</dd></div>
        </dl>
        <p className="fine">Saving posts the invoice to the books: receivable, revenue and output GST, through the approved posting rule.</p>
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
  const [on, setOn] = useState(todayIso());
  const [reference, setReference] = useState("");
  const [tried, setTried] = useState(false);
  const url = incoming ? `/api/finance/invoices/${doc.id}/payments` : `/api/finance/bills/${doc.id}/payments`;
  const { m, error, setError } = useSave(url, onDone);
  const max = Number(doc.outstanding);
  const amtErr = !amountOk(amount) ? "Enter the amount." : num(amount) > max ? `Only ${inr2(max)} is outstanding.` : undefined;
  function submit(e: FormEvent) {
    e.preventDefault(); setTried(true); setError(null);
    if (amtErr) return;
    m.mutate({ amount: amount.replace(/,/g, ""), date: on, reference: reference.trim() });
  }
  return (
    <Dialog title={incoming ? `Record payment from ${doc.counterparty}` : `Pay ${doc.counterparty}`} onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <p className="muted">{doc.number} · {doc.description} · {inr2(doc.outstanding)} outstanding</p>
        <div className="form-grid">
          <Field label={incoming ? "Amount received (₹)" : "Amount paid (₹)"} required error={tried ? amtErr : undefined} k="pay-amt">
            <input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} autoFocus />
          </Field>
          <Field label={incoming ? "Received on" : "Paid on"} required>
            <input type="date" value={on} min={doc.date} max={todayIso()} onChange={(e) => setOn(e.target.value)} />
          </Field>
          <Field label="Bank reference" wide hint="UTR or cheque number, so the bank statement matches later.">
            <input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="UTR HDFC 6612078" />
          </Field>
        </div>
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
  const [tds, setTds] = useState("");
  const [on, setOn] = useState(todayIso());
  const [tried, setTried] = useState(false);
  const { m, error, setError } = useSave("/api/finance/bills", onDone);
  const v = setup.data?.vendors.find((x) => x.id === vendor);
  const gst = amountOk(taxable) ? Math.round(num(taxable) * Number(rate)) / 100 : 0;
  const tdsN = tds && amountOk(tds) ? num(tds) : 0;
  const open = Number(setup.data?.goods_not_billed ?? 0);
  const errs = {
    vendor: !vendor ? "Choose the supplier." : undefined,
    project: kind === "service" && !project ? "A service bill is charged to a project." : undefined,
    description: description.trim().length < 3 ? "Say what the bill is for." : undefined,
    reference: !reference.trim() ? "Enter the supplier's invoice number." : undefined,
    taxable: !amountOk(taxable) ? "Enter the amount before GST."
      : kind === "goods" && num(taxable) > open ? `Only ${inr2(open)} of goods is received and not yet billed.` : undefined,
    tds: tds && !(/^\d+(\.\d{1,2})?$/.test(tds.replace(/,/g, ""))) ? "Enter TDS as an amount, or leave it blank." : undefined,
  };
  function submit(e: FormEvent) {
    e.preventDefault(); setTried(true); setError(null);
    if (Object.values(errs).some(Boolean)) return;
    m.mutate({ vendor_id: vendor, kind, project: project || null, description: description.trim(), reference: reference.trim(),
               taxable: taxable.replace(/,/g, ""), gst_rate: rate, tds: tdsN, date: on });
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
          <Field label="Bill date" required>
            <input type="date" value={on} max={todayIso()} onChange={(e) => setOn(e.target.value)} />
          </Field>
          <Field label="Description" required wide error={tried ? errs.description : undefined} k="bill-desc">
            <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Installation crew, weaving unit 1 roof" />
          </Field>
          <Field label="Amount before GST (₹)" required error={tried ? errs.taxable : undefined} k="bill-amt">
            <input inputMode="decimal" value={taxable} onChange={(e) => setTaxable(e.target.value)} />
          </Field>
          <Field label="GST rate">
            <select value={rate} onChange={(e) => setRate(e.target.value)}>{setup.data?.gst_rates.map((r) => <option key={r} value={r}>{Number(r)}%</option>)}</select>
          </Field>
          <Field label="TDS deducted (₹)" error={tried ? errs.tds : undefined} k="bill-tds" hint="Leave blank if none. Your CA confirms the section and rate.">
            <input inputMode="decimal" value={tds} onChange={(e) => setTds(e.target.value)} />
          </Field>
        </div>
        <dl className="totals">
          <div><dt>Bill total with GST</dt><dd>{amountOk(taxable) ? inr2(num(taxable) + gst) : "–"}</dd></div>
          <div><dt>Less TDS</dt><dd>{tdsN ? `− ${inr2(tdsN)}` : "–"}</dd></div>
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
  const d = q.data;
  const isInv = d?.type === "customer_invoice";
  const rows = useMemo(() => d ? [
    ["Amount before GST", inr2(d.taxable)], ["GST", inr2(d.gst)], ...(Number(d.tds) ? [["TDS deducted", `− ${inr2(d.tds)}`]] : []),
    [isInv ? "Invoice total" : "Amount payable", inr2(d.total)], [isInv ? "Received" : "Paid", inr2(d.settled)],
    ["Outstanding", inr2(d.outstanding)],
  ] : [], [d, isInv]);
  return (
    <Drawer title={d ? `${d.number} · ${d.counterparty}` : "Loading…"} onClose={onClose}>
      {d && (
        <div className="drawer-body">
          <p><span className={`pill ${statusPill[d.status]}`}>{d.status_label}</span></p>
          <p className="drawer-desc">{d.description}</p>
          <dl className="facts">
            <div><dt>{isInv ? "Invoice date" : "Bill date"}</dt><dd>{date(d.date)}</dd></div>
            {d.due_date && <div><dt>Due</dt><dd>{date(d.due_date)}</dd></div>}
            {d.project && <div><dt>Project</dt><dd>{d.project} · {d.project_name}</dd></div>}
            {d.reference && <div><dt>{isInv ? "Reference" : "Supplier invoice"}</dt><dd>{d.reference}</dd></div>}
            {d.bill_kind && <div><dt>Type</dt><dd>{d.bill_kind === "goods" ? "Goods received" : "Service or subcontract"}</dd></div>}
            <div><dt>Journal</dt><dd>{d.journal_id}</dd></div>
          </dl>
          <dl className="totals">{rows.map(([k, v], i) => <div key={k} className={i === rows.length - 1 ? "grand" : undefined}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
          <h3 className="drawer-h">{isInv ? "Payments received" : "Payments made"}</h3>
          {d.allocations && d.allocations.length ? (
            <ul className="alloc-list">
              {d.allocations.map((a) => (
                <li key={a.number + a.date}><span>{a.type === "customer_advance" ? `Advance ${a.number} applied` : a.number} · {date(a.date)}</span><strong>{inr2(a.amount)}</strong></li>
              ))}
            </ul>
          ) : <p className="muted">Nothing yet.</p>}
          {canEdit && Number(d.outstanding) > 0 && (
            <div className="form-actions"><button className="btn btn-primary" onClick={() => onPay(d)}>{isInv ? "Record payment" : "Pay supplier"}</button></div>
          )}
        </div>
      )}
    </Drawer>
  );
}
