// One letterhead for every printed document: proposal today; purchase orders, invoices, delivery challans,
// GRNs and reports as they are built. Each document supplies its title, references and body; the company's
// branding (Settings, Branding) supplies the rest.
import { CSSProperties, ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";

export type Letterhead = {
  name: string; legal_name: string; gstin: string; state: string; logo: string | null; colour: string;
  address: string; phone: string; email: string; website: string; pan: string; cin: string;
  bank_account_name: string; bank_name: string; bank_account_number: string; bank_ifsc: string; bank_branch: string;
  signatory_name: string; signatory_title: string; footer: string;
  bank_masked?: boolean;   // true when this person may not see the account number and IFSC in full
};

export const useLetterhead = () =>
  useQuery({ queryKey: ["branding"], queryFn: () => api<Letterhead>("/api/branding"), staleTime: 5 * 60_000 });

/** The toolbar above a printable document (hidden when printing) and the A4 sheet. */
export function DocumentPage({ back, backLabel, hint, canPrint = true, printBlockedReason, brand, children }: {
  back: string; backLabel: string; hint: string; canPrint?: boolean; printBlockedReason?: string; brand: Letterhead; children: ReactNode;
}) {
  return (
    <div className="proposal-wrap">
      <div className="proposal-bar no-print">
        <Link className="btn btn-ghost" to={back}>{backLabel}</Link>
        <span className="proposal-hint">{hint}</span>
        <button className="btn btn-primary" onClick={() => window.print()} disabled={!canPrint} title={canPrint ? undefined : printBlockedReason}>Print or save as PDF</button>
      </div>
      <article className="proposal" style={{ "--doc-accent": brand.colour } as CSSProperties}>{children}</article>
    </div>
  );
}

/** Company block on the left, the document's references on the right. */
export function DocHeader({ brand, refs }: { brand: Letterhead; refs: [string, ReactNode][] }) {
  const ids = [brand.gstin && `GSTIN ${brand.gstin}`, brand.pan && `PAN ${brand.pan}`, brand.cin && `CIN ${brand.cin}`].filter(Boolean);
  const contact = [brand.phone, brand.email, brand.website].filter(Boolean);
  return (
    <header className="pp-head">
      <div className="pp-from">
        {brand.logo ? <img className="pp-logo" src={brand.logo} alt={brand.name} /> : <div className="pp-company">{brand.name}</div>}
        <div className="pp-small">
          {brand.legal_name || brand.name}
          {brand.address && <span className="pp-line-text">{brand.address.split("\n").join(", ")}</span>}
          {!brand.address && <span className="pp-line-text">{brand.state}</span>}
          {contact.length > 0 && <span className="pp-line-text">{contact.join(" · ")}</span>}
          {ids.length > 0 && <span className="pp-line-text">{ids.join(" · ")}</span>}
        </div>
      </div>
      <dl className="pp-ref">
        {refs.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
      </dl>
    </header>
  );
}

/** Bank details for documents the customer pays against (invoices). */
export function BankDetails({ brand }: { brand: Letterhead }) {
  if (!brand.bank_account_number) return null;
  return (
    <div className="pp-bank">
      <strong>Pay to</strong>
      <span>{brand.bank_account_name || brand.legal_name || brand.name}</span>
      <span>{brand.bank_name}{brand.bank_branch && `, ${brand.bank_branch}`}</span>
      <span>Account {brand.bank_account_number} · IFSC {brand.bank_ifsc}</span>
    </div>
  );
}

/** Signature lines and the company footer. `counterparty` adds an acceptance line for the customer or supplier. */
export function DocFooter({ brand, counterparty }: { brand: Letterhead; counterparty?: string }) {
  return (
    <>
      <section className="pp-sign">
        <div>
          <div className="pp-line" />
          For {brand.legal_name || brand.name}
          {brand.signatory_name && <span className="pp-line-text">{brand.signatory_name}{brand.signatory_title && `, ${brand.signatory_title}`}</span>}
          <span className="pp-line-text">Authorised signatory</span>
        </div>
        {counterparty && <div><div className="pp-line" />Accepted for {counterparty}: name, signature and date</div>}
      </section>
      {brand.footer && <footer className="pp-foot">{brand.footer}</footer>}
    </>
  );
}
