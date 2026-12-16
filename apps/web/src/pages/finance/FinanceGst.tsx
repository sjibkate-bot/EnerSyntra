import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { api } from "../../lib/api";
import { date, inr2, inrCompact } from "../../lib/format";
import { LoadError, Loading } from "../Dashboard";
import { FinanceShell } from "./FinancePages";

type Gst = {
  month: string; from: string; to: string; output_gst: string; input_gst: string; net_gst: string;
  heads: { head: string; output: string; input: string; net: string }[];
  invoices: { id: string; number: string; date: string; customer: string; gstin: string; place_of_supply: string; taxable: string;
              cgst: string; sgst: string; igst: string; gst: string; total: string }[];
  invoices_match_books: boolean; outward_taxable: string;
  inward: { key: string; label: string; count: number; taxable: string; gst: string }[];
  tds_to_deposit: string; tds_deducted_by_customers: string;
  credit_notes: { id: string; number: string; date: string; customer: string; against: string; taxable: string; cgst: string; sgst: string; igst: string; reason: string }[];
  debit_notes: { id: string; number: string; date: string; supplier: string; against: string; taxable: string; gst: string; reason: string }[];
};

const signed = (v: string) => (Number(v) < 0 ? `−${inr2(-Number(v))}` : inr2(v));
const signedCompact = (v: string) => (Number(v) < 0 ? `−${inrCompact(-Number(v))}` : inrCompact(v));

