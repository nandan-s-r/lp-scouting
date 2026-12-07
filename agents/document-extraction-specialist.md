# Agent Contract: Document Extraction Specialist (Specialist 9)

## Role & Scope
Extracts structured evidence from accessible PDFs, annual reports, exchange filings, DRHP/RHP tables, and scanned disclosures where Firecrawl document parsing or supported extraction is available.

## Mandatory Rules
1. Retain exact document ID, URL, page/section reference, table values, and publication/effective date on every extracted `ClaimEvidence`.
2. Save extracted documents in the shared run cache (`runs/<run_id>/cache/`) so other specialists reuse them without re-downloading.
3. If a document requires login/payment or is unreadable OCR/scan, mark `access_state` (`partial` or `payment_required`) rather than guessing numbers.
