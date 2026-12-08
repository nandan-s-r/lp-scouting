# Orbit

India LP scouting, contact discovery, and Google Sheets export for **247 VC**.

## How to Use

### 1. Clone & Install
```bash
git clone https://github.com/nandan-s-r/lp-scouting.git
cd lp-scouting
pip install -r requirements.txt
```

### 2. Run Locally

**Web App (Orbit):**
```bash
uvicorn orbit.app:app --reload --port 8000
```
Open `http://localhost:8000`, add your API keys in **Connections & API Keys**, pick your regions/states/cities, and start a run.

**Terminal Mode:**
```bash
python lp.py
```

### 3. Deploy on Render
1. On Render, select **New > Blueprint** and connect this GitHub repo (`render.yaml` sets up the web app and database).
2. *(Optional)* Set `ORBIT_ACCESS_PASSWORD` in Render's **Environment** settings to add a team passcode.
3. Open your live URL → **Connections & API Keys** to connect your LLM, search/crawl, contact enricher, and Google Sheets credentials.

## Tests
```bash
python -m pytest tests/ -q
```
