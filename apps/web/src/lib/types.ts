export type Project = {
  code: string;
  name: string;
  customer: string;
  city: string;
  capacity_kwp: string;
  stage: string;
  contract_value: string;
  budget_cost: string;
  actual_cost: string;
  committed_cost: string;
  estimate_to_complete: string;
  eac: string;
  budget_margin_pct: string;
  forecast_margin_pct: string;
  forecast_margin: string;
  billed: string;
  collected: string;
  receivable: string;
  target_commissioning: string;
  at_risk: boolean;
};

export type Opportunity = {
  title: string;
  customer: string;
  city: string;
  segment: string;
  stage: string;
  capacity_kwp: string;
  value: string;
  probability: number;
  owner: string;
  expected_close: string | null;
};

export type Alert = {
  severity: "critical" | "warning" | "info";
  plant: string;
  device: string;
  message: string;
  lost_kwh: string;
  raised_at: string;
};

export type JournalLine = {
  line: number;
  account: string;
  account_name: string;
  side: "debit" | "credit";
  amount: string;
  dimensions: Record<string, string>;
  memo: string;
};

export type Journal = {
  journal_id: string;
  date: string;
  event_type: string;
  event_key: string;
  source_document: string;
  rule: string;
  posted_by: string;
  reverses: string | null;
  total: string;
  lines: JournalLine[];
};

/** Home page. A section and its figures are present only if the user may see that module. */
export type Dashboard = {
  user: { name: string };
  sections: { pipeline: boolean; projects: boolean; finance: boolean; energy: boolean };
  kpis: Partial<{
    pipeline_value: string;
    pipeline_weighted: string;
    pipeline_count: number;
    active_projects: number;
    active_capacity_kwp: string;
    forecast_margin_pct: string;
    budget_margin_pct: string;
    receivables: string;
    projects_at_risk: number;
    open_alerts: number;
    lost_kwh_today: string;
    bank_balance: string;
  }>;
  pipeline: { stage: string; count: number; value: string; capacity_kwp: string }[];
  projects: Project[];
  alerts: Alert[];
  recent_journals: Journal[];
  ledger_balanced: boolean | null;
};

export type TrialBalance = {
  company: string;
  total: string;
  rows: { account: string; name: string; type: string; balance: string }[];
};
