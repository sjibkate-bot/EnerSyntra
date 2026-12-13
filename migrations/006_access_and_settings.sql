-- Role-based access and Admin-only settings.
--  * user_module_access: per-user overrides of the role's default level for a module
--  * tenant_config: company profile and sales setup that an administrator can change
--  * settings_audit: who changed which setting and when (never edited or deleted)

ALTER TABLE users ADD COLUMN must_change_password boolean NOT NULL DEFAULT false;
ALTER TABLE users ADD COLUMN last_sign_in_at timestamptz;

CREATE TABLE user_module_access (
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    user_id    uuid NOT NULL REFERENCES users(id),
    module     text NOT NULL CHECK (module IN ('acquisition', 'engineering', 'commercial', 'supply',
                                               'projects', 'energy', 'assets', 'finance')),
    level      text NOT NULL CHECK (level IN ('none', 'view', 'edit', 'manage')),
    PRIMARY KEY (user_id, module)
);

CREATE TABLE tenant_config (
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    key         text NOT NULL,
    value       jsonb NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    updated_by  text NOT NULL,
    PRIMARY KEY (tenant_id, key)
);

CREATE TABLE settings_audit (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    at          timestamptz NOT NULL DEFAULT now(),
    actor       text NOT NULL,
    actor_name  text NOT NULL,
    area        text NOT NULL CHECK (area IN ('users', 'company', 'sales')),
    subject     text NOT NULL,
    detail      text NOT NULL
);
CREATE INDEX settings_audit_at_idx ON settings_audit (tenant_id, at DESC);
CREATE TRIGGER settings_audit_immutable BEFORE UPDATE OR DELETE ON settings_audit
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['user_module_access', 'tenant_config', 'settings_audit'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)::uuid) '
            'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true)::uuid)', t);
    END LOOP;
END $$;

GRANT SELECT, INSERT, UPDATE, DELETE ON user_module_access TO enersynvra_app;
GRANT SELECT, INSERT, UPDATE ON tenant_config TO enersynvra_app;
GRANT SELECT, INSERT ON settings_audit TO enersynvra_app;
-- The company name can be changed from Settings; row-level security limits it to the own tenant.
GRANT UPDATE (name) ON tenants TO enersynvra_app;

-- Lead sources become configurable per company, so the fixed list moves out of the schema.
ALTER TABLE leads DROP CONSTRAINT IF EXISTS leads_source_check;
