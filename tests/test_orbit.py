"""Full-stack validation tests for Orbit (FastAPI, encrypted BYOK vault, Gemini/Groq router, and 5-pass runner)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
from typing import Any

from fastapi.testclient import TestClient
import pytest

WORKSPACE_SRC = Path(__file__).resolve().parent.parent
if str(WORKSPACE_SRC) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_SRC))

from orbit.app import create_orbit_app
from orbit.runner import execute_orbit_run


def _create_temp_workspace(tmp_path: Path) -> Path:
    for folder in ("context", "schemas", "agents", "workflows", "integrations", "orbit"):
        src = WORKSPACE_SRC / folder
        if src.exists():
            shutil.copytree(src, tmp_path / folder, ignore=shutil.ignore_patterns("*.db", ".orbit_secret.key", "__pycache__"))
    shutil.copy2(WORKSPACE_SRC / "AGENTS.md", tmp_path / "AGENTS.md")
    (tmp_path / "registry").mkdir(parents=True, exist_ok=True)
    for reg_file in ("sources.json", "credit_ledger.json"):
        shutil.copy2(WORKSPACE_SRC / "registry" / reg_file, tmp_path / "registry" / reg_file)
    (tmp_path / "registry" / "sectors.json").write_text(
        json.dumps({"schema_version": "2.0.0", "policy_version": "2.0.0", "sectors": {}, "runs": {}}, indent=2),
        encoding="utf-8",
    )
    (tmp_path / "registry" / "entities.json").write_text(
        json.dumps({"schema_version": "2.0.0", "entities": {}, "aliases": {}, "families": {}}, indent=2),
        encoding="utf-8",
    )
    return tmp_path


def test_orbit_encrypted_keys_passcode_and_gemini_groq_api(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ws = _create_temp_workspace(tmp_path)
    monkeypatch.setenv("ORBIT_SECRET_KEY", "unit-test-orbit-secret")
    monkeypatch.setenv("ORBIT_ACCESS_PASSWORD", "team-secret-247")

    app = create_orbit_app(ws, database_url=f"sqlite:///{(tmp_path / 'test_orbit.db').as_posix()}")
    client = TestClient(app)

    # /healthz stays open for Render health probes
    assert client.get("/healthz").json()["status"] == "ok"

    # Protected endpoints enforce ORBIT_ACCESS_PASSWORD when set, while /api/auth/status tells UI to prompt
    auth_unauth = client.get("/api/auth/status")
    assert auth_unauth.status_code == 200
    assert auth_unauth.json() == {"auth_required": True, "unlocked": False}
    assert client.get("/api/overview").status_code == 401
    headers = {"X-Orbit-Passcode": "team-secret-247"}
    assert client.get("/api/auth/status", headers=headers).json() == {
        "auth_required": True,
        "unlocked": True,
    }
    ov = client.get("/api/overview", headers=headers)
    assert ov.status_code == 200
    assert ov.json()["platform"] == "Orbit"

    # Save Gemini, Groq, Firecrawl, Tavily, Spider, Hyperbrowser keys; raw keys must NEVER appear in GET response
    save_res = client.post(
        "/api/keys",
        headers=headers,
        json={
            "keys": {
                "GEMINI_API_KEY": "AIzaFixtureGeminiKey1234567890",
                "GROQ_API_KEY": "gsk_FixtureGroqKey1234567890",
                "FIRECRAWL_API_KEY": "fc_FixtureFirecrawl1234567890",
                "HYPERBROWSER_API_KEY": "hb_FixtureHyperbrowser123456",
                "GOOGLE_SHARE_EMAILS": "teammate@247vc.in, analyst@247vc.in",
            }
        },
    )
    assert save_res.status_code == 200
    body_text = json.dumps(save_res.json())
    assert "AIzaFixtureGeminiKey1234567890" not in body_text
    assert "gsk_FixtureGroqKey1234567890" not in body_text
    assert save_res.json()["keys"]["GEMINI_API_KEY"]["configured"] is True
    assert save_res.json()["keys"]["GROQ_API_KEY"]["configured"] is True
    assert save_res.json()["keys"]["HYPERBROWSER_API_KEY"]["source"] == "orbit_vault"
    assert save_res.json()["keys"]["GOOGLE_SHARE_EMAILS"]["configured"] is True

    # Redesigned Orbit UI shell & static assets serve cleanly
    home = client.get("/")
    assert home.status_code == 200
    assert "Orbit" in home.text
    assert "app.js" in home.text
    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/motion.css").status_code == 200
    assert client.get("/static/motion.js").status_code == 200
    assert client.get("/static/scenes.js").status_code == 200
    assert client.get("/static/app.js").status_code == 200

    # Invalid Google Service Account JSON is rejected cleanly
    bad_sa = client.post(
        "/api/keys",
        headers=headers,
        json={"keys": {"GOOGLE_SERVICE_ACCOUNT_JSON": '{"not_sa": true}'}},
    )
    assert bad_sa.status_code == 400

    # Delete a key
    del_res = client.delete("/api/keys/GROQ_API_KEY", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["keys"]["GROQ_API_KEY"]["configured"] is False


def test_orbit_run_lifecycle_with_mocked_groq_and_web_providers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ws = _create_temp_workspace(tmp_path)
    monkeypatch.delenv("ORBIT_ACCESS_PASSWORD", raising=False)
    monkeypatch.setenv("ORBIT_SECRET_KEY", "unit-test-orbit-secret")

    app = create_orbit_app(ws, database_url=f"sqlite:///{(tmp_path / 'test_run.db').as_posix()}")
    client = TestClient(app)

    # Save Groq + Tavily keys
    client.post(
        "/api/keys",
        json={
            "keys": {
                "GROQ_API_KEY": "gsk_FixtureGroqKey1234567890",
                "TAVILY_API_KEY": "tvly-FixtureTavilyKey123456",
            }
        },
    )

    # Initialize run without immediate background thread, then execute synchronously with mocks
    create_res = client.post(
        "/api/runs",
        json={
            "sector": "Specialty Chemicals",
            "llm_provider": "groq",
            "llm_model": "llama-3.3-70b-versatile",
            "max_credits": 80,
            "max_searches": 8,
            "max_pages": 12,
            "regions": [{"region": "West", "state": "Gujarat", "clusters": ["Vapi-Ankleshwar"]}],
            "execute_immediately": False,
        },
    )
    assert create_res.status_code == 200
    run_id = create_res.json()["run_id"]

    # Mock web search/scrape and Groq LLM JSON responses
    monkeypatch.setattr(
        "orbit.web_clients.WebProviderRouter.search",
        lambda self, q, limit=5: {
            "provider": "tavily",
            "query": q,
            "results": [{"title": "[FIXTURE] Navkar Chem", "url": "https://example.com/navkar", "snippet": "Gujarat chemical promoter"}],
            "cache_hit": False,
        },
    )
    monkeypatch.setattr(
        "orbit.web_clients.WebProviderRouter.scrape",
        lambda self, url: {
            "provider": "tavily",
            "url": url,
            "document_id": "doc_fix_1",
            "markdown": "Navkar Specialty Chem Ltd (Vapi, Gujarat). Promoter: Rajesh Mehta (62% equity).",
            "access_state": "success",
            "cache_hit": False,
        },
    )

    def fake_generate_json(*, provider: str, api_key: str, system_prompt: str, user_prompt: str, model: str | None = None) -> dict[str, Any]:
        assert provider == "groq"
        if "discovery_route" in system_prompt:
            return {
                "leads": [
                    {
                        "company_name": "[FIXTURE] Navkar Specialty Chem Ltd",
                        "city": "Vapi",
                        "promoter_or_family": "Rajesh Mehta [FIXTURE]",
                        "role": "Promoter & MD",
                        "discovery_route": "Gujarat industrial cluster directory",
                        "source_url": "https://example.com/navkar",
                        "excerpt": "Promoter Rajesh Mehta listed at Vapi GIDC.",
                    }
                ]
            }
        return {
            "ownership_evidence": "62% promoter equity in Navkar Specialty Chem Ltd",
            "net_assets_or_net_worth_inr_cr": 185.0,
            "financial_metric": "Net Assets",
            "accounting_basis": "standalone",
            "qualification_basis": "company_net_assets",
            "liquidity_evidence": "Not verified",
            "investment_activity": "No confirmed LP commitment",
            "potential_relevance_to_247_vc": "Industrial manufacturing overlap",
            "contact": {
                "contact_person": "Rajesh Mehta [FIXTURE]",
                "designation": "Managing Director",
                "contact_type": "direct",
                "email": "rajesh@navkar-fixture.in",
                "phone": None,
                "linkedin": None,
                "business_address": "GIDC Vapi, Gujarat",
                "exact_source": "https://example.com/navkar",
                "relationship_evidence": "Listed as MD on company website",
            },
        }

    monkeypatch.setattr("orbit.runner.generate_json", fake_generate_json)

    final_snap = execute_orbit_run(
        ws, app.state.db, run_id, llm_provider="groq", llm_model="llama-3.3-70b-versatile"
    )
    assert final_snap["status"] == "completed"
    assert len(final_snap["candidates"]) == 1
    assert len(final_snap["contacts"]) == 1

    fetched = client.get(f"/api/runs/{run_id}")
    assert fetched.status_code == 200
    assert fetched.json()["candidates"][0]["person_or_family"] == "Rajesh Mehta [FIXTURE]"


def test_google_sheets_private_team_share_never_public(monkeypatch: pytest.MonkeyPatch) -> None:
    from integrations import sheets_adapter

    created_permissions: list[dict] = []

    class FakeExec:
        def __init__(self, payload: dict) -> None:
            self._payload = payload

        def execute(self) -> dict:
            return self._payload

    class FakePermissions:
        def create(self, **kwargs):
            created_permissions.append(kwargs)
            return FakeExec({"id": "perm-1"})

    class FakeDriveService:
        def permissions(self):
            return FakePermissions()

    class FakeSpreadsheets:
        def create(self, body=None, fields=None):
            return FakeExec(
                {
                    "spreadsheetId": "sheet-fixture-123",
                    "spreadsheetUrl": "https://docs.google.com/spreadsheets/d/sheet-fixture-123",
                }
            )

        def get(self, spreadsheetId=None, fields=None):
            return FakeExec({"sheets": [{"properties": {"title": "Sheet1"}}]})

        def batchUpdate(self, spreadsheetId=None, body=None):
            return FakeExec({})

    class FakeSheetsService:
        def spreadsheets(self):
            return FakeSpreadsheets()

    import google.oauth2.service_account as service_account_mod
    import googleapiclient.discovery as discovery_mod

    monkeypatch.setattr(
        service_account_mod.Credentials,
        "from_service_account_info",
        staticmethod(lambda info, scopes=None: object()),
    )

    def fake_build(service_name, version, credentials=None, cache_discovery=False):
        return FakeSheetsService() if service_name == "sheets" else FakeDriveService()

    monkeypatch.setattr(discovery_mod, "build", fake_build)

    client = sheets_adapter.GoogleAPISheetsClient(
        {"type": "service_account", "client_email": "bot@proj.iam.gserviceaccount.com"},
        share_emails=["teammate@247vc.in", "partner@247vc.in"],
    )
    res = client.create_spreadsheet("247 VC — Fixture Run", ["Prospects"])
    assert res["spreadsheet_id"] == "sheet-fixture-123"
    assert len(created_permissions) == 2
    for call in created_permissions:
        assert call["fileId"] == "sheet-fixture-123"
        assert call["sendNotificationEmail"] is False
        assert call["body"]["type"] == "user"
        assert call["body"]["role"] == "writer"
        assert call["body"]["type"] != "anyone"
    assert {c["body"]["emailAddress"] for c in created_permissions} == {
        "teammate@247vc.in",
        "partner@247vc.in",
    }
