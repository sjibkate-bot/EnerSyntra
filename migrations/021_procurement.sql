-- Procurement: approved vendors and makes, each project's materials list, requests for material beyond it,
-- and purchase orders approved in a chain (Purchase head, Finance head, CEO by default).
--
-- A project's materials list starts as its bill of materials. An approved request adds lines to it. Orders draw
-- from it: an order cannot buy more of a line than is still left, so anything extra goes through a request.

-- Vendors: who to contact, what they supply and which makes, and whether the Purchase head has approved them.
-- supplies: [{"category": "module", "makes": ["Waaree", "Adani"]}]; an empty makes list means any make.
ALTER TABLE vendors
    ADD COLUMN contact_name text NOT NULL DEFAULT '',
    ADD COLUMN phone        text NOT NULL DEFAULT '',
    ADD COLUMN email        text NOT NULL DEFAULT '',
    ADD COLUMN address      text NOT NULL DEFAULT '',
    ADD COLUMN supplies     jsonb NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN approved_by  text,
    ADD COLUMN approved_as  text CHECK (approved_as IN ('holder', 'delegate')),
    ADD COLUMN approved_at  timestamptz,
    ADD COLUMN updated_at   timestamptz NOT NULL DEFAULT now(),
    ADD CONSTRAINT vendors_approval_whole CHECK ((approved_by IS NULL) = (approved_at IS NULL));

-- What a project needs to buy: its bill of materials, plus lines added by approved requests.
CREATE TABLE material_requests (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    number         text NOT NULL,
    project_code   text NOT NULL,
    lines          jsonb NOT NULL,           -- [{item_code, name, category, unit, qty, budget_rate}]
    reason         text NOT NULL CHECK (length(trim(reason)) >= 5),
    status         text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'withdrawn')),
    requested_by   text NOT NULL,
    requested_at   timestamptz NOT NULL DEFAULT now(),
    decided_by     text,
    decided_as     text CHECK (decided_as IN ('holder', 'delegate')),
    decided_at     timestamptz,
    decision_note  text,
    UNIQUE (tenant_id, number),
    FOREIGN KEY (tenant_id, project_code) REFERENCES projects (tenant_id, code)
);
CREATE INDEX material_requests_project_idx ON material_requests (tenant_id, project_code);

CREATE TABLE project_materials (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    project_code  text NOT NULL,
    seq           integer NOT NULL CHECK (seq >= 1),
    item_code     text,
    name          text NOT NULL,
    category      text NOT NULL CHECK (category IN ('module', 'inverter', 'structure', 'cable', 'bos', 'battery', 'service')),
    unit          text NOT NULL,
    qty           numeric(14, 3) NOT NULL CHECK (qty > 0),
    budget_rate   numeric(14, 2) NOT NULL CHECK (budget_rate >= 0),
    source        text NOT NULL CHECK (source IN ('bom', 'request')),
    request_id    uuid REFERENCES material_requests(id),
    created_by    text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    CHECK ((source = 'request') = (request_id IS NOT NULL)),
    UNIQUE (tenant_id, project_code, seq),
    FOREIGN KEY (tenant_id, project_code) REFERENCES projects (tenant_id, code)
);

-- The materials list is a record: lines are added, never changed or removed.
CREATE FUNCTION project_material_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'materials lines are kept as they are: raise a request for anything more';
END $$;
CREATE TRIGGER project_materials_guard BEFORE UPDATE OR DELETE ON project_materials FOR EACH ROW EXECUTE FUNCTION project_material_guard();

CREATE FUNCTION material_request_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'requests are kept for the record';
    END IF;
    IF OLD.status <> 'pending' OR NEW.lines <> OLD.lines OR NEW.project_code <> OLD.project_code OR NEW.reason <> OLD.reason THEN
        RAISE EXCEPTION 'a decided request cannot be changed';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER material_requests_guard BEFORE UPDATE OR DELETE ON material_requests FOR EACH ROW EXECUTE FUNCTION material_request_guard();

-- Purchase orders. A draft can be edited; once sent for approval it is locked until approved or sent back.
-- An approved order is final.
CREATE TABLE purchase_orders (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    number         text NOT NULL,
    project_code   text NOT NULL,
    vendor_id      uuid NOT NULL REFERENCES vendors(id),
    status         text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'pending_approval', 'approved', 'cancelled')),
    lines          jsonb NOT NULL,           -- [{material_id, item_code, name, category, unit, make, qty, rate, budget_rate}]
    gst_rate       numeric(5, 2) NOT NULL CHECK (gst_rate >= 0 AND gst_rate <= 28),
    taxable        numeric(18, 2) NOT NULL CHECK (taxable >= 0),
    gst            numeric(18, 2) NOT NULL CHECK (gst >= 0),
    total          numeric(18, 2) NOT NULL CHECK (total >= 0),
    delivery_date  date,
    deliver_to     text NOT NULL DEFAULT 'site' CHECK (deliver_to IN ('site', 'store')),
    terms          text NOT NULL DEFAULT '',
    note           text NOT NULL DEFAULT '',  -- for the approvers; never printed
    return_note    text,
    created_by     text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    submitted_by   text,
    submitted_at   timestamptz,
    approved_at    timestamptz,
    UNIQUE (tenant_id, number),
    FOREIGN KEY (tenant_id, project_code) REFERENCES projects (tenant_id, code)
);
CREATE INDEX purchase_orders_project_idx ON purchase_orders (tenant_id, project_code);

CREATE FUNCTION purchase_order_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'purchase orders are kept for the record: cancel a draft instead';
    END IF;
    IF OLD.status IN ('approved', 'cancelled') THEN
        RAISE EXCEPTION 'an approved or cancelled purchase order cannot be changed';
    END IF;
    IF OLD.status = 'pending_approval' AND NEW.status = 'pending_approval'
       AND (NEW.lines <> OLD.lines OR NEW.vendor_id <> OLD.vendor_id OR NEW.total <> OLD.total) THEN
        RAISE EXCEPTION 'a purchase order waiting for approval cannot be edited';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER purchase_orders_guard BEFORE UPDATE OR DELETE ON purchase_orders FOR EACH ROW EXECUTE FUNCTION purchase_order_guard();

-- Purchase orders use the same approval steps as quotations; purchase approvals are a business rule the CEO approves.
ALTER TABLE approval_steps DROP CONSTRAINT approval_steps_doc_type_check,
    ADD CONSTRAINT approval_steps_doc_type_check CHECK (doc_type IN ('quotation', 'purchase_order'));
ALTER TABLE policy_changes DROP CONSTRAINT policy_changes_area_check,
    ADD CONSTRAINT policy_changes_area_check CHECK (area IN ('quotations', 'approvers', 'procurement'));

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['material_requests', 'project_materials', 'purchase_orders'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)::uuid) '
                       'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true)::uuid)', t);
    END LOOP;
END $$;
GRANT SELECT, INSERT, UPDATE ON material_requests, purchase_orders TO enersynvra_app;
GRANT SELECT, INSERT ON project_materials TO enersynvra_app;

ALTER TABLE settings_audit DROP CONSTRAINT IF EXISTS settings_audit_area_check;
ALTER TABLE settings_audit ADD CONSTRAINT settings_audit_area_check
    CHECK (area IN ('users', 'roles', 'company', 'sales', 'quotations', 'approvers', 'engineering', 'finance', 'projects', 'procurement'));
