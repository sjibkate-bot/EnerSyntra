// Finance API types and hooks.
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

export type DocType = "customer_invoice" | "customer_receipt" | "customer_advance" | "vendor_bill" | "supplier_payment";
export type DocStatus = "open" | "part_paid" | "overdue" | "paid" | "unapplied" | "done";

export type FinDoc = {
  id: string; type: DocType; number: string; date: string; due_date: string | null;
  project: string | null; project_name: string | null; bill_kind: "goods" | "service" | null;
  description: string; reference: string; taxable: string; gst: string; tds: string; total: string;
  settled: string; outstanding: string; days_late: number; status: DocStatus; status_label: string;
  journal_id: string; created_by: string; counterparty: string; counterparty_id: string;
  allocations?: { number: string; type: DocType; date: string; amount: string; journal_id: string }[];
};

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
  from: string; to: string; revenue: string; cost_of_sales: string; gross_profit: string; gross_margin_pct: string | null; wip: string;
  projects: { project: string | null; name: string; project_name: string; revenue: string; cost_of_sales: string; gross_profit: string; gross_margin_pct: string | null }[];
};

export type FinanceSetup = {
  projects: { code: string; name: string; customer: string; contract_value: string }[];
  vendors: { id: string; name: string; category: string; payment_days: number }[];
  gst_rates: string[];
  goods_not_billed: string;
};

export const useFinanceSetup = () =>
  useQuery({ queryKey: ["fin", "setup"], queryFn: () => api<FinanceSetup>("/api/finance/setup"), staleTime: 60_000 });

export const FIN_KEYS = [["fin"], ["dashboard"], ["projects"], ["tb"], ["journals"]];

export const statusPill: Record<DocStatus, string> = {
  open: "pill-info", part_paid: "pill-info", overdue: "pill-critical", paid: "pill-good", unapplied: "pill-warning", done: "",
};
