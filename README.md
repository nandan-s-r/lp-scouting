# 247 VC — LP Scouting System (Antigravity IDE, Policy v2.0.0)

An Antigravity IDE-based **Limited Partner (LP) discovery, evidence verification, and Google Sheets publishing system** for **Nandan S R (Analyst, 247 VC)**.

> **Scope:** Strictly India-focused LP scouting (prioritizing lesser-known business promoters, industrial families, traditional-business owners, wealthy individuals, exited founders, family offices, and corporate leads). **No startup deal sourcing.**

---

## Core Policy v2.0.0 Rules

- **₹150 Crore Qualification Rule:** Prospects qualify via EITHER individual/family net worth **> ₹150 crore** OR owned/controlled company net assets **> ₹150 crore** (never revenue, turnover, gross assets, project cost, funding raised, market cap, or valuation). Passing the threshold does not prove willingness, liquidity, eligibility, or ₹1 Cr commitment ability.
- **Discovery Priority & Coverage:** Systematic `Region → State → Industrial cluster/district → Business → Owner/family → Potential investing entity → Contact route`, prioritizing regional associations, chambers, member/exhibitor directories, clusters, export councils, and filings.
- **Contact Fallbacks (`Contacts` Tab):** 6-level relevance hierarchy stored separately with role, `contact_type`, and explicit relationship evidence (statutory filing CS emails are never mislabeled as promoter personal emails).
- **New Google Spreadsheet Every Run:** Title `247 VC — <Sector> — <Geography> — <Date> — <Short Run ID>` with 5 tabs (`Prospects`, `Needs Review`, `Contacts`, `Evidence`, `Coverage and Usage`). Retry/resume of the **same run** reuses its sheet; earlier sheets stay untouched and prior-run overlaps are flagged.
- **Firecrawl Monthly Credit Ceiling:** **1,100 credits/month** ceiling tracked in `registry/credit_ledger.json`, with shared cross-run caching, in-flight request coalescing, and conservative per-run caps.

---

## Setup & CLI Commands

1. **Firecrawl MCP:** Configure `firecrawl` in `C:\Users\srnan\.gemini\config\mcp_config.json` using [mcp_config.example.json](file:///c:/Users/srnan/OneDrive/Desktop/LP/integrations/mcp_config.example.json) (Streamable HTTP OAuth) or `npx -y firecrawl-mcp`. Never store API keys in tracked files.
2. **Google Sheets (`gsheets` plugin):** Already installed & authenticated (`srnandan.44@gmail.com`).

```powershell
# Probe live connectivity, context, sources, and credit ledger
python -m harness.cli preflight --workspace .

# Persist approved per-run credit limits
python -m harness.cli set-limits --max-searches 8 --max-pages 20 --max-credits 120 --monthly-reserve 250

# Inspect monthly Firecrawl credit ledger or reconcile with provider balance
python -m harness.cli credit-status --workspace .
python -m harness.cli reconcile-credits --remaining-credits 1100

# Initialize, inspect coverage, validate, and summarize a run
python -m harness.cli init-run --sector "Automotive" --prompt "Scout automotive LP prospects across India" --max-searches 8 --max-pages 20 --max-credits 120
python -m harness.cli validate-run --run-id <run_id>
python -m harness.cli coverage --run-id <run_id>
python -m harness.cli summary --run-id <run_id>

# Run validation test suite
python -m pytest tests/test_lp_system.py -v
```
