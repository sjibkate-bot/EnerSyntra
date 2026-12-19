import { useEffect } from "react";
import { Navigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { DocFooter, DocHeader, DocumentPage, useLetterhead } from "../../components/Letterhead";
import { api, session } from "../../lib/api";
import { date, inr2 } from "../../lib/format";
import { Order } from "../../lib/supply";

/** An approved purchase order on the company letterhead, for the vendor. */
export default function PurchaseOrderPrint() {
  const { id = "" } = useParams();
  const signedIn = !!session.user();
  const q = useQuery({ queryKey: ["supply", "print", id], queryFn: () => api<Order>(`/api/supply/orders/${id}/print`), enabled: signedIn });
  const brand = useLetterhead();
  useEffect(() => {
    if (q.data) document.title = `${q.data.number} ${q.data.vendor.name} purchase order`;
  }, [q.data]);
  if (!signedIn) return <Navigate to="/login" replace />;
  if (q.isLoading || brand.isLoading) return <p className="proposal-loading">Preparing the purchase order…</p>;
  if (!brand.data) return <p className="proposal-loading">The company letterhead could not be loaded. Reload the page.</p>;
  if (q.error || !q.data) return <p className="proposal-loading">{(q.error as Error)?.message ?? "Purchase order not found."}</p>;
  const o = q.data;
  const v = o.vendor;
  const approvedBy = o.approval.steps.filter((s) => s.status === "approved").map((s) => `${s.label} ${s.acted_by ?? ""}`.trim());
  return (
    <DocumentPage brand={brand.data} back={`/app/procurement/orders/${o.id}`} backLabel="Back to the order"
                  hint="The vendor's copy. To send it, choose Print, then Save as PDF as the printer.">
      <DocHeader brand={brand.data} refs={[["Purchase order", o.number], ["Date", date(o.approved_at ?? o.created_at)],
        ...(o.delivery_date ? [["Deliver by", date(o.delivery_date)] as [string, string]] : []), ...(o.project ? [["Project", o.project] as [string, string]] : [])]} />
      <section className="pp-parties">
        <div>
          <div className="pp-small">To (vendor)</div>
          <div className="pp-customer">{v.name}</div>
          <div className="pp-small">{v.address || v.city}
            {v.gstin && <span className="pp-line-text">GSTIN {v.gstin}</span>}
            {(v.contact_name || v.phone) && <span className="pp-line-text">{[v.contact_name, v.phone, v.email].filter(Boolean).join(" · ")}</span>}</div>
        </div>
        <div>
          <div className="pp-small">Deliver to</div>
          {o.deliver_to === "office"
            ? <><div className="pp-customer pp-customer-s">Our office</div><div className="pp-small">{brand.data.address.split("\n").join(", ") || brand.data.state}</div></>
            : o.deliver_to === "site"
            ? <><div className="pp-customer pp-customer-s">{o.project_name}, {o.customer}</div><div className="pp-small">{o.city}{o.site_state ? `, ${o.site_state}` : ""}</div></>
            : <><div className="pp-customer pp-customer-s">Our store</div><div className="pp-small">{brand.data.address.split("\n").join(", ") || brand.data.state}</div></>}
          <div className="pp-small pp-line-text">Quote {o.number} on the invoice, delivery challan and every package.</div>
        </div>
      </section>
      <section className="pp-title">
        <h1>Purchase order</h1>
        <div className="pp-sub">{o.project ? `For project ${o.project}, ${o.project_name}` : o.charge_to === "asset" ? "Company asset" : "Office and overheads"}</div>
      </section>
      <section>
        <table className="pp-table">
          <thead><tr><th>#</th><th>Description</th><th>HSN</th><th>Make</th><th className="r">Quantity</th><th className="r">Rate (₹)</th><th className="r">GST</th><th className="r">Amount (₹)</th></tr></thead>
          <tbody>
            {o.lines.map((l, i) => (
              <tr key={l.material_id}>
                <td>{i + 1}</td><td>{l.name}{l.item_code && <span className="pp-line-text pp-small">{l.item_code}{l.promised_on ? ` · deliver by ${date(l.promised_on)}` : ""}</span>}</td>
                <td>{l.hsn}</td><td>{l.make || "As agreed"}</td><td className="r">{l.qty} {l.unit}</td>
                <td className="r">{inr2(l.rate).replace("₹", "")}</td><td className="r">{l.gst_rate}%</td><td className="r">{inr2(l.amount).replace("₹", "")}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            {o.charges.length > 0 && <tr><td colSpan={7}>Goods</td><td className="r">{inr2(o.goods_value)}</td></tr>}
            {o.charges.map((c) => <tr key={c.label}><td colSpan={7}>{c.label}{c.basis === "percent" ? ` at ${c.value}% of goods` : ""}</td>
              <td className="r">{c.basis === "amount" || c.basis === "percent" ? inr2(c.amount ?? "0") : (c.basis === "included" ? "Included in rates" : "Paid by us")}</td></tr>)}
            <tr><td colSpan={7}>Total before GST</td><td className="r">{inr2(o.taxable)}</td></tr>
            {o.gst_summary.map((g) => <tr key={g.rate}><td colSpan={7}>GST at {g.rate}% on {inr2(g.taxable)}</td><td className="r">{inr2(g.gst)}</td></tr>)}
            <tr className="pp-grand"><td colSpan={7}>Order total</td><td className="r">{inr2(o.total)}</td></tr>
          </tfoot>
        </table>
      </section>
      <section>
        <p className="pp-small" style={{ marginTop: 10 }}><strong>Payment.</strong> {o.payment_terms}</p>
        {o.terms && <p className="pp-small"><strong>Terms.</strong> {o.terms}</p>}
        {v.msme_protected && <p className="pp-small">Supplier registered as a {v.msme_label?.toLowerCase()} enterprise ({v.udyam_number}).</p>}
      </section>
      {approvedBy.length > 0 && <p className="pp-small">Approved by {approvedBy.join(", ")}.</p>}
      <DocFooter brand={brand.data} counterparty={v.name} />
    </DocumentPage>
  );
}
