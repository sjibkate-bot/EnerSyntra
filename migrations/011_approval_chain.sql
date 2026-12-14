-- Approval chain: named duties (Purchase head, Finance head, CEO) held by users, approval steps that run in order,
-- and changes to business rules that wait for the CEO before they take effect.

-- Who holds each duty, and who stands in for them while they are away.
CREATE TABLE duty_holders (
    tenant_id         uuid NOT NULL REFERENCES tenants(id),
    duty              text NOT NULL CHECK (duty IN ('purchase_head', 'finance_head', 'ceo')),
    user_id           uuid NOT NULL REFERENCES users(id),
    delegate_user_id  uuid REFERENCES users(id),
    delegate_until    date,
    updated_by        text NOT NULL,
    updated_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, duty),
    CHECK (delegate_user_id IS NULL OR delegate_user_id <> user_id),
    CHECK ((delegate_user_id IS NULL) = (delegate_until IS NULL))
);

-- One row per step per round. Sending back ends a round; resubmitting starts the next one.
CREATE TABLE approval_steps (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    doc_type    text NOT NULL CHECK (doc_type IN ('quotation')),
    doc_id      uuid NOT NULL,
    round       integer NOT NULL CHECK (round >= 1),
    seq         integer NOT NULL CHECK (seq >= 1),
    duty        text NOT NULL CHECK (duty IN ('purchase_head', 'finance_head', 'ceo')),
    reasons     text NOT NULL,                      -- the rules that asked for this step, for the record
    status      text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'returned', 'cancelled')),
    acted_by    text,
    acted_as    text CHECK (acted_as IN ('holder', 'delegate')),
    note        text,
    acted_at    timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, doc_type, doc_id, round, seq)
);
CREATE INDEX approval_steps_doc_idx ON approval_steps (tenant_id, doc_type, doc_id);

-- A decision, once recorded, never changes; steps are never deleted.
CREATE FUNCTION approval_step_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'approval steps are kept for the record';
    END IF;
    IF OLD.status <> 'pending' THEN
        RAISE EXCEPTION 'an approval decision cannot be changed';
    END IF;
    IF NEW.doc_id <> OLD.doc_id OR NEW.duty <> OLD.duty OR NEW.seq <> OLD.seq OR NEW.round <> OLD.round THEN
        RAISE EXCEPTION 'approval steps cannot be moved';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER approval_steps_guard BEFORE UPDATE OR DELETE ON approval_steps FOR EACH ROW EXECUTE FUNCTION approval_step_guard();

-- Changes to business rules proposed by an administrator, waiting for the CEO.
CREATE TABLE policy_changes (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    uuid NOT NULL REFERENCES tenants(id),
    area         text NOT NULL CHECK (area IN ('quotations', 'approvers')),
    summary      text NOT NULL,
    proposed     jsonb NOT NULL,
    status       text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'withdrawn')),
    proposed_by  text NOT NULL,
    proposed_at  timestamptz NOT NULL DEFAULT now(),
    decided_by   text,
    decided_at   timestamptz,
    note         text
);
CREATE UNIQUE INDEX policy_changes_one_pending ON policy_changes (tenant_id, area) WHERE status = 'pending';

CREATE FUNCTION policy_change_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'policy changes are kept for the record';
    END IF;
    IF OLD.status <> 'pending' OR NEW.proposed <> OLD.proposed OR NEW.summary <> OLD.summary THEN
        RAISE EXCEPTION 'a decided policy change cannot be altered';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER policy_changes_guard BEFORE UPDATE OR DELETE ON policy_changes FOR EACH ROW EXECUTE FUNCTION policy_change_guard();

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['duty_holders', 'approval_steps', 'policy_changes'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)::uuid) '
            'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true)::uuid)', t);
    END LOOP;
END $$;

GRANT SELECT, INSERT, UPDATE ON approval_steps, policy_changes TO enersynvra_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON duty_holders TO enersynvra_app;

ALTER TABLE settings_audit DROP CONSTRAINT IF EXISTS settings_audit_area_check;
ALTER TABLE settings_audit ADD CONSTRAINT settings_audit_area_check
    CHECK (area IN ('users', 'roles', 'company', 'sales', 'quotations', 'approvers'));
