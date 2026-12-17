-- Plan revisions, baseline and delay reasons; feedback from testers.
--
-- Baseline: the dates each task had when the plan was first approved. Set once, never changed, so every later
-- revision is measured against the original commitment.
-- Revision: a proposed change to an approved plan (start date, durations, links) with a reason. It changes nothing
-- until the approver (the Purchase head) approves it; the database lets an approved plan's dates move only while an
-- approved, not-yet-applied revision exists for it.

ALTER TABLE project_tasks
    ADD COLUMN baseline_start  date,
    ADD COLUMN baseline_finish date,
    ADD COLUMN delay_reason    text CHECK (delay_reason IN ('customer', 'approvals', 'material', 'manpower', 'weather',
                                                            'design', 'payment', 'other'));
ALTER TABLE project_plans ADD COLUMN revision integer NOT NULL DEFAULT 0 CHECK (revision >= 0);

CREATE TABLE plan_revisions (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    plan_id        uuid NOT NULL REFERENCES project_plans(id),
    number         integer NOT NULL CHECK (number > 0),
    status         text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'withdrawn')),
    reason_code    text NOT NULL CHECK (reason_code IN ('customer', 'approvals', 'material', 'manpower', 'weather',
                                                        'design', 'payment', 'other')),
    reason         text NOT NULL CHECK (length(trim(reason)) >= 5),
    changes        jsonb NOT NULL,
    preview        jsonb NOT NULL,
    requested_by   text NOT NULL,
    requested_at   timestamptz NOT NULL DEFAULT now(),
    decided_by     text,
    decided_as     text,
    decided_at     timestamptz,
    decision_note  text,
    applied_at     timestamptz,
    UNIQUE (plan_id, number),
    CHECK ((status = 'pending') = (decided_at IS NULL)),
    CHECK (applied_at IS NULL OR status = 'approved')
);
CREATE UNIQUE INDEX plan_revisions_one_pending ON plan_revisions (plan_id) WHERE status = 'pending';

-- A revision's request never changes; only its decision is recorded, once, and then when it was applied.
CREATE FUNCTION plan_revision_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'plan revisions are never deleted';
    END IF;
    IF (NEW.plan_id, NEW.number, NEW.reason_code, NEW.reason, NEW.changes, NEW.preview, NEW.requested_by, NEW.requested_at)
       IS DISTINCT FROM (OLD.plan_id, OLD.number, OLD.reason_code, OLD.reason, OLD.changes, OLD.preview, OLD.requested_by, OLD.requested_at) THEN
        RAISE EXCEPTION 'a plan revision request cannot be edited';
    END IF;
    IF OLD.status <> 'pending' AND (NEW.status, NEW.decided_by, NEW.decided_at) IS DISTINCT FROM (OLD.status, OLD.decided_by, OLD.decided_at) THEN
        RAISE EXCEPTION 'the decision on this plan revision is final';
    END IF;
    IF OLD.applied_at IS NOT NULL AND NEW.applied_at IS DISTINCT FROM OLD.applied_at THEN
        RAISE EXCEPTION 'this plan revision is already applied';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER plan_revisions_guard BEFORE UPDATE OR DELETE ON plan_revisions
    FOR EACH ROW EXECUTE FUNCTION plan_revision_guard();

CREATE FUNCTION plan_revision_applying(p uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT 1 FROM plan_revisions WHERE plan_id = p AND status = 'approved' AND applied_at IS NULL)
$$;

CREATE OR REPLACE FUNCTION project_task_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE st text;
BEGIN
    SELECT status INTO st FROM project_plans WHERE id = COALESCE(OLD.plan_id, NEW.plan_id);
    IF st = 'approved' THEN
        IF TG_OP = 'DELETE' OR TG_OP = 'INSERT' THEN
            RAISE EXCEPTION 'the plan is approved: tasks cannot be added or removed';
        END IF;
        -- The baseline is written once and kept.
        IF (OLD.baseline_start IS NOT NULL AND NEW.baseline_start IS DISTINCT FROM OLD.baseline_start)
           OR (OLD.baseline_finish IS NOT NULL AND NEW.baseline_finish IS DISTINCT FROM OLD.baseline_finish) THEN
            RAISE EXCEPTION 'the baseline of an approved plan never changes';
        END IF;
        -- What a task is never changes after approval; its schedule changes only through an approved revision.
        -- The billing link (milestone_id) belongs to Finance's milestone plan and may follow it.
        IF (NEW.seq, NEW.key, NEW.phase, NEW.name, NEW.owner_role, NEW.billing)
           IS DISTINCT FROM (OLD.seq, OLD.key, OLD.phase, OLD.name, OLD.owner_role, OLD.billing) THEN
            RAISE EXCEPTION 'the plan is approved: only progress can change';
        END IF;
        IF (NEW.duration, NEW.links, NEW.start_date, NEW.finish_date)
           IS DISTINCT FROM (OLD.duration, OLD.links, OLD.start_date, OLD.finish_date)
           AND NOT plan_revision_applying(NEW.plan_id) THEN
            RAISE EXCEPTION 'the plan is approved: dates change only through an approved plan revision';
        END IF;
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

CREATE OR REPLACE FUNCTION project_plan_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'project plans are never deleted';
    END IF;
    IF OLD.status = 'approved' THEN
        -- An approved revision may move the start date and raise the revision number; nothing else changes.
        IF plan_revision_applying(OLD.id)
           AND (NEW.project_code, NEW.template_id, NEW.status, NEW.created_by, NEW.approved_by, NEW.approved_as, NEW.approved_at, NEW.approval_note)
               IS NOT DISTINCT FROM (OLD.project_code, OLD.template_id, OLD.status, OLD.created_by, OLD.approved_by, OLD.approved_as, OLD.approved_at, OLD.approval_note)
           AND NEW.revision = OLD.revision + 1 THEN
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'the plan is approved and cannot change';
    END IF;
    RETURN NEW;
END $$;

-- Plans approved before this release: their dates as they stand become the baseline.
UPDATE project_tasks t SET baseline_start = t.start_date, baseline_finish = t.finish_date
  FROM project_plans p WHERE p.id = t.plan_id AND t.baseline_start IS NULL;

-- Feedback from people trying the product, sent from any page.
CREATE TABLE feedback (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    user_email  text NOT NULL,
    user_name   text NOT NULL,
    kind        text NOT NULL CHECK (kind IN ('problem', 'idea', 'question')),
    message     text NOT NULL CHECK (length(trim(message)) BETWEEN 5 AND 2000),
    page        text NOT NULL DEFAULT '',
    screen      text NOT NULL DEFAULT '',
    status      text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'seen', 'done')),
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX feedback_tenant_idx ON feedback (tenant_id, created_at DESC);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['plan_revisions', 'feedback'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)::uuid) '
                       'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true)::uuid)', t);
    END LOOP;
END $$;
GRANT SELECT, INSERT, UPDATE ON plan_revisions TO enersynvra_app;
GRANT SELECT, INSERT, UPDATE ON feedback TO enersynvra_app;
