# 247 VC — LP Scouting System Instructions (Policy v2.0.0)

This workspace is an Antigravity IDE-based **Limited Partner (LP) scouting and fundraising research system** for **247 VC** (Nandan S R, Analyst).

## 1. Strict Scope, Priority & Public-Web Policy
- **LP Scouting Only:** Discover and verify wealthy individuals, promoters, business/industrial families, traditional-business owners, founders with documented liquidity, family offices, family investment vehicles, and potential corporate investment leads across India.
- **Lesser-Known Prospects Priority:** Prioritize lesser-known regional/industrial promoters and traditional-business owners discovered via regional associations, chambers, member/exhibitor directories, clusters, export councils, regional press, and filings over famous billionaire lists.
- **Systematic Geography Hierarchy:** `Region → State → Industrial cluster/district → Business → Owner/family → Potential investing entity → Contact route`.
- **₹150 Crore Qualification Rule:** Prospect qualifies via EITHER individual/family net worth **> ₹150 crore** OR owned/controlled company net assets **> ₹150 crore** (explicit `capital_qualification` record; never substitute revenue, turnover, gross assets, project cost, funding raised, market cap, or valuation).
- **Public Web Only & Dual Runtime (IDE + Orbit Render Web Platform):** Use openly accessible public internet sources via **Firecrawl MCP** / connected public-web providers (`Firecrawl`, `Tavily`, `Spider`, `Hyperbrowser`); never assume paid Crunchbase, Tracxn, or MCA subscriptions. Supports both Antigravity IDE (`python lp.py`) and the user-authorized **Orbit** full-stack web platform (`orbit/`, deployable on Render).

## 2. Mandatory Context Loading & Live Pre-Flight
Load in order before any run:
1. `context/config.json` (Policy v2.0.0 facts, ₹150 Cr rule, 1,100 monthly credit ceiling, `unset` parameters)
2. `context/FUND.md` & `context/RESEARCH_RULES.md`
3. `context/USER_PREFERENCES.md` & `context/OPEN_QUESTIONS.md`
4. `registry/sectors.json`, `registry/entities.json`, `registry/sources.json`, and `registry/credit_ledger.json`

Run `python -m harness.cli preflight --workspace .` to **probe live runtime connectivity**.
- If `approved_per_run_credit_cap` is `unset`, propose a conservative per-run allowance and monthly reserve (against the 1,100 monthly ceiling) and persist once approved via `python -m harness.cli set-limits ...`.
- If Firecrawl MCP is disconnected in this session, stop before live web collection and report the exact blocker without storing secrets.

## 3. Hierarchical Multi-Agent Architecture (Lead + 3 Coordinators + 14 Specialists)
- **Lead Orchestrator** (`agents/lead-orchestrator.md`): Owns assignment, task graph, credit ledger, checkpoints, and final handover.
- **A. Discovery Coordinator** (`agents/discovery-coordinator.md`): `industry-cluster-scout`, `promoter-family-scout`, `family-office-allocator-scout`, `exit-liquidity-scout`, `vc-lp-reverse-engineer`.
- **B. Evidence Coordinator** (`agents/evidence-coordinator.md`): `corporate-identity-mca-researcher`, `ownership-financial-researcher`, `investment-activity-researcher`, `professional-profile-contact-researcher`, `document-extraction-specialist`.
- **C. Quality & Delivery Coordinator** (`agents/quality-delivery-coordinator.md`): `entity-resolution-specialist`, `verification-specialist`, `independent-critic`, `prioritization-specialist`, `sheets-publisher`.

## 4. Parallel Execution, Batches & Barriers
Execute bounded parallel subagents via Antigravity's `run_workflow` (`workflows/sector_scouting_workflow.py`) or `define_subagent` + `invoke_subagent`. Never claim parallel execution if run sequentially in one context.

`Intake & Connectivity -> Research Plan & State/Region Coverage -> Pass 1 Parallel Discovery -> Pass 2 Entity Resolution -> Pass 3 Parallel Enrichment -> Pass 4 Verification & Critic -> Pass 5 Prioritization & Google Sheets Publication + Read-Back`

Enforce `RunStateStore` barriers:
- Coordinators cannot complete while child tasks are active.
- Verification cannot start before required batch enrichment tasks finish.
- Blocked sources (`login_required`, `payment_required`, `captcha_required`, `blocked`) route to fallbacks in `registry/sources.json` without stalling unrelated prospects.

## 5. Google Sheets, Contacts & Security Rules
- **New Spreadsheet Every Run:** Every genuinely new run receives a new Google spreadsheet (`247 VC — <Sector> — <Geography> — <Date> — <Short Run ID>`) with tabs `Prospects`, `Needs Review`, `Contacts`, `Evidence`, and `Coverage and Usage`. Retrying/resuming the **same run** reuses its registered sheet. Preserve earlier sheets and flag cross-run overlaps.
- **Contact Hierarchy:** Use the 6-level fallback order (`contacts/` + `Contacts` tab); never attribute statutory filing / CS emails to promoters directly, never infer closeness from shared surnames, never guess contact info or send outreach.
- **Sheets Publisher Only:** Escape formula prefixes (`=`, `+`, `-`, `@`, `\t`, `\r`), preserve `Relationship Status (Analyst)` and `Analyst Notes`, verify every write via read-back, and never auto-mark `Contacted`, `Interested`, `In diligence`, `Qualified LP`, or `Committed`.
