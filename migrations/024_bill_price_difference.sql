-- A supplier bill that differs from the order value of the goods it covers: the difference, posted to the project.
ALTER TABLE bill_matches
    ADD COLUMN order_value       numeric(18, 2),
    ADD COLUMN price_difference  numeric(18, 2),
    ADD COLUMN difference_journal_id text;
