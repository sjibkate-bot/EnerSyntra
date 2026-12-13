import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { ApiError, api } from "../../lib/api";
import { SalesSetup as Setup } from "../../lib/settings";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

export default function SalesSetup() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings", "sales"], queryFn: () => api<Setup>("/api/settings/sales") });
  const [f, setF] = useState<Setup | null>(null);
  const [newReason, setNewReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (q.data && !f) setF(structuredClone(q.data)); }, [q.data, f]);

  const save = useMutation({
    mutationFn: (body: Setup) => api<Setup>("/api/settings/sales", { method: "PUT", body: JSON.stringify(body) }),
    onSuccess: (s) => {
      qc.setQueryData(["settings", "sales"], s);
      for (const k of [["crm-meta"], ["opps"], ["dashboard"], ["settings", "audit"]]) qc.invalidateQueries({ queryKey: k });
      setF(structuredClone(s));
      setSaved(true);
      setError(null);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The sales setup could not be saved. Try again."),
  });

  if (q.isLoading || !f) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const dirty = JSON.stringify(f) !== JSON.stringify(q.data);
  const edit = (fn: (d: Setup) => void) => { setSaved(false); setF((d) => { const c = structuredClone(d!); fn(c); return c; }); };

  // Checked here so the message appears next to the problem; the server checks the same rules.
  const probs = f.stages.map((s) => s.probability);
  const stageError = probs.some((p) => !(p >= 1 && p <= 99)) ? "Use a whole number from 1 to 99 for each stage."
    : probs.some((p, i) => i > 0 && p <= probs[i - 1]) ? "Each stage should have a higher win chance than the stage before it." : undefined;
  const labels = f.sources.map((s) => s.label.trim().toLowerCase());
  const sourceError = labels.some((l) => l.length < 2) ? "Give every lead source a name."
    : new Set(labels).size !== labels.length ? "Two lead sources have the same name."
    : !f.sources.some((s) => s.active) ? "Keep at least one lead source switched on." : undefined;
  const reasonError = f.lost_reasons.length === 0 ? "Keep at least one lost reason." : undefined;
  const blocked = !!(stageError || sourceError || reasonError);

  function addReason() {
    const r = newReason.trim();
    if (!r || f!.lost_reasons.some((x) => x.toLowerCase() === r.toLowerCase())) return;
    edit((d) => d.lost_reasons.push(r));
    setNewReason("");
  }

  return (
    <div className="page">
      <SettingsHeader title="Settings" summary="How your sales team works: the chance of winning at each stage, where leads come from, and why deals are lost." />
      {saved && <div className="notice" role="status"><CheckIcon />Sales setup saved.</div>}

      <div className="setup-grid">
        <section className="panel" aria-labelledby="st-h">
          <div className="panel-head"><h2 id="st-h">Win chance by stage</h2></div>
          <div className="panel-body">
            <p className="muted">Used for the weighted pipeline value. A change applies to open deals in that stage straight away.</p>
            <ul className="stage-probs">
              {f.stages.map((s, i) => (
                <li key={s.key}>
                  <label htmlFor={`p-${s.key}`}>{s.label}</label>
                  <span className="pct-input"><input id={`p-${s.key}`} type="number" min={1} max={99} inputMode="numeric" value={Number.isNaN(s.probability) ? "" : s.probability}
                         onChange={(e) => edit((d) => { d.stages[i].probability = parseInt(e.target.value, 10); })} aria-invalid={!!stageError} />%</span>
                  <span className="prob-bar" aria-hidden="true"><span style={{ width: `${Math.max(0, Math.min(99, s.probability || 0))}%` }} /></span>
                </li>
              ))}
            </ul>
            <p className="fine">Won is always 100% and Lost 0%.</p>
            {stageError && <div className="field-error" role="alert">{stageError}</div>}
          </div>
        </section>

        <section className="panel" aria-labelledby="src-h">
          <div className="panel-head"><h2 id="src-h">Lead sources</h2></div>
          <div className="panel-body">
            <p className="muted">The list on the Capture lead form. Switch off a source you no longer use; leads that already have it keep it.</p>
            <ul className="edit-list">
              {f.sources.map((s, i) => (
                <li key={s.key ?? `new-${i}`} className={s.active ? undefined : "off"}>
                  <input aria-label="Source name" value={s.label} onChange={(e) => edit((d) => { d.sources[i].label = e.target.value; })} />
                  <label className="switch">
                    <input type="checkbox" checked={s.active} onChange={(e) => edit((d) => { d.sources[i].active = e.target.checked; })} />
                    <span>{s.active ? "On" : "Off"}</span>
                  </label>
                  {!s.key && <button type="button" className="link-btn" onClick={() => edit((d) => { d.sources.splice(i, 1); })}>Remove</button>}
                </li>
              ))}
            </ul>
            <button type="button" className="btn btn-small btn-ghost" onClick={() => edit((d) => { d.sources.push({ label: "", active: true }); })}>Add a source</button>
            {sourceError && <div className="field-error" role="alert">{sourceError}</div>}
          </div>
        </section>

        <section className="panel" aria-labelledby="lr-h">
          <div className="panel-head"><h2 id="lr-h">Reasons a deal is lost</h2></div>
          <div className="panel-body">
            <p className="muted">Offered when a deal is moved to Lost, so the reasons can be compared later.</p>
            <ul className="edit-list">
              {f.lost_reasons.map((r, i) => (
                <li key={r}>
                  <span>{r}</span>
                  <button type="button" className="link-btn" onClick={() => edit((d) => { d.lost_reasons.splice(i, 1); })}>Remove</button>
                </li>
              ))}
            </ul>
            <div className="add-row">
              <input aria-label="New lost reason" placeholder="For example: Subsidy delayed" value={newReason} onChange={(e) => setNewReason(e.target.value)}
                     onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addReason(); } }} maxLength={80} />
              <button type="button" className="btn btn-small btn-ghost" onClick={addReason} disabled={!newReason.trim()}>Add</button>
            </div>
            {reasonError && <div className="field-error" role="alert">{reasonError}</div>}
          </div>
        </section>
      </div>

      {error && <div className="form-error" role="alert">{error}</div>}
      <div className="sticky-actions">
        <button className="btn btn-primary" disabled={!dirty || blocked || save.isPending} onClick={() => save.mutate(f)}>{save.isPending ? "Saving…" : "Save sales setup"}</button>
        {dirty && <button className="btn btn-ghost" onClick={() => setF(structuredClone(q.data!))}>Discard</button>}
        <span className="fine">{blocked ? "Fix the highlighted item to save." : dirty ? "You have unsaved changes." : "No unsaved changes."}</span>
      </div>
    </div>
  );
}
