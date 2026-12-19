-- Item master: items the company maintains itself, for solar, water treatment and control panels.
--
-- Categories: a standard set in the application (solar, water, panels, common) plus the company's own. The fixed list
-- of seven solar categories is lifted from items and materials lists; the application checks a category is known.
-- Each item says how it is accounted for (stocked, consumable, service), its tax (HSN or SAC code and GST rate), units,
-- serial tracking, reorder level, lead time and approved makes. Items in use are retired, never deleted; every change
-- is logged.

ALTER TABLE items DROP CONSTRAINT IF EXISTS items_category_check;
ALTER TABLE project_materials DROP CONSTRAINT IF EXISTS project_materials_category_check;

ALTER TABLE items
    ADD COLUMN description      text NOT NULL DEFAULT '',
    ADD COLUMN spec             text NOT NULL DEFAULT '',
    ADD COLUMN hsn              text NOT NULL DEFAULT '',
    ADD COLUMN gst_rate         numeric(5, 2) NOT NULL DEFAULT 18 CHECK (gst_rate >= 0 AND gst_rate <= 40),
    ADD COLUMN item_type        text NOT NULL DEFAULT 'stock' CHECK (item_type IN ('stock', 'consumable', 'service')),
    ADD COLUMN serial_tracked   boolean NOT NULL DEFAULT false,
    ADD COLUMN purchase_unit    text NOT NULL DEFAULT '',
    ADD COLUMN purchase_factor  numeric(14, 3) NOT NULL DEFAULT 1 CHECK (purchase_factor > 0),
    ADD COLUMN reorder_level    numeric(14, 3) NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
    ADD COLUMN lead_time_days   integer NOT NULL DEFAULT 0 CHECK (lead_time_days BETWEEN 0 AND 365),
    ADD COLUMN makes            jsonb NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN created_at       timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN updated_at       timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN updated_by       text;

-- What existing items already were.
UPDATE items SET item_type = 'service' WHERE category = 'service';
UPDATE items SET serial_tracked = true WHERE category IN ('inverter', 'battery');

-- The company's own categories, beside the standard ones.
CREATE TABLE item_categories (
    tenant_id       uuid NOT NULL REFERENCES tenants(id),
    key             text NOT NULL CHECK (key ~ '^[a-z][a-z0-9_]{1,30}$'),
    label           text NOT NULL,
    industry        text NOT NULL CHECK (industry IN ('solar', 'water', 'panels', 'common')),
    default_type    text NOT NULL DEFAULT 'stock' CHECK (default_type IN ('stock', 'consumable', 'service')),
    serial_default  boolean NOT NULL DEFAULT false,
    created_by      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, key)
);

-- Every change to an item: who, when, and each field from and to.
CREATE TABLE item_changes (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    item_code   text NOT NULL,
    action      text NOT NULL CHECK (action IN ('created', 'changed', 'retired', 'restored', 'imported')),
    changes     jsonb NOT NULL DEFAULT '{}'::jsonb,
    changed_by  text NOT NULL,
    changed_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX item_changes_item_idx ON item_changes (tenant_id, item_code, changed_at DESC);
CREATE TRIGGER item_changes_guard BEFORE UPDATE OR DELETE ON item_changes FOR EACH ROW EXECUTE FUNCTION supply_record_guard();

-- Items are never deleted: retire them instead, so orders, receipts and designs that used them still read.
CREATE FUNCTION item_no_delete() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'items are retired, not deleted';
END $$;
CREATE TRIGGER items_no_delete BEFORE DELETE ON items FOR EACH ROW EXECUTE FUNCTION item_no_delete();

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['item_categories', 'item_changes'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)::uuid) '
                       'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true)::uuid)', t);
    END LOOP;
END $$;
GRANT SELECT, INSERT ON item_categories, item_changes TO enersynvra_app;
GRANT SELECT, INSERT, UPDATE ON items TO enersynvra_app;

-- An order's GST rate is now the rate of its largest part by value; items can be at any rate up to 40%.
ALTER TABLE purchase_orders DROP CONSTRAINT IF EXISTS purchase_orders_gst_rate_check;
ALTER TABLE purchase_orders ADD CONSTRAINT purchase_orders_gst_rate_check CHECK (gst_rate >= 0 AND gst_rate <= 40);

-- A supplier invoice with items at different GST rates is recorded in Finance as one bill per rate.
ALTER TABLE bill_matches ADD COLUMN bill_ids jsonb NOT NULL DEFAULT '[]'::jsonb;
