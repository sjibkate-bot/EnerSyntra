// Finance API types and hooks.
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

export type DocType = "customer_invoice" | "customer_receipt" | "customer_advance" | "vendor_bill" | "supplier_payment"
  | "customer_credit_note" | "supplier_debit_note";
export type DocStatus = "open" | "part_paid" | "overdue" | "paid" | "unapplied" | "done";

export type FinDoc = {
  id: string; type: DocType; number: string; date: string; due_date: string | null;
  project: string | null; project_name: string | null; bill_kind: "goods" | "service" | null;
  description: string; reference: string; taxable: string; gst: string; tds: string; total: string;
  settled: string; outstanding: string; days_late: number; status: DocStatus; status_label: string;
  journal_id: string; created_by: string; counterparty: string; counterparty_id: string;
  cgst: string; sgst: string; igst: string; tax_lines: TaxLine[]; place_of_supply: string | null;
  bill_to: Party | null; ship_to: Party | null; milestone_id: string | null; milestone_name: string | null; tds_nature: string | null;
  gst_treatment: GstTreatment | null;
  reason: string | null; against_id: string | null; against_number: string | null;
  allocations?: { number: string; type: DocType; date: string; amount: string; journal_id: string }[];
  credit_note_by?: string; credit_note_why?: string; gst_year?: string;
};

export type TaxLine = { description: string; hsn_sac: string; taxable: string; rate: string; gst: string; cgst: string; sgst: string; igst: string };
export type Party = { name: string; gstin?: string; address: string; state: string; state_code: string };

export type Bucket = { key: string; label: string; amount: string; count: number };
export type Ageing = { total: string; overdue: string; open_count: number; overdue_count: number; buckets: Bucket[] };
export type PartyRow = { name: string; outstanding: string; overdue: string; oldest_days_late: number; documents: number };

export type CashMonth = { month: string; in: string; out: string; net: string };
export type Cash = {
  bank_balance: string; months: CashMonth[]; this_month_in: string; this_month_out: string;
  recent: { date: string; what: string; document: string; counterparty: string | null; description: string | null; direction: "in" | "out"; amount: string }[];
};

export type Overview = {
  cash: Cash;
  receivables: Ageing & { advances_unapplied: string };
  payables: Ageing & { due_next_7_days: string; goods_not_billed: string };
  late_invoices: FinDoc[];
  bills_due: FinDoc[];
};

export type Receivables = {
  summary: Ageing & { by_customer: PartyRow[]; advances_unapplied: string; ledger_receivables: string };
  invoices: FinDoc[]; advances: FinDoc[]; receipts: FinDoc[];
};

export type Payables = {
  summary: Ageing & { by_vendor: PartyRow[]; due_next_7_days: string; goods_not_billed: string; tds_payable: string };
  bills: FinDoc[]; payments: FinDoc[];
};

export type ProfitLoss = {
  from: string; to: string; revenue: string; cost_of_sales: string | null; gross_profit: string | null; gross_margin_pct: string | null; wip: string | null;
  visibility: "full" | "margin" | "prices";
  projects: { project: string | null; name: string; project_name: string; revenue: string; cost_of_sales: string | null; gross_profit: string | null; gross_margin_pct: string | null }[];
};

export type GstTreatment = "itc" | "no_itc" | "exempt" | "nil" | "non_gst";
export type TdsNature = { key: string; label: string; section: string; rate: string };
export type TaxSetup = {
  gst_rates: string[];
  invoice_treatment: "split" | "single";
  split: { goods_pct: string; goods_rate: string; goods_code: string; goods_label: string; service_rate: string; service_code: string; service_label: string };
  single: { rate: string; code: string; label: string };
  tds: TdsNature[];
};

export type FinanceSetup = {
  projects: { code: string; name: string; customer: string; contract_value: string; supply_type: "intra" | "inter" }[];
  vendors: { id: string; name: string; category: string; payment_days: number }[];
  gst_rates: string[];
  tax: TaxSetup;
  gst_treatments: { key: GstTreatment; label: string }[];
  lock_date: string | null;
  goods_not_billed: string;
};

export type Milestone = {
  id: string; seq: number; name: string; percent: string; amount: string; status: "to_bill" | "invoiced" | "paid";
  status_label: string; invoice_id: string | null; invoice_number: string | null; invoice_date: string | null;
  proforma_id: string | null; proforma_number: string | null;
  ready?: boolean; done_task?: string | null;
};

export type Proforma = {
  id: string; number: string; project: string; project_name: string; customer: string; milestone_id: string | null;
  milestone_name: string | null; description: string; amount: string; date: string; valid_until: string; note: string;
  bill_to: Party; ship_to: Party; status: "issued" | "converted" | "cancelled"; status_label: string; expired: boolean;
  invoice_id: string | null; invoice_number: string | null; cancel_reason: string | null; amount_in_words: string;
};
export const useProformas = (project: string) =>
  useQuery({ queryKey: ["fin", "proformas", project], queryFn: () => api<Proforma[]>(`/api/finance/proformas?project=${project}`), enabled: !!project });
export type MilestonePlan = {
  project: string; contract_value: string; items: Milestone[]; planned: string; billed_on_milestones: string; left_to_bill: string;
  other_invoices: string; other_invoice_count: number; complete: boolean; template: { name: string; percent: string }[];
};
export const useMilestones = (project: string) =>
  useQuery({ queryKey: ["fin", "milestones", project], queryFn: () => api<MilestonePlan>(`/api/finance/projects/${project}/milestones`), enabled: !!project });

export type InvoicePreview = {
  bill_to: Party; ship_to: Party; place_of_supply: string; supply_type: "intra" | "inter";
  lines: TaxLine[]; taxable: string; gst: string; total: string;
};

export type ChartAccount = { code: string; name: string; type: string; group: string; active: boolean; balance: string; used_for: string[]; pending_use: boolean };
export type FinanceConfig = {
  chart: { tree: { type: string; label: string; groups: { name: string; accounts: ChartAccount[] }[] }[]; groups: string[] };
  accounts: { code: string; name: string; type: string; active: boolean }[];
  mapping: { version: number; accounts: Record<string, string>; approved_by: string; approved_at: string | null;
             purposes: { key: string; label: string; type: string }[] };
  pending: { accounts: Record<string, string>; changes: { purpose: string; label: string; from: string; to: string }[];
             proposed_by: string; proposed_name: string; proposed_at: string; note: string } | null;
  tax: TaxSetup;
  lock: { lock_date: string | null; by_name: string | null; at: string | null; reason: string | null };
  company_state: string;
  me: string;
};
export const useFinanceConfig = () => useQuery({ queryKey: ["fin", "config"], queryFn: () => api<FinanceConfig>("/api/finance/config") });

export const useFinanceSetup = () =>
  useQuery({ queryKey: ["fin", "setup"], queryFn: () => api<FinanceSetup>("/api/finance/setup"), staleTime: 60_000 });

export const FIN_KEYS = [["fin"], ["dashboard"], ["projects"], ["tb"], ["journals"]];

export const statusPill: Record<DocStatus, string> = {
  open: "pill-info", part_paid: "pill-info", overdue: "pill-critical", paid: "pill-good", unapplied: "pill-warning", done: "",
};
