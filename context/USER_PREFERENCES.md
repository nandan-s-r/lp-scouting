# User Preferences & Operational Constraints (Policy v2.0.0)

- **Owner:** Nandan S R, Analyst, 247 VC.
- **Primary Geography:** India, organized systematically: `Region → State → Industrial cluster/district → Business → Owner/family → Potential investing entity → Contact route`.
- **Minimum LP Commitment Reference:** ₹1 crore (commitment minimum only; research capital qualification is **> ₹150 crore** net worth OR owned/controlled company net assets).
- **Discovery Focus:** Prioritize lesser-known regional/industrial promoters, business families, and traditional-business owners over celebrity lists; target sector/group is given per assignment.
- **Google Sheets Delivery (New Spreadsheet Every Run):**
  - **Every genuinely new run creates a new Google spreadsheet** (even if the sector was researched previously).
  - Title format: `247 VC — <Sector> — <Geography> — <YYYY-MM-DD> — <Short Run ID>`
  - **Retrying or resuming the SAME run reuses its registered spreadsheet.**
  - Required tabs: `Prospects`, `Needs Review`, `Contacts`, `Evidence`, `Coverage and Usage`.
  - Earlier spreadsheets are preserved untouched and used for cross-run overlap flagging (`flag_and_retain`, never silent exclusion unless instructed).
  - Public link sharing is never enabled automatically.
- **Firecrawl MCP & Credit Conservation:**
  - Use Firecrawl strictly through MCP on openly accessible public-web sources (no paid Crunchbase/Tracxn/MCA subscriptions).
  - Monthly ceiling: **1,100 credits** (do not consume in one run; conserve credits via URL/query deduplication, shared cross-run cache, in-flight request sharing, and incremental batching).
- **Environment Scope:** Supports both **Antigravity IDE** (`python lp.py` / `run_workflow`) and the user-authorized **Orbit** full-stack web platform (`orbit/`, FastAPI + PostgreSQL/SQLite, deployable to Render) with BYOK support for **Gemini** and **Groq** LLM API keys, **Firecrawl**, **Tavily**, **Spider Crawl**, **Hyperbrowser**, and **Google Sheets**.
- **Outreach Policy:** Research and verified contact-route discovery only. Never send outreach or guess contact info.
