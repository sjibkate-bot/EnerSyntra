import { useEffect } from "react";
import { Navigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { BankDetails, DocFooter, DocHeader, DocumentPage, useLetterhead } from "../../components/Letterhead";
import { api, session } from "../../lib/api";
import { FinDoc } from "../../lib/finance";
import { date, inr2 } from "../../lib/format";

type Printable = FinDoc & {
  supplier: { name: string; gstin: string; state: string; state_code: string };
  against_date?: string | null;
  place_code: string;
  amount_in_words: string;
  recipient?: { name: string; gstin: string; city: string };
  note_total?: string;
};

/** A GST tax invoice on the company letterhead: printed, or saved as PDF from the browser. */
export default function TaxInvoice() {
  const { id = "" } = useParams();
  const signedIn = !!session.user();
  const q = useQuery({ queryKey: ["fin", "print", id], queryFn: () => api<Printable>(`/api/finance/invoices/${id}/print`), enabled: signedIn });
  const brand = useLetterhead();
  useEffect(() => {
    if (q.data) document.title = `${q.data.number} ${q.data.counterparty} ${q.data.type === "customer_credit_note" ? "credit note" : q.data.type === "supplier_debit_note" ? "debit note" : "tax invoice"}`;
  }, [q.data]);
  if (!signedIn) return <Navigate to="/login" replace />;
  if (q.isLoading || brand.isLoading) return <p className="proposal-loading">Preparing the invoice…</p>;
  if (!brand.data) return <p className="proposal-loading">The company letterhead could not be loaded. Reload the page.</p>;
  if (q.error || !q.data) return <p className="proposal-loading">{(q.error as Error)?.message ?? "Invoice not found."}</p>;
  const x = q.data;
  const intra = Number(x.cgst) + Number(x.sgst) > 0;
  const cn = x.type === "customer_credit_note";
  const dn = x.type === "supplier_debit_note";
  const title = dn ? "Debit note" : cn ? "Credit note" : "Tax invoice";
  const bill = x.bill_to;
  const ship = x.ship_to;

  return (
    <DocumentPage brand={brand.data} back={dn ? "/app/finance/payables" : "/app/finance/receivables"} backLabel={dn ? "Back to payables" : "Back to receivables"}
                  hint={brand.data.bank_masked
                    ? "Bank details are masked for your role, so this copy cannot be printed. The finance team prints and sends invoices."
                    : dn ? "The supplier's copy. To send it, choose Print, then Save as PDF as the printer."
                    : "The customer's copy. To send it, choose Print, then Save as PDF as the printer."}
                  canPrint={!brand.data.bank_masked} printBlockedReason="Only Finance and Purchase can print bank details">
      {brand.data.bank_masked && <style>{"@media print { .proposal { display: none !important; } }"}</style>}
      <DocHeader brand={brand.data} refs={dn
        ? [["Debit note", x.number], ["Date", date(x.date)], ["Against bill", `${x.against_number}${x.against_date ? `, ${date(x.against_date)}` : ""}`], ...(x.project ? [["Project", x.project] as [string, string]] : [])]
        : cn
        ? [["Credit note", x.number], ["Date", date(x.date)], ["Against invoice", `${x.against_number}${x.against_date ? `, ${date(x.against_date)}` : ""}`], ["Project", x.project ?? ""]]
        : [["Tax invoice", x.number], ["Date", date(x.date)], ...(x.due_date ? [["Due", date(x.due_date)] as [string, string]] : []), ["Project", x.project ?? ""]]} />

      {dn ? (
        <section className="pp-parties">
          <div>
            <div className="pp-small">Issued to (supplier)</div>
            <div className="pp-customer">{x.recipient?.name ?? x.counterparty}</div>
            <div className="pp-small">{x.recipient?.city}{x.recipient?.gstin && <span className="pp-line-text">GSTIN {x.recipient.gstin}</span>}</div>
          </div>
          <div>
            <div className="pp-small">Issued by</div>
            <div className="pp-customer pp-customer-s">{x.supplier.name || brand.data.legal_name}</div>
            <div className="pp-small">{x.supplier.gstin && <span className="pp-line-text">GSTIN {x.supplier.gstin}</span>}
              <span className="pp-line-text">State: {x.supplier.state}{x.supplier.state_code && ` (${x.supplier.state_code})`}</span></div>
          </div>
        </section>
      ) : (
      <section className="pp-parties">
        <div>
          <div className="pp-small">Bill to</div>
          <div className="pp-customer">{bill?.name ?? x.counterparty}</div>
          {bill && <div className="pp-small">{bill.address.split("\n").join(", ")}
            {bill.gstin && <span className="pp-line-text">GSTIN {bill.gstin}</span>}
            <span className="pp-line-text">State: {bill.state}{bill.state_code && ` (${bill.state_code})`}</span></div>}
        </div>
        <div>
          <div className="pp-small">Ship to (site)</div>
          {ship && <><div className="pp-customer pp-customer-s">{ship.name}</div>
            <div className="pp-small">{ship.address}</div></>}
          <div className="pp-small pp-line-text">Place of supply: {x.place_of_supply}{x.place_code && ` (${x.place_code})`}</div>
        </div>
      </section>
      )}

      <section className="pp-title">
        <h1>{title}</h1>
        <div className="pp-sub">{cn || dn ? `Reason: ${x.reason}` : x.milestone_name ? `Milestone: ${x.milestone_name}` : x.description}{x.project_name && ` · ${x.project_name}`}</div>
      </section>

      <section>
        <table className="pp-table ti-table">
          <thead>
            <tr>
              <th>Description</th><th>HSN/SAC</th><th className="r">Taxable value (₹)</th><th className="r">Rate</th>
              {intra ? <><th className="r">CGST (₹)</th><th className="r">SGST (₹)</th></> : <th className="r">IGST (₹)</th>}
            </tr>
          </thead>
          <tbody>
            {x.tax_lines.map((l) => (
              <tr key={l.hsn_sac + l.rate + l.description}>
                <td>{l.description}</td><td>{l.hsn_sac}</td><td className="r">{inr2(l.taxable).replace("₹", "")}</td>
                <td className="r">{intra ? `${Number(l.rate) / 2}% + ${Number(l.rate) / 2}%` : `${Number(l.rate)}%`}</td>
                {intra ? <><td className="r">{inr2(l.cgst).replace("₹", "")}</td><td className="r">{inr2(l.sgst).replace("₹", "")}</td></>
                  : <td className="r">{inr2(l.igst).replace("₹", "")}</td>}
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr><td colSpan={intra ? 5 : 4}>Total taxable value</td><td className="r">{inr2(x.taxable)}</td></tr>
            {intra ? (
              <>
                <tr><td colSpan={5}>CGST</td><td className="r">{inr2(x.cgst)}</td></tr>
                <tr><td colSpan={5}>SGST</td><td className="r">{inr2(x.sgst)}</td></tr>
              </>
            ) : <tr><td colSpan={4}>IGST</td><td className="r">{inr2(x.igst)}</td></tr>}
            <tr className="pp-grand"><td colSpan={intra ? 5 : 4}>{dn ? "Total debited" : cn ? "Total credited" : "Invoice total"}</td><td className="r">{inr2(dn ? x.note_total ?? x.total : x.total)}</td></tr>
          </tfoot>
        </table>
        <p className="pp-small ti-words">Amount in words: <strong>{x.amount_in_words}</strong></p>
      </section>

      {!cn && !dn && <BankDetails brand={brand.data} />}
      {dn ? (
        <p className="pp-small" style={{ marginTop: 10 }}>
          This debit note reduces what we owe you on {x.against_number}. Please issue a matching GST credit note and reduce your output tax for it.
          {Number(x.tds) > 0 && ` TDS of ${inr2(x.tds)} deducted on this part is reversed in our books.`}
        </p>
      ) : (
      <p className="pp-small" style={{ marginTop: 10 }}>
        Supplier GSTIN {x.supplier.gstin || brand.data.gstin} · State {x.supplier.state}{x.supplier.state_code && ` (${x.supplier.state_code})`}.{" "}
        {intra ? "Supply within the state: CGST and SGST apply." : "Inter-state supply: IGST applies."}{" "}
        Tax is not payable on reverse charge. {cn ? `This credit note reduces the amount due on ${x.against_number}.` : `Please quote ${x.number} with your payment.`}
      </p>
      )}
      <DocFooter brand={brand.data} />
    </DocumentPage>
  );
}
