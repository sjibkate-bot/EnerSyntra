-- Finance setup: account groups for the chart-of-accounts tree, project billing milestones,
-- the GST split (CGST, SGST, IGST) and tax lines on documents, TDS deducted by customers,
-- and the site state that decides the place of supply.

ALTER TABLE accounts ADD COLUMN account_group text NOT NULL DEFAULT '';

-- Where the plant is built. Place of supply for an EPC invoice is the site; older projects fall back to
-- the customer's state.
ALTER TABLE projects ADD COLUMN site_state text;

-- What a project is billed on: each milestone is invoiced once. Amounts are before GST and add up to the
-- contract value. A milestone that has been invoiced can no longer be changed or removed.
CREATE TABLE project_milestones (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    project_code  text NOT NULL,
    seq           integer NOT NULL CHECK (seq > 0),
    name          text NOT NULL CHECK (length(trim(name)) >= 3),
    percent       numeric(7, 3) NOT NULL CHECK (percent > 0 AND percent <= 100),
    amount        numeric(18, 2) NOT NULL CHECK (amount > 0),
    created_by    text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (tenant_id, project_code) REFERENCES projects (tenant_id, code)
);
CREATE INDEX project_milestones_project_idx ON project_milestones (tenant_id, project_code, seq);

ALTER TABLE finance_documents
    ADD COLUMN milestone_id    uuid REFERENCES project_milestones(id),
    ADD COLUMN cgst            numeric(18, 2) NOT NULL DEFAULT 0 CHECK (cgst >= 0),
    ADD COLUMN sgst            numeric(18, 2) NOT NULL DEFAULT 0 CHECK (sgst >= 0),
    ADD COLUMN igst            numeric(18, 2) NOT NULL DEFAULT 0 CHECK (igst >= 0),
    ADD COLUMN tax_lines       jsonb NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN place_of_supply text,
    ADD COLUMN bill_to         jsonb,
    ADD COLUMN ship_to         jsonb,
    ADD COLUMN tds_nature      text,
    ADD CONSTRAINT finance_documents_gst_split CHECK (cgst + sgst + igst = 0 OR cgst + sgst + igst = gst),
    ADD CONSTRAINT finance_documents_milestone_invoice CHECK (milestone_id IS NULL OR doc_type = 'customer_invoice');

-- No double billing: one invoice per milestone.
CREATE UNIQUE INDEX finance_documents_milestone_uq ON finance_documents (milestone_id) WHERE milestone_id IS NOT NULL;

-- A milestone that has been invoiced is part of the books.
CREATE FUNCTION milestone_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM finance_documents WHERE milestone_id = OLD.id) THEN
        RAISE EXCEPTION 'milestone % has been invoiced and cannot be changed', OLD.name;
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;
CREATE TRIGGER project_milestones_guard BEFORE UPDATE OR DELETE ON project_milestones
    FOR EACH ROW EXECUTE FUNCTION milestone_guard();

ALTER TABLE project_milestones ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_milestones FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON project_milestones
    USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
    WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
GRANT SELECT, INSERT, UPDATE, DELETE ON project_milestones TO enersynvra_app;

ALTER TABLE settings_audit DROP CONSTRAINT IF EXISTS settings_audit_area_check;
ALTER TABLE settings_audit ADD CONSTRAINT settings_audit_area_check
    CHECK (area IN ('users', 'roles', 'company', 'sales', 'quotations', 'approvers', 'engineering', 'finance'));
