-- Freight, packing, insurance and other charges on purchase orders, with the vendor's usual terms as defaults, and
-- charges as billed on a supplier's invoice. Lead time per vendor lives in the vendor's supplies list (JSON), and the
-- promised date per order line in the order's lines (JSON).
ALTER TABLE vendors ADD COLUMN charge_terms jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE purchase_orders
    ADD COLUMN charges        jsonb NOT NULL DEFAULT '[]'::jsonb,   -- [{kind, label, basis, value, amount}]
    ADD COLUMN goods_value    numeric(18, 2),
    ADD COLUMN charges_total  numeric(18, 2) NOT NULL DEFAULT 0 CHECK (charges_total >= 0);
UPDATE purchase_orders SET goods_value = taxable;
ALTER TABLE bill_matches ADD COLUMN charges jsonb NOT NULL DEFAULT '[]'::jsonb;  -- [{kind, label, amount}]
