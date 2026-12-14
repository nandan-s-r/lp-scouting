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
    assert "Orbit <span class=\"brand-serif\">Intelligence</span>" not in home.text
    assert "no-store" in (home.headers.get("cache-control") or "")
    assert "app.js" in home.text
    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/india_geo.js").status_code == 200
    assert client.get("/static/india_map.js").status_code == 200
    assert client.get("/static/motion.css").status_code == 200
    assert client.get("/static/motion.js").status_code == 200
    assert client.get("/static/scenes.js").status_code == 200
    assert client.get("/static/india_geo.js").status_code == 200
    assert client.get("/static/india_map.js").status_code == 200
    assert client.get("/static/hierarchy_picker.js").status_code == 200
    assert client.get("/static/app.js").status_code == 200

    # Complete 28 States + 8 UTs hierarchy API endpoint
    geo_res = client.get("/api/geography", headers=headers)
    assert geo_res.status_code == 200
    assert geo_res.json()["summary"]["states"] == 28
    assert geo_res.json()["summary"]["union_territories"] == 8
    assert geo_res.json()["summary"]["total_jurisdictions"] == 36
    assert geo_res.json()["summary"]["regions"] == 4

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


def test_contact_enrichment_keys_vault_verify_and_auto_scrape(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from integrations import contact_enrichment
    from harness.orchestrator import init_scouting_run
    from harness.state import RunStateStore
    from harness.validator import validate_run_records
    from orbit.runner import sync_run_snapshot_to_db

    ws = _create_temp_workspace(tmp_path)
    monkeypatch.delenv("ORBIT_ACCESS_PASSWORD", raising=False)
    monkeypatch.setenv("ORBIT_SECRET_KEY", "unit-test-enrichment-secret")

    app = create_orbit_app(ws, database_url=f"sqlite:///{(tmp_path / 'enrich.db').as_posix()}")
    client = TestClient(app)

    # Save all 4 enrichment keys in Orbit DB Vault (never echoed raw)
    save_res = client.post(
        "/api/keys",
        json={
            "keys": {
                "APOLLO_API_KEY": "ap_FixtureApolloSecret999",
                "SIGNALHIRE_API_KEY": "sh_FixtureSignalHireSecret999",
                "CONTACTOUT_API_KEY": "co_FixtureContactOutSecret999",
                "LUSHA_API_KEY": "lu_FixtureLushaSecret999",
            }
        },
    )
    assert save_res.status_code == 200
    dumped = json.dumps(save_res.json())
    for raw in (
        "ap_FixtureApolloSecret999",
        "sh_FixtureSignalHireSecret999",
        "co_FixtureContactOutSecret999",
        "lu_FixtureLushaSecret999",
    ):
        assert raw not in dumped
    for kname in ("APOLLO_API_KEY", "SIGNALHIRE_API_KEY", "CONTACTOUT_API_KEY", "LUSHA_API_KEY"):
        assert save_res.json()["keys"][kname]["configured"] is True

    # Mock HTTP transport for Apollo, SignalHire, ContactOut, and Lusha
    class FakeResp:
        def __init__(self, status_code: int, payload: dict | list) -> None:
            self.status_code = status_code
            self._payload = payload
            self.content = b"{}"
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    def fake_get(url, headers=None, params=None, timeout=10):
        if "apollo.io" in url:
            assert headers.get("X-Api-Key") == "ap_FixtureApolloSecret999"
            return FakeResp(200, {"is_logged_in": True})
        if "signalhire.com" in url:
            assert headers.get("apikey") == "sh_FixtureSignalHireSecret999"
            return FakeResp(200, {"credits": 120})
        if "contactout.com" in url:
            assert headers.get("token") == "co_FixtureContactOutSecret999"
            return FakeResp(
                200,
                {
                    "profile": {
                        "emails": ["rajesh.personal@fixture.in"],
                        "phones": ["+91-9820000001"],
                    }
                },
            )
        raise AssertionError(f"Unexpected GET {url}")

    def fake_post(url, headers=None, json=None, timeout=10):
        if "apollo.io/api/v1/people/match" in url:
            assert headers.get("X-Api-Key") == "ap_FixtureApolloSecret999"
            return FakeResp(
                200,
                {
                    "person": {
                        "email": "rajesh@navkar-fixture.in",
                        "personal_emails": ["rajesh.apollo@fixture.in"],
                        "phone_numbers": [{"raw_number": "+91-9820000002"}],
                        "linkedin_url": "https://www.linkedin.com/in/rajesh-mehta-fixture",
                    }
                },
            )
        if "signalhire.com/api/v1/candidate/search" in url:
            assert headers.get("apikey") == "sh_FixtureSignalHireSecret999"
            return FakeResp(
                200,
                [
                    {
                        "contacts": [
                            {"type": "email", "value": "rajesh.sh@fixture.in"},
                            {"type": "phone", "value": "+91-9820000003"},
                        ]
                    }
                ],
            )
        if "lusha.com/v3/contacts/search-and-enrich" in url:
            assert headers.get("api_key") == "lu_FixtureLushaSecret999"
            if not (json or {}).get("contacts"):
                return FakeResp(200, {"contacts": []})
            return FakeResp(
                200,
                {
                    "contacts": [
                        {
                            "emails": [{"email": "rajesh.lusha@fixture.in"}],
                            "phones": [{"internationalNumber": "+91-9820000004"}],
                        }
                    ]
                },
            )
        if "contactout.com/v1/people/enrich" in url:
            assert headers.get("token") == "co_FixtureContactOutSecret999"
            return FakeResp(
                200,
                {
                    "profile": {
                        "emails": ["rajesh.personal@fixture.in"],
                        "phones": ["+91-9820000001"],
                    }
                },
            )
        raise AssertionError(f"Unexpected POST {url}")

    monkeypatch.setattr(contact_enrichment.requests, "get", fake_get)
    monkeypatch.setattr(contact_enrichment.requests, "post", fake_post)

    for prov in ("apollo", "signalhire", "contactout", "lusha"):
        test_res = client.post("/api/keys/test", json={"provider": prov})
        assert test_res.status_code == 200
        assert test_res.json()["ok"] is True

    # Initialize a synthetic run & prospect, then invoke POST /api/runs/{run_id}/enrich-contacts
    assignment = init_scouting_run(
        ws,
        sector="Specialty Chemicals [FIXTURE]",
        prompt="Test fixture contact enrichment",
        max_searches=5,
        max_pages=10,
        max_credits=40,
    )
    run_id = assignment["run_id"]
    store = RunStateStore(ws, run_id)
    store.save_candidate(
        {
            "prospect_id": "pros_fixture_enr",
            "policy_version": "2.0.0",
            "entity_ids": {"person_id": "ent_ind_enr", "operating_company_id": "ent_op_enr"},
            "person_or_family": "Rajesh Mehta [FIXTURE]",
            "business_or_group": "Navkar Chemicals Pvt Ltd [FIXTURE]",
            "potential_investing_entity": "Navkar Chemicals Pvt Ltd [FIXTURE]",
            "potential_investing_entity_type": "operating_company",
            "prospect_type": "Business Owner / Promoter",
            "role_or_ownership": "Managing Director",
            "wealth_creation_sector": "Specialty Chemicals",
            "business_geography": "Vapi, Gujarat, India",
            "residence_base": "Mumbai",
            "discovery_route": "Regional association",
            "regional_connection": "Vapi, Gujarat",
            "visibility_assessment": "Regional / trade-circle visibility",
            "visibility_assessment_basis": "Trade directory",
            "capital_qualification": {
                "qualification_basis": "company_net_assets",
                "qualifying_person_family_or_company": "Navkar Chemicals Pvt Ltd [FIXTURE]",
                "financial_metric": "Net Assets",
                "accounting_basis": "standalone",
                "amount": 185.0,
                "currency": "INR",
                "effective_date": "2025-03-31",
                "ownership_or_control_evidence": "Promoter holds 74%",
                "source_ids": ["industrial_ecosystems"],
                "reported_or_estimated": "reported",
                "qualification_status": "needs_review",
                "limitations": "Fixture test",
            },
            "ownership_evidence": "74% promoter shareholding",
            "company_financials": {"summary": "Standalone net assets INR 185 Cr"},
            "personal_family_wealth_evidence": "Not verified",
            "estimated_stake_value_summary": None,
            "liquidity_evidence": "Not verified",
            "investment_activity": "No confirmed LP commitment",
            "potential_relevance_to_247_vc": "Industrial manufacturing overlap",
            "priority_assessment": {
                "priority": "P1",
                "rationale": "Fixture test",
                "lp_type_distinction": "Possible first-time LP",
            },
            "evidence_confidence": "High",
            "contact_ids": [],
            "professional_linkedin": None,
            "professional_email": None,
            "professional_phone": None,
            "contact_type_access_route": "Pending",
            "source_urls": ["https://example.com/navkar"],
            "claim_ids": [],
            "open_questions": [],
            "prior_run_flags": [],
            "cross_sector_flags": [],
            "review_status": "Needs Review",
            "analyst_relationship_status": None,
            "analyst_notes": None,
            "last_verified": "2026-12-08",
            "run_id": run_id,
        }
    )
    sync_run_snapshot_to_db(ws, app.state.db, run_id, status="completed")

    enr_res = client.post(f"/api/runs/{run_id}/enrich-contacts")
    assert enr_res.status_code == 200
    body = enr_res.json()
    assert set(body["providers"]) == {"apollo", "signalhire", "contactout", "lusha"}
    assert body["enriched_contacts"] == 1
    assert body["emails_found"] >= 4
    assert body["phones_found"] >= 4

    contact = store.load_contacts()[0]
    assert "rajesh@navkar-fixture.in" in contact["all_emails"]
    assert "rajesh.sh@fixture.in" in contact["all_emails"]
    assert "rajesh.personal@fixture.in" in contact["all_emails"]
    assert "rajesh.lusha@fixture.in" in contact["all_emails"]
    assert "+91-9820000002" in contact["all_phones"]
    assert "+91-9820000003" in contact["all_phones"]
    assert "+91-9820000001" in contact["all_phones"]
    assert "+91-9820000004" in contact["all_phones"]

    # Ensure schemas/contact.schema.json validation passes cleanly with enriched fields
    val = validate_run_records(ws, store)
    assert [i for i in val.issues if i.severity == "error"] == []


def test_india_geography_hierarchy_and_multi_city_scraping(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from harness.geography import (
        expand_selected_regions,
        load_india_geography,
        validate_india_geography,
    )

    tree = load_india_geography()
    summary = validate_india_geography(tree)
    assert summary["regions"] == 4
    assert summary["states"] == 28
    assert summary["union_territories"] == 8
    assert summary["total_jurisdictions"] == 36

    # State selection with empty clusters automatically expands to all major cities in that state
    expanded = expand_selected_regions(
        [
            {"region": "West", "state": "Gujarat", "clusters": []},
            {"region": "East India", "state": "Sikkim", "clusters": []},
        ]
    )
    assert expanded[0]["region"] == "West India"
    assert "Ahmedabad" in expanded[0]["clusters"]
    assert "Surat" in expanded[0]["clusters"]
    assert "Rajkot" in expanded[0]["clusters"]
    assert expanded[1]["region"] == "East India"
    assert "Gangtok" in expanded[1]["clusters"]

    # Verify runner searches across multiple batches of selected major cities during Pass 1
    ws = _create_temp_workspace(tmp_path)
    monkeypatch.delenv("ORBIT_ACCESS_PASSWORD", raising=False)
    monkeypatch.setenv("ORBIT_SECRET_KEY", "unit-test-city-scrape")
    app = create_orbit_app(ws, database_url=f"sqlite:///{(tmp_path / 'city.db').as_posix()}")
    client = TestClient(app)
    client.post(
        "/api/keys",
        json={"keys": {"GROQ_API_KEY": "gsk_FixtureKey123", "TAVILY_API_KEY": "tvly_FixtureKey123"}},
    )

    queries_seen: list[str] = []

    def fake_search(self, query: str, *, limit: int = 5):
        queries_seen.append(query)
        return {"provider": "tavily", "results": []}

    monkeypatch.setattr("orbit.runner.WebProviderRouter.search", fake_search)
    monkeypatch.setattr(
        "orbit.runner.generate_json",
        lambda **kw: {"leads": []},
    )

    create_res = client.post(
        "/api/runs",
        json={
            "sector": "Specialty Chemicals [FIXTURE]",
            "llm_provider": "groq",
            "max_credits": 80,
            "max_searches": 6,
            "max_pages": 12,
            "regions": [
                {
                    "region": "West India",
                    "state": "Gujarat",
                    "clusters": ["Ahmedabad", "Surat", "Vadodara", "Vapi", "Ankleshwar", "Rajkot", "Morbi"],
                }
            ],
            "execute_immediately": False,
        },
    )
    assert create_res.status_code == 200
    run_id = create_res.json()["run_id"]
    execute_orbit_run(ws, app.state.db, run_id, llm_provider="groq")
    joined = " | ".join(queries_seen)
    assert "Ahmedabad" in joined
    assert "Vapi" in joined
    assert "Morbi" in joined
    assert len(queries_seen) >= 3

    # Verify selecting a state with only one cluster still expands & targets ALL cities in that state
    create_full_res = client.post(
        "/api/runs",
        json={
            "sector": "Precision Engineering [FIXTURE]",
            "llm_provider": "groq",
            "max_credits": 80,
            "max_searches": 6,
            "max_pages": 12,
            "regions": [{"region": "West India", "state": "Gujarat", "clusters": ["Rajkot"]}],
            "execute_immediately": False,
        },
    )
    assert create_full_res.status_code == 200
    full_cov = create_full_res.json()["coverage"]["regions"][0]["clusters"]
    assert {"Rajkot", "Ahmedabad", "Surat", "Vapi", "Morbi", "Jamnagar"}.issubset(set(full_cov))


def test_google_sheet_regional_split_north_east_south_west(tmp_path: Path) -> None:
    from harness.orchestrator import init_scouting_run
    from harness.publisher import publish_run_to_sheets
    from harness.state import RunStateStore

    ws = _create_temp_workspace(tmp_path)
    assignment = init_scouting_run(
        ws,
        sector="Industrial Components [FIXTURE]",
        prompt="Test North East South West Sheet split",
        max_searches=5,
        max_pages=10,
        max_credits=40,
    )
    run_id = assignment["run_id"]
    store = RunStateStore(ws, run_id)

    samples = [
        ("pros_n1", "Amit Kapoor [FIXTURE]", "Kapoor Gears Pvt Ltd", "Gurugram, Haryana"),
        ("pros_e1", "Subhash Bose [FIXTURE]", "Bengal Forge Ltd", "Kolkata, West Bengal"),
        ("pros_s1", "Karthik Rao [FIXTURE]", "Peenya Tools Pvt Ltd", "Bengaluru, Karnataka"),
        ("pros_w1", "Rohan Deshmukh [FIXTURE]", "Chakan Auto Ltd", "Pune, Maharashtra"),
    ]
    for pid, person, company, geo in samples:
        store.save_candidate(
            {
                "prospect_id": pid,
                "policy_version": "2.0.0",
                "entity_ids": {"person_id": f"ent_p_{pid}", "operating_company_id": f"ent_c_{pid}"},
                "person_or_family": person,
                "business_or_group": company,
                "potential_investing_entity": company,
                "potential_investing_entity_type": "operating_company",
                "prospect_type": "Business Owner / Promoter",
                "role_or_ownership": "Managing Director",
                "wealth_creation_sector": "Industrial Components",
                "business_geography": geo,
                "residence_base": geo,
                "discovery_route": "Regional association",
                "regional_connection": geo,
                "visibility_assessment": "Regional / trade-circle visibility",
                "visibility_assessment_basis": "Trade directory",
                "capital_qualification": {
                    "qualification_basis": "company_net_assets",
                    "qualifying_person_family_or_company": company,
                    "financial_metric": "Net Assets",
                    "accounting_basis": "standalone",
                    "amount": 180.0,
                    "currency": "INR",
                    "effective_date": "2025-03-31",
                    "ownership_or_control_evidence": "Promoter holds 70%",
                    "source_ids": ["industrial_ecosystems"],
                    "reported_or_estimated": "reported",
                    "qualification_status": "needs_review",
                    "limitations": "Fixture test",
                },
                "ownership_evidence": "70% promoter shareholding",
                "company_financials": {"summary": "Standalone net assets INR 180 Cr"},
                "personal_family_wealth_evidence": "Not verified",
                "estimated_stake_value_summary": None,
                "liquidity_evidence": "Not verified",
                "investment_activity": "No confirmed LP commitment",
                "potential_relevance_to_247_vc": "Industrial overlap",
                "priority_assessment": {
                    "priority": "P1",
                    "rationale": "Fixture test",
                    "lp_type_distinction": "Possible first-time LP",
                },
                "evidence_confidence": "High",
                "contact_ids": [],
                "professional_linkedin": None,
                "professional_email": None,
                "professional_phone": None,
                "contact_type_access_route": "Direct",
                "source_urls": ["https://example.com/fixture"],
                "claim_ids": [],
                "open_questions": [],
                "prior_run_flags": [],
                "cross_sector_flags": [],
                "review_status": "Needs Review",
                "analyst_relationship_status": None,
                "analyst_notes": None,
                "last_verified": "2026-12-08",
                "run_id": run_id,
            }
        )

    class MemorySheetsClient:
        def __init__(self) -> None:
            self.tabs: dict[str, list[list[str]]] = {}

        def create_spreadsheet(self, title: str, tab_names: list[str]) -> dict[str, str]:
            for t in tab_names:
                self.tabs[t] = []
            return {
                "spreadsheet_id": "sheet-split-123",
                "spreadsheet_url": "https://docs.google.com/spreadsheets/d/sheet-split-123/edit",
            }

        def read_tab(self, spreadsheet_id: str, tab_name: str) -> list[list[str]]:
            return self.tabs.get(tab_name, [])

        def write_tab(self, spreadsheet_id: str, tab_name: str, rows: list[list[str]]) -> None:
            self.tabs[tab_name] = rows

    client = MemorySheetsClient()
    pub = publish_run_to_sheets(ws, run_id, client)
    assert pub["readback_verified"] is True
    assert pub["regional_tabs_written"] == {"North": 1, "East": 1, "South": 1, "West": 1}
    assert set(["North", "East", "South", "West"]).issubset(client.tabs.keys())
    assert "Amit Kapoor [FIXTURE]" in " ".join(client.tabs["North"][1])
    assert "Subhash Bose [FIXTURE]" in " ".join(client.tabs["East"][1])
    assert "Karthik Rao [FIXTURE]" in " ".join(client.tabs["South"][1])
    assert "Rohan Deshmukh [FIXTURE]" in " ".join(client.tabs["West"][1])


def test_audit_regressions_budget_sheets_geo_llm_and_validator(tmp_path: Path, monkeypatch) -> None:
    import pytest as _pytest

    from harness.budget import BudgetExceededError, BudgetTracker, CreditLedger
    from harness.geography import resolve_region_short_name
    from harness.validator import _validate_capital_qualification, _validate_contact_record
    from integrations.firecrawl_adapter import classify_access_state
    from integrations.sheets_adapter import verify_tab_readback
    from orbit.llm_router import _parse_json_dict
    from orbit.web_clients import WebProviderRouter

    # 1. LLM parser strips <think> tags and wraps list responses into {"leads": [...]}
    parsed = _parse_json_dict('<think>reasoning</think>\n```json\n[{"person_or_family": "Test"}]\n```')
    assert parsed == {"leads": [{"person_or_family": "Test"}]}

    # 2. Word-boundary region matching does not confuse "Kotak" with "Kota" or "Agrawal" with "Agra"
    assert resolve_region_short_name({"business_geography": "Kotak Towers, Bengaluru, Karnataka"}) == "South"
    assert resolve_region_short_name({"business_geography": "Agrawal Motors, Chennai, Tamil Nadu"}) == "South"

    # 3. Formula-escaped leading quote stripped by Sheets on readback still verifies cleanly
    rb = verify_tab_readback(
        expected_rows=[{"Prospect ID": "lp_1", "Person / Family": "+91 Promoter"}],
        readback_table=[["Prospect ID", "Person / Family"], ["lp_1", "+91 Promoter"]],
        key_fields=("Prospect ID", "Person / Family"),
    )
    assert rb.verified is True

    # 4. Substantial HTTP 200 article mentioning "404" or "503" is not misclassified as blocked/not_found
    assert classify_access_state("Company raised ₹503 crore under Section 404. " * 30, status_code=200, content_len=1500) == "success"

    # 5. Validator rejects non-INR currency & does not false-positive on "logistics@"
    cap_issues = _validate_capital_qualification(
        {
            "prospect_id": "lp_val",
            "person_or_family": "Test Family",
            "business_or_group": "Test Logistics",
            "capital_qualification": {
                "qualification_status": "qualified_company_net_assets",
                "qualification_basis": "company_net_assets",
                "currency": "USD",
                "amount": 200,
                "financial_metric": "company_net_assets",
                "ownership_or_control_evidence": "100% promoter owned",
                "accounting_basis": "standalone",
            },
        }
    )
    con_issues = _validate_contact_record(
        {
            "contact_id": "cnt_1",
            "prospect_id": "lp_val",
            "contact_type": "direct",
            "email": "logistics@example.com",
            "exact_source": "Company website",
            "relationship_to_principal": "Principal",
            "relationship_evidence": "Official site",
        }
    )
    assert "BELOW_150CR_THRESHOLD" in {i.code for i in cap_issues}
    assert "FILING_EMAIL_MISATTRIBUTED_AS_DIRECT" not in {i.code for i in con_issues}

    # 6. BudgetExceededError must NOT fall back to next paid provider
    ws = _create_temp_workspace(tmp_path)
    ledger = CreditLedger(ws)
    tracker = BudgetTracker(
        ws / "runs" / "r1" / "budget.json",
        {"max_searches": 0, "max_pages": 5, "max_crawls": 1, "max_credits": 5, "max_tasks": 10},
        credit_ledger=ledger,
        run_id="r1",
    )
    router = WebProviderRouter(
        {"FIRECRAWL_API_KEY": "fc-test", "TAVILY_API_KEY": "tvly-test"},
        ws / "cache",
        credit_ledger=ledger,
        budget_tracker=tracker,
    )

    calls: list[str] = []

    class FakeResp:
        status_code = 200

        @staticmethod
        def json():
            return {"data": [{"title": "Hit", "url": "https://example.com", "description": "Desc"}]}

    def fake_post(url, **kwargs):
        calls.append(url)
        return FakeResp()

    monkeypatch.setattr("orbit.web_clients.requests.post", fake_post)
    with _pytest.raises(BudgetExceededError):
        router.search("specialty chemicals India")
    assert len(calls) == 1