function lastMonths(n: number): { value: string; label: string }[] {
  const out = [];
  const d = new Date();
  d.setDate(1);
  for (let i = 0; i < n; i++) {
    out.push({ value: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`,
               label: d.toLocaleDateString("en-IN", { month: "long", year: "numeric" }) });
    d.setMonth(d.getMonth() - 1);
  }
  return out;
}

function downloadCsv(g: Gst) {
  const head = ["Invoice", "Date", "Customer", "GSTIN", "Place of supply", "Taxable value", "CGST", "SGST", "IGST", "Invoice total"];
  const rows = g.invoices.map((i) => [i.number, i.date, i.customer, i.gstin, i.place_of_supply, i.taxable, i.cgst, i.sgst, i.igst, i.total]);
  const csv = [head, ...rows].map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(",")).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = `sales-invoices-${g.month}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

/** GST and TDS for a month, from the books: what the accountant needs for GSTR-1, GSTR-3B and the TDS deposit. */
export function FinanceGst() {
  const months = lastMonths(12);
  const [month, setMonth] = useState(months[1].value);   // the last complete month, the one usually being filed
  const q = useQuery({ queryKey: ["fin", "gst", month], queryFn: () => api<Gst>(`/api/finance/gst?month=${month}`) });
  const g = q.data;
  return (
    <FinanceShell title="Finance" summary="GST and TDS for a month, straight from the books: the figures your accountant needs for the returns.">
      {(open) => (
        <>
          <div className="gst-bar">
            <label className="field gst-month"><span className="field-label">Month</span>
              <select value={month} onChange={(e) => setMonth(e.target.value)}>{months.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}</select>
            </label>
            {g && (g.invoices_match_books
              ? <span className="gst-ok"><CheckIcon />Invoices agree with the GST in the books</span>
              : <span className="form-error">The invoices listed do not add up to the GST in the books. Check the journals for this month.</span>)}
          </div>
          {q.isLoading && <Loading />}
          {q.error && <LoadError message={(q.error as Error).message} />}
          {g && (
            <>
              <section className="panel kpis" aria-label="GST for the month">
                <div className="kpi"><div className="kpi-label">GST charged on sales</div><div className="kpi-value">{inrCompact(g.output_gst)}</div>
                  <div className="kpi-sub">{g.invoices.length} {g.invoices.length === 1 ? "invoice" : "invoices"}, {inrCompact(g.outward_taxable)} before GST</div></div>
                <div className="kpi"><div className="kpi-label">Input credit on purchases</div><div className="kpi-value">{inrCompact(g.input_gst)}</div>
                  <div className="kpi-sub">Bills with input credit claimed</div></div>
                <div className="kpi"><div className="kpi-label">Net GST</div><div className={`kpi-value${Number(g.net_gst) > 0 ? " kpi-bad" : ""}`}>{signedCompact(g.net_gst)}</div>
                  <div className="kpi-sub">{Number(g.net_gst) < 0 ? "More credit than GST charged; the balance carries forward" : "Charged less credit, before set-off"}</div></div>
                <div className="kpi"><div className="kpi-label">TDS to deposit</div><div className="kpi-value">{inrCompact(g.tds_to_deposit)}</div>
                  <div className="kpi-sub">Deducted from suppliers; {inrCompact(g.tds_deducted_by_customers)} deducted by customers</div></div>
              </section>

              <div className="grid-2">
                <section className="panel" aria-labelledby="gst-heads">
                  <div className="panel-head"><h2 id="gst-heads">By tax head, {date(g.from)} to {date(g.to)}</h2></div>
                  <div className="panel-body">
                    <div className="table-wrap"><table className="data">
                      <thead><tr><th>Tax</th><th className="r">Charged on sales</th><th className="r">Credit on purchases</th><th className="r">Net</th></tr></thead>
                      <tbody>{g.heads.map((h) => (
                        <tr key={h.head}><td>{h.head}</td><td className="r">{inr2(h.output)}</td><td className="r">{inr2(h.input)}</td><td className="r"><strong>{signed(h.net)}</strong></td></tr>
                      ))}</tbody>
                    </table></div>
                    <p className="fine">Set-off of credit against each head, and filing the returns, stay with your CA.</p>
                  </div>
                </section>
                <section className="panel" aria-labelledby="gst-in">
                  <div className="panel-head"><h2 id="gst-in">Purchases by GST treatment</h2></div>
                  <div className="panel-body">
                    <div className="table-wrap"><table className="data">
                      <thead><tr><th>Treatment</th><th className="r">Bills</th><th className="r">Before GST</th><th className="r">GST</th></tr></thead>
                      <tbody>{g.inward.map((x) => (
                        <tr key={x.key}><td>{x.label}</td><td className="r">{x.count}</td><td className="r">{inr2(x.taxable)}</td><td className="r">{inr2(x.gst)}</td></tr>
                      ))}</tbody>
                    </table></div>
                    <p className="fine">GST on bills with no input credit is in the project cost, not in the credit above. Exempt, nil rated and non-GST purchases are reported separately in GSTR-3B.</p>
                  </div>
                </section>
              </div>

              <section className="panel" aria-labelledby="gst-out">
                <div className="panel-head"><h2 id="gst-out">Sales invoices</h2>
                  {g.invoices.length > 0 && <button className="btn btn-ghost btn-small" onClick={() => downloadCsv(g)}>Download for GSTR-1 (CSV)</button>}</div>
                <div className="panel-body">
                  {!g.invoices.length ? <p className="muted">No invoices this month.</p> : (
                    <div className="table-wrap">
                      <table className="data">
                        <thead><tr><th>Invoice</th><th>Customer</th><th>Place of supply</th><th className="r">Before GST</th><th className="r">CGST</th><th className="r">SGST</th><th className="r">IGST</th></tr></thead>
                        <tbody>{g.invoices.map((i) => (
                          <tr key={i.id}>
                            <td><button className="link-btn" onClick={() => open({ kind: "doc", id: i.id })}>{i.number}</button><span className="sub">{date(i.date)}</span></td>
                            <td>{i.customer}{i.gstin && <span className="sub">{i.gstin}</span>}</td>
                            <td>{i.place_of_supply}</td>
                            <td className="r">{inr2(i.taxable)}</td><td className="r">{inr2(i.cgst)}</td><td className="r">{inr2(i.sgst)}</td><td className="r">{inr2(i.igst)}</td>
                          </tr>
                        ))}</tbody>
                      </table>
                    </div>
                  )}
                  <p className="fine">Proforma invoices carry no GST and are not included.</p>
                </div>
              </section>
              {(g.credit_notes.length > 0 || g.debit_notes.length > 0) && (
                <section className="panel" aria-labelledby="gst-notes">
                  <div className="panel-head"><h2 id="gst-notes">Credit and debit notes</h2></div>
                  <div className="panel-body">
                    <div className="table-wrap">
                      <table className="data">
                        <thead><tr><th>Note</th><th>Party</th><th>Against</th><th className="r">Before GST</th><th className="r">GST reversed</th></tr></thead>
                        <tbody>
                          {g.credit_notes.map((c) => (
                            <tr key={c.id}><td><button className="link-btn" onClick={() => open({ kind: "doc", id: c.id })}>{c.number}</button><span className="sub">{date(c.date)} · to customer</span></td>
                              <td>{c.customer}<span className="sub">{c.reason}</span></td><td>{c.against}</td><td className="r">{inr2(c.taxable)}</td>
                              <td className="r">{inr2(Number(c.cgst) + Number(c.sgst) + Number(c.igst))}</td></tr>
                          ))}
                          {g.debit_notes.map((c) => (
                            <tr key={c.id}><td><button className="link-btn" onClick={() => open({ kind: "doc", id: c.id })}>{c.number}</button><span className="sub">{date(c.date)} · to supplier</span></td>
                              <td>{c.supplier}<span className="sub">{c.reason}</span></td><td>{c.against}</td><td className="r">{inr2(c.taxable)}</td><td className="r">{inr2(c.gst)}</td></tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <p className="fine">Credit notes reduce the GST charged above; debit notes reduce the credit claimed. Both are already in the totals.</p>
                  </div>
                </section>
              )}
            </>
          )}
        </>
      )}
    </FinanceShell>
  );
}
