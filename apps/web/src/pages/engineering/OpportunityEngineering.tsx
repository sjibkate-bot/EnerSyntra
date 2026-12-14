import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { DesignSummary, Survey, designPill, surveyPill } from "../../lib/engineering";
import { date, inrCompact, kwp } from "../../lib/format";
import { ScheduleDialog } from "./EngineeringPages";

/** Survey and design status on the opportunity page, with the next step. */
export function OpportunityEngineering({ opportunityId, open }: { opportunityId: string; open: boolean }) {
  const q = useQuery({
    queryKey: ["eng", "opp", opportunityId],
    queryFn: () => api<{ surveys: Survey[]; designs: DesignSummary[]; can_edit: boolean }>(`/api/engineering/opportunities/${opportunityId}`),
  });
  const [scheduling, setScheduling] = useState(false);
  const navigate = useNavigate();
  if (!q.data) return null;
  const { surveys, designs, can_edit } = q.data;
  const none = surveys.length === 0 && designs.length === 0;

  return (
    <section className="panel" aria-labelledby={`eng-${opportunityId}`}>
      <div className="panel-head">
        <h2 id={`eng-${opportunityId}`}>Survey and design</h2>
        {can_edit && open && surveys.length === 0 && <button className="btn btn-small btn-primary" onClick={() => setScheduling(true)}>Schedule survey</button>}
      </div>
      <div className="panel-body">
        {none ? (
          <p className="muted">No site survey yet. {can_edit && open ? "Schedule one to check the roof and electrical connection before designing." : ""}</p>
        ) : (
          <ul className="eng-panel-list">
            {surveys.map((s) => (
              <li key={s.id}>
                <Link to={`/app/engineering/surveys/${s.id}`}>Site survey {s.number}</Link>
                <span className={`pill ${surveyPill(s.status)}`}>{s.status_label}</span>
                <span className="meta">{s.surveyor}, {date(s.scheduled_on)}{s.photos ? ` · ${s.photos} photo${s.photos === 1 ? "" : "s"}` : ""}</span>
              </li>
            ))}
            {designs.map((d) => (
              <li key={d.id}>
                <Link to={`/app/engineering/designs/${d.id}`}>Design {d.number}, revision {d.revision}</Link>
                <span className={`pill ${designPill(d.status)}`}>{d.status_label}</span>
                <span className="meta">
                  {kwp(d.dc_kwp)} DC, {Number(d.ac_kw).toLocaleString("en-IN")} kW AC · {Number(d.annual_kwh).toLocaleString("en-IN")} kWh a year{d.bom_total != null && <> · materials and installation {inrCompact(d.bom_total)}</>}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      {scheduling && <ScheduleDialog opportunityId={opportunityId} onClose={() => setScheduling(false)} onDone={(s) => navigate(`/app/engineering/surveys/${s.id}`)} />}
    </section>
  );
}
