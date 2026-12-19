-- Purchases that are not for a project: office and overhead items charged to a cost centre (water, stationery, repairs)
-- and company assets (tools, equipment, vehicles). They use the same requests, approval chain, receiving and three-way
-- match as project purchases, but have no project, no materials list and no project budget.
ALTER TABLE material_requests ALTER COLUMN project_code DROP NOT NULL,
    ADD COLUMN charge_to   text NOT NULL DEFAULT 'project' CHECK (charge_to IN ('project', 'overhead', 'asset')),
    ADD COLUMN cost_centre text,
    ADD CONSTRAINT material_requests_charge_check CHECK ((charge_to = 'project') = (project_code IS NOT NULL));

ALTER TABLE purchase_orders ALTER COLUMN project_code DROP NOT NULL,
    ADD COLUMN charge_to   text NOT NULL DEFAULT 'project' CHECK (charge_to IN ('project', 'overhead', 'asset')),
    ADD COLUMN cost_centre text,
    ADD COLUMN request_id  uuid REFERENCES material_requests(id),
    ADD CONSTRAINT purchase_orders_charge_check CHECK ((charge_to = 'project') = (project_code IS NOT NULL)),
    ADD CONSTRAINT purchase_orders_cost_centre_check CHECK (charge_to <> 'overhead' OR cost_centre IS NOT NULL);
ALTER TABLE purchase_orders DROP CONSTRAINT purchase_orders_deliver_to_check;
ALTER TABLE purchase_orders ADD CONSTRAINT purchase_orders_deliver_to_check CHECK (deliver_to IN ('site', 'store', 'office'));
CREATE INDEX purchase_orders_request_idx ON purchase_orders (tenant_id, request_id);

ALTER TABLE goods_receipts ALTER COLUMN project_code DROP NOT NULL;
ALTER TABLE goods_receipts DROP CONSTRAINT goods_receipts_location_check;
ALTER TABLE goods_receipts ADD CONSTRAINT goods_receipts_location_check CHECK (location IN ('site', 'store', 'office'));

CREATE OR REPLACE FUNCTION material_request_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'requests are kept for the record';
    END IF;
    IF OLD.status <> 'pending' OR NEW.lines <> OLD.lines OR NEW.project_code IS DISTINCT FROM OLD.project_code
       OR NEW.reason <> OLD.reason OR NEW.charge_to <> OLD.charge_to OR NEW.cost_centre IS DISTINCT FROM OLD.cost_centre THEN
        RAISE EXCEPTION 'a decided request cannot be changed';
    END IF;
    RETURN NEW;
END $$;

-- Two accounts the new purchases post to, added to every company that does not have them yet.
DO $$
DECLARE t record; c record;
BEGIN
    FOR t IN SELECT id FROM tenants LOOP
        PERFORM set_config('app.tenant_id', t.id::text, true);
        FOR c IN SELECT code FROM companies WHERE tenant_id = t.id LOOP
            INSERT INTO accounts (tenant_id, company, code, name, type, account_group) VALUES
                (t.id, c.code, '150100', 'Tools, equipment and other assets', 'asset', 'Fixed assets'),
                (t.id, c.code, '530100', 'Office and administration expenses', 'expense', 'Indirect expenses')
            ON CONFLICT DO NOTHING;
        END LOOP;
    END LOOP;
    PERFORM set_config('app.tenant_id', '', true);
END $$;
