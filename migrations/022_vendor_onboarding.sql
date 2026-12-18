-- Vendor onboarding: tax and MSME details, bank account, payment terms, and documents attached to the vendor.
-- The Purchase head approves a vendor only once the required documents are attached. Payment terms set on the
-- vendor are the default on every new purchase order, which keeps its own copy.

ALTER TABLE vendors
    ADD COLUMN pan                  text,
    ADD COLUMN msme_category        text CHECK (msme_category IN ('micro', 'small', 'medium')),
    ADD COLUMN udyam_number         text,
    ADD COLUMN msme_trader          boolean NOT NULL DEFAULT false,
    ADD COLUMN payment_terms        text NOT NULL DEFAULT '',
    ADD COLUMN bank_account_name    text NOT NULL DEFAULT '',
    ADD COLUMN bank_name            text NOT NULL DEFAULT '',
    ADD COLUMN bank_account_number  text NOT NULL DEFAULT '',
    ADD COLUMN bank_ifsc            text NOT NULL DEFAULT '',
    ADD COLUMN bank_branch          text NOT NULL DEFAULT '',
    ADD CONSTRAINT vendors_udyam_with_category CHECK ((msme_category IS NULL) = (udyam_number IS NULL));

ALTER TABLE purchase_orders
    ADD COLUMN payment_terms text NOT NULL DEFAULT '',
    ADD COLUMN payment_days  integer CHECK (payment_days BETWEEN 0 AND 365);

-- Documents and the change log can be kept on a vendor, like on leads and surveys.
ALTER TABLE record_attachments DROP CONSTRAINT IF EXISTS record_attachments_entity_type_check;
ALTER TABLE record_attachments ADD CONSTRAINT record_attachments_entity_type_check
    CHECK (entity_type IN ('lead', 'opportunity', 'survey', 'vendor'));
ALTER TABLE record_comments DROP CONSTRAINT IF EXISTS record_comments_entity_type_check;
ALTER TABLE record_comments ADD CONSTRAINT record_comments_entity_type_check
    CHECK (entity_type IN ('lead', 'opportunity', 'survey', 'vendor'));
ALTER TABLE record_attachments DROP CONSTRAINT IF EXISTS record_attachments_category_check;
ALTER TABLE record_attachments ADD CONSTRAINT record_attachments_category_check
    CHECK (category IN ('electricity_bill', 'site_photo', 'site_video', 'other',
                        'gst_certificate', 'pan_card', 'cancelled_cheque', 'msme_certificate'));
