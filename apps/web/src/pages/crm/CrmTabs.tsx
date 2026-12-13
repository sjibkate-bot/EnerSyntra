import { Link, NavLink } from "react-router-dom";
import { useCan } from "../../lib/access";

/** Header shared by the customer acquisition screens. */
export function CrmHeader({ title, summary }: { title: string; summary?: string }) {
  const canEdit = useCan("acquisition", "edit");
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{title}</h1>
          {summary && <p>{summary}</p>}
        </div>
        {canEdit && <Link to="/app/crm/leads/new" className="btn btn-primary">Capture lead</Link>}
      </div>
      <nav className="tabs" aria-label="Customer acquisition">
        <NavLink to="/app/crm" end>Sales pipeline</NavLink>
        <NavLink to="/app/crm/leads">Leads</NavLink>
        <NavLink to="/app/crm/segments">Customer segments</NavLink>
      </nav>
    </>
  );
}
