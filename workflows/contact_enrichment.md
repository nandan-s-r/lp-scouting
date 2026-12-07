# Workflow: Contact Enrichment (Public & Authorized Only)

Use this workflow when the user asks to enrich missing professional contact routes or verify access paths for existing prospects.

## Hard Constraints
- **Never guess emails or phone numbers.**
- **Never bypass logins/CAPTCHAs or scrape restricted personal directories.**
- **Never send outreach.**
- Only use public corporate/family-office/filing pages or an explicitly connected, authorized contact provider.

## Steps
1. **Preflight & Target Selection**
   - Run `python -m harness.cli preflight --workspace .` and identify prospects missing `Professional LinkedIn`, `Professional Email`, `Professional Phone`, or `Contact Type / Access Route`.
2. **Initialize Enrichment Run**
   - Run `python -m harness.cli init-run --mode contact_enrichment --sector "<Sector>" --prompt "<Prompt>" ...`.
3. **Entity-Verified Contact Discovery**
   - Dispatch `Contact and Access Researcher` (`agents/contact-access-researcher.md`) with exact entity identifiers (name, company, city, DIN/role) so namesake LinkedIn profiles are rejected.
4. **Verification & Critic Check**
   - `Verification Agent` confirms every contact field links to an opened public source or authorized provider response (`ClaimEvidence` attached).
5. **Upsert & Read-Back**
   - `Sheets Publisher` updates only the contact and verification columns by `Prospect ID` (preserving all analyst notes/statuses) and verifies via read-back.
