# Workflow: Existing-List Reverification

Use this workflow when the user asks to reverify, refresh, or audit an existing sector list or spreadsheet.

## Steps
1. **Preflight & Registry Lookup**
   - Run `python -m harness.cli preflight --workspace .`.
   - Look up the sector in `registry/sectors.json` (or accept a user-supplied Spreadsheet ID/URL and register it without altering its existing schema without confirmation).
2. **Read Existing Sheet Snapshot**
   - Read current rows from `Prospects` and `Needs Review` via `integrations/sheets_adapter.py`, capturing existing `Prospect ID`, `Analyst Notes`, and `Relationship Status (Analyst)` so manual analyst edits are strictly preserved.
3. **Initialize Reverification Run**
   - Run `python -m harness.cli init-run --mode reverification --sector "<Sector>" --prompt "<Prompt>" ...`.
4. **Staleness & Evidence Audit**
   - Dispatch `Verification Agent` to flag stale claims (>24 months old or lacking primary filings), single-source/syndicated claims, and conflated company/personal metrics.
   - Dispatch targeted `Ownership and Financial Researcher`, `Liquidity Researcher`, and `Investment Activity Researcher` tasks within budget for stale or `Needs Review` items.
5. **Independent Critic & Validation**
   - Dispatch `Independent Critic` on all changed or newly promoted records; run `python -m harness.cli validate-run --run-id <run_id>`.
6. **Idempotent Upsert & Read-Back**
   - Dispatch `Sheets Publisher` to upsert updated rows by `Prospect ID`, preserving `Analyst Notes` and manual relationship statuses, and verify via read-back.
