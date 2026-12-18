-- Goods received against approved purchase orders, the store's stock and issues to site, and the three-way match of a
-- supplier's bill against the order and what was received.
--
-- Accounting (existing posting rules): a receipt debits stock and credits goods received not billed; goods delivered
-- straight to site are issued to the project in the same step. An issue from the store moves stock to project cost.
-- A matched bill clears goods received not billed. Receipts, issues and matches are records: never changed or deleted.

CREATE TABLE goods_receipts (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    number         text NOT NULL,
    order_id       uuid NOT NULL REFERENCES purchase_orders(id),
    project_code   text NOT NULL,
    vendor_id      uuid NOT NULL REFERENCES vendors(id),
    location       text NOT NULL CHECK (location IN ('site', 'store')),
    received_on    date NOT NULL,
    challan_no     text NOT NULL,
    vehicle_no     text NOT NULL DEFAULT '',
    lines          jsonb NOT NULL,   -- [{material_id, item_code, name, category, unit, rate, received, accepted, rejected, reject_reason, serials}]
    value          numeric(18, 2) NOT NULL CHECK (value >= 0),
    note           text NOT NULL DEFAULT '',
    journal_id     text,
    issue_journal_id text,
    created_by     text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, number),
    FOREIGN KEY (tenant_id, project_code) REFERENCES projects (tenant_id, code)
);
CREATE INDEX goods_receipts_order_idx ON goods_receipts (tenant_id, order_id);

-- Stock in and out. location is 'STORE' or a project code (material at that project's site).
CREATE TABLE stock_moves (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    location      text NOT NULL,
    item_code     text,
    name          text NOT NULL,
    category      text NOT NULL,
    unit          text NOT NULL,
    qty           numeric(14, 3) NOT NULL CHECK (qty <> 0),
    value         numeric(18, 2) NOT NULL,
    kind          text NOT NULL CHECK (kind IN ('receipt', 'issue_out', 'issue_in')),
    ref_type      text NOT NULL CHECK (ref_type IN ('goods_receipt', 'issue')),
    ref_id        uuid NOT NULL,
    ref_number    text NOT NULL,
    for_project   text,             -- the project the material was bought for
    serials       jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_by    text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX stock_moves_loc_idx ON stock_moves (tenant_id, location, item_code);

CREATE TABLE material_issues (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    number        text NOT NULL,
    project_code  text NOT NULL,
    issued_on     date NOT NULL,
    lines         jsonb NOT NULL,    -- [{item_code, name, category, unit, qty, rate, value}]
    value         numeric(18, 2) NOT NULL CHECK (value >= 0),
    note          text NOT NULL DEFAULT '',
    journal_id    text,
    created_by    text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, number),
    FOREIGN KEY (tenant_id, project_code) REFERENCES projects (tenant_id, code)
);

-- A supplier's bill checked against the order and the goods accepted. Matched bills go to Finance at once; a bill that
-- does not match is held until the Finance head releases it, or Purchase cancels it for a corrected invoice.
CREATE TABLE bill_matches (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    order_id       uuid NOT NULL REFERENCES purchase_orders(id),
    vendor_id      uuid NOT NULL REFERENCES vendors(id),
    reference      text NOT NULL,     -- the supplier's invoice number
    bill_date      date NOT NULL,
    lines          jsonb NOT NULL,    -- [{material_id, name, unit, qty, rate, order_rate, receivable, problems}]
    gst_rate       numeric(5, 2) NOT NULL,
    taxable        numeric(18, 2) NOT NULL CHECK (taxable > 0),
    gst            numeric(18, 2) NOT NULL CHECK (gst >= 0),
    problems       jsonb NOT NULL DEFAULT '[]'::jsonb,
    status         text NOT NULL CHECK (status IN ('matched', 'held', 'released', 'cancelled')),
    bill_id        uuid REFERENCES finance_documents(id),
    created_by     text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    decided_by     text,
    decided_as     text CHECK (decided_as IN ('holder', 'delegate')),
    decided_at     timestamptz,
    decision_note  text
);
CREATE UNIQUE INDEX bill_matches_reference_idx ON bill_matches (tenant_id, vendor_id, lower(reference)) WHERE status <> 'cancelled';

CREATE FUNCTION supply_record_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% records are kept as they are', TG_TABLE_NAME;
END $$;
CREATE TRIGGER goods_receipts_guard BEFORE UPDATE OR DELETE ON goods_receipts FOR EACH ROW EXECUTE FUNCTION supply_record_guard();
CREATE TRIGGER stock_moves_guard BEFORE UPDATE OR DELETE ON stock_moves FOR EACH ROW EXECUTE FUNCTION supply_record_guard();
CREATE TRIGGER material_issues_guard BEFORE UPDATE OR DELETE ON material_issues FOR EACH ROW EXECUTE FUNCTION supply_record_guard();

CREATE FUNCTION bill_match_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'bill matches are kept for the record';
    END IF;
    IF OLD.status <> 'held' OR NEW.lines <> OLD.lines OR NEW.taxable <> OLD.taxable OR NEW.reference <> OLD.reference THEN
        RAISE EXCEPTION 'only a held bill can be released or cancelled, and its figures cannot change';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER bill_matches_guard BEFORE UPDATE OR DELETE ON bill_matches FOR EACH ROW EXECUTE FUNCTION bill_match_guard();

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['goods_receipts', 'stock_moves', 'material_issues', 'bill_matches'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)::uuid) '
                       'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true)::uuid)', t);
    END LOOP;
END $$;
GRANT SELECT, INSERT ON goods_receipts, stock_moves, material_issues TO enersynvra_app;
GRANT SELECT, INSERT, UPDATE ON bill_matches TO enersynvra_app;

-- Delivery challans and photos can be attached to a goods receipt.
ALTER TABLE record_attachments DROP CONSTRAINT IF EXISTS record_attachments_entity_type_check;
ALTER TABLE record_attachments ADD CONSTRAINT record_attachments_entity_type_check
    CHECK (entity_type IN ('lead', 'opportunity', 'survey', 'vendor', 'goods_receipt'));
ALTER TABLE record_comments DROP CONSTRAINT IF EXISTS record_comments_entity_type_check;
ALTER TABLE record_comments ADD CONSTRAINT record_comments_entity_type_check
    CHECK (entity_type IN ('lead', 'opportunity', 'survey', 'vendor', 'goods_receipt'));
