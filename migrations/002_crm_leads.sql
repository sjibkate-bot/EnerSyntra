-- CRM lead process: lead capture, customer energy profile, stage history.

-- Customer energy profile, used for sizing and segmentation.
ALTER TABLE parties
    ADD COLUMN tariff_category     text CHECK (tariff_category IN ('HT', 'LT')),
    ADD COLUMN sanctioned_load_kva numeric(10, 2) CHECK (sanctioned_load_kva >= 0),
    ADD COLUMN monthly_bill_inr    numeric(14, 2) CHECK (monthly_bill_inr >= 0),
    ADD COLUMN created_at          timestamptz NOT NULL DEFAULT now();

ALTER TABLE opportunities
    ADD COLUMN lost_reason       text,
    ADD COLUMN stage_changed_at  timestamptz NOT NULL DEFAULT now(),
    ADD CONSTRAINT opportunities_tenant_id_uq UNIQUE (tenant_id, id);
-- Opportunities lost before this migration had no reason field.
UPDATE opportunities SET lost_reason = 'Not recorded' WHERE stage = 'lost' AND lost_reason IS NULL;
ALTER TABLE opportunities
    ADD CONSTRAINT lost_needs_reason CHECK (stage <> 'lost' OR coalesce(trim(lost_reason), '') <> '');

-- A lead is an enquiry that has not been qualified yet. Qualifying it creates
-- (or links) the customer and opens an opportunity.
CREATE TABLE leads (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id            uuid NOT NULL REFERENCES tenants(id),
    company_name         text NOT NULL CHECK (trim(company_name) <> ''),
    contact_name         text NOT NULL CHECK (trim(contact_name) <> ''),
    designation          text,
    phone                text,
    email                text,
    gstin                text,
    city                 text NOT NULL,
    state                text NOT NULL,
    industry             text NOT NULL,
    source               text NOT NULL CHECK (source IN ('website', 'referral', 'channel_partner', 'exhibition',
                                                          'cold_call', 'whatsapp', 'existing_customer')),
    tariff_category      text CHECK (tariff_category IN ('HT', 'LT')),
    monthly_bill_inr     numeric(14, 2) CHECK (monthly_bill_inr >= 0),
    sanctioned_load_kva  numeric(10, 2) CHECK (sanctioned_load_kva >= 0),
    roof_area_sqm        numeric(10, 2) CHECK (roof_area_sqm >= 0),
    estimated_kwp        numeric(10, 2),
    notes                text NOT NULL DEFAULT '',
    owner                text NOT NULL,
    status               text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'contacted', 'qualified', 'disqualified')),
    disqualify_reason    text,
    party_id             uuid,
    opportunity_id       uuid,
    created_by           text NOT NULL,
    created_at           timestamptz NOT NULL DEFAULT now(),
    updated_at           timestamptz NOT NULL DEFAULT now(),
    CHECK (phone IS NOT NULL OR email IS NOT NULL),
    CHECK (status <> 'disqualified' OR coalesce(trim(disqualify_reason), '') <> ''),
    CHECK (status <> 'qualified' OR opportunity_id IS NOT NULL),
    FOREIGN KEY (tenant_id, party_id) REFERENCES parties (tenant_id, id),
    FOREIGN KEY (tenant_id, opportunity_id) REFERENCES opportunities (tenant_id, id)
);
CREATE INDEX leads_status_idx ON leads (tenant_id, status, created_at DESC);
CREATE INDEX leads_phone_idx ON leads (tenant_id, phone);
CREATE INDEX leads_email_idx ON leads (tenant_id, lower(email));

ALTER TABLE parties ADD COLUMN phone text, ADD COLUMN email text, ADD COLUMN contact_name text;
CREATE INDEX parties_gstin_idx ON parties (tenant_id, gstin);

-- Every stage change, append-only.
CREATE TABLE opportunity_stage_history (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       uuid NOT NULL,
    opportunity_id  uuid NOT NULL,
    from_stage      text,
    to_stage        text NOT NULL,
    note            text NOT NULL DEFAULT '',
    changed_by      text NOT NULL,
    changed_at      timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (tenant_id, opportunity_id) REFERENCES opportunities (tenant_id, id)
);
CREATE INDEX stage_history_opp_idx ON opportunity_stage_history (tenant_id, opportunity_id, changed_at);
-- Give opportunities that existed before this migration a starting history entry.
INSERT INTO opportunity_stage_history (tenant_id, opportunity_id, from_stage, to_stage, note, changed_by, changed_at)
SELECT tenant_id, id, NULL, stage, 'Stage recorded when history tracking began', 'system', created_at FROM opportunities;

CREATE TRIGGER stage_history_immutable BEFORE UPDATE OR DELETE ON opportunity_stage_history
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['leads', 'opportunity_stage_history'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)::uuid) '
            'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true)::uuid)', t);
    END LOOP;
END $$;

GRANT SELECT, INSERT, UPDATE ON leads TO enersyntra_app;
GRANT SELECT, INSERT ON opportunity_stage_history TO enersyntra_app;
