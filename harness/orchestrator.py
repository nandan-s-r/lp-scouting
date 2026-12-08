"""Lead Orchestrator state machine, live connectivity probes, coverage planning, and summary."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from typing import Any
import uuid

from harness.budget import BudgetTracker, CreditLedger
from harness.dedup import resolve_run_entities
from harness.registry import RegistryManager, normalize_sector
from harness.source_routing import SourceRegistry
from harness.state import (
    _ProcessFileLock,
    RunStateStore,
    atomic_write_json,
    atomic_write_text,
    read_json,
    utc_now,
)
from harness.validator import validate_run_records
from integrations.connections import inspect_all_providers
from integrations.firecrawl_adapter import inspect_tools
from integrations.sheets_adapter import GSheetsCLIClient, build_spreadsheet_title


def load_structured_config(workspace_root: Path) -> dict[str, Any]:
    path = workspace_root / "context" / "config.json"
    data = read_json(path)
    if data is None:
        raise FileNotFoundError(f"Missing structured configuration file: {path}")
    return data


def persist_run_limits(
    workspace_root: Path,
    *,
    max_searches: int,
    max_pages: int,
    max_crawls: int,
    max_credits: int,
    target_prospects: int | None = None,
    monthly_reserve: int | None = None,
) -> dict[str, Any]:
    """Persist user-approved per-run limits into context/config.json so the user isn't asked every time."""
    path = workspace_root / "context" / "config.json"
    lock_path = workspace_root / "context" / ".config.lock"
    with _ProcessFileLock(lock_path):
        cfg = load_structured_config(workspace_root)
        params = cfg.setdefault("parameters", {})
        today = datetime.now(timezone.utc).date().isoformat()
        approved_payload = {
            "max_searches": int(max_searches),
            "max_pages": int(max_pages),
            "max_crawls": int(max_crawls),
            "max_credits": int(max_credits),
        }
        params["approved_per_run_credit_cap"] = {
            "status": "confirmed",
            "value": approved_payload,
            "confirmed_date": today,
        }
        credit_policy = cfg.setdefault("credit_policy", {})
        credit_policy["approved_per_run_policy"] = {
            "status": "confirmed",
            "per_run_cap": int(max_credits),
            "monthly_reserve": int(monthly_reserve) if monthly_reserve is not None else 250,
            "max_searches": int(max_searches),
            "max_pages": int(max_pages),
            "confirmed_date": today,
        }
        if target_prospects is not None:
            params["target_prospects_per_run"] = {
                "status": "confirmed",
                "value": int(target_prospects),
                "confirmed_date": today,
            }
        atomic_write_json(path, cfg)
        return cfg


