# Workflow: Additional Discovery in Previously Researched Sector (Policy v2.0.0)

Use this workflow when running a new scouting pass in a previously researched sector (e.g., expanding to uncovered states or Tier-2 industrial clusters).

1. **Preflight & Prior-Run Lookup**
   - Run `python -m harness.cli preflight --workspace .` and inspect earlier runs in `registry/sectors.json` (`sectors[norm].run_ids`) without modifying prior spreadsheets.
2. **Initialize New Run**
   - `python -m harness.cli init-run --mode additional_discovery --sector "<Sector>" --prompt "<Prompt>"` creates a **new run ID and new Google spreadsheet** for this run.
3. **Target Uncovered Regions & Flag Overlaps**
   - Build `coverage.json` targeting uncovered states/clusters while loading `registry/entities.json` and shared Firecrawl caches (`cache/`) to avoid re-scraping identical pages.
   - Flag any previously seen prospects with `prior_run_flags` rather than silently excluding them.
4. **Enrich, Verify, Criticize, Publish & Read-Back**
   - Execute Passes 2–5 and publish to the new run's 5-tab spreadsheet with read-back verification.
