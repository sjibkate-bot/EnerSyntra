-- EnerSynvra initial schema.
-- Every business table carries tenant_id and is protected by row-level security:
-- the application role only ever sees rows of the tenant set in app.tenant_id.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE tenants (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name        text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE users (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    email          text NOT NULL,
    full_name      text NOT NULL,
    role           text NOT NULL CHECK (role IN ('admin', 'finance', 'sales', 'projects', 'service', 'viewer')),
    password_hash  text NOT NULL,
    active         boolean NOT NULL DEFAULT true,
    created_at     timestamptz NOT NULL DEFAULT now()
);
-- Emails are unique across the platform so login can find the tenant.
CREATE UNIQUE INDEX users_email_uq ON users (lower(email));

CREATE TABLE companies (
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    code       text NOT NULL,
    name       text NOT NULL,
    gstin      text,
    PRIMARY KEY (tenant_id, code)
);

CREATE TABLE accounts (
    tenant_id  uuid NOT NULL,
    company    text NOT NULL,
    code       text NOT NULL,
    name       text NOT NULL,
    type       text NOT NULL CHECK (type IN ('asset', 'liability', 'equity', 'income', 'expense')),
    active     boolean NOT NULL DEFAULT true,
    PRIMARY KEY (tenant_id, company, code),
    FOREIGN KEY (tenant_id, company) REFERENCES companies (tenant_id, code)
);

CREATE TABLE parties (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    name       text NOT NULL,
    gstin      text,
    city       text NOT NULL,
    state      text NOT NULL,
    segment    text NOT NULL,
    UNIQUE (tenant_id, id)
);

CREATE TABLE opportunities (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id        uuid NOT NULL,
    party_id         uuid NOT NULL,
    title            text NOT NULL,
    stage            text NOT NULL CHECK (stage IN ('lead', 'survey', 'design', 'proposal', 'negotiation', 'won', 'lost')),
    capacity_kwp     numeric(10, 2) NOT NULL,
    value_inr        numeric(18, 2) NOT NULL,
    probability      integer NOT NULL CHECK (probability BETWEEN 0 AND 100),
    owner            text NOT NULL,
    expected_close   date,
    created_at       timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (tenant_id, party_id) REFERENCES parties (tenant_id, id)
);

CREATE TABLE projects (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id              uuid NOT NULL,
    code                   text NOT NULL,
    party_id               uuid NOT NULL,
    name                   text NOT NULL,
    city                   text NOT NULL,
    capacity_kwp           numeric(10, 2) NOT NULL,
    stage                  text NOT NULL CHECK (stage IN ('planning', 'procurement', 'installation', 'commissioning', 'handed_over')),
    contract_value         numeric(18, 2) NOT NULL,
    budget_cost            numeric(18, 2) NOT NULL,
    actual_cost            numeric(18, 2) NOT NULL DEFAULT 0,
    committed_cost         numeric(18, 2) NOT NULL DEFAULT 0,
    estimate_to_complete   numeric(18, 2) NOT NULL DEFAULT 0,
    billed                 numeric(18, 2) NOT NULL DEFAULT 0,
    collected              numeric(18, 2) NOT NULL DEFAULT 0,
    target_commissioning   date NOT NULL,
    UNIQUE (tenant_id, code),
    FOREIGN KEY (tenant_id, party_id) REFERENCES parties (tenant_id, id)
);

CREATE TABLE energy_alerts (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    uuid NOT NULL REFERENCES tenants(id),
    severity     text NOT NULL CHECK (severity IN ('critical', 'warning', 'info')),
    plant        text NOT NULL,
    device       text NOT NULL,
    message      text NOT NULL,
    lost_kwh     numeric(12, 2) NOT NULL DEFAULT 0,
    raised_at    timestamptz NOT NULL
);

-- ---- Ledger (written only by the posting engine) ---------------------------------

CREATE TABLE journals (
    tenant_id        uuid NOT NULL,
    company          text NOT NULL,
    journal_id       text NOT NULL,
    journal_date     date NOT NULL,
    event_key        text NOT NULL,
    event_type       text NOT NULL,
    source_document  text NOT NULL,
    rule_id          text NOT NULL,
    rule_version     integer NOT NULL,
    posted_by        text NOT NULL,
    posted_at        timestamptz NOT NULL,
    reverses         text,
    reason           text NOT NULL DEFAULT '',
    PRIMARY KEY (tenant_id, company, journal_id),
    FOREIGN KEY (tenant_id, company) REFERENCES companies (tenant_id, code)
);
-- One reversal per journal, at most.
CREATE UNIQUE INDEX journals_reverses_uq ON journals (tenant_id, company, reverses) WHERE reverses IS NOT NULL;

CREATE TABLE journal_lines (
    tenant_id   uuid NOT NULL,
    company     text NOT NULL,
    journal_id  text NOT NULL,
    line_no     integer NOT NULL,
    account     text NOT NULL,
    side        text NOT NULL CHECK (side IN ('debit', 'credit')),
    amount      numeric(18, 2) NOT NULL CHECK (amount > 0),
    dimensions  jsonb NOT NULL DEFAULT '{}'::jsonb,
    memo        text NOT NULL DEFAULT '',
    PRIMARY KEY (tenant_id, company, journal_id, line_no),
    FOREIGN KEY (tenant_id, company, journal_id) REFERENCES journals (tenant_id, company, journal_id),
    FOREIGN KEY (tenant_id, company, account) REFERENCES accounts (tenant_id, company, code)
);

-- Exactly-once posting: an event key can be processed once per company.
CREATE TABLE processed_events (
    tenant_id    uuid NOT NULL,
    company      text NOT NULL,
    event_key    text NOT NULL,
    fingerprint  text NOT NULL,
    journal_id   text,
    processed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, company, event_key)
);

