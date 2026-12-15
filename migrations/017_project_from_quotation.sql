-- A project is created from the approved quotation it was won on, so contract value, budget, capacity and
-- billing milestones all come from the same record. Older projects have no quotation.
ALTER TABLE projects
    ADD COLUMN opportunity_id uuid REFERENCES opportunities(id),
    ADD COLUMN quotation_id   uuid REFERENCES quotations(id);
CREATE UNIQUE INDEX projects_quotation_uq ON projects (quotation_id) WHERE quotation_id IS NOT NULL;
CREATE UNIQUE INDEX projects_opportunity_uq ON projects (opportunity_id) WHERE opportunity_id IS NOT NULL;
