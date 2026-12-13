// Settings API types (Admin only).
import { useQuery } from "@tanstack/react-query";
import { Level, ModuleKey, api } from "./api";

export type Role = "admin" | "sales" | "projects" | "service" | "finance" | "viewer";

export type RolesInfo = {
  roles: { key: Role; label: string; description: string; defaults: Record<ModuleKey, Level> }[];
  modules: { key: ModuleKey; label: string }[];
  levels: { key: Level; label: string; help: string }[];
};

export type AdminUser = {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  role_label: string;
  active: boolean;
  must_change_password: boolean;
  last_sign_in_at: string | null;
  created_at: string;
  access: Record<ModuleKey, Level>;
  overrides: Partial<Record<ModuleKey, Level>>;
};

export type Company = {
  name: string; legal_name: string; gstin: string; state: string; financial_year_start: string;
  states: string[]; months: string[];
};

export type SalesSetup = {
  stages: { key: string; label: string; probability: number }[];
  sources: { key?: string; label: string; active: boolean }[];
  lost_reasons: string[];
};

export type AuditEntry = { id: string; at: string; actor: string; actor_name: string; area: "users" | "company" | "sales"; subject: string; detail: string };

export function useRoles() {
  return useQuery({ queryKey: ["settings", "roles"], queryFn: () => api<RolesInfo>("/api/settings/roles"), staleTime: Infinity });
}

export function userStatus(u: AdminUser): { label: string; pill: string } {
  if (!u.active) return { label: "Deactivated", pill: "pill-muted" };
  if (u.must_change_password) return { label: u.last_sign_in_at ? "Password reset" : "Invited", pill: "pill-info" };
  return { label: "Active", pill: "pill-good" };
}