CREATE TABLE journal_counters (
    tenant_id  uuid NOT NULL,
    company    text NOT NULL,
    last_no    integer NOT NULL DEFAULT 0,
    PRIMARY KEY (tenant_id, company)
);

-- Posted journals are immutable: no updates or deletes, even by mistake.
CREATE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'posted ledger records are immutable; post a reversal instead';
END $$;
CREATE TRIGGER journals_immutable BEFORE UPDATE OR DELETE ON journals FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER journal_lines_immutable BEFORE UPDATE OR DELETE ON journal_lines FOR EACH ROW EXECUTE FUNCTION forbid_change();

-- ---- Row-level security ---------------------------------------------------------

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['users', 'companies', 'accounts', 'parties', 'opportunities', 'projects',
                             'energy_alerts', 'journals', 'journal_lines', 'processed_events', 'journal_counters']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)::uuid) '
            'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true)::uuid)', t);
    END LOOP;
END $$;

ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE tenants FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON tenants USING (id = current_setting('app.tenant_id', true)::uuid);

-- Login must find a user by email before the tenant is known: a narrow SECURITY DEFINER
-- function returns only what authentication needs.
CREATE FUNCTION auth_lookup(p_email text)
RETURNS TABLE (user_id uuid, tenant_id uuid, password_hash text, active boolean)
LANGUAGE sql SECURITY DEFINER SET search_path = public AS $$
    SELECT id, tenant_id, password_hash, active FROM users WHERE lower(email) = lower(p_email)
$$;

-- The application connects as this role. It is not the table owner, so RLS always applies.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'enersynvra_app') THEN
        CREATE ROLE enersynvra_app LOGIN PASSWORD 'enersynvra_app';
    END IF;
END $$;
GRANT USAGE ON SCHEMA public TO enersynvra_app;
GRANT SELECT ON tenants TO enersynvra_app;
GRANT SELECT, INSERT, UPDATE ON users, companies, accounts, parties, opportunities, projects, energy_alerts TO enersynvra_app;
GRANT SELECT, INSERT ON journals, journal_lines, processed_events TO enersynvra_app;
GRANT SELECT, INSERT, UPDATE ON journal_counters TO enersynvra_app;
GRANT EXECUTE ON FUNCTION auth_lookup(text) TO enersynvra_app;
