-- An approved purchase order can be closed when the vendor cannot deliver: in full when nothing was received,
-- or short when part was. What was received stays, the rest is released back to the materials list and the budget.
ALTER TABLE purchase_orders DROP CONSTRAINT purchase_orders_status_check,
    ADD CONSTRAINT purchase_orders_status_check CHECK (status IN ('draft', 'pending_approval', 'approved', 'closed', 'cancelled'));
ALTER TABLE purchase_orders
    ADD COLUMN closed_lines   jsonb,            -- [{material_id, received}] at closing
    ADD COLUMN closed_by      text,
    ADD COLUMN closed_at      timestamptz,
    ADD COLUMN close_reason   text,
    ADD COLUMN released_value numeric(18, 2);

CREATE OR REPLACE FUNCTION purchase_order_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'purchase orders are kept for the record: cancel a draft instead';
    END IF;
    IF OLD.status = 'approved' AND NEW.status = 'closed' AND NEW.lines = OLD.lines AND NEW.vendor_id = OLD.vendor_id
       AND NEW.total = OLD.total AND NEW.taxable = OLD.taxable AND NEW.closed_lines IS NOT NULL AND NEW.close_reason IS NOT NULL THEN
        RETURN NEW;
    END IF;
    IF OLD.status IN ('approved', 'closed', 'cancelled') THEN
        RAISE EXCEPTION 'an approved, closed or cancelled purchase order cannot be changed';
    END IF;
    IF OLD.status = 'pending_approval' AND NEW.status = 'pending_approval'
       AND (NEW.lines <> OLD.lines OR NEW.vendor_id <> OLD.vendor_id OR NEW.total <> OLD.total) THEN
        RAISE EXCEPTION 'a purchase order waiting for approval cannot be edited';
    END IF;
    RETURN NEW;
END $$;
