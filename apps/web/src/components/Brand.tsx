import { Link } from "react-router-dom";

/** The mark: a sun arc rising over the horizon line. */
export function Mark({ size = 28, onDark = false }: { size?: number; onDark?: boolean }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="7" fill={onDark ? "#ffffff" : "#0E5A3A"} />
      <path d="M7 21a9 9 0 0 1 18 0" fill="none" stroke="#E59A12" strokeWidth="3" strokeLinecap="round" />
      <path d="M5 24.5h22" stroke={onDark ? "#0E5A3A" : "#ffffff"} strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  );
}

export function Wordmark({ to = "/", onDark = false }: { to?: string; onDark?: boolean }) {
  return (
    <Link to={to} className="wordmark" aria-label="EnerSyntra home">
      <Mark onDark={onDark} />
      <span className="wordmark-text">EnerSyntra</span>
    </Link>
  );
}

export function SeverityIcon({ severity }: { severity: "critical" | "warning" | "info" }) {
  if (severity === "critical")
    return (
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
        <circle cx="6" cy="6" r="5.5" fill="currentColor" />
        <path d="M6 3v3.4M6 8.4v.1" stroke="#fff" strokeWidth="1.6" strokeLinecap="round" />
      </svg>
    );
  if (severity === "warning")
    return (
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
        <path d="M6 1 11.2 10.5H.8z" fill="currentColor" />
        <path d="M6 4.6v2.6M6 8.8v.1" stroke="#fff" strokeWidth="1.4" strokeLinecap="round" />
      </svg>
    );
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
      <circle cx="6" cy="6" r="5.5" fill="currentColor" />
      <path d="M6 5.4V9M6 3.2v.1" stroke="#fff" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}

export function CheckIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
      <circle cx="7" cy="7" r="6.5" fill="currentColor" />
      <path d="m4 7.2 2 2 4-4.2" fill="none" stroke="#fff" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
