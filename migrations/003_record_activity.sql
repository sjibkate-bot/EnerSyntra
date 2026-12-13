-- Comments, change log and file attachments on business records (leads, opportunities,
-- and later every document type). Both tables are tenant-isolated with row-level security.

CREATE TABLE record_comments (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    uuid NOT NULL REFERENCES tenants(id),
    entity_type  text NOT NULL CHECK (entity_type IN ('lead', 'opportunity')),
    entity_id    uuid NOT NULL,
    kind         text NOT NULL CHECK (kind IN ('comment', 'change', 'file')),
    body         text NOT NULL CHECK (trim(body) <> ''),
    author       text NOT NULL,
    author_name  text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX record_comments_entity_idx ON record_comments (tenant_id, entity_type, entity_id, created_at);
-- Comments and change entries are part of the audit trail: never edited or deleted.
CREATE TRIGGER record_comments_immutable BEFORE UPDATE OR DELETE ON record_comments
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

CREATE TABLE record_attachments (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    entity_type   text NOT NULL CHECK (entity_type IN ('lead', 'opportunity')),
    entity_id     uuid NOT NULL,
    category      text NOT NULL CHECK (category IN ('electricity_bill', 'site_photo', 'site_video', 'other')),
    filename      text NOT NULL,
    content_type  text NOT NULL,
    size_bytes    bigint NOT NULL CHECK (size_bytes > 0),
    sha256        text NOT NULL,
    storage_key   text NOT NULL,
    uploaded_by   text NOT NULL,
    uploaded_at   timestamptz NOT NULL DEFAULT now(),
    deleted_at    timestamptz,
    deleted_by    text
);
CREATE INDEX record_attachments_entity_idx ON record_attachments (tenant_id, entity_type, entity_id) WHERE deleted_at IS NULL;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['record_comments', 'record_attachments'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)::uuid) '
            'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true)::uuid)', t);
    END LOOP;
END $$;

GRANT SELECT, INSERT ON record_comments TO enersynvra_app;
-- Files are removed by marking them deleted (kept for audit); the app may only set the deletion columns.
GRANT SELECT, INSERT ON record_attachments TO enersynvra_app;
GRANT UPDATE (deleted_at, deleted_by) ON record_attachments TO enersynvra_app;
