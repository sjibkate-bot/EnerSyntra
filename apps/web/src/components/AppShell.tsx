import { NavLink, Navigate, Outlet, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Wordmark } from "./Brand";
import { session } from "../lib/api";

type NavItem = { no?: string; label: string; to: string; tag?: string };

const MODULES: NavItem[] = [
  { no: "01", label: "Customer acquisition", to: "/app/crm" },
  { no: "02", label: "Survey & engineering", to: "/app/module/engineering", tag: "Planned" },
  { no: "03", label: "Commercial", to: "/app/module/commercial", tag: "Planned" },
  { no: "04", label: "Procurement & supply", to: "/app/module/supply", tag: "Planned" },
  { no: "05", label: "Project execution", to: "/app/projects" },
  { no: "06", label: "Energy intelligence", to: "/app/energy", tag: "Preview" },
  { no: "07", label: "Asset lifecycle", to: "/app/module/assets", tag: "R2" },
  { no: "08", label: "Business intelligence", to: "/app/finance" },
];

export default function AppShell() {
  const user = session.user();
  const navigate = useNavigate();
  const qc = useQueryClient();
  if (!session.token() || !user) return <Navigate to="/login" replace />;

  const initials = user.name.split(" ").map((p) => p[0]).slice(0, 2).join("");

  function signOut() {
    session.clear();
    qc.clear();
    navigate("/login", { replace: true });
  }

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="sidebar-head"><Wordmark to="/app" /></div>
        <div className="company">
          <strong>{user.tenant}</strong>
          <span>IN01 · Maharashtra</span>
        </div>
        <nav className="nav" aria-label="Modules">
          <NavLink to="/app" end><span className="no" aria-hidden="true">⌂</span><span>Home</span></NavLink>
          <div className="nav-group">Lifecycle</div>
          {MODULES.map((m) => (
            <NavLink key={m.to} to={m.to}>
              <span className="no">{m.no}</span>
              <span>{m.label}</span>
              {m.tag && <span className="tag">{m.tag}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">
          <span className="avatar" aria-hidden="true">{initials}</span>
          <div className="who">
            <strong>{user.name}</strong>
            <span>{user.role}</span>
          </div>
          <button className="link-btn" onClick={signOut}>Sign out</button>
        </div>
      </aside>
      <div className="main">
        <Outlet />
      </div>
    </div>
  );
}
