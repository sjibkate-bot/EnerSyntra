-- Credit notes to customers and debit notes to suppliers. Each is raised against one invoice or bill,
-- reverses part of its value with GST (and TDS) in the same proportion, and is settled against it at once.
DO $$
DECLARE c record;
BEGIN
    FOR c IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'finance_documents'::regclass AND contype = 'c'
               -- the type list and the two party/vendor checks; the milestone and GST checks name neither
               AND (pg_get_constraintdef(oid) LIKE '%customer_receipt%' OR pg_get_constraintdef(oid) LIKE '%supplier_payment%')
    LOOP
        EXECUTE format('ALTER TABLE finance_documents DROP CONSTRAINT %I', c.conname);
    END LOOP;
END $$;

ALTER TABLE finance_documents
    ADD CONSTRAINT finance_documents_doc_type_check CHECK (doc_type IN ('customer_invoice', 'customer_receipt', 'customer_advance',
        'customer_credit_note', 'vendor_bill', 'supplier_payment', 'supplier_debit_note')),
    ADD CONSTRAINT finance_documents_party_check
        CHECK ((doc_type IN ('customer_invoice', 'customer_receipt', 'customer_advance', 'customer_credit_note')) = (party_id IS NOT NULL)),
    ADD CONSTRAINT finance_documents_vendor_check
        CHECK ((doc_type IN ('vendor_bill', 'supplier_payment', 'supplier_debit_note')) = (vendor_id IS NOT NULL)),
    ADD COLUMN against_id uuid REFERENCES finance_documents(id),
    ADD COLUMN reason     text,
    ADD CONSTRAINT finance_documents_note_against
        CHECK ((doc_type IN ('customer_credit_note', 'supplier_debit_note')) = (against_id IS NOT NULL AND reason IS NOT NULL));
CREATE INDEX finance_documents_against_idx ON finance_documents (against_id) WHERE against_id IS NOT NULL;
