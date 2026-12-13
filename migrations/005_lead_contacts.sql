-- Contact log: every call, visit or meeting with a lead is recorded in the record's
-- history with how the customer was reached and what was discussed. Like comments,
-- contact entries can never be edited or deleted (record_comments_immutable).

ALTER TABLE record_comments DROP CONSTRAINT record_comments_kind_check;
ALTER TABLE record_comments ADD CONSTRAINT record_comments_kind_check
    CHECK (kind IN ('comment', 'change', 'file', 'contact'));

ALTER TABLE record_comments ADD COLUMN contact_channel text
    CHECK (contact_channel IN ('call', 'visit', 'meeting', 'whatsapp', 'email'));
ALTER TABLE record_comments ADD COLUMN follow_up_on date;
-- A contact entry always says how the customer was reached; other entries never do.
ALTER TABLE record_comments ADD CONSTRAINT record_comments_contact_channel
    CHECK ((kind = 'contact') = (contact_channel IS NOT NULL));

ALTER TABLE leads ADD COLUMN last_contacted_at timestamptz;
ALTER TABLE leads ADD COLUMN next_follow_up_on date;
