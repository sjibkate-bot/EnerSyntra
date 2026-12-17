import { useTheme } from "../lib/theme";

/** A switch for dark mode. On means dark. */
export function ThemeToggle({ compact = false }: { compact?: boolean }) {
  const [theme, setTheme] = useTheme();
  const dark = theme === "dark";
  return (
    <button type="button" role="switch" aria-checked={dark} className={`theme-switch${compact ? " compact" : ""}`}
            onClick={() => setTheme(dark ? "light" : "dark")} title={dark ? "Switch to light mode" : "Switch to dark mode"}>
      <span className="theme-track" aria-hidden="true">
        <span className="theme-thumb">
          {dark ? (
            <svg viewBox="0 0 16 16" width="12" height="12"><path d="M13.5 10.2A5.8 5.8 0 0 1 5.8 2.5a5.8 5.8 0 1 0 7.7 7.7z" fill="currentColor" /></svg>
          ) : (
            <svg viewBox="0 0 16 16" width="12" height="12"><circle cx="8" cy="8" r="3" fill="currentColor" />
              <path d="M8 1v2M8 13v2M1 8h2M13 8h2M3 3l1.4 1.4M11.6 11.6 13 13M3 13l1.4-1.4M11.6 4.4 13 3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /></svg>
          )}
        </span>
      </span>
      <span className={compact ? "sr-only" : "theme-label"}>Dark mode</span>
    </button>
  );
}
