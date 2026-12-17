import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { exportDrill, fmt, type Drill } from "../lib/bi";

/** The records behind one bar, slice or point. Each row opens its record; Excel export if the role allows it. */
export function DrillDrawer({ drill, onClose, canExport, stamp }: { drill: Drill; onClose: () => void; canExport: boolean; stamp: string }) {
  const [rows, setRows] = useState<unknown[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let live = true;
    setRows(null); setError(null);
    Promise.resolve(drill.load()).then((r) => live && setRows(r)).catch(() => live && setError("The records could not be loaded. Close this and try again."));
    return () => { live = false; };
  }, [drill]);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    panel.current?.focus();
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", esc);
    return () => { window.removeEventListener("keydown", esc); prev?.focus?.(); };
  }, [onClose]);

  const totals = drill.columns.map((c) => (c.kind === "money" || c.kind === "kwp" || c.kind === "count") && rows
    ? rows.reduce<number>((a, r) => a + Number(c.value(r) ?? 0), 0) : null);

  async function excel() {
    if (!rows) return;
    setBusy(true);
    try { await exportDrill(drill, rows, stamp); } catch { setError("The Excel file could not be made. Try again."); } finally { setBusy(false); }
  }

  return (
    <div className="scrim scrim-light" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="drawer drill-drawer" role="dialog" aria-modal="true" aria-labelledby="drill-h" tabIndex={-1} ref={panel}>
        <div className="dialog-head">
          <h2 id="drill-h">{drill.title}</h2>
          <button className="icon-btn" aria-label="Close" onClick={onClose}>×</button>
        </div>
        <p className="drawer-sub">
          {drill.summary}{drill.summary && rows ? " · " : ""}{rows && `${rows.length} ${rows.length === 1 ? "record" : "records"}`}
        </p>
        {canExport && rows && rows.length > 0 && (
          <div className="drill-actions"><button className="btn btn-ghost btn-small" onClick={excel} disabled={busy}>{busy ? "Preparing…" : "Export to Excel"}</button></div>
        )}
        {error && <div className="form-error" role="alert">{error}</div>}
        {!rows && !error && <div className="skeleton" style={{ height: 120, marginTop: 16 }} aria-busy="true" />}
        {rows && rows.length === 0 && <p className="empty">{drill.empty ?? "No records."}</p>}
        {rows && rows.length > 0 && (
          <div className="table-wrap drill-table">
            <table className="data">
              <thead><tr>{drill.columns.map((c) => <th key={c.label} className={c.kind && c.kind !== "text" && c.kind !== "date" ? "r" : ""}>{c.label}</th>)}</tr></thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={i}>
                    {drill.columns.map((c) => {
                      const text = fmt(c.kind, c.value(r));
                      const to = c.link?.(r);
                      return <td key={c.label} className={c.kind === "date" ? "d" : c.kind && c.kind !== "text" ? "r" : "nowrap-soft"}>
                        {to ? <Link to={to} className="row-link">{text}</Link> : text}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
              {rows.length > 1 && totals.some((t) => t !== null) && (
                <tfoot><tr>{drill.columns.map((c, i) => <td key={c.label} className="r">{i === 0 ? <span style={{ float: "left" }}>Total</span> : totals[i] !== null ? fmt(c.kind, totals[i]) : ""}</td>)}</tr></tfoot>
              )}
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
