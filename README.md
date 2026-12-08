# 247 VC — LP Scouting System (Antigravity IDE, Policy v2.0.0)

An Antigravity IDE-based **Limited Partner (LP) discovery, evidence verification, and Google Sheets publishing system** for **Nandan S R (Analyst, 247 VC)**.

> **Scope:** Strictly India-focused LP scouting (prioritizing lesser-known business promoters, industrial families, traditional-business owners, wealthy individuals, exited founders, family offices, and corporate leads). **No startup deal sourcing.**

---

## Orbit Web Platform & Render Deployment

**Orbit** (`orbit/`) is the full-stack FastAPI + PostgreSQL/SQLite web platform for team-wide LP scouting, BYOK API key management (**Google Gemini**, **Groq**, **Firecrawl**, **Tavily**, **Spider Crawl**, **Hyperbrowser**, and **Google Sheets Service Account JSON**), and live run inspection.

### Run Orbit Locally
```powershell
pip install -r requirements.txt
uvicorn orbit.app:app --reload --port 8000
# Open http://localhost:8000
```

### Deploy to Render (`render.yaml` Blueprint)
1. Push your repo to GitHub and in Render choose **New > Blueprint**, pointing to this repository (`render.yaml` provisions `orbit-lp-scouting` Web Service + `orbit-db` PostgreSQL + `ORBIT_SECRET_KEY`).
2. Optionally set `ORBIT_ACCESS_PASSWORD` in Render's Environment tab to lock the web UI behind a team passcode.
3. Open your `*.onrender.com` URL -> **Connections & API Keys** tab -> paste your **Gemini** or **Groq** key, web provider keys, and **Google Sheets Service Account JSON** (encrypted at rest in Render PostgreSQL).

---

## Team Quickstart (Clone & Connect Your Own Keys)

```bash
git clone https://github.com/nandan-s-r/lp-scouting.git
cd lp-scouting
pip install -r requirements.txt
python lp.py
```

1. Open **`[1] Connections & API Keys Hub`** inside `python lp.py` to add your own **Firecrawl**, **Tavily**, **Spider Crawl**, and **Hyperbrowser** API keys (saved strictly to your local git-ignored `.env`, or copied from `.env.example`), and optionally register their MCP servers in `~/.gemini/config/mcp_config.json`.
2. Press **`6`** in the hub to live-test your saved API keys.
3. For **Google Sheets**, install & sign in to the **Google Sheets** plugin (`gsheets`) in Antigravity IDE (or set `GOOGLE_SHEETS_CREDENTIALS_PATH` in `.env`), then verify with `python lp.py --view dashboard`.
4. Press **`2`** in `python lp.py` to set your approved per-run credit cap, then run `python -m pytest tests/test_lp_system.py -v` to verify your setup.

---

## Core Policy v2.0.0 Rules

- **₹150 Crore Qualification Rule:** Prospects qualify via EITHER individual/family net worth **> ₹150 crore** OR owned/controlled company net assets **> ₹150 crore** (never revenue, turnover, gross assets, project cost, funding raised, market cap, or valuation). Passing the threshold does not prove willingness, liquidity, eligibility, or ₹1 Cr commitment ability.
- **Discovery Priority & Coverage:** Systematic `Region → State → Industrial cluster/district → Business → Owner/family → Potential investing entity → Contact route`, prioritizing regional associations, chambers, member/exhibitor directories, clusters, export councils, and filings.
- **Contact Fallbacks (`Contacts` Tab):** 6-level relevance hierarchy stored separately with role, `contact_type`, and explicit relationship evidence (statutory filing CS emails are never mislabeled as promoter personal emails).
- **New Google Spreadsheet Every Run:** Title `247 VC — <Sector> — <Geography> — <Date> — <Short Run ID>` with 5 tabs (`Prospects`, `Needs Review`, `Contacts`, `Evidence`, `Coverage and Usage`). Retry/resume of the **same run** reuses its sheet; earlier sheets stay untouched and prior-run overlaps are flagged.
- **Firecrawl Monthly Credit Ceiling:** **1,100 credits/month** ceiling tracked in `registry/credit_ledger.json`, with shared cross-run caching, in-flight request coalescing, and conservative per-run caps.

---

## Interactive Terminal (Recommended Entry Point)

Launch the guided terminal inside Antigravity IDE or PowerShell to inspect live connectivity, understand the 18-agent pipeline, configure Firecrawl MCP, approve credit limits, initialize runs, inspect/resume runs, and run self-tests:

```powershell
python lp.py
# or
python -m harness.cli terminal --workspace .

# Quick single-screen views:
python lp.py --view dashboard
python lp.py --view architecture
python lp.py --view sources
```

---

## Setup & Multi-Provider Connections

Run `python lp.py` and select **`[1] Connections & API Keys Hub`** to connect your own keys safely (stored ONLY in git-ignored `.env`, or registered in `~/.gemini/config/mcp_config.json` outside the repo):

- **Firecrawl** (`FIRECRAWL_API_KEY` or OAuth MCP — `1,100 credits / month` default ceiling)
- **Tavily** (`TAVILY_API_KEY` or `tavily-mcp`)
- **Spider Crawl** (`SPIDER_API_KEY` or `spider-cloud-mcp`)
- **Hyperbrowser** (`HYPERBROWSER_API_KEY` or `hyperbrowser-mcp` — `5,000 credits / month` default ceiling)
- **Google Sheets** (Antigravity `gsheets` plugin or `GOOGLE_SHEETS_CREDENTIALS_PATH`)

See [integrations/mcp_config.example.json](integrations/mcp_config.example.json) and [.env.example](.env.example) for the full multi-provider templates. Never store API keys in tracked files.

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
