import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { ApiError, api } from "../../lib/api";
import { useMeta } from "../../lib/crm";
import { WEEKDAYS, type WorkCalendar } from "../../lib/execution";
import { date } from "../../lib/format";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

export default function WorkingCalendar() {
  const qc = useQueryClient();
  const meta = useMeta();
  const q = useQuery({ queryKey: ["exec", "calendar"], queryFn: () => api<WorkCalendar>("/api/execution/calendar") });
  const [cal, setCal] = useState<WorkCalendar | null>(null);
  const [year, setYear] = useState(new Date().getFullYear());
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (q.data && !cal) setCal(structuredClone(q.data)); }, [q.data, cal]);

  const save = useMutation({
    mutationFn: () => api<WorkCalendar>("/api/execution/calendar", {
      method: "PUT", body: JSON.stringify({ ...cal, holidays: cal!.holidays.filter((h) => h.date || h.name) }),
    }),
    onSuccess: (d) => {
      qc.setQueryData(["exec", "calendar"], d);
      for (const k of [["exec", "plan"], ["settings", "audit"]]) qc.invalidateQueries({ queryKey: k });
      setCal(structuredClone(d)); setSaved(true); setError(null);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The calendar could not be saved. Try again."),
  });

  if (q.isLoading || !cal) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const edit = (fn: (c: WorkCalendar) => void) => { setSaved(false); setCal((x) => { const c = structuredClone(x!); fn(c); return c; }); };
  const dirty = JSON.stringify(cal) !== JSON.stringify(q.data);
  const years = [...new Set([new Date().getFullYear(), new Date().getFullYear() + 1, ...cal.holidays.map((h) => Number(h.date.slice(0, 4))).filter(Boolean)])].sort();
  const shown = cal.holidays.map((h, i) => ({ h, i })).filter(({ h }) => !h.date || h.date.startsWith(String(year)))
    .sort((a, b) => (a.h.date || "9999").localeCompare(b.h.date || "9999"));

  return (
    <div className="page">
      <SettingsHeader title="Settings" summary="Working days for project plans. Plans count durations in working days, so tasks skip weekly offs and holidays. Approved plans keep their dates; drafts move when you save." />
      {saved && <div className="notice" role="status"><CheckIcon />Working calendar saved. Draft plans now use it.</div>}

      <section className="panel" aria-labelledby="wc-week">
        <div className="panel-head"><h2 id="wc-week">Weekly offs</h2></div>
        <div className="panel-body">
          <div className="weekday-picks" role="group" aria-labelledby="wc-week">
            {WEEKDAYS.map((d, i) => {
              const on = cal.weekly_offs.includes(i);
              return (
                <label key={d} className={on ? "on" : ""}>
                  <input type="checkbox" checked={on} onChange={() => edit((c) => { c.weekly_offs = on ? c.weekly_offs.filter((x) => x !== i) : [...c.weekly_offs, i].sort(); })} />{d}
                </label>
              );
            })}
          </div>
          <label className="check" style={{ marginTop: 12, display: "flex", gap: 8, alignItems: "center" }}>
            <input type="checkbox" checked={cal.second_fourth_saturday} onChange={(e) => edit((c) => { c.second_fourth_saturday = e.target.checked; })} />
            Second and fourth Saturdays are off
          </label>
        </div>
      </section>

      <section className="panel" aria-labelledby="wc-hol">
        <div className="panel-head">
          <h2 id="wc-hol">Company holidays</h2>
          <div className="segmented" role="radiogroup" aria-label="Year" style={{ height: 32 }}>
            {years.map((y) => <label key={y} className={year === y ? "on" : ""} style={{ padding: "0 12px" }}><input type="radio" checked={year === y} onChange={() => setYear(y)} />{y}</label>)}
          </div>
        </div>
        <div className="panel-body" style={{ display: "grid", gap: 8 }}>
          <p className="muted" style={{ fontSize: "var(--t-s)" }}>A holiday for one state applies only to projects in that state. Festival dates change every year, so add them for each year.</p>
          {shown.length === 0 && <p className="empty">No holidays for {year} yet.</p>}
          {shown.map(({ h, i }) => (
            <div className="hol-row" key={i}>
              <input type="date" aria-label="Date" value={h.date} onChange={(e) => edit((c) => { c.holidays[i].date = e.target.value; })} />
              <input aria-label="Holiday" placeholder="For example: Diwali" value={h.name} onChange={(e) => edit((c) => { c.holidays[i].name = e.target.value; })} />
              <select aria-label="Applies to" value={h.state ?? ""} onChange={(e) => edit((c) => { c.holidays[i].state = e.target.value || null; })}>
                <option value="">All states</option>
                {meta.data?.states.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
              <button className="icon-btn" aria-label={`Remove ${h.name || "holiday"}${h.date ? ` on ${date(h.date)}` : ""}`}
                      onClick={() => edit((c) => { c.holidays.splice(i, 1); })}>×</button>
            </div>
          ))}
          <div><button className="btn btn-ghost btn-small" onClick={() => edit((c) => { c.holidays.push({ date: `${year}-01-01`, name: "", state: null }); })}>Add a holiday</button></div>
        </div>
      </section>

      {error && <div className="form-error" role="alert">{error}</div>}
      <div className="form-actions">
        <button className="btn btn-primary" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>{save.isPending ? "Saving…" : "Save working calendar"}</button>
        {dirty && <button className="btn btn-ghost" onClick={() => { setCal(structuredClone(q.data!)); setError(null); }}>Discard changes</button>}
      </div>
    </div>
  );
}
