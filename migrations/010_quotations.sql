-- Commercial: quotations priced from an approved design, with a margin floor that needs a manager's approval to go under.

CREATE TABLE quotations (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id        uuid NOT NULL REFERENCES tenants(id),
    number           text NOT NULL,
    revision         integer NOT NULL CHECK (revision >= 1),
    opportunity_id   uuid NOT NULL REFERENCES opportunities(id),
    design_id        uuid NOT NULL REFERENCES designs(id),
    status           text NOT NULL DEFAULT 'draft'
                     CHECK (status IN ('draft', 'pending_approval', 'approved', 'superseded')),
    lines            jsonb NOT NULL,
    totals           jsonb NOT NULL,
    gst_rate         numeric(5, 2) NOT NULL,
    payment_terms    jsonb NOT NULL,
    tariff_per_kwh   numeric(8, 2) NOT NULL,
    valid_until      date NOT NULL,
    customer_note    text NOT NULL DEFAULT '',    -- printed on the proposal
    internal_note    text NOT NULL DEFAULT '',    -- reason for a discount, for the approver; never printed
    created_by       text NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    submitted_by     text,
    submitted_at     timestamptz,
    approved_by      text,
    approved_at      timestamptz,
    approval_note    text,
    UNIQUE (tenant_id, number, revision)
);
CREATE INDEX quotations_opp_idx ON quotations (tenant_id, opportunity_id);
CREATE UNIQUE INDEX quotations_one_approved ON quotations (tenant_id, opportunity_id) WHERE status = 'approved';
CREATE UNIQUE INDEX quotations_one_open ON quotations (tenant_id, number) WHERE status IN ('draft', 'pending_approval');

-- Approved quotations go to customers: they can only be marked superseded, and none is ever deleted.
CREATE FUNCTION quotation_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'quotations are kept for the record: create a new revision instead';
    END IF;
    IF OLD.status IN ('approved', 'superseded') THEN
        IF NOT (OLD.status = 'approved' AND NEW.status = 'superseded'
                AND NEW.lines = OLD.lines AND NEW.totals = OLD.totals AND NEW.gst_rate = OLD.gst_rate
                AND NEW.payment_terms = OLD.payment_terms AND NEW.revision = OLD.revision
                AND NEW.approved_by IS NOT DISTINCT FROM OLD.approved_by) THEN
            RAISE EXCEPTION 'approved quotations are locked: create a new revision instead';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER quotations_guard BEFORE UPDATE OR DELETE ON quotations FOR EACH ROW EXECUTE FUNCTION quotation_guard();

ALTER TABLE quotations ENABLE ROW LEVEL SECURITY;
ALTER TABLE quotations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON quotations USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
    WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
GRANT SELECT, INSERT, UPDATE ON quotations TO enersynvra_app;

ALTER TABLE settings_audit DROP CONSTRAINT IF EXISTS settings_audit_area_check;
ALTER TABLE settings_audit ADD CONSTRAINT settings_audit_area_check
    CHECK (area IN ('users', 'roles', 'company', 'sales', 'quotations'));
