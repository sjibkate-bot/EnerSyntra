-- Finance documents: customer invoices and receipts, vendor bills and supplier payments.
-- Every document posts through the posting engine (one journal per document, keyed by the
-- document id so a retry never posts twice). Payments are allocated to invoices or bills;
-- what is still owed is the document total less its allocations.

CREATE TABLE vendors (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    name        text NOT NULL CHECK (length(trim(name)) >= 2),
    gstin       text,
    city        text NOT NULL DEFAULT '',
    category    text NOT NULL DEFAULT 'Materials',
    payment_days integer NOT NULL DEFAULT 30 CHECK (payment_days BETWEEN 0 AND 365),
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX vendors_name_uq ON vendors (tenant_id, lower(name));

CREATE TABLE finance_documents (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    uuid NOT NULL REFERENCES tenants(id),
    company      text NOT NULL,
    doc_type     text NOT NULL CHECK (doc_type IN ('customer_invoice', 'customer_receipt', 'customer_advance',
                                                   'vendor_bill', 'supplier_payment')),
    number       text NOT NULL,
    doc_date     date NOT NULL,
    due_date     date,
    party_id     uuid REFERENCES parties(id),
    vendor_id    uuid REFERENCES vendors(id),
    project_code text,
    bill_kind    text CHECK (bill_kind IN ('goods', 'service')),
    description  text NOT NULL DEFAULT '',
    reference    text NOT NULL DEFAULT '',
    taxable      numeric(18, 2) NOT NULL DEFAULT 0 CHECK (taxable >= 0),
    gst          numeric(18, 2) NOT NULL DEFAULT 0 CHECK (gst >= 0),
    tds          numeric(18, 2) NOT NULL DEFAULT 0 CHECK (tds >= 0),
    total        numeric(18, 2) NOT NULL CHECK (total > 0),
    journal_id   text NOT NULL,
    created_by   text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    CHECK ((doc_type IN ('customer_invoice', 'customer_receipt', 'customer_advance')) = (party_id IS NOT NULL)),
    CHECK ((doc_type IN ('vendor_bill', 'supplier_payment')) = (vendor_id IS NOT NULL)),
    UNIQUE (tenant_id, company, number)
);
CREATE INDEX finance_documents_type_idx ON finance_documents (tenant_id, doc_type, doc_date DESC);

-- Which payment (or advance) settles which invoice or bill, and by how much.
CREATE TABLE finance_allocations (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    payment_id  uuid NOT NULL REFERENCES finance_documents(id),
    target_id   uuid NOT NULL REFERENCES finance_documents(id),
    amount      numeric(18, 2) NOT NULL CHECK (amount > 0),
    journal_id  text,          -- set when applying an advance posts its own journal
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (payment_id <> target_id)
);
CREATE INDEX finance_allocations_target_idx ON finance_allocations (tenant_id, target_id);

CREATE TABLE document_counters (
    tenant_id  uuid NOT NULL,
    prefix     text NOT NULL,
    last_no    integer NOT NULL DEFAULT 0,
    PRIMARY KEY (tenant_id, prefix)
);

-- Posted documents and allocations are part of the books: never edited or deleted.
CREATE TRIGGER finance_documents_immutable BEFORE UPDATE OR DELETE ON finance_documents
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER finance_allocations_immutable BEFORE UPDATE OR DELETE ON finance_allocations
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['vendors', 'finance_documents', 'finance_allocations', 'document_counters'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)::uuid) '
            'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true)::uuid)', t);
    END LOOP;
END $$;

GRANT SELECT, INSERT, UPDATE ON vendors TO enersynvra_app;
GRANT SELECT, INSERT ON finance_documents, finance_allocations TO enersynvra_app;
GRANT SELECT, INSERT, UPDATE ON document_counters TO enersynvra_app;
