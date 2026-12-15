-- How GST on a supplier bill is treated: input credit claimed (the usual case), GST paid but not
-- claimable (it becomes part of the cost), or a supply with no GST: exempt, nil rated or non-GST.
ALTER TABLE finance_documents
    ADD COLUMN gst_treatment text CHECK (gst_treatment IN ('itc', 'no_itc', 'exempt', 'nil', 'non_gst')),
    ADD CONSTRAINT finance_documents_no_gst_supply CHECK (gst_treatment NOT IN ('exempt', 'nil', 'non_gst') OR gst = 0);
