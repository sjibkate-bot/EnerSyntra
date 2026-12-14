-- Customer billing address, and Bill to / Ship to / freight on quotations.
ALTER TABLE parties ADD COLUMN billing_address text;

-- Snapshots at quotation time, so a printed proposal never changes after approval.
ALTER TABLE quotations ADD COLUMN bill_to jsonb;
ALTER TABLE quotations ADD COLUMN ship_to jsonb;
ALTER TABLE quotations ADD COLUMN freight jsonb;

-- Approved quotations stay locked, including the new fields.
CREATE OR REPLACE FUNCTION quotation_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'quotations are kept for the record: create a new revision instead';
    END IF;
    IF OLD.status IN ('approved', 'superseded') THEN
        IF NOT (OLD.status = 'approved' AND NEW.status = 'superseded'
                AND NEW.lines = OLD.lines AND NEW.totals = OLD.totals AND NEW.gst_rate = OLD.gst_rate
                AND NEW.payment_terms = OLD.payment_terms AND NEW.revision = OLD.revision
                AND NEW.bill_to IS NOT DISTINCT FROM OLD.bill_to AND NEW.ship_to IS NOT DISTINCT FROM OLD.ship_to
                AND NEW.freight IS NOT DISTINCT FROM OLD.freight
                AND NEW.approved_by IS NOT DISTINCT FROM OLD.approved_by) THEN
            RAISE EXCEPTION 'approved quotations are locked: create a new revision instead';
        END IF;
    END IF;
    RETURN NEW;
END $$;