def probe_live_connectivity(
    workspace_root: Path,
    *,
    probe_live: bool = True,
    discovered_tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Probe actual Firecrawl MCP and Google Sheets runtime connectivity rather than trusting saved Booleans."""
    gsheets_bin = GSheetsCLIClient.resolve_cli()
    sheets_ok = False
    sheets_detail = "gsheets CLI not found on PATH."
    if gsheets_bin:
        if not probe_live:
            sheets_ok = True
            sheets_detail = f"gsheets CLI found at {gsheets_bin} (live network probe skipped)."
        else:
            try:
                proc = subprocess.run(
                    [gsheets_bin, "auth", "status", "--json"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=8,
                    check=False,
                )
                auth_true = False
                if proc.returncode == 0 and proc.stdout.strip():
                    try:
                        auth_true = bool(json.loads(proc.stdout).get("authenticated"))
                    except Exception:
                        auth_true = False
                if auth_true:
                    sheets_ok = True
                    sheets_detail = "gsheets local auth verified."
                else:
                    proc2 = subprocess.run(
                        [gsheets_bin, "readonly", "list", "--json"],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        timeout=10,
                        check=False,
                    )
                    if proc2.returncode == 0:
                        sheets_ok = True
                        sheets_detail = "gsheets live Drive API probe succeeded (Antigravity-managed OAuth)."
                    else:
                        sheets_ok = False
                        sheets_detail = (proc2.stderr or proc2.stdout or proc.stderr or "gsheets auth failed").strip()
            except Exception as exc:
                sheets_ok = False
                sheets_detail = f"gsheets live probe error: {exc}"

    caps = inspect_tools(discovered_tools or [])
    mcp_configs = [
        Path.home() / ".gemini" / "config" / "mcp_config.json",
        Path.home() / ".gemini" / "antigravity" / "mcp_config.json",
    ]
    firecrawl_configured = False
    for cfg_path in mcp_configs:
        if cfg_path.exists() and cfg_path.stat().st_size > 0:
            try:
                raw = json.loads(cfg_path.read_text(encoding="utf-8"))
                servers = raw.get("mcpServers") or {}
                if any("firecrawl" in k.lower() for k in servers):
                    firecrawl_configured = True
            except Exception:
                pass

    firecrawl_ok = caps.is_connected or (firecrawl_configured and discovered_tools is None and not probe_live)
    if caps.is_connected:
        firecrawl_detail = "Firecrawl MCP tools discovered in active session."
    elif firecrawl_configured:
        firecrawl_detail = "Firecrawl found in mcp_config.json, but no firecrawl_* tools exposed in active session yet."
    else:
        firecrawl_detail = "Firecrawl MCP server is not configured in ~/.gemini/config/mcp_config.json and no firecrawl_* tools are active."

    providers_status = inspect_all_providers(workspace_root)
    firecrawl_env_ok = providers_status["firecrawl"]["api_key_configured"]

    return {
        "firecrawl_connected": bool(firecrawl_ok),
        "firecrawl_configured": firecrawl_configured or firecrawl_env_ok,
        "firecrawl_detail": firecrawl_detail,
        "google_sheets_connected": bool(sheets_ok),
        "google_sheets_detail": sheets_detail,
        "providers": providers_status,
    }


def run_preflight(
    workspace_root: Path,
    *,
    probe_live: bool = True,
    discovered_tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Load Policy v2.0.0 config, probe live connectivity, inspect credit ledger and sources."""
    required_files = [
        "AGENTS.md",
        "context/config.json",
        "context/FUND.md",
        "context/RESEARCH_RULES.md",
        "context/USER_PREFERENCES.md",
        "context/OPEN_QUESTIONS.md",
        "registry/sectors.json",
        "registry/entities.json",
        "registry/sources.json",
        "registry/credit_ledger.json",
        "integrations/mcp_bindings.json",
    ]
    missing_files = [f for f in required_files if not (workspace_root / f).exists()]

    cfg = load_structured_config(workspace_root) if (workspace_root / "context" / "config.json").exists() else {}
    params = cfg.get("parameters") or {}
    unset_fields = [
        k for k, v in params.items() if isinstance(v, dict) and v.get("status") == "unset"
    ]
    saved_limits = (params.get("approved_per_run_credit_cap") or {}).get("value")
    credit_policy = cfg.get("credit_policy") or {}

    conn = probe_live_connectivity(
        workspace_root, probe_live=probe_live, discovered_tools=discovered_tools
    )

    registry = RegistryManager(workspace_root)
    sectors_data = registry.load_sectors()
    source_reg = SourceRegistry(workspace_root).load().get("sources", {})
    ledger = CreditLedger(workspace_root).snapshot()

    runs_dir = workspace_root / "runs"
    existing_runs = sorted([p.name for p in runs_dir.iterdir() if p.is_dir()]) if runs_dir.exists() else []

    blockers = []
    if not conn["firecrawl_connected"]:
        blockers.append(conn["firecrawl_detail"])
    if not conn["google_sheets_connected"]:
        blockers.append(conn["google_sheets_detail"])

    return {
        "ok": len(missing_files) == 0,
        "policy_version": cfg.get("policy_version", "2.0.0"),
        "missing_files": missing_files,
        "firecrawl_connected": conn["firecrawl_connected"],
        "firecrawl_detail": conn["firecrawl_detail"],
        "google_sheets_connected": conn["google_sheets_connected"],
        "google_sheets_detail": conn["google_sheets_detail"],
        "providers": conn.get("providers", {}),
        "blockers": blockers,
        "capital_qualification_rule": cfg.get("capital_qualification_rule"),
        "credit_ledger_summary": {
            "monthly_ceiling_credits": ledger.get("monthly_ceiling_credits"),
            "remaining_allowance_estimate": (ledger.get("totals") or {}).get("remaining_allowance_estimate"),
            "approved_per_run_policy": credit_policy.get("approved_per_run_policy"),
        },
        "unset_fund_fields": unset_fields,
        "saved_run_limits": saved_limits,
        "registered_sectors": list((sectors_data.get("sectors") or {}).keys()),
        "registered_run_sheets": list((sectors_data.get("runs") or {}).keys()),
        "registered_sources": list(source_reg.keys()),
        "existing_runs": existing_runs,
    }


def make_task(
    *,
    run_id: str,
    task_id: str,
    role: str,
    coordinator: str,
    dependencies: list[str],
    input_schema: str,
    output_schema: str,
    allowed_tools: list[str],
    idempotency_key: str,
    pass_name: str = "discover",
    batch_id: str | None = None,
    parent_task_id: str | None = None,
    require_children_complete: bool = True,
    usage_allocation: dict[str, int] | None = None,
    input_payload: dict[str, Any] | None = None,
    entity_ids: list[str] | None = None,
) -> dict[str, Any]:
    now = utc_now()
    return {
        "run_id": run_id,
        "task_id": task_id,
        "role": role,
        "coordinator": coordinator,
        "pass_name": pass_name,
        "batch_id": batch_id,
        "parent_task_id": parent_task_id,
        "child_task_ids": [],
        "require_children_complete": require_children_complete,
        "dependencies": dependencies,
        "input_schema": input_schema,
        "output_schema": output_schema,
        "input_payload": input_payload or {},
        "allowed_tools": allowed_tools,
        "tool_calls": [],
        "source_ids": [],
        "entity_ids": entity_ids or [],
        "status": "queued",
        "attempt_count": 0,
        "max_attempts": 3,
        "usage_allocation": usage_allocation
        or {"searches": 0, "pages": 0, "crawls": 0, "credits": 0},
        "usage_actual": {"searches": 0, "pages": 0, "crawls": 0, "credits": 0},
        "error_details": None,
        "created_at": now,
        "updated_at": now,
        "started_at": None,
        "completed_at": None,
        "checkpoint": None,
        "idempotency_key": idempotency_key,
        "output_path": None,
    }


def init_scouting_run(
    workspace_root: Path,
    *,
    sector: str,
    prompt: str,
    mode: str = "sector_scouting",
    target_group: str | None = None,
    max_searches: int | None = None,
    max_pages: int | None = None,
    max_crawls: int | None = None,
    max_credits: int | None = None,
    max_tasks: int = 50,
    target_prospects: int | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Create a bounded run directory; every new run gets its own spreadsheet title and monthly ledger check."""
    cfg = load_structured_config(workspace_root)
    saved_budget = ((cfg.get("parameters") or {}).get("approved_per_run_credit_cap") or {}).get("value")
    if max_searches is None or max_pages is None or max_credits is None:
        if isinstance(saved_budget, dict):
            max_searches = saved_budget.get("max_searches")
            max_pages = saved_budget.get("max_pages")
            max_crawls = saved_budget.get("max_crawls", 0)
            max_credits = saved_budget.get("max_credits")
        else:
            raise ValueError(
                "Explicit or approved per-run budget caps (max_searches, max_pages, max_credits) are required; "
                "missing budget cannot be treated as unlimited."
            )

    norm_sector = normalize_sector(sector)
    resolved_run_id = run_id or f"{norm_sector}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    store = RunStateStore(workspace_root, resolved_run_id)
    store.ensure_dirs()

    registry = RegistryManager(workspace_root)
    existing_run_sheet = registry.get_run_spreadsheet(resolved_run_id)
    ledger = CreditLedger(workspace_root)
    ledger_rem = ledger.snapshot()["totals"]["remaining_allowance_estimate"]
    if int(max_credits) > int(ledger_rem):
        raise ValueError(
            f"Requested run max_credits ({max_credits}) exceeds remaining monthly Firecrawl allowance ({ledger_rem})."
        )

    date_str = datetime.now(timezone.utc).date().isoformat()
    spreadsheet_title = (
        existing_run_sheet["title"]
        if existing_run_sheet
        else build_spreadsheet_title(sector, geography="India", date_str=date_str, run_id=resolved_run_id)
    )

    unset_fields = [
        k for k, v in (cfg.get("parameters") or {}).items()
        if isinstance(v, dict) and v.get("status") == "unset"
    ]

    assignment = {
        "run_id": resolved_run_id,
        "policy_version": cfg.get("policy_version", "2.0.0"),
        "mode": mode,
        "sector": sector.strip(),
        "normalized_sector": norm_sector,
        "target_group": target_group,
        "geography": "India",
        "prompt": prompt.strip(),
        "target_prospects": target_prospects,
        "sector_exclusions": [],
        "cross_run_policy": (
            (cfg.get("parameters") or {}).get("cross_run_overlap_policy") or {}
        ).get("value", "flag_and_retain"),
        "budget": {
            "max_searches": int(max_searches),
            "max_pages": int(max_pages),
            "max_crawls": int(max_crawls or 0),
            "max_credits": int(max_credits),
            "max_tasks": int(max_tasks),
        },
        "spreadsheet_id": existing_run_sheet["spreadsheet_id"] if existing_run_sheet else None,
        "spreadsheet_url": existing_run_sheet["spreadsheet_url"] if existing_run_sheet else None,
        "spreadsheet_title": spreadsheet_title,
        "spreadsheet_update_mode": "reuse_same_run" if existing_run_sheet else "new_sheet_per_run",
        "unset_parameters": unset_fields,
        "created_at": utc_now(),
    }
    store.save_assignment(assignment)
    BudgetTracker(store.budget_path, limits=assignment["budget"], credit_ledger=ledger, run_id=resolved_run_id)

    plan_task = make_task(
        run_id=resolved_run_id,
        task_id="task_01_plan",
        role="lead_orchestrator",
        coordinator="lead_orchestrator",
        pass_name="intake",
        dependencies=[],
        input_schema="schemas/assignment.schema.json",
        output_schema="plan.json",
        allowed_tools=["read_context", "route_sources"],
        idempotency_key=f"{resolved_run_id}:plan:{norm_sector}",
        input_payload={"sector": sector, "geography": "India", "target_group": target_group},
    )
    disc_coord_task = make_task(
        run_id=resolved_run_id,
        task_id="task_02_discovery_coord",
        role="discovery_coordinator",
        coordinator="lead_orchestrator",
        pass_name="discover",
        dependencies=["task_01_plan"],
        input_schema="plan.json",
        output_schema="schemas/coverage.schema.json",
        allowed_tools=["read_plan", "dispatch_discovery"],
        idempotency_key=f"{resolved_run_id}:disc_coord:{norm_sector}",
    )
    dedup_task = make_task(
        run_id=resolved_run_id,
        task_id="task_03_entity_resolution",
        role="entity_resolution_specialist",
        coordinator="quality_delivery_coordinator",
        pass_name="resolve",
        dependencies=["task_02_discovery_coord"],
        input_schema="schemas/entity.schema.json",
        output_schema="dedup_report.json",
        allowed_tools=["dedup_check", "read_registry"],
        idempotency_key=f"{resolved_run_id}:dedup:{norm_sector}",
    )
    ev_coord_task = make_task(
        run_id=resolved_run_id,
        task_id="task_04_evidence_coord",
        role="evidence_coordinator",
        coordinator="lead_orchestrator",
        pass_name="enrich",
        dependencies=["task_03_entity_resolution"],
        input_schema="schemas/prospect.schema.json",
        output_schema="schemas/claim_evidence.schema.json",
        allowed_tools=["dispatch_enrichment", "route_sources"],
        idempotency_key=f"{resolved_run_id}:ev_coord:{norm_sector}",
    )
    verify_task = make_task(
        run_id=resolved_run_id,
        task_id="task_05_verification",
        role="verification_specialist",
        coordinator="quality_delivery_coordinator",
        pass_name="verify",
        dependencies=["task_04_evidence_coord"],
        input_schema="schemas/claim_evidence.schema.json",
        output_schema="schemas/review_decision.schema.json",
        allowed_tools=["validate_run", "firecrawl_scrape_bounded"],
        idempotency_key=f"{resolved_run_id}:verify:{norm_sector}",
    )
    critic_task = make_task(
        run_id=resolved_run_id,
        task_id="task_06_independent_critic",
        role="independent_critic",
        coordinator="quality_delivery_coordinator",
        pass_name="verify",
        dependencies=["task_05_verification"],
        input_schema="schemas/claim_evidence.schema.json",
        output_schema="schemas/review_decision.schema.json",
        allowed_tools=["read_evidence", "validate_run"],
        idempotency_key=f"{resolved_run_id}:critic:{norm_sector}",
    )
    prio_task = make_task(
        run_id=resolved_run_id,
        task_id="task_07_prioritize",
        role="prioritization_specialist",
        coordinator="quality_delivery_coordinator",
        pass_name="prioritize_publish",
        dependencies=["task_06_independent_critic"],
        input_schema="schemas/prospect.schema.json",
        output_schema="schemas/prospect.schema.json",
        allowed_tools=["read_evidence", "read_reviews"],
        idempotency_key=f"{resolved_run_id}:prioritize:{norm_sector}",
    )
    publish_task = make_task(
        run_id=resolved_run_id,
        task_id="task_08_sheets_publish",
        role="sheets_publisher",
        coordinator="quality_delivery_coordinator",
        pass_name="prioritize_publish",
        dependencies=["task_07_prioritize"],
        input_schema="schemas/prospect.schema.json",
        output_schema="publication.json",
        allowed_tools=["gsheets_create", "gsheets_read", "gsheets_write"],
        idempotency_key=f"{resolved_run_id}:publish:{norm_sector}",
    )

    for task in (
        plan_task,
        disc_coord_task,
        dedup_task,
        ev_coord_task,
        verify_task,
        critic_task,
        prio_task,
        publish_task,
    ):
        store.upsert_task(task)

    return assignment


def build_state_coverage_plan(
    store: RunStateStore,
    *,
    sector: str,
    regions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Create and persist a non-overlapping state/region coverage plan with per-region budget caps."""
    budget = BudgetTracker(store.budget_path).snapshot()
    total_pages = max(1, budget["limits"]["pages"])
    total_searches = max(1, budget["limits"]["searches"])
    n = max(1, len(regions))

    entries = []
    for idx, reg in enumerate(regions):
        tid = reg.get("task_id") or f"task_disc_{idx + 1}_{reg['state'].lower().replace(' ', '_')}"
        entries.append(
            {
                "region": reg["region"],
                "state": reg["state"],
                "clusters": list(reg.get("clusters") or []),
                "task_id": tid,
                "status": reg.get("status", "queued"),
                "budget_cap_share": reg.get("budget_cap_share")
                or {
                    "max_searches": max(1, total_searches // n),
                    "max_pages": max(1, total_pages // n),
                },
                "queries_attempted": list(reg.get("queries_attempted") or []),
                "source_routes_attempted": list(reg.get("source_routes_attempted") or []),
                "companies_discovered": int(reg.get("companies_discovered", 0)),
                "owners_families_resolved": int(reg.get("owners_families_resolved", 0)),
                "threshold_supported_prospects": int(reg.get("threshold_supported_prospects", 0)),
                "candidates_needing_review": int(reg.get("candidates_needing_review", 0)),
                "contacts_located": int(reg.get("contacts_located", 0)),
                "access_limitations": list(reg.get("access_limitations") or []),
                "incremental_yield": float(reg.get("incremental_yield", 0.0)),
            }
        )

    coverage = {
        "run_id": store.run_id,
        "sector": sector,
        "geography": "India",
        "regions": entries,
        "updated_at": utc_now(),
    }
    store.save_coverage(coverage)
    return coverage


def create_targeted_followup_task(
    store: RunStateStore,
    *,
    prospect_id: str,
    question: str,
    role: str,
    source_ids: list[str],
    loop_index: int = 1,
    max_loops: int = 2,
    parent_task_id: str = "task_04_evidence_coord",
) -> dict[str, Any]:
    if loop_index > max_loops:
        raise ValueError(
            f"Follow-up loop_index {loop_index} exceeds bounded max_loops ({max_loops}) for '{prospect_id}'."
        )
    tid = f"task_followup_{prospect_id}_{role}_L{loop_index}"
    task = make_task(
        run_id=store.run_id,
        task_id=tid,
        role=role,
        coordinator="evidence_coordinator",
        pass_name="followup",
        parent_task_id=parent_task_id,
        dependencies=[],
        input_schema="schemas/prospect.schema.json",
        output_schema="schemas/claim_evidence.schema.json",
        allowed_tools=["firecrawl_search_bounded", "firecrawl_scrape_bounded", "route_sources"],
        idempotency_key=f"{store.run_id}:followup:{prospect_id}:{role}:{loop_index}",
        input_payload={"prospect_id": prospect_id, "targeted_question": question, "loop_index": loop_index},
        entity_ids=[prospect_id],
    )
    task["source_ids"] = list(source_ids)
    return store.register_child_task(parent_task_id, task)


def next_ready_tasks(store: RunStateStore) -> list[dict[str, Any]]:
    tasks = store.list_tasks()
    by_id = {t["task_id"]: t for t in tasks}
    ready = []
    for task in tasks:
        if task["status"] not in {"queued", "waiting"}:
            continue
        deps = task.get("dependencies") or []
        deps_ok = True
        for dep_id in deps:
            dep = by_id.get(dep_id)
            if not dep or dep["status"] != "completed":
                deps_ok = False
                break
            for cid in dep.get("child_task_ids") or []:
                child = by_id.get(cid)
                if child and child["status"] in {"queued", "running", "waiting"}:
                    deps_ok = False
                    break
            if not deps_ok:
                break
        if deps_ok:
            ready.append(task)
    return ready


def generate_run_summary(workspace_root: Path, run_id: str) -> str:
    store = RunStateStore(workspace_root, run_id)
    registry = RegistryManager(workspace_root)
    assignment = store.load_assignment()
    tasks = store.list_tasks()
    candidates = store.load_candidates()
    contacts = store.load_contacts()
    claims = store.load_claims()
    budget = BudgetTracker(store.budget_path).snapshot()
    ledger = CreditLedger(workspace_root).snapshot()
    validation = validate_run_records(workspace_root, store)
    dedup = resolve_run_entities(
        store,
        registry,
        sector=assignment["sector"],
        cross_run_policy=assignment.get("cross_run_policy", "flag_and_retain"),
        persist_registry=False,
    )
    pub = read_json(store.publication_path)
    sources = SourceRegistry(workspace_root).load().get("sources", {})

    status_counts: dict[str, int] = {}
    for c in candidates:
        st = c.get("review_status", "Unknown")
        status_counts[st] = status_counts.get(st, 0) + 1

    lines = [
        f"# 247 VC LP Scouting Summary — {assignment['sector']} (`{run_id}`)",
        "",
        f"- **Policy Version:** `{assignment.get('policy_version', '2.0.0')}`",
        f"- **Mode:** `{assignment['mode']}`",
        f"- **Geography:** {assignment['geography']}",
        f"- **Validation Status:** {'PASS' if validation.valid else f'FAIL ({len(validation.issues)} issues)'}",
        "",
        "## Entity, Contact & Prospect Counts",
        f"- Unique People: {dedup.counts.get('unique_people', 0)}",
        f"- Unique Business Families: {dedup.counts.get('unique_families', 0)}",
        f"- Unique Operating Companies: {dedup.counts.get('unique_operating_companies', 0)}",
        f"- Unique Investing Entities: {dedup.counts.get('unique_investing_entities', 0)}",
        f"- Total Candidate Records: {len(candidates)}",
        f"- Separate Contact Records: {len(contacts)}",
        f"- Total Evidence Claims: {len(claims)}",
        f"- Prior-Run Overlaps Flagged: {len(dedup.prior_run_overlaps)}",
        "",
        "## Prospect Review Status Breakdown",
    ]
    for k, v in sorted(status_counts.items()):
        lines.append(f"- {k}: {v}")

    lines.extend(["", "## Source Access States"])
    for sid, sdata in sorted(sources.items()):
        lines.append(f"- `{sid}`: {sdata.get('access_state', 'untested')} (fallback: `{sdata.get('fallback_route')}`)")

    lines.extend(
        [
            "",
            "## Budget & Monthly Credit Ledger",
            f"- Run Searches: {budget['consumed']['searches']} / {budget['limits']['searches']}",
            f"- Run Pages: {budget['consumed']['pages']} / {budget['limits']['pages']}",
            f"- Run Credits (Reported / Estimated): {budget.get('actual_reported_credits', 0)} / {budget.get('estimated_credits', 0)} (Limit: {budget['limits']['credits']})",
            f"- Monthly Ceiling: {ledger['monthly_ceiling_credits']} | Remaining Est.: {ledger['totals']['remaining_allowance_estimate']}",
            f"- Tasks: {len([t for t in tasks if t['status'] == 'completed'])} completed / {len(tasks)} total",
            "",
            "## Google Sheets Publication",
        ]
    )
    if pub:
        lines.extend(
            [
                f"- **Status:** {pub.get('status')}",
                f"- **Spreadsheet ID:** `{pub.get('spreadsheet_id')}`",
                f"- **Spreadsheet URL:** {pub.get('spreadsheet_url')}",
                f"- **Read-Back Verified:** {pub.get('readback_verified')}",
            ]
        )
    else:
        lines.append("- Not yet published to Google Sheets.")

    content = "\n".join(lines) + "\n"
    atomic_write_text(store.summary_path, content)
    return content
