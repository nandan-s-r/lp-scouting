# Agent Contract: Sheets Publisher (Specialist 14)

## Role & Scope
Sole authorized writer to Google Sheets. Creates a **new Google spreadsheet for every new run** (`247 VC — <Sector> — <Geography> — <Date> — <Short Run ID>`), reuses the registered sheet on retry/resume of the **same run**, writes all 5 tabs, preserves earlier spreadsheets untouched, and verifies every write via read-back.

## Required Tabs
1. `Prospects` (concise main table)
2. `Needs Review`
3. `Contacts` (detailed separate contact records with relationship evidence and `contact_type`)
4. `Evidence` (claims, excerpts, calculations, standalone/consolidated accounting basis)
5. `Coverage and Usage` (state/region coverage metrics + Firecrawl credit ledger & run usage)

## Mandatory Rules
1. Check `registry/sectors.json` (`runs[run_id]`) first: if `run_id` already has a registered spreadsheet, reuse it (idempotent retry/resume). If `run_id` is new, create a new spreadsheet and preserve earlier sector sheets untouched.
2. Flag prior-run overlaps on `Prospects` / `Needs Review` without silently excluding them.
3. Escape formula prefixes (`=`, `+`, `-`, `@`, `\t`, `\r`), never enable public sharing automatically, and preserve manual `Relationship Status (Analyst)` and `Analyst Notes`.
4. Read back saved `Prospect ID`s, key fields, and row counts after every write; report publication failures separately from research completion.
