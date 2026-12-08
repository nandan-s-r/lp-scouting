# Orbit

India LP scouting, verification, and Google Sheets delivery for **247 VC**.

---

## Orbit Web App

**Orbit** (`orbit/`) provides a FastAPI + PostgreSQL/SQLite workspace for India-wide LP discovery across all 28 States and 8 Union Territories, encrypted BYOK key management, contact enrichment, and regional Google Sheets export (`North`, `East`, `South`, `West`).

### Run Locally
```powershell
pip install -r requirements.txt
uvicorn orbit.app:app --reload --port 8000
# Open http://localhost:8000
```

### Deploy on Render (`render.yaml`)
1. Connect this repository in Render via **New > Blueprint** (`orbit-lp-scouting` + `orbit-db` PostgreSQL + `ORBIT_SECRET_KEY`).
2. Optionally set `ORBIT_ACCESS_PASSWORD` in Render's Environment tab to gate the workspace behind a team passcode.
3. Open **Connections & API Keys** to add your LLM, web search/crawl, contact enricher, and Google Sheets credentials (encrypted at rest).

---

## Quickstart & CLI

```bash
git clone https://github.com/nandan-s-r/lp-scouting.git
cd lp-scouting
pip install -r requirements.txt
python lp.py
```

- **Interactive Terminal:** `python lp.py` (configure `.env` keys, inspect coverage, and manage runs).
- **Preflight & Credit Status:**
  ```powershell
  python -m harness.cli preflight --workspace .
  python -m harness.cli credit-status --workspace .
  ```
- **Run Tests:**
  ```powershell
  python -m pytest tests/ -v
  ```

---

## Key Rules

- **Qualification (> ₹150 Cr):** Individual/family net worth **> ₹150 crore** OR owned/controlled company net assets **> ₹150 crore** (never revenue, turnover, funding raised, or valuation).
- **Geography Hierarchy:** `India → Region (North / South / West / East) → State → City` across all 28 States & 8 Union Territories.
- **Google Sheets Output:** Creates a new private spreadsheet per run (`247 VC — <Sector> — <Geography> — <Date> — <Short Run ID>`) with `Prospects`, `Needs Review`, `Contacts`, `Evidence`, `Coverage and Usage`, plus `North`, `East`, `South`, `West` regional tabs.
- **Secrets:** Never commit API keys or credentials; use `.env` locally or Render environment variables + encrypted Orbit Vault.
