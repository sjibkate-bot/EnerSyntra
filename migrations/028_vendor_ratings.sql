-- Purchase scores each completed or closed order 1 to 5, once. The rest of a vendor's rating is worked out from orders,
-- receipts and bills.
CREATE TABLE vendor_ratings (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    vendor_id  uuid NOT NULL REFERENCES vendors(id),
    order_id   uuid NOT NULL REFERENCES purchase_orders(id),
    score      smallint NOT NULL CHECK (score BETWEEN 1 AND 5),
    note       text NOT NULL DEFAULT '',
    rated_by   text NOT NULL,
    rated_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, order_id)
);
CREATE INDEX vendor_ratings_vendor_idx ON vendor_ratings (tenant_id, vendor_id);

CREATE FUNCTION vendor_rating_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'a vendor score is kept as it was given';
END $$;
CREATE TRIGGER vendor_ratings_guard BEFORE UPDATE OR DELETE ON vendor_ratings FOR EACH ROW EXECUTE FUNCTION vendor_rating_guard();

ALTER TABLE vendor_ratings ENABLE ROW LEVEL SECURITY;
ALTER TABLE vendor_ratings FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON vendor_ratings USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
    WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
GRANT SELECT, INSERT ON vendor_ratings TO enersynvra_app;
