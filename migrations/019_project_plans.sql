-- Project execution: work breakdown templates, and the plan of each project made from one.
--
-- A template is versioned: saving it adds a new version, so a plan always names the exact version it came from.
-- A plan starts as a draft. Once approved (by the Purchase head) its structure and dates are fixed; only progress
-- (status, % complete, actual dates, notes) changes after that.

CREATE TABLE wbs_templates (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    key         text NOT NULL CHECK (key ~ '^[a-z0-9_]{2,40}$'),
    version     integer NOT NULL CHECK (version > 0),
    name        text NOT NULL CHECK (length(trim(name)) >= 3),
    description text NOT NULL DEFAULT '',
    tasks       jsonb NOT NULL,
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, key, version)
);

CREATE TABLE project_plans (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id        uuid NOT NULL REFERENCES tenants(id),
    project_code     text NOT NULL,
    template_id      uuid NOT NULL REFERENCES wbs_templates(id),
    start_date       date NOT NULL,
    status           text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved')),
    created_by       text NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    approved_by      text,
    approved_as      text,
    approved_at      timestamptz,
    approval_note    text,
    UNIQUE (tenant_id, project_code),
    FOREIGN KEY (tenant_id, project_code) REFERENCES projects (tenant_id, code),
    CHECK ((status = 'approved') = (approved_by IS NOT NULL AND approved_at IS NOT NULL))
);

CREATE TABLE project_tasks (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    plan_id       uuid NOT NULL REFERENCES project_plans(id),
    seq           integer NOT NULL,
    key           text NOT NULL,
    phase         text NOT NULL,
    name          text NOT NULL CHECK (length(trim(name)) >= 3),
    duration      integer NOT NULL CHECK (duration BETWEEN 0 AND 365),
    links         jsonb NOT NULL DEFAULT '[]'::jsonb,
    owner_role    text NOT NULL DEFAULT '',
    billing       boolean NOT NULL DEFAULT false,
    milestone_id  uuid REFERENCES project_milestones(id) ON DELETE SET NULL,  -- Finance re-saves open milestones; links are restored by name
    start_date    date NOT NULL,
    finish_date   date NOT NULL,
    status        text NOT NULL DEFAULT 'not_started' CHECK (status IN ('not_started', 'in_progress', 'blocked', 'done')),
    pct           integer NOT NULL DEFAULT 0 CHECK (pct BETWEEN 0 AND 100),
    actual_start  date,
    actual_finish date,
    note          text NOT NULL DEFAULT '',
    updated_by    text,
    updated_at    timestamptz,
    UNIQUE (plan_id, key),
    CHECK (finish_date >= start_date),
    CHECK ((status = 'done') = (pct = 100 AND actual_finish IS NOT NULL)),
    CHECK (status = 'not_started' OR actual_start IS NOT NULL)
);
CREATE INDEX project_tasks_plan_idx ON project_tasks (plan_id, seq);

-- Once a plan is approved its tasks keep their structure and dates; changing them is a plan revision (next release).
CREATE FUNCTION project_task_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE st text;
BEGIN
    SELECT status INTO st FROM project_plans WHERE id = COALESCE(OLD.plan_id, NEW.plan_id);
    IF st = 'approved' THEN
        IF TG_OP = 'DELETE' OR TG_OP = 'INSERT' THEN
            RAISE EXCEPTION 'the plan is approved: tasks cannot be added or removed';
        END IF;
        -- The billing link (milestone_id) belongs to Finance's milestone plan and may follow it.
        IF (NEW.seq, NEW.key, NEW.phase, NEW.name, NEW.duration, NEW.links, NEW.owner_role, NEW.billing,
            NEW.start_date, NEW.finish_date)
           IS DISTINCT FROM (OLD.seq, OLD.key, OLD.phase, OLD.name, OLD.duration, OLD.links, OLD.owner_role, OLD.billing,
            OLD.start_date, OLD.finish_date) THEN
            RAISE EXCEPTION 'the plan is approved: only progress can change';
        END IF;
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;
CREATE TRIGGER project_tasks_guard BEFORE INSERT OR UPDATE OR DELETE ON project_tasks
    FOR EACH ROW EXECUTE FUNCTION project_task_guard();

CREATE FUNCTION project_plan_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'project plans are never deleted';
    END IF;
    IF OLD.status = 'approved' THEN
        RAISE EXCEPTION 'the plan is approved and cannot change';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER project_plans_guard BEFORE UPDATE OR DELETE ON project_plans
    FOR EACH ROW EXECUTE FUNCTION project_plan_guard();

CREATE FUNCTION wbs_template_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'template versions never change; save a new version';
END $$;
CREATE TRIGGER wbs_templates_guard BEFORE UPDATE OR DELETE ON wbs_templates
    FOR EACH ROW EXECUTE FUNCTION wbs_template_guard();

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['wbs_templates', 'project_plans', 'project_tasks'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)::uuid) '
                       'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true)::uuid)', t);
    END LOOP;
END $$;
GRANT SELECT, INSERT ON wbs_templates TO enersynvra_app;
GRANT SELECT, INSERT, UPDATE ON project_plans TO enersynvra_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON project_tasks TO enersynvra_app;

ALTER TABLE settings_audit DROP CONSTRAINT IF EXISTS settings_audit_area_check;
ALTER TABLE settings_audit ADD CONSTRAINT settings_audit_area_check
    CHECK (area IN ('users', 'roles', 'company', 'sales', 'quotations', 'approvers', 'engineering', 'finance', 'projects'));
