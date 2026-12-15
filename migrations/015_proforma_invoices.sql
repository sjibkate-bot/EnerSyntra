-- Proforma invoices: a request for payment sent before the tax invoice, without GST.
-- A proforma is not a tax invoice and does not touch the books. It is issued for a milestone or for other
-- work, and is later converted into the tax invoice (or cancelled). Once converted or cancelled it is final.

CREATE TABLE proforma_invoices (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    number        text NOT NULL,
    project_code  text NOT NULL,
    milestone_id  uuid REFERENCES project_milestones(id),
    description   text NOT NULL CHECK (length(trim(description)) >= 3),
    amount        numeric(18, 2) NOT NULL CHECK (amount > 0),
    doc_date      date NOT NULL,
    valid_until   date NOT NULL,
    note          text NOT NULL DEFAULT '',
    bill_to       jsonb NOT NULL,
    ship_to       jsonb NOT NULL,
    status        text NOT NULL DEFAULT 'issued' CHECK (status IN ('issued', 'converted', 'cancelled')),
    invoice_id    uuid REFERENCES finance_documents(id),
    cancel_reason text,
    created_by    text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    decided_by    text,
    decided_at    timestamptz,
    UNIQUE (tenant_id, number),
    CHECK (valid_until >= doc_date),
    CHECK ((status = 'converted') = (invoice_id IS NOT NULL)),
    CHECK ((status = 'cancelled') = (cancel_reason IS NOT NULL)),
    FOREIGN KEY (tenant_id, project_code) REFERENCES projects (tenant_id, code)
);
CREATE INDEX proforma_project_idx ON proforma_invoices (tenant_id, project_code, doc_date DESC);
-- At most one open proforma per milestone.
CREATE UNIQUE INDEX proforma_open_milestone_uq ON proforma_invoices (milestone_id) WHERE milestone_id IS NOT NULL AND status = 'issued';

-- Only an issued proforma can change, and only to converted or cancelled; nothing is ever deleted.
CREATE FUNCTION proforma_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'proforma invoices are never deleted; cancel it instead';
    END IF;
    IF OLD.status <> 'issued' THEN
        RAISE EXCEPTION 'proforma % is % and cannot change', OLD.number, OLD.status;
    END IF;
    IF NEW.status = 'issued' OR (NEW.number, NEW.project_code, NEW.milestone_id, NEW.description, NEW.amount, NEW.doc_date,
        NEW.valid_until, NEW.bill_to, NEW.ship_to, NEW.created_by)
        IS DISTINCT FROM (OLD.number, OLD.project_code, OLD.milestone_id, OLD.description, OLD.amount, OLD.doc_date,
        OLD.valid_until, OLD.bill_to, OLD.ship_to, OLD.created_by) THEN
        RAISE EXCEPTION 'a proforma can only be converted or cancelled';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER proforma_invoices_guard BEFORE UPDATE OR DELETE ON proforma_invoices
    FOR EACH ROW EXECUTE FUNCTION proforma_guard();

ALTER TABLE proforma_invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE proforma_invoices FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON proforma_invoices
    USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
    WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
GRANT SELECT, INSERT, UPDATE ON proforma_invoices TO enersynvra_app;
