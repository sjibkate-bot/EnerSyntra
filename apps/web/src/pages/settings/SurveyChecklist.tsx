import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { ApiError, api } from "../../lib/api";
import { LoadError, Loading } from "../Dashboard";
import { SettingsHeader } from "./SettingsTabs";

type Point = { key?: string; label: string; required: boolean; allow_na: boolean; note_on_no: boolean; active: boolean };

export default function SurveyChecklist() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings", "checklist"], queryFn: () => api<{ points: Point[] }>("/api/settings/checklist") });
  const [pts, setPts] = useState<Point[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (q.data && !pts) setPts(structuredClone(q.data.points)); }, [q.data, pts]);

  const save = useMutation({
    mutationFn: () => api<{ points: Point[] }>("/api/settings/checklist", { method: "PUT", body: JSON.stringify({ points: pts }) }),
    onSuccess: (d) => {
      qc.setQueryData(["settings", "checklist"], d);
      for (const k of [["eng", "meta"], ["settings", "audit"]]) qc.invalidateQueries({ queryKey: k });
      setPts(structuredClone(d.points)); setSaved(true); setError(null);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The checklist could not be saved. Try again."),
  });

  if (q.isLoading || !pts) return <Loading />;
  if (q.error || !q.data) return <LoadError message={(q.error as Error)?.message ?? ""} />;
  const dirty = JSON.stringify(pts) !== JSON.stringify(q.data.points);
  const edit = (fn: (p: Point[]) => void) => { setSaved(false); setPts((x) => { const c = structuredClone(x!); fn(c); return c; }); };
  const move = (i: number, d: number) => edit((p) => { const [x] = p.splice(i, 1); p.splice(i + d, 0, x); });
  const labels = pts.map((p) => p.label.trim().toLowerCase());
  const problem = labels.some((l) => l.length < 3) ? "Write every point as a short sentence."
    : new Set(labels).size !== labels.length ? "Two points have the same wording."
    : !pts.some((p) => p.active) ? "Keep at least one point switched on." : undefined;

  return (
    <div className="page">
      <SettingsHeader title="Settings" summary="The yes/no points a surveyor answers on site. Changes apply to surveys scheduled from now on; earlier surveys keep the wording they were answered with." />
      {saved && <div className="notice" role="status"><CheckIcon />Checklist saved. New surveys will use it.</div>}
      <section className="panel" aria-labelledby="ck-h">
        <div className="panel-head"><h2 id="ck-h">Site survey checklist</h2><span className="aside">{pts.filter((p) => p.active).length} points in use</span></div>
        <div className="panel-body table-wrap">
          <table className="data checklist-edit">
            <thead><tr><th aria-label="Order" /><th>Point</th><th>Must be answered</th><th>Allow “Not applicable”</th><th>“No” needs a note</th><th>In use</th></tr></thead>
            <tbody>
              {pts.map((p, i) => (
                <tr key={p.key ?? `new-${i}`} className={p.active ? undefined : "row-off"}>
                  <td className="nowrap">
                    <button className="icon-btn" aria-label={`Move "${p.label}" up`} disabled={i === 0} onClick={() => move(i, -1)}>↑</button>
                    <button className="icon-btn" aria-label={`Move "${p.label}" down`} disabled={i === pts.length - 1} onClick={() => move(i, 1)}>↓</button>
                  </td>
                  <td><input aria-label="Checklist point" value={p.label} placeholder="For example: Safe access to the roof for the crew"
                             onChange={(e) => edit((x) => { x[i].label = e.target.value; })} /></td>
                  <td><input type="checkbox" aria-label={`${p.label}: must be answered`} checked={p.required} onChange={(e) => edit((x) => { x[i].required = e.target.checked; })} /></td>
                  <td><input type="checkbox" aria-label={`${p.label}: allow not applicable`} checked={p.allow_na} onChange={(e) => edit((x) => { x[i].allow_na = e.target.checked; })} /></td>
                  <td><input type="checkbox" aria-label={`${p.label}: No needs a note`} checked={p.note_on_no} onChange={(e) => edit((x) => { x[i].note_on_no = e.target.checked; })} /></td>
                  <td>
                    {p.key ? <input type="checkbox" aria-label={`${p.label}: in use`} checked={p.active} onChange={(e) => edit((x) => { x[i].active = e.target.checked; })} />
                      : <button className="link-btn" onClick={() => edit((x) => { x.splice(i, 1); })}>Remove</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div style={{ padding: "10px 16px 14px" }}>
            <button className="btn btn-small btn-ghost" onClick={() => edit((x) => x.push({ label: "", required: true, allow_na: false, note_on_no: false, active: true }))}>Add a point</button>
            {problem && <p className="field-error">{problem}</p>}
            <p className="fine">Points already used cannot be deleted, because old surveys answered them; switch them off instead. Every change is recorded in the change history.</p>
          </div>
        </div>
      </section>
      {error && <div className="form-error" role="alert">{error}</div>}
      <div className="save-bar">
        <span className="muted">{dirty ? "You have unsaved changes." : "Saved."}</span>
        <button className="btn btn-ghost" disabled={!dirty} onClick={() => { setPts(structuredClone(q.data!.points)); setSaved(false); }}>Discard</button>
        <button className="btn btn-primary" disabled={!dirty || !!problem || save.isPending} onClick={() => save.mutate()}>{save.isPending ? "Saving…" : "Save checklist"}</button>
      </div>
    </div>
  );
}
