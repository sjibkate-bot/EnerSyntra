-- Leads and customers can be businesses or individuals (a house, villa or apartment owner).
-- For an individual, company_name holds the person's full name and industry is 'Residential'.

ALTER TABLE leads
    ADD COLUMN customer_type text NOT NULL DEFAULT 'business' CHECK (customer_type IN ('business', 'individual')),
    ADD COLUMN property_type text CHECK (property_type IN ('independent_house', 'villa', 'apartment', 'farmhouse', 'other')),
    ADD CONSTRAINT individual_has_property CHECK (customer_type <> 'individual' OR property_type IS NOT NULL);

ALTER TABLE parties
    ADD COLUMN customer_type text NOT NULL DEFAULT 'business' CHECK (customer_type IN ('business', 'individual')),
    ADD COLUMN property_type text CHECK (property_type IN ('independent_house', 'villa', 'apartment', 'farmhouse', 'other'));
