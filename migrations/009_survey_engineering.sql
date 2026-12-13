-- Survey and engineering: an item list with standard costs, site surveys on opportunities,
-- and sales-stage designs with a bill of materials. An approved design is locked: changes
-- become a new revision, and the earlier approved one is marked superseded.

CREATE TABLE items (
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    code        text NOT NULL,
    name        text NOT NULL,
    category    text NOT NULL CHECK (category IN ('module', 'inverter', 'structure', 'cable', 'bos', 'battery', 'service')),
    unit        text NOT NULL,
    unit_cost   numeric(14, 2) NOT NULL CHECK (unit_cost >= 0),
    watt_peak   integer NOT NULL DEFAULT 0,
    ac_kw       numeric(10, 2) NOT NULL DEFAULT 0,
    area_m2     numeric(8, 3) NOT NULL DEFAULT 0,
    make        text NOT NULL DEFAULT '',
    active      boolean NOT NULL DEFAULT true,
    PRIMARY KEY (tenant_id, code)
);

CREATE TABLE site_surveys (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       uuid NOT NULL REFERENCES tenants(id),
    number          text NOT NULL,
    opportunity_id  uuid NOT NULL REFERENCES opportunities(id),
    status          text NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled', 'submitted', 'approved')),
    scheduled_on    date NOT NULL,
    surveyor        text NOT NULL,
    data            jsonb NOT NULL DEFAULT '{}'::jsonb,
    checklist       jsonb NOT NULL DEFAULT '{}'::jsonb,
    notes           text NOT NULL DEFAULT '',
    submitted_by    text,
    submitted_at    timestamptz,
    approved_by     text,
    approved_at     timestamptz,
    created_by      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, number)
);
CREATE INDEX site_surveys_opp_idx ON site_surveys (tenant_id, opportunity_id);

CREATE TABLE designs (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       uuid NOT NULL REFERENCES tenants(id),
    number          text NOT NULL,
    revision        integer NOT NULL CHECK (revision >= 1),
    opportunity_id  uuid NOT NULL REFERENCES opportunities(id),
    survey_id       uuid REFERENCES site_surveys(id),
    status          text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'superseded')),
    inputs          jsonb NOT NULL,
    results         jsonb NOT NULL,
    bom             jsonb NOT NULL,
    notes           text NOT NULL DEFAULT '',
    created_by      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    approved_by     text,
    approved_at     timestamptz,
    UNIQUE (tenant_id, number, revision)
);
CREATE INDEX designs_opp_idx ON designs (tenant_id, opportunity_id);
-- At most one approved revision per opportunity at a time.
CREATE UNIQUE INDEX designs_one_approved ON designs (tenant_id, opportunity_id) WHERE status = 'approved';

-- An approved revision can only be marked superseded; nothing else about it may change, and designs are never deleted.
CREATE FUNCTION design_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'designs are immutable: create a new revision instead';
    END IF;
    IF OLD.status IN ('approved', 'superseded') THEN
        IF NOT (OLD.status = 'approved' AND NEW.status = 'superseded'
                AND NEW.inputs = OLD.inputs AND NEW.results = OLD.results AND NEW.bom = OLD.bom
                AND NEW.revision = OLD.revision AND NEW.approved_by IS NOT DISTINCT FROM OLD.approved_by) THEN
            RAISE EXCEPTION 'approved designs are immutable: create a new revision instead';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER designs_guard BEFORE UPDATE OR DELETE ON designs FOR EACH ROW EXECUTE FUNCTION design_guard();

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['items', 'site_surveys', 'designs'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)::uuid) '
            'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true)::uuid)', t);
    END LOOP;
END $$;

GRANT SELECT, INSERT, UPDATE ON items, site_surveys, designs TO enersynvra_app;

-- Photos, videos and comments can now be attached to a site survey too.
ALTER TABLE record_attachments DROP CONSTRAINT IF EXISTS record_attachments_entity_type_check;
ALTER TABLE record_attachments ADD CONSTRAINT record_attachments_entity_type_check
    CHECK (entity_type IN ('lead', 'opportunity', 'survey'));
ALTER TABLE record_comments DROP CONSTRAINT IF EXISTS record_comments_entity_type_check;
ALTER TABLE record_comments ADD CONSTRAINT record_comments_entity_type_check
    CHECK (entity_type IN ('lead', 'opportunity', 'survey'));
