# Workflow: Sector Scouting (India, Policy v2.0.0)

1. **Context & Live Preflight**
   - Load `context/config.json`, `context/FUND.md`, `context/RESEARCH_RULES.md`, `context/USER_PREFERENCES.md`, `context/OPEN_QUESTIONS.md`, `registry/sectors.json`, `registry/sources.json`, and `registry/credit_ledger.json`.
   - Run `python -m harness.cli preflight --workspace .`.
   - If Firecrawl MCP is disconnected or `approved_per_run_credit_cap` is `unset`, ask concise blocking setup/approval questions before live web collection.

2. **Initialize Run & State/Region Coverage Plan**
   - Run `python -m harness.cli init-run --sector "<Sector>" --prompt "<Prompt>" ...`.
   - Each new run gets a new Google spreadsheet title (`247 VC — <Sector> — <Geography> — <Date> — <Short Run ID>`).
   - `Discovery Coordinator` builds `runs/<run_id>/coverage.json` across `Region → State → Industrial cluster/district`, assigning bounded `budget_cap_share` per region so one state cannot consume the entire run allowance.

3. **Pass 1 — Parallel Discovery (Lesser-Known Priority)**
   - Dispatch parallel regional/cluster scouts (`industry-cluster-scout`, `promoter-family-scout`, `family-office-allocator-scout`, `exit-liquidity-scout`) prioritizing regional associations, chambers, member/exhibitor directories, export councils, regional press, and filings.

4. **Pass 2 — Entity Resolution & Cross-Run Overlap Check**
   - Run `Entity Resolution Specialist` (`python -m harness.cli dedup-check --run-id <run_id>`) to merge aliases, protect namesakes, and flag overlaps with earlier runs without silently excluding them.

5. **Pass 3 — Parallel Evidence Enrichment (Per Batch)**
   - Dispatch `corporate-identity-mca-researcher`, `ownership-financial-researcher` (evaluating the **> ₹150 crore** net worth or company net assets qualification rule), `exit-liquidity-scout`, `investment-activity-researcher`, and `professional-profile-contact-researcher` (6-level fallback order into `runs/<run_id>/contacts/`) concurrently per prospect batch.
   - Reuse cached documents across agents and runs; route around restricted sources via `SourceRegistry`.

6. **Pass 4 & Pass 5 — Verification, Independent Critic, Prioritization & Sheets Publication**
   - Run `verification-specialist` -> `independent-critic` (bounded follow-ups max 2 loops) -> `prioritization-specialist` -> `python -m harness.cli validate-run --run-id <run_id>`.
   - `sheets-publisher` creates the run's new spreadsheet (or reuses the same run's registered sheet on retry/resume), writes `Prospects`, `Needs Review`, `Contacts`, `Evidence`, and `Coverage and Usage`, and verifies via mandatory read-back.
