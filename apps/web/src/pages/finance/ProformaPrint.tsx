import { useEffect } from "react";
import { Navigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { BankDetails, DocFooter, DocHeader, DocumentPage, useLetterhead } from "../../components/Letterhead";
import { api, session } from "../../lib/api";
import { Proforma } from "../../lib/finance";
import { date, inr2 } from "../../lib/format";

/** A proforma invoice on the letterhead: a request for payment without GST. Not a tax invoice. */
export default function ProformaPrint() {
  const { id = "" } = useParams();
  const signedIn = !!session.user();
  const q = useQuery({ queryKey: ["fin", "proforma", id], queryFn: () => api<Proforma>(`/api/finance/proformas/${id}`), enabled: signedIn });
  const brand = useLetterhead();
  useEffect(() => {
    if (q.data) document.title = `${q.data.number} ${q.data.customer} proforma invoice`;
  }, [q.data]);
  if (!signedIn) return <Navigate to="/login" replace />;
  if (q.isLoading || brand.isLoading) return <p className="proposal-loading">Preparing the proforma…</p>;
  if (!brand.data) return <p className="proposal-loading">The company letterhead could not be loaded. Reload the page.</p>;
  if (q.error || !q.data) return <p className="proposal-loading">{(q.error as Error)?.message ?? "Proforma not found."}</p>;
  const x = q.data;
  const closed = x.status !== "issued";
  const masked = !!brand.data.bank_masked;
  const hint = masked ? "Bank details are masked for your role, so this copy cannot be printed. The finance team sends proformas."
    : closed ? `This proforma is ${x.status}${x.invoice_number ? ` (${x.invoice_number})` : ""}; it is shown for reference and cannot be printed.`
      : "The customer's copy. To send it, choose Print, then Save as PDF as the printer.";

  return (
    <DocumentPage brand={brand.data} back="/app/finance/billing" backLabel="Back to billing" hint={hint}
                  canPrint={!masked && !closed} printBlockedReason={masked ? "Only Finance and Purchase can print bank details" : "Only an open proforma can be sent"}>
      {(masked || closed) && <style>{"@media print { .proposal { display: none !important; } }"}</style>}
      {closed && <div className="proposal-draft" aria-hidden="true">{x.status === "converted" ? "Invoiced" : "Cancelled"}</div>}
      <DocHeader brand={brand.data} refs={[["Proforma", x.number], ["Date", date(x.date)], ["Valid until", date(x.valid_until)], ["Project", x.project]]} />

      <section className="pp-parties">
        <div>
          <div className="pp-small">Bill to</div>
          <div className="pp-customer">{x.bill_to.name}</div>
          <div className="pp-small">{x.bill_to.address.split("\n").join(", ")}
            {x.bill_to.gstin && <span className="pp-line-text">GSTIN {x.bill_to.gstin}</span>}</div>
        </div>
        <div>
          <div className="pp-small">Ship to (site)</div>
          <div className="pp-customer pp-customer-s">{x.ship_to.name}</div>
          <div className="pp-small">{x.ship_to.address}</div>
        </div>
      </section>

      <section className="pp-title">
        <h1>Proforma invoice</h1>
        <div className="pp-sub">{x.project_name}</div>
      </section>

      <section>
        <table className="pp-table">
          <thead><tr><th>Description</th><th className="r">Amount (₹)</th></tr></thead>
          <tbody><tr><td>{x.milestone_name ? `Milestone: ${x.milestone_name}` : x.description}</td><td className="r">{inr2(x.amount).replace("₹", "")}</td></tr></tbody>
          <tfoot><tr className="pp-grand"><td>Amount requested</td><td className="r">{inr2(x.amount)}</td></tr></tfoot>
        </table>
        <p className="pp-small ti-words">Amount in words: <strong>{x.amount_in_words}</strong></p>
        <p className="pp-small pf-not-tax">This is a proforma invoice, not a tax invoice. GST as applicable will be charged on the tax invoice.</p>
        {x.note && <p className="pp-terms">{x.note}</p>}
      </section>

      <BankDetails brand={brand.data} />
      <DocFooter brand={brand.data} />
    </DocumentPage>
  );
}
