-- Custom roles: a company's own named sets of module access levels, defined by an
-- administrator and given to users like a built-in role. Never deleted, only archived.

CREATE TABLE tenant_roles (
    tenant_id    uuid NOT NULL REFERENCES tenants(id),
    key          text NOT NULL CHECK (key ~ '^c_[a-z0-9_]{1,40}$'),
    label        text NOT NULL CHECK (length(trim(label)) BETWEEN 2 AND 60),
    description  text NOT NULL DEFAULT '',
    defaults     jsonb NOT NULL,
    active       boolean NOT NULL DEFAULT true,
    created_at   timestamptz NOT NULL DEFAULT now(),
    created_by   text NOT NULL,
    PRIMARY KEY (tenant_id, key)
);
CREATE UNIQUE INDEX tenant_roles_label_uq ON tenant_roles (tenant_id, lower(label));

ALTER TABLE tenant_roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE tenant_roles FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON tenant_roles
    USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
    WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
GRANT SELECT, INSERT, UPDATE ON tenant_roles TO enersynvra_app;

-- A user's role is now either a built-in role or one of the company's custom roles.
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_known
    CHECK (role IN ('admin', 'finance', 'sales', 'projects', 'service', 'viewer') OR role ~ '^c_[a-z0-9_]{1,40}$');

ALTER TABLE settings_audit DROP CONSTRAINT IF EXISTS settings_audit_area_check;
ALTER TABLE settings_audit ADD CONSTRAINT settings_audit_area_check
    CHECK (area IN ('users', 'roles', 'company', 'sales'));
