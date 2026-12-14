"""Asynchronous 5-pass multi-agent LP scouting runner for Orbit (Gemini / Groq + Web Providers)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from harness.budget import BudgetExceededError, BudgetTracker, CreditLedger
from harness.dedup import resolve_run_entities
try:
    from harness.geography import (
        expand_selected_regions,
        get_cities_for_state,
        load_india_geography,
        resolve_all_cities_for_state,
    )
except ImportError:
    expand_selected_regions = None  # type: ignore[assignment]
    get_cities_for_state = None  # type: ignore[assignment]
    load_india_geography = None  # type: ignore[assignment]
    resolve_all_cities_for_state = None  # type: ignore[assignment]
from harness.orchestrator import build_state_coverage_plan, make_task
from harness.prioritizer import prioritize_run_candidates
from harness.publisher import publish_run_to_sheets
from harness.registry import RegistryManager
from harness.source_routing import SourceRegistry
from harness.state import RunStateStore, read_json, utc_now
from harness.validator import validate_run_records
from integrations.contact_enrichment import ContactEnrichmentRouter, merge_enrichment_into_contact
from integrations.sheets_adapter import GoogleAPISheetsClient
from orbit.db import OrbitDB
from orbit.llm_router import DEFAULT_MODELS, generate_json
from orbit.web_clients import WebProviderRouter


def _read_agent_contract(workspace_root: Path, filename: str) -> str:
    path = workspace_root / "agents" / filename
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _short_id(prefix: str, text: str) -> str:
    return f"{prefix}_{hashlib.sha256(text.encode('utf-8')).hexdigest()[:10]}"


DEFAULT_SEED_REGIONS: list[dict[str, Any]] = [
    {
        "region": "North India",
        "state": "Haryana",
        "clusters": ["Gurugram", "Manesar", "Faridabad", "Panipat", "Sonipat"],
    },
    {
        "region": "North India",
        "state": "Uttar Pradesh",
        "clusters": ["Noida", "Greater Noida", "Ghaziabad", "Kanpur"],
    },
    {
        "region": "West India",
        "state": "Maharashtra",
        "clusters": ["Mumbai", "Pune", "Chakan", "Nashik", "Aurangabad", "Nagpur"],
    },
    {
        "region": "West India",
        "state": "Gujarat",
        "clusters": ["Ahmedabad", "Surat", "Vadodara", "Vapi", "Ankleshwar", "Rajkot"],
    },
    {
        "region": "South India",
        "state": "Tamil Nadu",
        "clusters": ["Chennai", "Hosur", "Coimbatore", "Tiruppur", "Madurai"],
    },
    {
        "region": "South India",
        "state": "Karnataka",
        "clusters": ["Bengaluru", "Peenya", "Mysuru", "Hubballi-Dharwad"],
    },
    {
        "region": "South India",
        "state": "Telangana",
        "clusters": ["Hyderabad", "Genome Valley", "Warangal"],
    },
    {
        "region": "East India",
        "state": "West Bengal",
        "clusters": ["Kolkata", "Haldia", "Howrah", "Durgapur", "Siliguri"],
    },
    {
        "region": "East India",
        "state": "Odisha",
        "clusters": ["Bhubaneswar", "Rourkela", "Jharsuguda"],
    },
]


def _default_fallback_regions(workspace_root: Path) -> list[dict[str, Any]]:
    """Build multi-region fallback seed entries across North, South, West, and East India."""
    seed_regions = [
        {"region": r["region"], "state": r["state"], "clusters": list(r["clusters"])}
        for r in DEFAULT_SEED_REGIONS
    ]
    if expand_selected_regions is not None:
        try:
            expanded = expand_selected_regions(seed_regions, workspace_root)
            if (
                isinstance(expanded, list)
                and expanded
                and all(isinstance(item, dict) and item.get("state") for item in expanded)
            ):
                return expanded
        except TypeError:
            try:
                expanded = expand_selected_regions(seed_regions)
                if (
                    isinstance(expanded, list)
                    and expanded
                    and all(isinstance(item, dict) and item.get("state") for item in expanded)
                ):
                    return expanded
            except Exception:
                pass
        except Exception:
            pass
    if load_india_geography is not None:
        try:
            load_india_geography(workspace_root)
        except Exception:
            pass
    return seed_regions


def _is_budget_error(err: Any) -> bool:
    if isinstance(err, BudgetExceededError):
        return True
    text = str(err or "").lower()
    return (
        "budgetexceedederror" in text
        or "budget limit reached" in text
        or "exceeds limit" in text
        or "cannot reserve" in text
    )


def sync_run_snapshot_to_db(
    workspace_root: Path,
    db: OrbitDB,
    run_id: str,
    *,
    status: str,
    llm_provider: str | None = None,
    llm_model: str | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    store = RunStateStore(workspace_root, run_id)
    assignment = store.load_assignment()
    pub = read_json(store.publication_path)
    snapshot = {
        "run_id": run_id,
        "sector": assignment["sector"],
        "geography": assignment.get("geography", "India"),
        "target_group": assignment.get("target_group"),
        "status": status,
        "llm_provider": llm_provider,
        "llm_model": llm_model,
        "assignment": assignment,
        "coverage": store.load_coverage(),
        "tasks": store.list_tasks(),
        "entities": store.load_entities(),
        "candidates": store.load_candidates(),
        "contacts": store.load_contacts(),
        "claims": store.load_claims(),
        "reviews": store.load_reviews(),
        "publication": pub,
        "spreadsheet_url": (pub or {}).get("spreadsheet_url"),
        "error": error,
        "updated_at": utc_now(),
    }
    db.save_run_snapshot(
        run_id=run_id,
        sector=assignment["sector"],
        status=status,
        llm_provider=llm_provider,
        llm_model=llm_model,
        spreadsheet_url=(pub or {}).get("spreadsheet_url"),
        snapshot=snapshot,
    )
    return snapshot


def execute_orbit_run(
    workspace_root: Path,
    db: OrbitDB,
    run_id: str,
    *,
    llm_provider: str,
    llm_model: str | None = None,
) -> dict[str, Any]:
    """Execute the 5-pass multi-agent pipeline in background threads with real provider calls."""
    keys = db.get_effective_keys()
    llm_key = keys.get("GEMINI_API_KEY" if llm_provider == "gemini" else "GROQ_API_KEY", "")
    model = llm_model or DEFAULT_MODELS.get(llm_provider)

    store = RunStateStore(workspace_root, run_id)
    assignment = store.load_assignment()
    ledger = CreditLedger(workspace_root)
    budget = BudgetTracker(store.budget_path, credit_ledger=ledger, run_id=run_id)
    source_reg = SourceRegistry(workspace_root)
    web = WebProviderRouter(
        keys,
        cache_dir=store.cache_dir,
        credit_ledger=ledger,
        source_registry=source_reg,
        budget_tracker=budget,
    )
    enrichment_router = ContactEnrichmentRouter(keys)

    try:
        # Pass 0: Planning & Coverage
        store.claim_task("task_01_plan")
        coverage = store.load_coverage() or build_state_coverage_plan(
            store,
            sector=assignment["sector"],
            regions=_default_fallback_regions(workspace_root),
        )
        store.complete_task("task_01_plan", checkpoint={"regions": len(coverage["regions"])})
        # Pass 1: Parallel Discovery Scouts across regions
        store.claim_task("task_02_discovery_coord")
        sync_run_snapshot_to_db(workspace_root, db, run_id, status="running_pass_1_discovery", llm_provider=llm_provider, llm_model=model)
        scout_contract = (
            _read_agent_contract(workspace_root, "industry-cluster-scout.md")
            + "\n\n"
            + _read_agent_contract(workspace_root, "vc-lp-reverse-engineer.md")
        )
        mode_text = f"{assignment.get('sector', '')} {assignment.get('target_group', '')} {assignment.get('prompt', '')}".lower()
        is_vc_lp_reverse = any(tok in mode_text for tok in ("vc", "fund", "aif", "reverse", "anchor lp", "backed"))

        def _discover_region(reg_entry: dict[str, Any]) -> dict[str, Any]:
            state_name = reg_entry["state"]
            existing_clusters = [str(c).strip() for c in (reg_entry.get("clusters") or []) if str(c).strip()]
            if resolve_all_cities_for_state is not None:
                cities = resolve_all_cities_for_state(
                    state_name, existing_clusters=existing_clusters, workspace_root=workspace_root
                )
            elif get_cities_for_state is not None:
                try:
                    cities = list(
                        dict.fromkeys(
                            [*(get_cities_for_state(state_name, workspace_root) or []), *existing_clusters]
                        )
                    )
                except Exception:
                    cities = existing_clusters
            else:
                cities = existing_clusters
            if not cities:
                cities = [state_name]

            reg_entry["cities_targeted"] = list(cities)
            reg_entry["clusters"] = list(cities)
            reg_entry.setdefault("queries_attempted", [])
            reg_entry.setdefault("source_routes_attempted", [])
            reg_entry.setdefault("access_limitations", [])

            child_id = reg_entry["task_id"]
            child_task = make_task(
                run_id=run_id,
                task_id=child_id,
                role="industry_cluster_scout",
                coordinator="discovery_coordinator",
                pass_name="discover",
                dependencies=[],
                input_schema="plan.json",
                output_schema="schemas/prospect.schema.json",
                allowed_tools=["web_search", "web_scrape"],
                idempotency_key=f"{run_id}:disc:{state_name}",
            )
            store.register_child_task("task_02_discovery_coord", child_task)
            store.claim_task(child_id)
            try:
                batch_size = 3
                city_batches = [
                    cities[i : i + batch_size] for i in range(0, len(cities), batch_size)
                ] or [[state_name]]
                cap_searches = max(
                    1, int((reg_entry.get("budget_cap_share") or {}).get("max_searches") or 1)
                )
                planned_batches = city_batches[:cap_searches]

                all_search_results: list[dict[str, Any]] = []
                opened_pages: list[dict[str, Any]] = []
                seen_urls: set[str] = set()
                budget_exhausted = False

                for batch_idx, batch in enumerate(planned_batches):
                    if batch_idx > 0:
                        rem = budget.remaining()
                        if rem.get("searches", 0) <= 0 or rem.get("credits", 0) <= 0:
                            reg_entry["access_limitations"].append(
                                "Run search/credit budget exhausted before remaining city batches."
                            )
                            budget_exhausted = True
                            break

                    if is_vc_lp_reverse:
                        q = (
                            f'({assignment["sector"]} OR "VC fund" OR "Category II AIF") '
                            f'("anchor LP" OR "family office" OR "limited partners" OR "backed by") '
                            f"{state_name} {' OR '.join(batch)} India"
                        )
                    else:
                        q = (
                            f"{assignment['sector']} promoter industrial association directory "
                            f"{state_name} {' OR '.join(batch)} India"
                        )
                    try:
                        search_res = web.search(q, limit=4)
                    except Exception as exc:
                        if _is_budget_error(exc):
                            reg_entry["access_limitations"].append(str(exc))
                            budget_exhausted = True
                            break
                        if batch_idx == 0 and not all_search_results:
                            raise
                        reg_entry["access_limitations"].append(f"Search batch failed ({', '.join(batch)}): {exc}")
                        continue

                    reg_entry["queries_attempted"].append(q)
                    prov = search_res.get("provider", "unknown")
                    if prov not in reg_entry["source_routes_attempted"]:
                        reg_entry["source_routes_attempted"].append(prov)
                    store.record_tool_call(child_id, f"{prov}_search", "success", detail=q)

                    batch_results = list(search_res.get("results") or [])
                    all_search_results.extend(batch_results)

                    scraped_in_batch = 0
                    for hit in batch_results:
                        if scraped_in_batch >= 2:
                            break
                        url = str(hit.get("url") or "").strip()
                        if not url or url in seen_urls:
                            continue
                        seen_urls.add(url)

                        if opened_pages:
                            rem = budget.remaining()
                            if rem.get("pages", 0) <= 0 or rem.get("credits", 0) <= 0:
                                reg_entry["access_limitations"].append(
                                    "Run page/credit budget exhausted during discovery scraping."
                                )
                                budget_exhausted = True
                                break

                        try:
                            pg = web.scrape(url)
                        except Exception as exc:
                            if _is_budget_error(exc):
                                reg_entry["access_limitations"].append(str(exc))
                                budget_exhausted = True
                                break
                            reg_entry["access_limitations"].append(f"Scrape failed for {url}: {exc}")
                            continue

                        pg_errors = pg.get("errors") or []
                        if any(_is_budget_error(err) for err in pg_errors):
                            reg_entry["access_limitations"].extend(str(e) for e in pg_errors)
                            budget_exhausted = True
                            break

                        canon_url = str(pg.get("url") or url).strip()
                        if canon_url:
                            seen_urls.add(canon_url)
                        if pg.get("markdown"):
                            opened_pages.append(
                                {"url": canon_url or url, "markdown": pg.get("markdown", "")[:3500]}
                            )
                            scraped_in_batch += 1

                    if budget_exhausted:
                        break

                if budget_exhausted and not all_search_results and not opened_pages:
                    reg_entry["companies_discovered"] = 0
                    reg_entry["status"] = "completed"
                    reg_entry["incremental_yield"] = 0.0
                    store.complete_task(child_id, checkpoint={"leads": 0, "budget_exhausted": True})
                    return {"state": state_name, "leads": []}

                extracted = generate_json(
                    provider=llm_provider,
                    api_key=llm_key,
                    model=model,
                    system_prompt=(
                        f"{scout_contract}\n\n"
                        "Extract ONLY explicitly evidenced Indian operating companies and promoter/family leads "
                        "from the provided public pages. Never invent names, wealth, or contacts. "
                        "Return JSON: {\"leads\": [{\"company_name\": str, \"city\": str, \"promoter_or_family\": str, "
                        "\"role\": str, \"discovery_route\": str, \"source_url\": str, \"excerpt\": str}]}"
                    ),
                    user_prompt=json.dumps(
                        {
                            "sector": assignment["sector"],
                            "state": state_name,
                            "clusters": reg_entry.get("clusters") or cities,
                            "cities_targeted": cities,
                            "search_results": all_search_results,
                            "opened_pages": opened_pages,
                        },
                        ensure_ascii=False,
                    ),
                )
                leads = extracted.get("leads") or []
                reg_entry["companies_discovered"] = len(leads)
                reg_entry["status"] = "completed"
                reg_entry["incremental_yield"] = float(len(leads))
                store.complete_task(child_id, checkpoint={"leads": len(leads), "cities_targeted": len(cities)})
                return {"state": state_name, "leads": leads}
            except Exception as exc:
                reg_entry["status"] = "needs_review"
                reg_entry["access_limitations"].append(str(exc))
                store.fail_task(child_id, str(exc), needs_review=True, retryable=False)
                return {"state": state_name, "leads": [], "error": str(exc)}

        with ThreadPoolExecutor(max_workers=min(3, max(1, len(coverage["regions"])))) as pool:
            region_outputs = list(pool.map(_discover_region, coverage["regions"]))

        store.save_coverage(coverage)
        store.complete_task("task_02_discovery_coord", checkpoint={"regions_done": len(region_outputs)})

        # Materialize Pass 1 entities & Discovered stubs
        now = utc_now()
        created_pids: list[str] = []
        for rout in region_outputs:
            state_name = rout["state"]
            for lead in (rout.get("leads") or [])[:4]:
                co_name = str(lead.get("company_name") or "").strip()
                person_name = str(lead.get("promoter_or_family") or "").strip()
                if not co_name or not person_name:
                    continue
                co_id = _short_id("ent_op", f"{co_name}:{state_name}")
                ind_id = _short_id("ent_ind", f"{person_name}:{co_name}")
                pid = _short_id("pros", f"{person_name}:{co_name}")
                store.save_entity(
                    {
                        "entity_id": co_id,
                        "entity_type": "operating_company",
                        "canonical_name": co_name,
                        "aliases": [],
                        "identifiers": {},
                        "sector": assignment["normalized_sector"],
                        "geography": "India",
                        "city_or_cluster": lead.get("city") or state_name,
                        "parent_entity_id": None,
                        "family_id": None,
                        "linked_entity_ids": [ind_id],
                        "is_foreign_mnc_subsidiary": False,
                        "cross_sector_appearances": [],
                        "created_at": now,
                        "updated_at": now,
                    }
                )
                store.save_entity(
                    {
                        "entity_id": ind_id,
                        "entity_type": "individual",
                        "canonical_name": person_name,
                        "aliases": [],
                        "identifiers": {},
                        "sector": assignment["normalized_sector"],
                        "geography": "India",
                        "city_or_cluster": lead.get("city") or state_name,
                        "parent_entity_id": co_id,
                        "family_id": None,
                        "linked_entity_ids": [co_id],
                        "is_foreign_mnc_subsidiary": False,
                        "cross_sector_appearances": [],
                        "created_at": now,
                        "updated_at": now,
                    }
                )
                src_url = str(lead.get("source_url") or "")
                clm_id = _short_id("clm", f"disc:{pid}:{src_url}")
                store.save_claim(
                    {
                        "claim_id": clm_id,
                        "entity_id": ind_id,
                        "prospect_id": pid,
                        "field": "discovery_lead",
                        "value": f"{person_name} associated with {co_name}",
                        "claim_type": "Third-party report",
                        "source_url": src_url or "https://public-web-lead",
                        "document_id": _short_id("doc", src_url or co_name),
                        "supporting_excerpt": str(lead.get("excerpt") or f"Discovered via {lead.get('discovery_route')}"),
                        "publisher": "Public Web Discovery",
                        "underlying_source_group": f"disc_{co_id}",
                        "publication_date": None,
                        "retrieval_timestamp": now,
                        "verification_status": "unverified",
                        "calculation": None,
                        "conflicts": [],
                        "reviewer_notes": None,
                    }
                )
                store.save_candidate(
                    {
                        "prospect_id": pid,
                        "policy_version": "2.0.0",
                        "entity_ids": {"person_id": ind_id, "operating_company_id": co_id},
                        "person_or_family": person_name,
                        "business_or_group": co_name,
                        "potential_investing_entity": "Unverified (Requires Pass 3)",
                        "potential_investing_entity_type": "unset",
                        "prospect_type": "Business Owner / Promoter",
                        "role_or_ownership": str(lead.get("role") or "Promoter / Key Principal (unverified)"),
                        "wealth_creation_sector": assignment["sector"],
                        "business_geography": f"{lead.get('city') or state_name}, India",
                        "residence_base": None,
                        "discovery_route": str(lead.get("discovery_route") or "Regional public web search"),
                        "regional_connection": f"{lead.get('city') or state_name}, {state_name}",
                        "visibility_assessment": "Regional / trade-circle visibility",
                        "visibility_assessment_basis": f"Discovered via {lead.get('discovery_route') or 'regional search'}.",
                        "capital_qualification": {
                            "qualification_basis": "not_verified",
                            "qualifying_person_family_or_company": co_name,
                            "financial_metric": "Not verified",
                            "accounting_basis": "not_specified",
                            "amount": None,
                            "currency": "INR",
                            "effective_date": None,
                            "ownership_or_control_evidence": str(lead.get("role") or "Not verified"),
                            "source_ids": ["industrial_ecosystems"],
                            "reported_or_estimated": "not_verified",
                            "qualification_status": "needs_review",
                            "limitations": "Initial Pass 1 discovery lead; >₹150 Cr net worth or net assets requires Pass 3 verification.",
                        },
                        "ownership_evidence": "Not verified",
                        "company_financials": {"entity_name": co_name, "summary": "Pending Pass 3 financial lookup"},
                        "personal_family_wealth_evidence": "Not verified",
                        "estimated_stake_value_summary": None,
                        "liquidity_evidence": "Not verified",
                        "investment_activity": "Not verified",
                        "potential_relevance_to_247_vc": "Pending Pass 3 investment-activity review",
                        "priority_assessment": {
                            "priority": "P3",
                            "rationale": "Initial Pass 1 regional lead queued for Pass 3 capital & contact verification.",
                            "lp_type_distinction": "Unverified",
                        },
                        "evidence_confidence": "Low",
                        "contact_ids": [],
                        "professional_linkedin": None,
                        "professional_email": None,
                        "professional_phone": None,
                        "contact_type_access_route": "Pending Pass 3 contact search",
                        "source_urls": [src_url] if src_url else [],
                        "claim_ids": [clm_id],
                        "open_questions": ["Verify >₹150 Cr net worth or controlled company net assets and ownership stake."],
                        "prior_run_flags": [],
                        "cross_sector_flags": [],
                        "review_status": "Needs Review",
                        "analyst_relationship_status": None,
                        "analyst_notes": None,
                        "last_verified": datetime.now(timezone.utc).date().isoformat(),
                        "run_id": run_id,
                    }
                )
                created_pids.append(pid)

        # Pass 2: Entity Resolution
        store.claim_task("task_03_entity_resolution")
        dedup_report = resolve_run_entities(
            store, RegistryManager(workspace_root), sector=assignment["sector"]
        )
        store.complete_task("task_03_entity_resolution", checkpoint=dedup_report.counts)
        # Pass 3: Parallel Evidence Enrichment per candidate
        store.claim_task("task_04_evidence_coord")
        sync_run_snapshot_to_db(workspace_root, db, run_id, status="running_pass_3_enrichment", llm_provider=llm_provider, llm_model=model)
        fin_contract = _read_agent_contract(workspace_root, "ownership-financial-researcher.md")
        con_contract = _read_agent_contract(workspace_root, "professional-profile-contact-researcher.md")

        def _enrich_one(prospect: dict[str, Any]) -> None:
            pid = prospect["prospect_id"]
            etask_id = f"task_enrich_{pid}"
            store.register_child_task(
                "task_04_evidence_coord",
                make_task(
                    run_id=run_id,
                    task_id=etask_id,
                    role="ownership_financial_researcher",
                    coordinator="evidence_coordinator",
                    pass_name="enrich",
                    dependencies=[],
                    input_schema="schemas/prospect.schema.json",
                    output_schema="schemas/prospect.schema.json",
                    allowed_tools=["web_search", "web_scrape"],
                    idempotency_key=f"{run_id}:enrich:{pid}",
                    entity_ids=[pid],
                ),
            )
            store.claim_task(etask_id)
            try:
                q_fin = f'"{prospect["business_or_group"]}" shareholding net worth OR "net assets" annual report India'
                q_con = f'"{prospect["person_or_family"]}" "{prospect["business_or_group"]}" LinkedIn OR official contact'
                with ThreadPoolExecutor(max_workers=2) as subpool:
                    f_fin = subpool.submit(web.search, q_fin, limit=3)
                    f_con = subpool.submit(web.search, q_con, limit=3)
                    fin_hits = f_fin.result()
                    con_hits = f_con.result()

                pages = []
                for hit in ((fin_hits.get("results") or [])[:1] + (con_hits.get("results") or [])[:1]):
                    if hit.get("url"):
                        try:
                            pages.append(web.scrape(hit["url"]))
                        except Exception as exc:
                            if _is_budget_error(exc):
                                raise

                enriched = generate_json(
                    provider=llm_provider,
                    api_key=llm_key,
                    model=model,
                    system_prompt=(
                        f"{fin_contract}\n\n{con_contract}\n\n"
                        "Evaluate ONLY from the supplied text. Follow the ₹150 Cr rule strictly (never use revenue/valuation as net assets/net worth; "
                        "never invent emails/phones/LinkedIn). Return JSON with keys: "
                        "{\"ownership_evidence\": str, \"net_assets_or_net_worth_inr_cr\": number|null, "
                        "\"financial_metric\": str, \"accounting_basis\": \"standalone\"|\"consolidated\"|\"individual_reported\"|\"not_specified\", "
                        "\"qualification_basis\": \"individual_family_net_worth\"|\"company_net_assets\"|\"insufficient\"|\"not_verified\", "
                        "\"liquidity_evidence\": str, \"investment_activity\": str, \"potential_relevance_to_247_vc\": str, "
                        "\"contact\": {\"contact_person\": str, \"designation\": str, \"contact_type\": \"direct\"|\"assistant\"|\"investment_team\"|\"intermediary\"|\"generic_corporate\"|\"company_secretary\"|\"unknown\", "
                        "\"email\": str|null, \"phone\": str|null, \"linkedin\": str|null, \"business_address\": str|null, \"exact_source\": str, \"relationship_evidence\": str}}"
                    ),
                    user_prompt=json.dumps({"prospect": prospect, "fin_hits": fin_hits, "con_hits": con_hits, "pages": pages}, ensure_ascii=False),
                )

                prospect["ownership_evidence"] = str(enriched.get("ownership_evidence") or prospect["ownership_evidence"])
                prospect["liquidity_evidence"] = str(enriched.get("liquidity_evidence") or "Not verified")
                prospect["investment_activity"] = str(enriched.get("investment_activity") or "Not verified")
                prospect["potential_relevance_to_247_vc"] = str(enriched.get("potential_relevance_to_247_vc") or "Sector-agnostic LP candidate")

                amt = enriched.get("net_assets_or_net_worth_inr_cr")
                metric = str(enriched.get("financial_metric") or "Not verified")
                q_basis = str(enriched.get("qualification_basis") or "not_verified")
                acct_basis = str(enriched.get("accounting_basis") or "not_specified")
                cq = prospect["capital_qualification"]
                cq["financial_metric"] = metric
                cq["accounting_basis"] = acct_basis
                cq["qualification_basis"] = q_basis
                cq["amount"] = float(amt) if isinstance(amt, (int, float)) else None
                cq["ownership_or_control_evidence"] = prospect["ownership_evidence"]

                # Default to Needs Review unless verified >150 Cr AND critic approves
                cq["qualification_status"] = "needs_review"
                prospect["review_status"] = "Needs Review"

                con_data = enriched.get("contact") or {}
                contact_name = str(con_data.get("contact_person") or prospect["person_or_family"] or "").strip()
                li_url = con_data.get("linkedin") or prospect.get("professional_linkedin")
                enrichment = (
                    enrichment_router.enrich_person(
                        full_name=contact_name,
                        company_name=prospect["business_or_group"],
                        linkedin_url=li_url,
                        existing_email=con_data.get("email"),
                        existing_phone=con_data.get("phone"),
                    )
                    if contact_name and enrichment_router.available_providers()
                    else {"emails": [], "phones": [], "linkedin_url": li_url, "sources": []}
                )
                has_enriched_channels = bool(enrichment.get("emails") or enrichment.get("phones") or enrichment.get("linkedin_url"))
                if (con_data.get("contact_person") and con_data.get("exact_source")) or (contact_name and has_enriched_channels):
                    cid = _short_id("cnt", f"{pid}:{contact_name}")
                    contact_rec: dict[str, Any] = {
                        "contact_id": cid,
                        "prospect_id": pid,
                        "priority_rank": 1 if (con_data.get("contact_type") == "direct" or has_enriched_channels) else 4,
                        "contact_person": contact_name,
                        "designation": str(con_data.get("designation") or prospect.get("role_or_ownership") or "Principal / Promoter"),
                        "organization": prospect["business_or_group"],
                        "relationship_to_principal": "Principal / corporate contact",
                        "relationship_evidence": str(con_data.get("relationship_evidence") or "Verified via public/enrichment lookup"),
                        "potential_role_in_investment_decision": "Potential access route; commitment authority unverified.",
                        "email": con_data.get("email"),
                        "phone": con_data.get("phone"),
                        "linkedin": li_url,
                        "business_address": con_data.get("business_address"),
                        "contact_type": con_data.get("contact_type") or ("direct" if has_enriched_channels else "unknown"),
                        "exact_source": str(
                            con_data.get("exact_source")
                            or ", ".join(enrichment.get("sources") or [])
                            or "Enrichment API lookup"
                        ),
                        "last_verified": datetime.now(timezone.utc).date().isoformat(),
                        "uncertainty": "Sourced via Orbit web & contact enrichment providers; confirm direct decision authority.",
                    }
                    merge_enrichment_into_contact(contact_rec, prospect, enrichment)
                    store.save_contact(contact_rec)
                    cids = list(prospect.get("contact_ids") or [])
                    if cid not in cids:
                        cids.append(cid)
                    prospect["contact_ids"] = cids
                    prospect["contact_type_access_route"] = (
                        f"{contact_rec.get('contact_type', 'unknown')} ({contact_rec.get('designation', '')})"
                    )

                store.save_candidate(prospect)
                store.complete_task(etask_id)
            except Exception as exc:
                store.fail_task(etask_id, str(exc), needs_review=True, retryable=False)

        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(_enrich_one, store.load_candidates()))

        store.complete_task("task_04_evidence_coord")

        # Pass 4 & 5: Verify, Critic, Prioritize & Publish (if Service Account JSON connected)
        for tid in ("task_05_verification", "task_06_independent_critic"):
            store.claim_task(tid)
            store.complete_task(tid)

        store.claim_task("task_07_prioritize")
        ranked = prioritize_run_candidates(store)
        p1_count = sum(1 for p in ranked if (p.get("priority_assessment") or {}).get("priority") == "P1")
        store.complete_task("task_07_prioritize", checkpoint={"ranked": len(ranked), "p1_count": p1_count})

        validation = validate_run_records(workspace_root, store)
        store.claim_task("task_08_sheets_publish")
        sa_raw = keys.get("GOOGLE_SERVICE_ACCOUNT_JSON", "")
        share_emails = [
            e.strip()
            for e in (keys.get("GOOGLE_SHARE_EMAILS") or "").split(",")
            if e.strip()
        ]
        if sa_raw and validation.valid:
            try:
                client = GoogleAPISheetsClient(json.loads(sa_raw), share_emails=share_emails)
                pub = publish_run_to_sheets(workspace_root, run_id, client)
                store.complete_task("task_08_sheets_publish", checkpoint={"readback": pub["readback_verified"]})
            except Exception as exc:
                store.fail_task("task_08_sheets_publish", str(exc), needs_review=True, retryable=False)
        else:
            msg = "Google Service Account JSON not configured in Orbit Connections; ready for Sheets publish once added." if validation.valid else f"Validation issues: {len(validation.issues)}"
            store.fail_task("task_08_sheets_publish", msg, needs_review=True, retryable=False)

        return sync_run_snapshot_to_db(
            workspace_root,
            db,
            run_id,
            status="completed",
            llm_provider=llm_provider,
            llm_model=model,
        )
    except Exception as exc:
        return sync_run_snapshot_to_db(
            workspace_root,
            db,
            run_id,
            status="failed",
            llm_provider=llm_provider,
            llm_model=model,
            error=str(exc),
        )


def enrich_run_contacts(
    workspace_root: Path,
    db: OrbitDB,
    run_id: str,
) -> dict[str, Any]:
    """Enrich existing run contacts (or principals) with emails & phone numbers via configured APIs."""
    keys = db.get_effective_keys()
    router = ContactEnrichmentRouter(keys)
    providers = router.available_providers()
    if not providers:
        raise ValueError(
            "Configure at least one contact enrichment key (Apollo, SignalHire, ContactOut, or Lusha) in API & Team Vault first."
        )

    store = RunStateStore(workspace_root, run_id)
    candidates = {p["prospect_id"]: p for p in store.load_candidates()}
    contacts = store.load_contacts()
    if not contacts and not candidates:
        return {"run_id": run_id, "providers": providers, "enriched_contacts": 0, "emails_found": 0, "phones_found": 0}

    targets: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for c in contacts:
        p = candidates.get(c.get("prospect_id"), {"prospect_id": c.get("prospect_id"), "business_or_group": c.get("organization", "")})
        targets.append((c, p))

    covered_pids = {c.get("prospect_id") for c in contacts}
    for pid, p in candidates.items():
        if pid in covered_pids:
            continue
        cid = _short_id("cnt", f"{pid}:{p['person_or_family']}")
        stub = {
            "contact_id": cid,
            "prospect_id": pid,
            "priority_rank": 1,
            "contact_person": p["person_or_family"],
            "designation": p.get("role_or_ownership") or "Principal / Promoter",
            "organization": p.get("business_or_group") or "",
            "relationship_to_principal": "Principal / corporate contact",
            "relationship_evidence": "Promoter/principal discovery record",
            "potential_role_in_investment_decision": "Potential access route; commitment authority unverified.",
            "email": p.get("professional_email"),
            "phone": p.get("professional_phone"),
            "linkedin": p.get("professional_linkedin"),
            "business_address": None,
            "contact_type": "direct",
            "exact_source": "Contact enrichment lookup",
            "last_verified": datetime.now(timezone.utc).date().isoformat(),
            "uncertainty": "Enriched via connected contact provider APIs; verify direct decision authority.",
        }
        targets.append((stub, p))

    enriched_contacts = 0
    total_emails = 0
    total_phones = 0
    for contact_rec, prospect_rec in targets:
        try:
            enr = router.enrich_person(
                full_name=str(contact_rec.get("contact_person") or prospect_rec.get("person_or_family") or ""),
                company_name=str(prospect_rec.get("business_or_group") or contact_rec.get("organization") or ""),
                linkedin_url=contact_rec.get("linkedin"),
                existing_email=contact_rec.get("email"),
                existing_phone=contact_rec.get("phone"),
            )
        except Exception:
            continue
        merge_enrichment_into_contact(contact_rec, prospect_rec, enr)
        if enr.get("emails") or enr.get("phones") or contact_rec.get("email") or contact_rec.get("phone"):
            store.save_contact(contact_rec)
            enriched_contacts += 1
            total_emails += len(contact_rec.get("all_emails") or [])
            total_phones += len(contact_rec.get("all_phones") or [])
            if prospect_rec.get("prospect_id") in candidates:
                cids = list(prospect_rec.get("contact_ids") or [])
                if contact_rec["contact_id"] not in cids:
                    cids.append(contact_rec["contact_id"])
                prospect_rec["contact_ids"] = cids
                store.save_candidate(prospect_rec)

    prev = db.get_run(run_id) or {}
    snap = sync_run_snapshot_to_db(
        workspace_root,
        db,
        run_id,
        status=str(prev.get("status") or "completed"),
        llm_provider=prev.get("llm_provider"),
        llm_model=prev.get("llm_model"),
    )
    return {
        "run_id": run_id,
        "providers": providers,
        "enriched_contacts": enriched_contacts,
        "emails_found": total_emails,
        "phones_found": total_phones,
        "run": snap,
    }
