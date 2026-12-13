import { useState } from "react";

export type View = "board" | "list";

/** Board or list, remembered per screen in this browser. */
export function useView(key: string, fallback: View): [View, (v: View) => void] {
  const storageKey = `enersynvra.view.${key}`;
  const [view, setView] = useState<View>(() => {
    try {
      const v = localStorage.getItem(storageKey);
      return v === "board" || v === "list" ? v : fallback;
    } catch {
      return fallback;
    }
  });
  return [view, (v: View) => {
    setView(v);
    try { localStorage.setItem(storageKey, v); } catch { /* storage unavailable: remembered for this visit only */ }
  }];
}

export function ViewSwitch({ view, onChange }: { view: View; onChange: (v: View) => void }) {
  return (
    <div className="segmented view-switch" role="radiogroup" aria-label="View">
      {(["board", "list"] as const).map((v) => (
        <label key={v} className={view === v ? "on" : ""}>
          <input type="radio" name="view" value={v} checked={view === v} onChange={() => onChange(v)} />
          <svg aria-hidden="true" width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="1.5">
            {v === "board"
              ? <><rect x="1" y="1.5" width="3.2" height="11" rx="1" /><rect x="5.4" y="1.5" width="3.2" height="7" rx="1" /><rect x="9.8" y="1.5" width="3.2" height="9" rx="1" /></>
              : <><path d="M1.5 3h11M1.5 7h11M1.5 11h11" strokeLinecap="round" /></>}
          </svg>
          {v === "board" ? "Board" : "List"}
        </label>
      ))}
    </div>
  );
}
