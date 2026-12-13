// Indian number formatting: lakh (1,00,000) and crore (1,00,00,000).

const grouped = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const grouped2 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function inr(value: string | number): string {
  return `₹${grouped.format(Number(value))}`;
}

export function inr2(value: string | number): string {
  return `₹${grouped2.format(Number(value))}`;
}

/** ₹22.70 Cr, ₹74.1 L, ₹48,500 */
export function inrCompact(value: string | number): string {
  const n = Number(value);
  const sign = n < 0 ? "−" : "";
  const a = Math.abs(n);
  if (a >= 1e7) return `${sign}₹${(a / 1e7).toFixed(a >= 1e9 ? 0 : 2)} Cr`;
  if (a >= 1e5) return `${sign}₹${(a / 1e5).toFixed(1)} L`;
  return `${sign}₹${grouped.format(a)}`;
}

export function pct(value: string | number, digits = 1): string {
  return `${Number(value).toFixed(digits)}%`;
}

const oneDecimal = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 });

/** 7.5 kWp for homes and small sites, 1,650 kWp for large ones. */
export function kwp(value: string | number): string {
  const n = Number(value);
  return `${n < 20 ? oneDecimal.format(n) : grouped.format(n)} kWp`;
}

const dateFmt = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" });
const shortDate = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" });

export function date(iso: string): string {
  return dateFmt.format(new Date(iso));
}

export function dayMonth(iso: string): string {
  return shortDate.format(new Date(iso));
}

/** A calendar date ("2026-12-16") as the user's local day, not midnight UTC. */
function localDay(isoDate: string): Date {
  const [y, m, d] = isoDate.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d);
}

/** Today's date as yyyy-mm-dd in the user's time zone, for date inputs. */
export function todayIso(): string {
  const n = new Date();
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, "0")}-${String(n.getDate()).padStart(2, "0")}`;
}

/** When a follow-up is due: "today", "tomorrow", "on 16 Dec", or overdue. */
export function followUp(isoDate: string): { text: string; overdue: boolean } {
  const day = localDay(isoDate);
  const t = new Date();
  const today = new Date(t.getFullYear(), t.getMonth(), t.getDate());
  const diff = Math.round((day.getTime() - today.getTime()) / 86_400_000);
  if (diff < 0) return { text: `Follow-up overdue since ${shortDate.format(day)}`, overdue: true };
  if (diff === 0) return { text: "Follow up today", overdue: false };
  if (diff === 1) return { text: "Follow up tomorrow", overdue: false };
  return { text: `Follow up on ${shortDate.format(day)}`, overdue: false };
}

export function calendarDate(isoDate: string): string {
  return dateFmt.format(localDay(isoDate));
}

export function ago(iso: string): string {
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const h = Math.floor(mins / 60);
  if (h < 24) return `${h} h ${mins % 60} min ago`;
  const d = Math.floor(h / 24);
  return d === 1 ? "yesterday" : `${d} days ago`;
}

export const stageLabel: Record<string, string> = {
  lead: "Qualified",
  survey: "Site survey",
  design: "Design",
  proposal: "Proposal sent",
  negotiation: "Negotiation",
  won: "Won",
  lost: "Lost",
  planning: "Planning",
  procurement: "Procurement",
  installation: "Installation",
  commissioning: "Commissioning",
  handed_over: "Handed over",
};

export function eventLabel(type: string): string {
  const map: Record<string, string> = {
    CUSTOMER_ADVANCE_RECEIVED: "Customer advance received",
    GRN_POSTED: "Goods received",
    VENDOR_BILL_POSTED: "Vendor bill",
    SUPPLIER_PAYMENT: "Supplier payment",
    MATERIAL_ISSUED: "Material issued to project",
    PROJECT_COST_ACCRUED: "Project cost accrued",
    PROJECT_COST_RECOGNISED: "Project cost recognised",
    CUSTOMER_INVOICE_POSTED: "Customer invoice",
    CUSTOMER_ADVANCE_APPLIED: "Advance applied to invoice",
    CUSTOMER_RECEIPT: "Customer receipt",
  };
  if (type.endsWith("_REVERSED")) return `Reversal: ${eventLabel(type.replace(/_REVERSED$/, ""))}`;
  return map[type] ?? type;
}
