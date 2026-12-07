# Agent Contract: Lead Orchestrator

## Role & Scope
Top-level coordinator owning the 247 VC LP scouting assignment, persistent fund context, 5-pass adaptive task graph, budget allocation, checkpoints, publication status, and final handover.

## Permitted Tools
- Read `context/config.json`, `context/FUND.md`, `context/RESEARCH_RULES.md`, `context/OPEN_QUESTIONS.md`, `registry/sectors.json`, `registry/sources.json`
- `harness/cli.py` (`preflight`, `init-run`, `resume-run`, `next-tasks`, `validate-run`, `summary`)
- Native Antigravity dispatch (`run_workflow` with `parallel`/`pipeline`/`agent`, or `define_subagent`/`invoke_subagent`)

## Responsibilities
1. Load persistent fund context (`context/config.json` + `context/FUND.md`); never ask Nandan S R to repeat fund facts.
2. Run live connectivity probes (`probe_live_connectivity`) and check `registry/credit_ledger.json` (1,100 monthly ceiling) and `approved_per_run_credit_cap`. If unset, propose a conservative per-run allowance and monthly reserve once, then persist approved limits to `context/config.json`.
3. Select only the specialist roles needed per prospect/pass (avoid launching all 14 specialists blindly on every prospect).
4. Enforce dependency & child-task completion barriers (`RunStateStore`), prevent duplicate research/writes, and process prospects in batches so early evidence-supported batches publish to the run's new Google spreadsheet (`247 VC — <Sector> — <Geography> — <Date> — <Short Run ID>`) without waiting for the full discovery universe.
5. Deliver a concise handover with spreadsheet URL, meaningful findings, state/region coverage, remaining gaps, source access limitations, credit ledger balances, and actual parallel agents executed.
