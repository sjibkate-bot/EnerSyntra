import { useEffect } from "react";
import { Navigate, useParams } from "react-router-dom";
import { DocFooter, DocHeader, DocumentPage, useLetterhead } from "../../components/Letterhead";
import { useQuery } from "@tanstack/react-query";
import { api, session } from "../../lib/api";
import { Quote } from "../../lib/commercial";
import { date, inr, kwp } from "../../lib/format";

/** The customer's proposal: printed or saved as PDF from the browser. Shows prices only, never costs or margins. */
export default function Proposal() {
  const { id = "" } = useParams();
  const signedIn = !!session.user();
  const q = useQuery({ queryKey: ["com", "quote", id], queryFn: () => api<Quote>(`/api/commercial/quotes/${id}`), enabled: signedIn });
  const brand = useLetterhead();
  useEffect(() => {
    if (q.data) document.title = `${q.data.number}-R${q.data.revision} ${q.data.customer} proposal`;
  }, [q.data]);
  if (!signedIn) return <Navigate to="/login" replace />;
  if (q.isLoading || brand.isLoading) return <p className="proposal-loading">Preparing the proposal…</p>;
  if (!brand.data) return <p className="proposal-loading">The company letterhead could not be loaded. Reload the page.</p>;
  if (q.error || !q.data) return <p className="proposal-loading">{(q.error as Error)?.message ?? "Quotation not found."}</p>;
  const x = q.data;
  const t = x.totals;
  const draft = x.status !== "approved";
  const issued = x.approved_at ?? x.updated_at;
  // Place of supply from the first two digits of each GSTIN: same state = CGST + SGST, otherwise IGST.
  const ours = (brand.data.gstin || x.company.gstin)?.slice(0, 2), theirs = x.gstin?.slice(0, 2);
  const split = ours && theirs ? (ours === theirs ? "intra" : "inter") : null;
  const half = (Number(t.gst) / 2).toFixed(2), halfRate = Number(t.gst_rate) / 2;

  return (
    <DocumentPage brand={brand.data} back={`/app/commercial/quotes/${x.id}`} backLabel="Back to the quotation"
                  hint={draft ? "Preview only: this revision is not approved, so it must not be sent."
                    : "This is what the customer sees. To send it, choose Print, then Save as PDF as the printer."}
                  canPrint={!draft} printBlockedReason="Approve the quotation first">
        {draft && <div className="proposal-draft" aria-hidden="true">Draft</div>}
        <DocHeader brand={brand.data} refs={[["Quotation", `${x.number} rev. ${x.revision}`], ["Date", date(issued)], ["Valid until", date(x.valid_until)]]} />

        <section className="pp-title">
          <div className="pp-small">Prepared for</div>
          <div className="pp-customer">{x.customer}</div>
          <div className="pp-small">{x.city}{x.gstin && <> · GSTIN {x.gstin}</>}</div>
          <h1>Proposal for a {kwp(x.design.dc_kwp)} solar plant</h1>
          <div className="pp-sub">{x.opportunity}</div>
        </section>

        <section className="pp-figures" aria-label="The plant at a glance">
          <div><span>{kwp(x.design.dc_kwp)}</span>Solar capacity (DC)</div>
          <div><span>{Number(x.design.ac_kw).toLocaleString("en-IN")} kW</span>Inverter capacity (AC)</div>
          <div><span>{(Number(x.design.annual_kwh) / 100000).toLocaleString("en-IN", { maximumFractionDigits: 2 })} lakh kWh</span>Expected energy a year</div>
          <div><span>{inr(x.savings.first_year)}</span>Saving in the first year at ₹{x.tariff_per_kwh}/kWh</div>
          <div><span>{x.savings.payback_years} years</span>Simple payback</div>
        </section>

        <section>
          <h2>Price</h2>
          <table className="pp-table">
            <thead><tr><th>Scope</th><th className="r">Amount (₹)</th></tr></thead>
            <tbody>
              {x.proposal_groups.map((g) => <tr key={g.label}><td>{g.label}</td><td className="r">{inr(g.amount)}</td></tr>)}
            </tbody>
            <tfoot>
              <tr><td>Total before GST</td><td className="r">{inr(t.price)}</td></tr>
              {split === "intra" ? (
                <>
                  <tr><td>CGST at {halfRate}%</td><td className="r">{inr(half)}</td></tr>
                  <tr><td>SGST at {halfRate}%</td><td className="r">{inr((Number(t.gst) - Number(half)).toFixed(2))}</td></tr>
                </>
              ) : <tr><td>{split === "inter" ? "IGST" : "GST"} at {t.gst_rate}%</td><td className="r">{inr(t.gst)}</td></tr>}
              <tr className="pp-grand"><td>Total payable</td><td className="r">{inr(t.total)}</td></tr>
            </tfoot>
          </table>
        </section>

        <section>
          <h2>Payment schedule</h2>
          <table className="pp-table">
            <thead><tr><th>Milestone</th><th className="r">Share</th><th className="r">Amount with GST (₹)</th></tr></thead>
            <tbody>
              {x.payment_terms.map((m) => (
                <tr key={m.label}><td>{m.label}</td><td className="r">{m.percent}%</td><td className="r">{inr(String((Number(t.total) * Number(m.percent)) / 100))}</td></tr>
              ))}
            </tbody>
          </table>
        </section>

        {x.customer_note && <section><h2>Terms</h2><p className="pp-terms">{x.customer_note}</p></section>}
        <p className="pp-small">
          {split === "inter" && "Inter-state supply: IGST applies. "}
          {split === "intra" && "Supply within the state: CGST and SGST apply. "}
          Energy and savings are estimates for the site as surveyed, using an expected yield of {Number(x.design.yield_kwh_per_kwp).toLocaleString("en-IN")} kWh per kWp a year.
          Actual generation depends on weather and site conditions.
        </p>

        <DocFooter brand={brand.data} counterparty={x.customer} />
    </DocumentPage>
  );
}
