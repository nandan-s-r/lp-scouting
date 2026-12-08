---
name: lp-scouting
description: >-
  Run, resume, reverify, expand, or enrich 247 VC LP scouting assignments in India
  using the workspace context, multi-agent contracts, Firecrawl MCP bindings,
  and Google Sheets verification pipeline.
---

# 247 VC LP Scouting Runbook

Activate this skill whenever the user asks to scout LPs in a sector, resume an interrupted run, reverify an existing sector list, expand discovery, or verify/enrich ownership, liquidity, or contact routes.

## Step 1: Preflight & Context Check
1. Read `context/FUND.md`, `context/RESEARCH_RULES.md`, `context/USER_PREFERENCES.md`, and `context/OPEN_QUESTIONS.md`.
2. Run (or open the interactive terminal via `python lp.py`):
   ```powershell
   python -m harness.cli preflight --workspace .
   ```
3. Inspect currently available MCP / plugin tools in the session:
   - Check for `firecrawl_*` tools (`firecrawl_search`, `firecrawl_scrape`, `firecrawl_map`, `firecrawl_crawl`, etc.).
   - Check for Google Sheets / Drive tools or `gsheets` plugin account via `list_plugin_accounts`.
4. If required connections or run caps (`research_budget_and_credit_cap`, `target_prospects_per_run`) are `unset`, batch concise questions for the user before starting live external calls.

## Step 2: Select Workflow
- **New sector scouting:** Follow [workflows/sector_scouting.md](../../../workflows/sector_scouting.md)
- **Existing-list reverification:** Follow [workflows/existing_list_reverification.md](../../../workflows/existing_list_reverification.md)
- **Additional discovery in existing sector:** Follow [workflows/additional_discovery.md](../../../workflows/additional_discovery.md)
- **Contact enrichment (authorized/public only):** Follow [workflows/contact_enrichment.md](../../../workflows/contact_enrichment.md)

## Step 3: Initialize or Resume Run State
- New run:
  ```powershell
  python -m harness.cli init-run --sector "<Sector>" --prompt "<User request>" --max-pages <N> --max-searches <M>
  ```
- Resume existing run:
  ```powershell
  python -m harness.cli resume-run --run-id <run_id>
  ```

## Step 4: Dispatch Agents & Enforce Gates
- Dispatch specialist roles (`agents/*.md`) using `define_subagent` / `invoke_subagent` or `run_workflow` (`workflows/sector_scouting_workflow.py`).
- Record every task transition (`claim-task`, `complete-task`, `fail-task`) and validate all candidate, entity, and claim records with `python -m harness.cli validate-run --run-id <run_id>`.
- Run `Independent Critic` and `Verification Agent` before `Sheets Publisher`.

## Step 5: Publish & Verify Read-Back
- Check `registry/sectors.json` for an existing sector spreadsheet before creating a new one (`247 VC — <Sector> — LP Scouting`).
- Execute `Sheets Publisher` to upsert sanitized rows while preserving analyst notes and relationship statuses, then run read-back verification (`python -m harness.cli verify-publish --run-id <run_id>`).
- Never report success without verified read-back counts and IDs.
