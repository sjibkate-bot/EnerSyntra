// Light or dark. A person's choice is kept in this browser; until they choose, the device's setting decides.
import { useEffect, useState } from "react";

export type Theme = "light" | "dark";
const KEY = "enersynvra.theme";
const EVENT = "enersynvra-theme";

function currentThemeApplied(): Theme {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

function stored(): Theme | null {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : null;
  } catch { return null; }
}

function system(): Theme {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function currentTheme(): Theme { return stored() ?? system(); }

export function applyTheme(t: Theme) {
  document.documentElement.dataset.theme = t;
  document.documentElement.style.colorScheme = t;
}

export function useTheme(): [Theme, (t: Theme) => void] {
  const [theme, setThemeState] = useState<Theme>(currentTheme);
  useEffect(() => {
    // Follow the device until the person picks one; keep every open tab in step.
    const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
    const onSystem = () => { if (!stored()) { const t = system(); applyTheme(t); setThemeState(t); } };
    const onStorage = (e: StorageEvent) => { if (e.key === KEY) { const t = currentTheme(); applyTheme(t); setThemeState(t); } };
    const onLocal = () => setThemeState(currentThemeApplied());
    mq?.addEventListener?.("change", onSystem);
    window.addEventListener("storage", onStorage);
    window.addEventListener(EVENT, onLocal);
    return () => {
      mq?.removeEventListener?.("change", onSystem);
      window.removeEventListener("storage", onStorage);
      window.removeEventListener(EVENT, onLocal);
    };
  }, []);
  const setTheme = (t: Theme) => {
    try { localStorage.setItem(KEY, t); } catch { /* applies to this visit only */ }
    applyTheme(t);
    setThemeState(t);
    window.dispatchEvent(new Event(EVENT));
  };
  return [theme, setTheme];
}

/** Printing and PDFs always use the light colours, whatever the screen shows. */
let printing: Theme | null = null;
export function installPrintTheme() {
  window.addEventListener("beforeprint", () => {
    printing = currentThemeApplied();
    if (printing === "dark") applyTheme("light");
  });
  window.addEventListener("afterprint", () => {
    if (printing === "dark") applyTheme("dark");
    printing = null;
  });
}
export function printLight() { window.print(); }
