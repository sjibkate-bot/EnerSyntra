import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckIcon } from "../../components/Brand";
import { ApiError, api } from "../../lib/api";
import { useCan } from "../../lib/access";
import { BomLine, CATEGORY_LABEL, Check, Design, DesignInputs, DesignResults, designPill, useEngMeta, useItems } from "../../lib/engineering";
import { date, inr, inrCompact, kwp } from "../../lib/format";
import { LoadError, Loading } from "../Dashboard";

type Draft = { inputs: DesignInputs; overrides: Record<string, string>; notes: string };

export default function DesignDetail() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const meta = useEngMeta();
  const items = useItems();
  const q = useQuery({ queryKey: ["eng", "design", id], queryFn: () => api<Design>(`/api/engineering/designs/${id}`) });
  const canEdit = useCan("engineering", "edit");
  const canSeeSales = useCan("acquisition", "view");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [dirty, setDirty] = useState(false);
  const [live, setLive] = useState<{ results: DesignResults; bom: BomLine[] } | null>(null);
  const [error, setError] = useState<{ message: string; missing: string[] } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    if (q.data && !dirty) {
      setDraft({ inputs: { ...q.data.inputs }, overrides: { ...(q.data.results.overrides ?? {}) }, notes: q.data.notes });
      setLive(null);
    }
  }, [q.data, dirty]);

  // Recalculate on the server shortly after each change, so the screen and the saved design always agree.
  useEffect(() => {
    if (!dirty || !draft) return;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      api<{ results: DesignResults; bom: BomLine[] }>("/api/engineering/designs/preview", {
        method: "POST", body: JSON.stringify({ inputs: draft.inputs, bom_overrides: draft.overrides }),
      }).then((r) => { setLive(r); setError(null); })
        .catch((e) => setError({ message: e instanceof ApiError ? e.message : "Could not recalculate.", missing: [] }));
    }, 300);
    return () => window.clearTimeout(timer.current);
  }, [draft, dirty]);

  const done = (d: Design, msg: string) => {
    qc.setQueryData(["eng", "design", d.id], d);
    qc.invalidateQueries({ queryKey: ["eng"] });
    qc.invalidateQueries({ queryKey: ["opp", d.opportunity_id] });
    qc.invalidateQueries({ queryKey: ["opps"] });
    setDirty(false); setLive(null); setError(null); setNotice(msg);
  };
  const fail = (e: unknown) => { setNotice(null); setError(e instanceof ApiError ? { message: e.message, missing: e.missing } : { message: "That did not work. Try again.", missing: [] }); };
  const putDraft = () => api<Design>(`/api/engineering/designs/${id}`, {
    method: "PUT", body: JSON.stringify({ inputs: draft!.inputs, bom_overrides: draft!.overrides, notes: draft!.notes }),
  });
  const save = useMutation({ mutationFn: putDraft, onSuccess: (d) => done(d, "Design saved."), onError: fail });
  const approve = useMutation({
    mutationFn: async () => {
      if (dirty) await putDraft();
      return api<Design>(`/api/engineering/designs/${id}/approve`, { method: "POST" });
    },
    onSuccess: (d) => done(d, `Revision ${d.revision} approved. The opportunity's capacity is now ${kwp(d.dc_kwp)}.`),
    onError: (e) => { q.refetch(); fail(e); },
  });
  const revise = useMutation({
    mutationFn: () => api<Design>(`/api/engineering/designs/${id}/revise`, { method: "POST" }),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ["eng"] }); navigate(`/app/engineering/designs/${d.id}`); },
    onError: fail,
  });

  const byCat = useMemo(() => {
    const m: Record<string, { code: string; name: string }[]> = {};
    items.data?.forEach((i) => { (m[i.category] ??= []).push({ code: i.code, name: i.name }); });
    return m;
  }, [items.data]);

  if (q.isLoading || meta.isLoading || items.isLoading || !draft) return q.error ? <LoadError message={(q.error as Error).message} /> : <Loading />;
  if (!q.data) return <LoadError message="Design not found." />;
  const d = q.data;
  const editable = canEdit && d.status === "draft";
  const results = live?.results ?? d.results;
  const bom = live?.bom ?? d.bom;
  const latest = d.revisions[0]?.id === d.id;
  const hasDraft = d.revisions.some((r) => r.status === "draft");
  const target = Number(d.target_kwp);
  const seesCost = results.bom_total != null;

  const setInput = <K extends keyof DesignInputs>(k: K, v: DesignInputs[K]) => {
    setDirty(true); setNotice(null);
    setDraft((x) => {
      if (!x) return x;
      const inputs = { ...x.inputs, [k]: v };
      if (k === "strings" || k === "modules_per_string") inputs.module_count = Number(inputs.strings) * Number(inputs.modules_per_string);
      return { ...x, inputs };
    });
  };
  const num = (k: keyof DesignInputs) => (e: { target: { value: string } }) => setInput(k, (e.target.value === "" ? 0 : Math.max(0, Math.round(Number(e.target.value)))) as never);
  const setQty = (code: string, v: string) => { setDirty(true); setNotice(null); setDraft((x) => x && { ...x, overrides: { ...x.overrides, [code]: v } }); };
  const resetQty = (code: string) => { setDirty(true); setDraft((x) => { if (!x) return x; const o = { ...x.overrides }; delete o[code]; return { ...x, overrides: o }; }); };

  return (
    <div className="page">
      <nav className="crumbs" aria-label="Breadcrumb"><Link to="/app/engineering/designs">Designs</Link> / {d.number}</nav>
      <div className="page-head">
        <div>
          <h1>{d.customer} <span className={`pill ${designPill(d.status)}`}>{d.status_label}</span></h1>
          <p>
            {d.number} revision {d.revision} · {d.opportunity}
            {d.survey_id && <> · based on survey <Link to={`/app/engineering/surveys/${d.survey_id}`}>{d.survey_number}</Link></>}
          </p>
        </div>
        {canEdit && (
          <div className="head-actions">
            {editable && <button className="btn btn-ghost" onClick={() => save.mutate()} disabled={!dirty || save.isPending}>{save.isPending ? "Saving…" : "Save draft"}</button>}
            {editable && (
              <button className="btn btn-primary" onClick={() => approve.mutate()} disabled={approve.isPending || !results.ok}
                      title={results.ok ? undefined : "Fix the failing checks first"}>
                {approve.isPending ? "Approving…" : "Approve design"}
              </button>
            )}
            {!editable && latest && !hasDraft && <button className="btn btn-primary" onClick={() => revise.mutate()} disabled={revise.isPending}>Start revision {d.revision + 1}</button>}
          </div>
        )}
      </div>

      {notice && <div className="notice" role="status"><CheckIcon />{notice}<button className="link-btn" onClick={() => setNotice(null)}>Dismiss</button></div>}
      {error && (
        <div className="form-error" role="alert" style={{ marginBottom: 16 }}>
          {error.message}
          {error.missing.length > 0 && <ul className="missing-list">{error.missing.map((x) => <li key={x}>{x}</li>)}</ul>}
        </div>
      )}
      {d.status === "approved" && <div className="callout" role="note">Approved by {d.approved_by}{d.approved_at && ` on ${date(d.approved_at)}`}. Approved revisions are locked; start a new revision to change anything.</div>}
      {d.status === "superseded" && <div className="callout" role="note">A newer revision has replaced this one. It is kept for the record.</div>}

      <section className="panel kpis" aria-label="Design results" aria-live="polite">
        <Kpi label="DC capacity" value={kwp(results.dc_kwp)} sub={target && Number(results.dc_kwp) !== target ? `Opportunity says ${kwp(target)}` : "Matches the opportunity"} />
        <Kpi label="Inverter capacity" value={`${Number(results.ac_kw).toLocaleString("en-IN")} kW`} sub={`DC/AC ratio ${results.dc_ac_ratio}`} />
        <Kpi label="Energy a year" value={`${(Number(results.annual_kwh) / 100000).toLocaleString("en-IN", { maximumFractionDigits: 2 })} lakh kWh`}
             sub={`${Number(results.yield_kwh_per_kwp).toLocaleString("en-IN")} kWh per kWp`} />
        {seesCost ? <Kpi label="Material and installation" value={inrCompact(results.bom_total!)} sub={`₹${results.cost_per_wp} per Wp, before GST and margin`} />
          : <Kpi label="Modules" value={d.inputs.module_count.toLocaleString("en-IN")} sub={`${d.inputs.strings} strings of ${d.inputs.modules_per_string}`} />}
      </section>

      <div className="record">
        <div className="record-main">
          <section className="panel" aria-labelledby="ds-inputs">
            <div className="panel-head"><h2 id="ds-inputs">System</h2>{dirty && <span className="aside">Recalculated as you type; save to keep it.</span>}</div>
            <div className="panel-body">
              <fieldset className="form-grid form-grid-3" disabled={!editable}>
                <label className="field field-wide"><span className="field-label">Module</span>
                  <select value={draft.inputs.module_code} onChange={(e) => setInput("module_code", e.target.value)}>
                    {byCat.module?.map((i) => <option key={i.code} value={i.code}>{i.name}</option>)}
                  </select>
                </label>
                <label className="field"><span className="field-label">Modules per string</span><input inputMode="numeric" value={draft.inputs.modules_per_string} onChange={num("modules_per_string")} /></label>
                <label className="field"><span className="field-label">Strings</span><input inputMode="numeric" value={draft.inputs.strings} onChange={num("strings")} /></label>
                <div className="field"><span className="field-label">Modules in total</span><output className="output">{draft.inputs.module_count.toLocaleString("en-IN")}</output></div>
                <label className="field field-wide"><span className="field-label">Inverter</span>
                  <select value={draft.inputs.inverter_code} onChange={(e) => setInput("inverter_code", e.target.value)}>
                    {byCat.inverter?.map((i) => <option key={i.code} value={i.code}>{i.name}</option>)}
                  </select>
                </label>
                <label className="field"><span className="field-label">Number of inverters</span><input inputMode="numeric" value={draft.inputs.inverter_count} onChange={num("inverter_count")} /></label>
                <label className="field"><span className="field-label">Roof type</span>
                  <select value={draft.inputs.roof_type} onChange={(e) => setInput("roof_type", e.target.value)}>
                    {meta.data!.roof_types.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}
                  </select>
                </label>
                <label className="field"><span className="field-label">Tilt (degrees)</span><input inputMode="numeric" value={draft.inputs.tilt} onChange={num("tilt")} /></label>
                <label className="field"><span className="field-label">Faces (degrees, 180 is south)</span><input inputMode="numeric" value={draft.inputs.azimuth} onChange={num("azimuth")} /></label>
                <label className="field"><span className="field-label">Shading</span>
                  <select value={draft.inputs.shading} onChange={(e) => setInput("shading", e.target.value)}>
                    {meta.data!.shading.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}
                  </select>
                </label>
                <label className="field"><span className="field-label">Usable roof area (m²)</span>
                  <input inputMode="decimal" value={draft.inputs.usable_area_m2 ?? ""} onChange={(e) => setInput("usable_area_m2", e.target.value || null)} />
                </label>
                <label className="field"><span className="field-label">AC cable to panel (m)</span><input inputMode="numeric" value={draft.inputs.ac_cable_m} onChange={num("ac_cable_m")} /></label>
              </fieldset>
            </div>
          </section>

          <section className="panel" aria-labelledby="ds-bom">
            <div className="panel-head"><h2 id="ds-bom">Bill of materials</h2><span className="aside">{seesCost ? "Standard costs from the item list" : "Costs are hidden for your role"}</span></div>
            <div className="panel-body table-wrap">
              <table className="data bom">
                <thead><tr><th>Item</th><th className="r">Quantity</th>{seesCost && <><th className="r">Rate</th><th className="r">Amount</th></>}</tr></thead>
                {groupBom(bom).map(([cat, lines]) => (
                  <tbody key={cat}>
                    <tr className="group-row"><td colSpan={seesCost ? 4 : 2}>{CATEGORY_LABEL[cat] ?? cat}</td></tr>
                    {lines.map((b) => {
                      const changed = b.code in draft.overrides;
                      return (
                        <tr key={b.code}>
                          <td>{b.name}<span className="sub">{b.basis}</span></td>
                          <td className="r nowrap">
                            {editable ? (
                              <span className="qty-edit">
                                <input aria-label={`Quantity of ${b.name}`} inputMode="decimal" value={draft.overrides[b.code] ?? Number(b.qty).toString()}
                                       onChange={(e) => setQty(b.code, e.target.value)} className={changed ? "changed" : ""} />
                                <span className="muted">{b.unit}</span>
                                {changed && <button type="button" className="link-btn" onClick={() => resetQty(b.code)}>Reset</button>}
                              </span>
                            ) : <>{Number(b.qty).toLocaleString("en-IN")} <span className="muted">{b.unit}</span></>}
                          </td>
                          {seesCost && <><td className="r nowrap">{inr(b.unit_cost!)}</td><td className="r nowrap">{inr(b.amount!)}</td></>}
                        </tr>
                      );
                    })}
                  </tbody>
                ))}
                {seesCost && <tfoot><tr><td colSpan={3}>Total, before GST and margin</td><td className="r nowrap">{inr(results.bom_total!)}</td></tr></tfoot>}
              </table>
            </div>
          </section>

          <section className="panel" aria-labelledby="ds-notes">
            <div className="panel-head"><h2 id="ds-notes">Engineer's notes</h2></div>
            <div className="panel-body">
              {editable ? (
                <textarea rows={3} className="full" aria-labelledby="ds-notes" value={draft.notes} placeholder="Assumptions, exclusions and anything the proposal should mention."
                          onChange={(e) => { setDirty(true); setDraft((x) => x && { ...x, notes: e.target.value }); }} />
              ) : d.notes ? <p className="record-notes">{d.notes}</p> : <p className="muted">No notes.</p>}
            </div>
          </section>
        </div>

        <aside className="record-side">
          <section className="panel" aria-labelledby="ds-checks">
            <div className="panel-head"><h2 id="ds-checks">Engineering checks</h2></div>
            <div className="panel-body">
              <ul className="checks">{results.checks.map((c) => <CheckRow key={c.key} c={c} />)}</ul>
              {!results.ok && <p className="fine" style={{ marginTop: 10 }}>A design with a failing check cannot be approved.</p>}
            </div>
          </section>
          <section className="panel" aria-labelledby="ds-yield">
            <div className="panel-head"><h2 id="ds-yield">How the energy figure is worked out</h2></div>
            <div className="panel-body">
              <dl className="statement">
                <div><dt>Base yield for the region</dt><dd>{Number(meta.data!.base_yield).toLocaleString("en-IN")} kWh per kWp</dd></div>
                {FACTOR_ORDER.filter((k) => k in results.factors).map((k) => [k, results.factors[k]] as const).map(([k, v]) => (
                  <div key={k}><dt>{FACTOR_LABEL[k] ?? k}</dt><dd>× {Number(v).toFixed(2)}</dd></div>
                ))}
                <div className="grand"><dt>Expected yield</dt><dd>{Number(results.yield_kwh_per_kwp).toLocaleString("en-IN")} kWh per kWp</dd></div>
              </dl>
              <p className="fine" style={{ marginTop: 10 }}>A sales-stage estimate. The detailed design uses a full simulation.</p>
            </div>
          </section>
          <section className="panel" aria-labelledby="ds-revs">
            <div className="panel-head"><h2 id="ds-revs">Revisions</h2></div>
            <div className="panel-body">
              <ul className="mini-list">
                {d.revisions.map((r) => (
                  <li key={r.id}>
                    {r.id === d.id ? <strong>Revision {r.revision}</strong> : <Link to={`/app/engineering/designs/${r.id}`}>Revision {r.revision}</Link>}
                    <span className="muted">{kwp(r.dc_kwp)}</span>
                    <span className={`pill ${designPill(r.status)}`}>{r.status_label}</span>
                  </li>
                ))}
              </ul>
              {canSeeSales && <Link className="aside" to={`/app/crm/opportunities/${d.opportunity_id}`}>Open the opportunity</Link>}
            </div>
          </section>
        </aside>
      </div>
    </div>
  );
}

const FACTOR_ORDER = ["orientation", "tilt", "shading"];
const FACTOR_LABEL: Record<string, string> = { orientation: "Direction the modules face", tilt: "Tilt", shading: "Shading" };

function groupBom(bom: BomLine[]): [string, BomLine[]][] {
  const out: [string, BomLine[]][] = [];
  bom.forEach((b) => {
    const last = out[out.length - 1];
    if (last && last[0] === b.category) last[1].push(b);
    else out.push([b.category, [b]]);
  });
  return out;
}

function CheckRow({ c }: { c: Check }) {
  const label = c.status === "pass" ? "Passes" : c.status === "warn" ? "Check" : "Fails";
  return (
    <li className={`check check-${c.status}`}>
      <span className="check-mark" aria-hidden="true">{c.status === "pass" ? "✓" : c.status === "warn" ? "!" : "×"}</span>
      <span><span className="sr-only">{label}: </span>{c.message}</span>
    </li>
  );
}

function Kpi({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="kpi">
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      {sub && <div className="kpi-sub">{sub}</div>}
    </div>
  );
}
