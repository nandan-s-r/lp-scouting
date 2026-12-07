# Open Questions & Configuration Blockers (Policy v2.0.0)

| ID | Parameter | Current Status | Actions Blocked / Affected | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `OQ-01` | **Firecrawl MCP Connection** | `unset` / Disconnected (`mcp_config.json` empty, 0 `firecrawl_*` tools active) | Live public-web search, scraping, mapping, crawling | Configure `firecrawl` in `C:\Users\srnan\.gemini\config\mcp_config.json` without placing secrets in tracked files. |
| `OQ-03` | **Approved Per-Run Credit Policy** | `unset` (Monthly ceiling confirmed: **1,100 credits**) | Starting live Firecrawl runs | Proposed conservative policy: **120 credits/run** cap (`8 searches` + `20 pages` initial discovery batch) with **250 credits** monthly reserve buffer. Approve or adjust before first live run. |
| `OQ-04` | **Target Prospects / Batch Size Preference** | `unset` (operational batch size: 5) | Scope sizing | Never exhaust credit balance just to meet a count. |
| `OQ-06` | **Fund Legal Structure & Eligibility Rules** | `unset` | Formal investor eligibility sign-off | Passing ₹150 Cr research threshold does not resolve legal eligibility. |
| `OQ-07` | **Universal Prospect-Sector Exclusions** | `unset` | Global sector exclusions | None configured unless user specifies. |
| `OQ-08` | **Historical Drive Spreadsheets (Overlap Reference)** | `Confirmed read-only` | Cross-run overlap flagging | Earlier Drive sheets (`Automobile LP Prospects`, `Chemical LP Prospects by Region`, Healthcare sheets) are preserved untouched; future runs create new run-scoped spreadsheets per Policy v2.0.0. |
| `OQ-10` | **Fund Fees, Carry, Tenure, Performance** | `unset` | Fund economics questions | Not required for discovery/qualification. |

## Resolved Answers Log

| ID | Question | Confirmed Answer | Confirmed Date | Updated Files |
| :--- | :--- | :--- | :--- | :--- |
| `RQ-01` | Fund context | 247 VC; ₹250 Cr; ₹1 Cr min commitment; 4 sectors; India | 2026-12-02 | `context/FUND.md`, `context/config.json` |
| `OQ-02` | Google Sheets connection | `gsheets` plugin active (`srnandan.44@gmail.com`) | 2026-12-02 | `integrations/mcp_bindings.json`, `context/config.json` |
| `OQ-05` | Capital qualification rule | **> ₹150 crore** individual/family net worth OR controlled company net assets | 2026-12-02 | `context/config.json`, `context/FUND.md`, `context/RESEARCH_RULES.md` |
| `OQ-09` | Cross-run overlap & Sheets policy | New spreadsheet per new run; reuse same-run sheet on retry/resume; flag prior-run overlaps (`flag_and_retain`) | 2026-12-02 | `context/config.json`, `context/USER_PREFERENCES.md`, `harness/registry.py` |
| `RQ-03` | Monthly Firecrawl ceiling & contact hierarchy | 1,100 credits/month ceiling; 6-level contact fallback hierarchy with separate `Contacts` tab | 2026-12-02 | `context/config.json`, `registry/credit_ledger.json`, `context/RESEARCH_RULES.md` |
