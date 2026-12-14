-- Each survey keeps the checklist it was scheduled with, plus a note per point (for example why the answer is No).
ALTER TABLE site_surveys ADD COLUMN checklist_spec jsonb;
ALTER TABLE site_surveys ADD COLUMN checklist_notes jsonb NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE settings_audit DROP CONSTRAINT IF EXISTS settings_audit_area_check;
ALTER TABLE settings_audit ADD CONSTRAINT settings_audit_area_check
    CHECK (area IN ('users', 'roles', 'company', 'sales', 'quotations', 'approvers', 'engineering'));
