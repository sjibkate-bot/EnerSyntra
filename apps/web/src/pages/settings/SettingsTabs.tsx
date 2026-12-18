import { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";

const TABS = [
  { to: "/app/settings", label: "Users and access" },
  { to: "/app/settings/roles", label: "Roles" },
  { to: "/app/settings/company", label: "Company" },
  { to: "/app/settings/branding", label: "Branding" },
  { to: "/app/settings/sales", label: "Sales setup" },
  { to: "/app/settings/checklist", label: "Survey checklist" },
  { to: "/app/settings/quotations", label: "Quotations" },
  { to: "/app/settings/approvers", label: "Approvers" },
  { to: "/app/settings/purchase-approvals", label: "Purchase approvals" },
  { to: "/app/settings/project-templates", label: "Project templates" },
  { to: "/app/settings/working-calendar", label: "Working calendar" },
  { to: "/app/settings/feedback", label: "Feedback" },
  { to: "/app/settings/history", label: "Change history" },
];

/** Header shared by the Settings screens. */
export function SettingsHeader({ title, summary, action }: { title: string; summary: string; action?: ReactNode }) {
  const path = useLocation().pathname;
  const current = TABS.slice(1).find((t) => path.startsWith(t.to))?.to ?? "/app/settings";
  return (
    <>
      <div className="page-head">
        <div><h1>{title}</h1><p>{summary}</p></div>
        {action && <div className="head-actions">{action}</div>}
      </div>
      <nav className="tabs" aria-label="Settings sections">
        {TABS.map((t) => (
          <Link key={t.to} to={t.to} className={t.to === current ? "active" : undefined} aria-current={t.to === current ? "page" : undefined}>
            {t.label}
          </Link>
        ))}
      </nav>
    </>
  );
}
