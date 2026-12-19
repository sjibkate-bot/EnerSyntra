-- Lines on a project purchase order that were not on the project's materials list.
--
-- Purchase can add such a line to an order with a reason; it carries no budget, so approvers see it as unbudgeted.
-- When the order is approved the line joins the project's materials list, marked as coming from that order.

ALTER TABLE project_materials DROP CONSTRAINT IF EXISTS project_materials_source_check;
ALTER TABLE project_materials ADD CONSTRAINT project_materials_source_check CHECK (source IN ('bom', 'request', 'order'));
ALTER TABLE project_materials ADD COLUMN order_id uuid REFERENCES purchase_orders(id);
ALTER TABLE project_materials ADD CONSTRAINT project_materials_order_check CHECK ((source = 'order') = (order_id IS NOT NULL));
