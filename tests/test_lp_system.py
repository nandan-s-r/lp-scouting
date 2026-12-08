"""Comprehensive validation suite for the 247 VC LP Scouting System (Policy v2.0.0).

All tests use clearly labeled synthetic fixtures ([FIXTURE]) and never claim
live research or live Google Sheets writes.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import time
from typing import Any

import pytest

WORKSPACE_SRC = Path(__file__).resolve().parent.parent
if str(WORKSPACE_SRC) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_SRC))

from harness.budget import BudgetExceededError, BudgetTracker, CreditLedger
from harness.dedup import resolve_run_entities
from harness.orchestrator import (
    build_state_coverage_plan,
    create_targeted_followup_task,
    generate_run_summary,
    init_scouting_run,
    make_task,
    next_ready_tasks,
    persist_run_limits,
    run_preflight,
)
from harness.publisher import publish_run_to_sheets
from harness.registry import RegistryManager
from harness.source_routing import SourceRegistry
from harness.state import RunStateStore
from harness.terminal import TerminalApp, configure_firecrawl_mcp
from harness.validator import validate_run_records
from integrations.connections import configure_provider_mcp, inspect_all_providers, load_dotenv, save_dotenv_key
from integrations.firecrawl_adapter import (
    FirecrawlAccessRestrictedError,
    FirecrawlAdapter,
    inspect_tools,
    redact_secrets,
)
from integrations.sheets_adapter import (
    GSheetsCLIClient,
    PRIMARY_COLUMNS,
    REQUIRED_TABS,
    SheetsClient,
    SheetsError,
    sanitize_cell_value,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _create_temp_workspace(tmp_path: Path) -> Path:
    for folder in ("context", "schemas", "agents", "workflows", "integrations"):
        shutil.copytree(WORKSPACE_SRC / folder, tmp_path / folder)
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


class FakeSheetsClient(SheetsClient):
    """In-memory Google Sheets mock supporting multi-sheet runs and read-back tamper checks."""

    def __init__(self, *, tamper_readback: bool = False) -> None:
        self.sheets: dict[str, dict[str, Any]] = {}
        self.create_calls = 0
        self.tamper_readback = tamper_readback

    def create_spreadsheet(self, title: str, tab_names: list[str]) -> dict[str, str]:
        self.create_calls += 1
        sid = f"sheet_fixture_{self.create_calls}"
        self.sheets[sid] = {"title": title, "tabs": {name: [] for name in tab_names}}
        return {
            "spreadsheet_id": sid,
            "spreadsheet_url": f"https://docs.google.com/spreadsheets/d/{sid}/edit",
        }

    def read_tab(self, spreadsheet_id: str, tab_name: str) -> list[list[str]]:
        rows = [list(r) for r in self.sheets[spreadsheet_id]["tabs"].get(tab_name, [])]
        if self.tamper_readback and tab_name == "Prospects" and len(rows) > 1:
            return rows[:-1]
        return rows

    def write_tab(self, spreadsheet_id: str, tab_name: str, rows: list[list[str]]) -> None:
        self.sheets[spreadsheet_id]["tabs"][tab_name] = [list(r) for r in rows]


def _fixture_entities() -> list[dict[str, Any]]:
    now = _now()
    return [
        {
            "entity_id": "ent_fam_kulkarni_fixture",
            "entity_type": "business_family",
            "canonical_name": "[FIXTURE] Kulkarni Automotive Family",
            "aliases": [],
            "identifiers": {},
            "sector": "automotive",
            "geography": "India",
            "city_or_cluster": "Pune",
            "parent_entity_id": None,
            "family_id": "ent_fam_kulkarni_fixture",
            "linked_entity_ids": ["ent_ind_arjun_pune", "ent_op_zenith_auto"],
            "is_foreign_mnc_subsidiary": False,
            "cross_sector_appearances": [],
            "created_at": now,
            "updated_at": now,
        },
        {
            "entity_id": "ent_ind_arjun_pune",
            "entity_type": "individual",
            "canonical_name": "Arjun Kulkarni",
            "aliases": [],
            "identifiers": {"din": "00112233", "linkedin_url": "https://www.linkedin.com/in/arjun-kulkarni-pune-fixture"},
            "sector": "automotive",
            "geography": "India",
            "city_or_cluster": "Pune",
            "parent_entity_id": "ent_op_zenith_auto",
            "family_id": "ent_fam_kulkarni_fixture",
            "linked_entity_ids": ["ent_inv_kulkarni_fo"],
            "is_foreign_mnc_subsidiary": False,
            "cross_sector_appearances": [],
            "created_at": now,
            "updated_at": now,
        },
        {
            "entity_id": "ent_op_zenith_auto",
            "entity_type": "operating_company",
            "canonical_name": "[FIXTURE] Zenith Auto Components Ltd",
            "aliases": ["Zenith Auto"],
            "identifiers": {"cin": "L29100MH1995PLC000001", "domain": "zenithauto-fixture.in"},
            "sector": "automotive",
            "geography": "India",
            "city_or_cluster": "Pune",
            "parent_entity_id": None,
            "family_id": "ent_fam_kulkarni_fixture",
            "linked_entity_ids": [],
            "is_foreign_mnc_subsidiary": False,
            "cross_sector_appearances": [],
            "created_at": now,
            "updated_at": now,
        },
        {
            "entity_id": "ent_inv_kulkarni_fo",
            "entity_type": "family_office",
            "canonical_name": "[FIXTURE] Kulkarni Family Ventures LLP",
            "aliases": [],
            "identifiers": {"llpin": "AAA-9999"},
            "sector": "automotive",
            "geography": "India",
            "city_or_cluster": "Pune",
            "parent_entity_id": None,
            "family_id": "ent_fam_kulkarni_fixture",
            "linked_entity_ids": ["ent_ind_arjun_pune"],
            "is_foreign_mnc_subsidiary": False,
            "cross_sector_appearances": [],
            "created_at": now,
            "updated_at": now,
        },
    ]


def _fixture_claims(run_id: str) -> list[dict[str, Any]]:
    now = _now()
    return [
        {
            "claim_id": "clm_own_001",
            "entity_id": "ent_ind_arjun_pune",
            "prospect_id": "pros_fixture_001",
            "field": "ownership_evidence",
            "value": "Arjun Kulkarni holds 54.2% promoter equity in Zenith Auto Components Ltd (standalone FY25 annual report).",
            "claim_type": "Verified fact",
            "source_url": "https://www.bseindia.com/fixture-shareholding-zenith",
            "document_id": "doc_bse_001",
            "supporting_excerpt": "Promoter Shareholding: Arjun Kulkarni - 54.20%; Standalone Net Assets: ₹420 crore as of 31-Mar-2025.",
            "publisher": "BSE India",
            "underlying_source_group": "bse_exchange_filing_fy25",
            "publication_date": "2025-05-20",
            "retrieval_timestamp": now,
            "verification_status": "verified",
            "calculation": None,
            "conflicts": [],
            "reviewer_notes": None,
        },
        {
            "claim_id": "clm_liq_001",
            "entity_id": "ent_ind_arjun_pune",
            "prospect_id": "pros_fixture_001",
            "field": "liquidity_evidence",
            "value": "Sold 2.1% stake via secondary block deal in 2024 for gross proceeds of ₹84 crore (pre-tax).",
            "claim_type": "Third-party report",
            "source_url": "https://www.livemint.com/fixture-zenith-block-deal",
            "document_id": "doc_mint_001",
            "supporting_excerpt": "Promoter Arjun Kulkarni offloaded 2.1% in an ₹84 crore secondary block trade.",
            "publisher": "Mint",
            "underlying_source_group": "mint_reporting_block_deal_2024",
            "publication_date": "2024-08-12",
            "retrieval_timestamp": now,
            "verification_status": "verified",
            "calculation": None,
            "conflicts": [],
            "reviewer_notes": "Gross proceeds before taxes/reinvestment.",
        },
    ]


def _fixture_contact(
    *,
    contact_id: str = "cnt_fixture_001",
    prospect_id: str = "pros_fixture_001",
    contact_type: str = "intermediary",
    email: str | None = "cfo.office@zenithauto-fixture.in",
    designation: str = "Chief Financial Officer",
    rel: str = "CFO of promoter-controlled Zenith Auto Components Ltd",
    rel_ev: str = "Named as CFO and key managerial personnel in Zenith Auto FY25 Annual Report (p. 18).",
    exact_source: str = "https://www.bseindia.com/fixture-annual-report-zenith",
) -> dict[str, Any]:
    return {
        "contact_id": contact_id,
        "prospect_id": prospect_id,
        "priority_rank": 4,
        "contact_person": "R. Subramanian [FIXTURE]",
        "designation": designation,
        "organization": "Zenith Auto Components Ltd [FIXTURE]",
        "relationship_to_principal": rel,
        "relationship_evidence": rel_ev,
        "potential_role_in_investment_decision": "Access route / financial diligence liaison; not automatically authorized to commit promoter or company funds.",
        "email": email,
        "phone": "+91-20-0000-0000",
        "linkedin": None,
        "business_address": "MIDC Chakan, Pune, Maharashtra 410501",
        "contact_type": contact_type,
        "exact_source": exact_source,
        "last_verified": "2026-12-02",
        "uncertainty": "Corporate finance executive; promoter approval required for any capital allocation.",
    }


def _fixture_prospect(
    run_id: str,
    *,
    review_status: str = "Evidence-supported prospect",
    qualification_basis: str = "company_net_assets",
    qualification_status: str = "qualified_company_net_assets",
    financial_metric: str = "Net Assets",
    accounting_basis: str = "standalone",
    amount: float | None = 420.0,
    ownership_or_control_evidence: str = "54.2% promoter equity in Zenith Auto Components Ltd (BSE FY25 filing).",
) -> dict[str, Any]:
    return {
        "prospect_id": "pros_fixture_001",
        "policy_version": "2.0.0",
        "entity_ids": {
            "person_id": "ent_ind_arjun_pune",
            "family_id": "ent_fam_kulkarni_fixture",
            "operating_company_id": "ent_op_zenith_auto",
            "holding_company_id": None,
            "investing_entity_id": "ent_inv_kulkarni_fo",
        },
        "person_or_family": "Arjun Kulkarni (Kulkarni Automotive Family) [FIXTURE]",
        "business_or_group": "Zenith Auto Components Ltd [FIXTURE]",
        "potential_investing_entity": "Kulkarni Family Ventures LLP [FIXTURE]",
        "potential_investing_entity_type": "family_office",
        "prospect_type": "Traditional Business Owner",
        "role_or_ownership": "Managing Director & Promoter (54.2% equity)",
        "wealth_creation_sector": "Automotive Components",
        "business_geography": "Pune, Maharashtra, India",
        "residence_base": "Pune, India",
        "discovery_route": "Regional industrial association directory (ACMA Western Region)",
        "regional_connection": "Pune–Chakan industrial belt, Maharashtra",
        "visibility_assessment": "Regional / trade-circle visibility",
        "visibility_assessment_basis": "Discovered via ACMA regional member list and exchange filings.",
        "capital_qualification": {
            "qualification_basis": qualification_basis,
            "qualifying_person_family_or_company": "Zenith Auto Components Ltd [FIXTURE]",
            "financial_metric": financial_metric,
            "accounting_basis": accounting_basis,
            "amount": amount,
            "currency": "INR",
            "effective_date": "2025-03-31",
            "ownership_or_control_evidence": ownership_or_control_evidence,
            "source_ids": ["company_exchange_filings"],
            "reported_or_estimated": "reported",
            "qualification_status": qualification_status,
            "limitations": "Company net assets are standalone FY25 book equity; passing ₹150 Cr does not establish liquidity or LP willingness.",
        },
        "ownership_evidence": ownership_or_control_evidence,
        "company_financials": {
            "entity_name": "Zenith Auto Components Ltd [FIXTURE]",
            "fiscal_year": "FY25",
            "accounting_basis": "standalone",
            "currency": "INR",
            "net_assets": "₹420 crore",
            "revenue": "₹1,420 crore",
            "pat": "₹118 crore",
            "ebitda": "₹210 crore",
            "market_cap_or_valuation": "₹3,800 crore",
            "company_cash_and_investments": "₹190 crore",
            "summary": "Standalone FY25 Net Assets ₹420 Cr; kept separate from personal wealth.",
        },
        "personal_family_wealth_evidence": "54.2% promoter stake in Zenith Auto (illiquid equity) plus 2024 secondary proceeds.",
        "estimated_stake_value_summary": "Illiquid promoter stake subject to lock-ins and market liquidity.",
        "liquidity_evidence": "₹84 crore gross pre-tax secondary block trade in Aug 2024; net deployable capital unverified.",
        "investment_activity": "Kulkarni Family Ventures LLP backed 3 Indian manufacturing/EV startups directly; no confirmed VC fund LP commitment.",
        "potential_relevance_to_247_vc": "Strong alignment with 247 VC's Advanced Manufacturing thesis.",
        "priority_assessment": {
            "priority": "P1",
            "rationale": "Promoter decision-maker (>₹150 Cr controlled net assets), documented 2024 secondary liquidity, regional industrial base.",
            "lp_type_distinction": "Possible first-time LP",
            "decision_maker_relevance": "Direct MD and FO principal",
            "capital_capacity_evidence": "Standalone net assets ₹420 Cr + 54.2% promoter stake",
            "liquidity_evidence_assessment": "Gross ₹84 Cr secondary in 2024",
            "investment_activity_assessment": "Direct angel/FO deals (LP status unconfirmed)",
            "fund_relevance_assessment": "Advanced manufacturing domain overlap",
            "verifiable_access": "CFO corporate route + verified LinkedIn",
            "evidence_quality_freshness": "High (2 independent sources incl. FY25 filing)",
        },
        "evidence_confidence": "High",
        "contact_ids": ["cnt_fixture_001"],
        "professional_linkedin": "https://www.linkedin.com/in/arjun-kulkarni-pune-fixture",
        "professional_email": None,
        "professional_phone": None,
        "contact_type_access_route": "CFO route (R. Subramanian) + verified principal LinkedIn",
        "source_urls": [
            "https://www.bseindia.com/fixture-shareholding-zenith",
            "https://www.livemint.com/fixture-zenith-block-deal",
        ],
        "claim_ids": ["clm_own_001", "clm_liq_001"],
        "open_questions": ["Confirm whether Kulkarni Family Ventures LLP invests as an AIF LP."],
        "prior_run_flags": [],
        "cross_sector_flags": [],
        "review_status": review_status,
        "analyst_relationship_status": None,
        "analyst_notes": None,
        "last_verified": "2026-12-02",
        "run_id": run_id,
    }


def _fixture_critic_decision(run_id: str) -> dict[str, Any]:
    return {
        "decision_id": "dec_critic_001",
        "run_id": run_id,
        "prospect_id": "pros_fixture_001",
        "reviewer_role": "independent_critic",
        "verdict": "approve_evidence_supported",
        "evidence_confidence": "High",
        "priority": "P1",
        "independent_source_groups_count": 2,
        "findings": [
            {
                "code": "SOURCE_INDEPENDENCE_OK",
                "severity": "info",
                "message": "Backed by standalone FY25 BSE filing and separate Mint reporting.",
                "claim_id": None,
            }
        ],
        "open_questions": ["Confirm AIF LP mandate."],
        "checked_claim_ids": ["clm_own_001", "clm_liq_001"],
        "decided_at": _now(),
    }


def _process_reserve_worker(args: tuple[str, int]) -> bool:
    budget_file, idx = args
    tracker = BudgetTracker(Path(budget_file))
    try:
        tracker.reserve(f"proc_{idx}", searches=1, pages=2, credits=2, tasks=1)
        return True
    except BudgetExceededError:
        return False


def test_150_crore_qualification_rules_and_contact_attribution(tmp_path: Path) -> None:
    ws = _create_temp_workspace(tmp_path)
    init_scouting_run(
        ws,
        sector="Automotive",
        prompt="Test ₹150 Cr rules",
        max_searches=5,
        max_pages=5,
        max_credits=5,
        run_id="run_150cr",
    )
    store = RunStateStore(ws, "run_150cr")
    for ent in _fixture_entities():
        store.save_entity(ent)
    for clm in _fixture_claims("run_150cr"):
        store.save_claim(clm)
    store.save_review(_fixture_critic_decision("run_150cr"))

    # 1. Company net-assets (>150 Cr standalone) + CFO fallback contact with relationship evidence PASS
    store.save_contact(_fixture_contact())
    store.save_candidate(_fixture_prospect("run_150cr"))
    assert validate_run_records(ws, store).valid is True

    # 2. Personal/family net worth (>150 Cr) PASSES
    p_nw = _fixture_prospect(
        "run_150cr",
        qualification_basis="individual_family_net_worth",
        qualification_status="qualified_net_worth",
        financial_metric="Family Net Worth",
        accounting_basis="individual_reported",
        amount=210.0,
        ownership_or_control_evidence="Primary promoter family holding 54.2% direct equity + reported family net worth.",
    )
    store.save_candidate(p_nw)
    assert validate_run_records(ws, store).valid is True

    # 3. Revenue-only evidence DOES NOT PASS
    p_rev = _fixture_prospect("run_150cr", financial_metric="Annual Revenue", amount=1420.0)
    store.save_candidate(p_rev)
    codes = {i.code for i in validate_run_records(ws, store).issues}
    assert "DISALLOWED_QUALIFICATION_METRIC" in codes

    # 4. Director-only evidence DOES NOT establish ownership
    p_dir = _fixture_prospect(
        "run_150cr",
        ownership_or_control_evidence="Director only on MCA master data",
    )
    store.save_candidate(p_dir)
    codes_dir = {i.code for i in validate_run_records(ws, store).issues}
    assert "DIRECTOR_ONLY_NOT_OWNERSHIP" in codes_dir

    # 5. Unsupported wealth CANNOT be promoted (remains provisional / needs_review)
    p_unsup = _fixture_prospect(
        "run_150cr",
        qualification_basis="not_verified",
        qualification_status="provisional",
        amount=None,
    )
    store.save_candidate(p_unsup)
    assert "UNSUPPORTED_WEALTH_PROVISIONAL_ONLY" in {i.code for i in validate_run_records(ws, store).issues}
    p_unsup["review_status"] = "Needs Review"
    store.save_candidate(p_unsup)
    assert validate_run_records(ws, store).valid is True

    # 6. Standalone vs. consolidated accounting basis must be explicit for company net assets
    p_acct = _fixture_prospect("run_150cr", accounting_basis="not_specified")
    store.save_candidate(p_acct)
    assert "ACCOUNTING_BASIS_UNSPECIFIED" in {i.code for i in validate_run_records(ws, store).issues}

    # Restore valid prospect and test Contact attribution rules
    store.save_candidate(_fixture_prospect("run_150cr"))

    # 7. Filing CS email labeled 'direct' FAILS
    bad_cs_contact = _fixture_contact(
        contact_id="cnt_bad_cs",
        contact_type="direct",
        email="cs@zenithauto-fixture.in",
        designation="Company Secretary",
        exact_source="MCA Form MGT-7 Annual Return",
    )
    store.save_contact(bad_cs_contact)
    assert "FILING_EMAIL_MISATTRIBUTED_AS_DIRECT" in {i.code for i in validate_run_records(ws, store).issues}

    # Labeling it properly as 'company_secretary' passes
    bad_cs_contact["contact_type"] = "company_secretary"
    store.save_contact(bad_cs_contact)

    # 8. Close-person / intermediary with surname-only evidence FAILS
    bad_rel = _fixture_contact(
        contact_id="cnt_bad_rel",
        contact_type="intermediary",
        rel="Close family associate",
        rel_ev="Same surname Kulkarni on public event photo",
    )
    store.save_contact(bad_rel)
    assert "UNSUPPORTED_RELATIONSHIP_EVIDENCE" in {i.code for i in validate_run_records(ws, store).issues}


def test_new_sheet_every_run_retry_reuse_and_prior_run_overlap_flagging(tmp_path: Path) -> None:
    ws = _create_temp_workspace(tmp_path)
    client = FakeSheetsClient()

    # Run 1 in Automotive -> creates Sheet 1 with 5 tabs
    init_scouting_run(
        ws, sector="Automotive", prompt="Run 1", max_searches=10, max_pages=20, max_credits=30, run_id="run_auto_1"
    )
    s1 = RunStateStore(ws, "run_auto_1")
    for ent in _fixture_entities():
        s1.save_entity(ent)
    for clm in _fixture_claims("run_auto_1"):
        s1.save_claim(clm)
    s1.save_contact(_fixture_contact())
    s1.save_candidate(_fixture_prospect("run_auto_1"))
    s1.save_review(_fixture_critic_decision("run_auto_1"))
    build_state_coverage_plan(
        s1, sector="Automotive", regions=[{"region": "West", "state": "Maharashtra", "clusters": ["Pune-Chakan"]}]
    )
    resolve_run_entities(s1, RegistryManager(ws), sector="Automotive")

    pub1 = publish_run_to_sheets(ws, "run_auto_1", client)
    assert pub1["readback_verified"] is True
    assert client.create_calls == 1
    assert set(client.sheets[pub1["spreadsheet_id"]]["tabs"].keys()) == set(REQUIRED_TABS)

    # Simulate analyst notes on Sheet 1, then retry SAME run_id -> MUST reuse Sheet 1 & preserve notes
    sid1 = pub1["spreadsheet_id"]
    p_rows = client.sheets[sid1]["tabs"]["Prospects"]
    rel_idx = p_rows[0].index("Relationship Status (Analyst)")
    notes_idx = p_rows[0].index("Analyst Notes")
    p_rows[1][rel_idx] = "Contacted"
    p_rows[1][notes_idx] = "Spoke to CFO office."

    pub1_retry = publish_run_to_sheets(ws, "run_auto_1", client)
    assert client.create_calls == 1
    assert pub1_retry["spreadsheet_id"] == sid1
    assert client.sheets[sid1]["tabs"]["Prospects"][1][rel_idx] == "Contacted"
    assert client.sheets[sid1]["tabs"]["Prospects"][1][notes_idx] == "Spoke to CFO office."

    # Run 2 in SAME sector ("Automotive") -> MUST create a NEW spreadsheet (Sheet 2), preserve Sheet 1, and flag overlap!
    init_scouting_run(
        ws, sector="Automotive", prompt="Run 2", max_searches=10, max_pages=20, max_credits=30, run_id="run_auto_2"
    )
    s2 = RunStateStore(ws, "run_auto_2")
    for ent in _fixture_entities():
        s2.save_entity(ent)
    for clm in _fixture_claims("run_auto_2"):
        s2.save_claim(clm)
    s2.save_contact(_fixture_contact())
    s2.save_candidate(_fixture_prospect("run_auto_2"))
    s2.save_review(_fixture_critic_decision("run_auto_2"))

    dedup2 = resolve_run_entities(s2, RegistryManager(ws), sector="Automotive")
    assert any("run_auto_1" in ov["prior_runs"] for ov in dedup2.prior_run_overlaps)
    cand2 = s2.load_candidates()[0]
    assert cand2["review_status"] != "Excluded"
    assert any("run_auto_1" in flag for flag in cand2["prior_run_flags"])

    pub2 = publish_run_to_sheets(ws, "run_auto_2", client)
    assert client.create_calls == 2
    assert pub2["spreadsheet_id"] != sid1
    assert pub2["readback_verified"] is True

    # Tampered read-back fails verification cleanly
    client.tamper_readback = True
    pub_bad = publish_run_to_sheets(ws, "run_auto_2", client)
    assert pub_bad["readback_verified"] is False
    assert pub_bad["publication_succeeded"] is False


def test_parallel_firecrawl_cache_sharing_inflight_and_credit_ledger(tmp_path: Path) -> None:
    ws = _create_temp_workspace(tmp_path)
    ledger = CreditLedger(ws)
    assert ledger.snapshot()["monthly_ceiling_credits"] == 1100

    budget = BudgetTracker(
        ws / "budget.json",
        limits={"max_searches": 10, "max_pages": 10, "max_crawls": 1, "max_credits": 20, "max_tasks": 10},
        credit_ledger=ledger,
        run_id="run_fc_share",
    )
    discovered = [
        {"name": "firecrawl_scrape", "inputSchema": {"properties": {"url": {}, "formats": {}}, "required": ["url"]}}
    ]
    caps = inspect_tools(discovered)
    call_count = {"n": 0}

    def slow_caller(name: str, params: dict[str, Any]) -> dict[str, Any]:
        call_count["n"] += 1
        time.sleep(0.08)
        return {
            "data": {
                "markdown": "Zenith Auto Standalone Net Assets ₹420 Cr",
                "metadata": {"statusCode": 200, "creditsUsed": 2},
            }
        }

    shared_cache = ws / "shared_cache"
    fc = FirecrawlAdapter(
        caps, slow_caller, ws / "run1_cache", ws / "jobs", budget, shared_cache_dir=shared_cache
    )

    # 5 parallel threads request the exact same URL simultaneously -> in-flight coalescing triggers ONLY 1 MCP call
    with ThreadPoolExecutor(max_workers=5) as pool:
        pages = list(pool.map(lambda _: fc.scrape("https://bseindia.com/zenith/?utm_source=test"), range(5)))

    assert call_count["n"] == 1
    assert sum(1 for p in pages if not p["cache_hit"]) == 1
    assert budget.snapshot()["actual_reported_credits"] == 2
    assert ledger.snapshot()["totals"]["actual_reported_credits"] == 2
    assert ledger.snapshot()["totals"]["remaining_allowance_estimate"] == 1098

    # A second run sharing shared_cache_dir reuses the cached page with 0 new MCP calls
    budget2 = BudgetTracker(
        ws / "budget2.json",
        limits={"max_searches": 5, "max_pages": 5, "max_crawls": 0, "max_credits": 10, "max_tasks": 5},
        credit_ledger=ledger,
        run_id="run_fc_share_2",
    )
    fc2 = FirecrawlAdapter(
        caps, slow_caller, ws / "run2_cache", ws / "jobs2", budget2, shared_cache_dir=shared_cache
    )
    cached_page = fc2.scrape("https://bseindia.com/zenith")
    assert cached_page["cache_hit"] is True
    assert call_count["n"] == 1

    # Provider balance reconciliation accounts for external usage
    rec = ledger.reconcile_provider_balance(1050)
    assert rec["totals"]["remaining_allowance_estimate"] == 1050


def test_cross_process_reservations_barriers_resume_and_blocked_source(tmp_path: Path) -> None:
    ws = _create_temp_workspace(tmp_path)
    pf = run_preflight(ws, probe_live=False)
    assert pf["ok"] is True
    assert pf["policy_version"] == "2.0.0"

    # Unapproved budget refuses init-run; persisting limits allows subsequent init-run
    with pytest.raises(ValueError):
        init_scouting_run(ws, sector="Chemicals", prompt="Scout chemicals LPs")
    persist_run_limits(ws, max_searches=8, max_pages=20, max_crawls=1, max_credits=120)

    assignment = init_scouting_run(ws, sector="Chemicals", prompt="Scout chemicals LPs", run_id="run_chem_01")
    store = RunStateStore(ws, assignment["run_id"])
    store.claim_task("task_01_plan")
    store.complete_task("task_01_plan")
    store.claim_task("task_02_discovery_coord")

    child = make_task(
        run_id=store.run_id,
        task_id="task_disc_gj",
        role="industry_cluster_scout",
        coordinator="discovery_coordinator",
        pass_name="discover",
        dependencies=[],
        input_schema="plan.json",
        output_schema="schemas/prospect.schema.json",
        allowed_tools=["firecrawl_search"],
        idempotency_key=f"{store.run_id}:disc:gujarat",
    )
    store.register_child_task("task_02_discovery_coord", child)
    with pytest.raises(ValueError, match="child tasks remain active"):
        store.complete_task("task_02_discovery_coord")

    # Simulate interruption while child is running -> resume preserves task_01_plan & recovers child
    store.claim_task("task_disc_gj")
    rec = store.resume_interrupted_tasks()
    assert "task_01_plan" in rec["preserved_completed"]
    assert "task_disc_gj" in rec["recovered_from_running"]

    store.claim_task("task_disc_gj")
    store.complete_task("task_disc_gj")
    store.claim_task("task_02_discovery_coord")
    store.complete_task("task_02_discovery_coord")
    assert [t["task_id"] for t in next_ready_tasks(store)] == ["task_03_entity_resolution"]

    # Cross-process budget reservation enforcement
    bpath = ws / "proc_budget.json"
    bt = BudgetTracker(bpath, limits={"max_searches": 5, "max_pages": 5, "max_crawls": 0, "max_credits": 5, "max_tasks": 5})
    with ProcessPoolExecutor(max_workers=4) as pool:
        ok_list = list(pool.map(_process_reserve_worker, [(str(bpath), i) for i in range(6)]))
    assert sum(1 for x in ok_list if x) == 2
    assert bt.remaining()["pages"] == 1

    # Blocked source fallback
    sreg = SourceRegistry(ws)
    caps = inspect_tools([{"name": "firecrawl_scrape", "inputSchema": {"properties": {"url": {}}, "required": ["url"]}}])
    fc = FirecrawlAdapter(
        caps,
        lambda n, p: {"data": {"markdown": "CAPTCHA verify you are human", "metadata": {"statusCode": 403}}},
        ws / "c",
        ws / "j",
        bt,
        source_registry=sreg,
    )
    with pytest.raises(FirecrawlAccessRestrictedError):
        fc.scrape("https://www.mca.gov.in/mcafoportal/view")
    route = sreg.route_for_claim("corporate_identity")
    assert route.skipped_restricted_sources[0]["source_id"] == "mca_public"
    assert route.ordered_sources[0]["source_id"] == "company_exchange_filings"

    # Follow-up loop bound
    create_targeted_followup_task(
        store, prospect_id="p1", question="Verify equity split", role="ownership_financial_researcher", source_ids=["company_exchange_filings"], loop_index=1
    )
    with pytest.raises(ValueError, match="exceeds bounded max_loops"):
        create_targeted_followup_task(
            store, prospect_id="p1", question="Loop 3", role="ownership_financial_researcher", source_ids=["company_exchange_filings"], loop_index=3, max_loops=2
        )

    assert sanitize_cell_value("=cmd|calc") == "'=cmd|calc"
    assert generate_run_summary(ws, "run_chem_01")


def test_terminal_app_wizards_and_firecrawl_config_merge(tmp_path: Path) -> None:
    ws = _create_temp_workspace(tmp_path)
    mcp_cfg = tmp_path / "mcp_config.json"
    mcp_cfg.write_text(
        json.dumps({"mcpServers": {"existing-tool": {"url": "https://example.com/mcp"}}}),
        encoding="utf-8",
    )
    configure_firecrawl_mcp(mcp_cfg, mode="oauth")
    saved_mcp = json.loads(mcp_cfg.read_text(encoding="utf-8"))
    assert "existing-tool" in saved_mcp["mcpServers"]
    assert saved_mcp["mcpServers"]["firecrawl"]["url"] == "https://mcp.firecrawl.dev/v2/mcp-oauth"

    answers = iter(
        [
            "120", "8", "20", "0", "250", "",  # action_configure_limits
            "Textiles", "Traditional spinning mill promoters", "", "",  # action_init_run_wizard
        ]
    )
    app = TerminalApp(
        ws,
        probe_live=False,
        input_fn=lambda _: next(answers),
        mcp_config_path=mcp_cfg,
    )
    pf = app.render_dashboard()
    assert pf["ok"] is True
    app.render_architecture()
    app.action_inspect_sources()

    cfg = app.action_configure_limits()
    assert cfg["credit_policy"]["approved_per_run_policy"]["per_run_cap"] == 120

    assignment = app.action_init_run_wizard()
    store = RunStateStore(ws, assignment["run_id"])
    cov = store.load_coverage()
    assert cov is not None and len(cov["regions"]) == 3
    app.action_inspect_run(assignment["run_id"])


def test_multi_provider_connections_and_hyperbrowser_5000_ledger(tmp_path: Path) -> None:
    ws = _create_temp_workspace(tmp_path)
    mcp_cfg = tmp_path / "mcp_config.json"

    # Save keys for Firecrawl, Tavily, Spider, Hyperbrowser in local .env & register stdio MCPs
    save_dotenv_key(ws / ".env", "TAVILY_API_KEY", "tvly-fixture-secret-123456")
    save_dotenv_key(ws / ".env", "SPIDER_API_KEY", "sk-fixture-spider-1234567890")
    save_dotenv_key(ws / ".env", "HYPERBROWSER_API_KEY", "hb_fixture-hyper-1234567890")
    configure_provider_mcp(mcp_cfg, provider_id="tavily", mode="stdio", api_key="tvly-fixture-secret-123456")
    configure_provider_mcp(mcp_cfg, provider_id="spider", mode="stdio", api_key="sk-fixture-spider-1234567890")
    configure_provider_mcp(mcp_cfg, provider_id="hyperbrowser", mode="stdio", api_key="hb_fixture-hyper-1234567890")

    env_loaded = load_dotenv(ws / ".env")
    assert env_loaded["TAVILY_API_KEY"] == "tvly-fixture-secret-123456"

    statuses = inspect_all_providers(ws, mcp_cfg)
    assert statuses["tavily"]["api_key_configured"] is True
    assert statuses["tavily"]["mcp_configured"] is True
    assert statuses["spider"]["mcp_configured"] is True
    assert statuses["hyperbrowser"]["mcp_configured"] is True
    assert statuses["hyperbrowser"]["default_monthly_credits"] == 5000
    assert "tvly-fixture" not in statuses["tavily"]["masked_key"] or "..." in statuses["tavily"]["masked_key"]

    # Secret redaction scrubs Tavily, Spider, and Hyperbrowser tokens too
    scrubbed = redact_secrets("tvly-abc1234567890123 hb_xyz1234567890123 sk-1234567890abcdef1234")
    assert scrubbed == "[REDACTED_SECRET] [REDACTED_SECRET] [REDACTED_SECRET]"

    # CreditLedger tracks Hyperbrowser 5,000/month separately from Firecrawl 1,100/month
    ledger = CreditLedger(ws)
    snap = ledger.snapshot()
    assert snap["providers"]["firecrawl"]["monthly_ceiling_credits"] == 1100
    assert snap["providers"]["hyperbrowser"]["monthly_ceiling_credits"] == 5000
    ledger.record_provider_usage("hyperbrowser", actual_reported=250)
    snap2 = ledger.snapshot()
    assert snap2["providers"]["hyperbrowser"]["remaining_allowance_estimate"] == 4750
    assert snap2["providers"]["firecrawl"]["remaining_allowance_estimate"] == 1100
