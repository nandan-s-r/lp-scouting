"""Sheets Publisher pipeline: new spreadsheet per run, same-run reuse, 5 tabs, and read-back verification."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from harness.budget import BudgetTracker, CreditLedger
from harness.dedup import resolve_run_entities
from harness.geography import resolve_region_short_name
from harness.registry import RegistryManager
from harness.state import RunStateStore, atomic_write_json, utc_now
from harness.validator import validate_run_records
from integrations.sheets_adapter import (
    CONTACTS_COLUMNS,
    COVERAGE_USAGE_COLUMNS,
    EVIDENCE_COLUMNS,
    NEEDS_REVIEW_COLUMNS,
    PRIMARY_COLUMNS,
    REGIONAL_TABS,
    REQUIRED_TABS,
    SheetsClient,
    SheetsError,
    build_spreadsheet_title,
    claim_to_evidence_row,
    contact_to_sheet_row,
    merge_upsert_rows,
    prospect_to_sheet_row,
    rows_to_dicts,
    sanitize_cell_value,
    verify_tab_readback,
)


@dataclass
class PublicationPackage:
    run_id: str
    sector: str
    geography: str
    title: str
    existing_run_spreadsheet_id: str | None
    existing_run_spreadsheet_url: str | None
    prior_runs: list[dict[str, Any]]
    primary_candidates: list[dict[str, Any]]
    needs_review_candidates: list[dict[str, Any]]
    contacts: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    coverage: dict[str, Any] | None
    counts: dict[str, int]


def prepare_publication_package(
    workspace_root: Path, run_id: str
) -> PublicationPackage:
    """Validate run records and assemble sanitized 5-tab publication payload."""
    store = RunStateStore(workspace_root, run_id)
    registry = RegistryManager(workspace_root)
    assignment = store.load_assignment()

    validation = validate_run_records(workspace_root, store)
    if not validation.valid:
        errors = [
            f"{i.code} ({i.record_id}): {i.message}"
            for i in validation.issues
            if i.severity == "error"
        ]
        raise SheetsError("Cannot publish run due to validation errors: " + "; ".join(errors))

    dedup = resolve_run_entities(
        store,
        registry,
        sector=assignment["sector"],
        cross_run_policy=assignment.get("cross_run_policy", "flag_and_retain"),
        persist_registry=False,
    )
    run_entry = registry.get_run_spreadsheet(run_id)
    prior_runs = registry.list_prior_runs_for_sector(
        assignment["sector"], exclude_run_id=run_id
    )
    candidates = sorted(
        store.load_candidates(),
        key=lambda c: (
            int((c.get("priority_assessment") or {}).get("rank") or 999999),
            -int((c.get("priority_assessment") or {}).get("score") or 0),
        ),
    )
    needs_review = [c for c in candidates if c.get("review_status") == "Needs Review"]
    primary = [c for c in candidates if c.get("review_status") != "Needs Review"]

    date_str = str(assignment.get("created_at") or utc_now())[:10]
    title = (
        (run_entry or {}).get("title")
        or assignment.get("spreadsheet_title")
        or build_spreadsheet_title(
            assignment["sector"],
            geography=assignment.get("geography") or "India",
            date_str=date_str,
            run_id=run_id,
        )
    )

    return PublicationPackage(
        run_id=run_id,
        sector=assignment["sector"],
        geography=assignment.get("geography") or "India",
        title=title,
        existing_run_spreadsheet_id=(run_entry or {}).get("spreadsheet_id") or assignment.get("spreadsheet_id"),
        existing_run_spreadsheet_url=(run_entry or {}).get("spreadsheet_url") or assignment.get("spreadsheet_url"),
        prior_runs=prior_runs,
        primary_candidates=primary,
        needs_review_candidates=needs_review,
        contacts=store.load_contacts(),
        claims=store.load_claims(),
        coverage=store.load_coverage(),
        counts=dedup.counts,
    )


def publish_run_to_sheets(
    workspace_root: Path,
    run_id: str,
    client: SheetsClient,
    *,
    allow_create: bool = True,
) -> dict[str, Any]:
    """Create a new spreadsheet for a new run (or reuse same-run sheet on retry/resume), write 5 tabs, and verify via read-back."""
    store = RunStateStore(workspace_root, run_id)
    registry = RegistryManager(workspace_root)
    assignment = store.load_assignment()
    pkg = prepare_publication_package(workspace_root, run_id)
    budget = BudgetTracker(store.budget_path).snapshot()
    ledger = CreditLedger(workspace_root).snapshot()

    reviews_by_pid: dict[str, list[str]] = {}
    for rev in store.load_reviews():
        msgs = [f"{f['severity']}:{f['code']}:{f['message']}" for f in rev.get("findings") or []]
        if msgs:
            reviews_by_pid.setdefault(rev["prospect_id"], []).extend(msgs)

    spreadsheet_id = pkg.existing_run_spreadsheet_id
    spreadsheet_url = pkg.existing_run_spreadsheet_url

    try:
        if not spreadsheet_id:
            if not allow_create:
                raise SheetsError(
                    f"No registered spreadsheet for run '{run_id}' and allow_create=False."
                )
            created = client.create_spreadsheet(pkg.title, REQUIRED_TABS)
            spreadsheet_id = created["spreadsheet_id"]
            spreadsheet_url = created["spreadsheet_url"]
            # Persist spreadsheet mapping immediately so retries of this same run_id never create a duplicate
            registry.register_run_spreadsheet(
                run_id=run_id,
                sector=pkg.sector,
                spreadsheet_id=spreadsheet_id,
                spreadsheet_url=spreadsheet_url,
                title=pkg.title,
                readback_verified=False,
            )

        existing_prospects_table = client.read_tab(spreadsheet_id, "Prospects")
        _, existing_prospects_by_id = rows_to_dicts(existing_prospects_table)

        existing_nr_table = client.read_tab(spreadsheet_id, "Needs Review")
        _, existing_nr_by_id = rows_to_dicts(existing_nr_table)

        primary_rows = [
            prospect_to_sheet_row(
                p, existing_row=existing_prospects_by_id.get(p["prospect_id"])
            )
            for p in pkg.primary_candidates
        ]
        nr_rows = [
            prospect_to_sheet_row(
                p,
                existing_row=existing_nr_by_id.get(p["prospect_id"]),
                extra_findings="; ".join(reviews_by_pid.get(p["prospect_id"], [])) or "Flagged for analyst review",
            )
            for p in pkg.needs_review_candidates
        ]

        merged_prospects = merge_upsert_rows(existing_prospects_table, primary_rows, PRIMARY_COLUMNS)
        merged_nr = merge_upsert_rows(existing_nr_table, nr_rows, NEEDS_REVIEW_COLUMNS)

        # Contacts tab (idempotent by Contact ID)
        existing_contacts = client.read_tab(spreadsheet_id, "Contacts")
        c_by_id: dict[str, list[str]] = {}
        c_order: list[str] = []
        if existing_contacts and len(existing_contacts) > 1:
            for row in existing_contacts[1:]:
                if row:
                    c_by_id[row[0]] = row
                    c_order.append(row[0])
        for contact in pkg.contacts:
            cid = contact["contact_id"]
            c_by_id[cid] = contact_to_sheet_row(contact)
            if cid not in c_order:
                c_order.append(cid)
        merged_contacts = [CONTACTS_COLUMNS] + [c_by_id[cid] for cid in c_order]

        # Evidence tab (idempotent by Claim ID)
        existing_ev = client.read_tab(spreadsheet_id, "Evidence")
        ev_by_id: dict[str, list[str]] = {}
        ev_order: list[str] = []
        if existing_ev and len(existing_ev) > 1:
            for row in existing_ev[1:]:
                if row:
                    ev_by_id[row[0]] = row
                    ev_order.append(row[0])
        for claim in pkg.claims:
            cid = claim["claim_id"]
            ev_by_id[cid] = claim_to_evidence_row(claim)
            if cid not in ev_order:
                ev_order.append(cid)
        merged_ev = [EVIDENCE_COLUMNS] + [ev_by_id[cid] for cid in ev_order]

        # Regional split tabs (North, East, South, West) containing all prospects partitioned by region
        coverage_regions = (pkg.coverage or {}).get("regions") or []
        all_candidates = [*pkg.primary_candidates, *pkg.needs_review_candidates]
        by_region: dict[str, list[dict[str, Any]]] = {tab: [] for tab in REGIONAL_TABS}
        for candidate in all_candidates:
            reg_tab = resolve_region_short_name(
                candidate, coverage_regions=coverage_regions, workspace_root=workspace_root
            )
            if reg_tab not in by_region:
                reg_tab = "West"
            by_region[reg_tab].append(candidate)

        regional_expected: dict[str, list[list[str]]] = {}
        regional_counts: dict[str, int] = {}
        for reg_tab in REGIONAL_TABS:
            existing_reg_table = client.read_tab(spreadsheet_id, reg_tab)
            _, existing_reg_by_id = rows_to_dicts(existing_reg_table)
            reg_rows = [
                prospect_to_sheet_row(
                    p,
                    existing_row=existing_reg_by_id.get(p["prospect_id"]),
                )
                for p in by_region[reg_tab]
            ]
            merged_reg = merge_upsert_rows(existing_reg_table, reg_rows, PRIMARY_COLUMNS)
            client.write_tab(spreadsheet_id, reg_tab, merged_reg)
            regional_expected[reg_tab] = reg_rows
            regional_counts[reg_tab] = len(reg_rows)

        client.write_tab(spreadsheet_id, "Prospects", merged_prospects)
        client.write_tab(spreadsheet_id, "Needs Review", merged_nr)
        client.write_tab(spreadsheet_id, "Contacts", merged_contacts)
        client.write_tab(spreadsheet_id, "Evidence", merged_ev)

        # Mandatory read-back verification across Prospects, Needs Review, North/East/South/West, Contacts, Evidence
        rb_prospects = verify_tab_readback(primary_rows, client.read_tab(spreadsheet_id, "Prospects"))
        rb_nr = verify_tab_readback(nr_rows, client.read_tab(spreadsheet_id, "Needs Review"))
        rb_regional = [
            verify_tab_readback(regional_expected[reg_tab], client.read_tab(spreadsheet_id, reg_tab))
            for reg_tab in REGIONAL_TABS
        ]
        rb_contacts_table = client.read_tab(spreadsheet_id, "Contacts")
        rb_ev_table = client.read_tab(spreadsheet_id, "Evidence")
        contacts_ok = max(0, len(rb_contacts_table) - 1) >= len(pkg.contacts)
        ev_ok = max(0, len(rb_ev_table) - 1) >= len(pkg.claims)

        verified = (
            rb_prospects.verified
            and rb_nr.verified
            and all(r.verified for r in rb_regional)
            and contacts_ok
            and ev_ok
        )
        discrepancies = [
            *rb_prospects.discrepancies,
            *rb_nr.discrepancies,
            *[d for r in rb_regional for d in r.discrepancies],
        ]
        if not contacts_ok:
            discrepancies.append(
                f"Contacts tab row count mismatch: expected >={len(pkg.contacts)}, got {max(0, len(rb_contacts_table) - 1)}."
            )
        if not ev_ok:
            discrepancies.append(
                f"Evidence tab row count mismatch: expected >={len(pkg.claims)}, got {max(0, len(rb_ev_table) - 1)}."
            )

        # Coverage and Usage tab
        cov_rows: list[list[str]] = [COVERAGE_USAGE_COLUMNS]
        cov_rows.append(
            [
                sanitize_cell_value(v)
                for v in [
                    "Run Summary",
                    run_id,
                    f"{pkg.sector} ({pkg.geography})",
                    assignment["mode"],
                    f"People:{pkg.counts.get('unique_people', 0)} Families:{pkg.counts.get('unique_families', 0)} Vehicles:{pkg.counts.get('unique_investing_entities', 0)}",
                    f"Prospects:{len(primary_rows)} Review:{len(nr_rows)} Contacts:{len(pkg.contacts)}",
                    f"ReadbackVerified={verified}; PriorRuns={len(pkg.prior_runs)}",
                ]
            ]
        )
        cov_rows.append(
            [
                sanitize_cell_value(v)
                for v in [
                    "Credit Ledger",
                    "Firecrawl MCP",
                    f"Monthly ceiling: {ledger.get('monthly_ceiling_credits', 1100)}",
                    f"Run Searches:{budget['consumed']['searches']} Pages:{budget['consumed']['pages']}",
                    f"Run Reported:{budget.get('actual_reported_credits', 0)} Estimated:{budget.get('estimated_credits', 0)}",
                    f"Monthly Remaining Est:{ledger['totals']['remaining_allowance_estimate']}",
                    ledger["provider_balance"].get("billing_cycle_note", ""),
                ]
            ]
        )
        for reg_entry in (pkg.coverage or {}).get("regions") or []:
            cov_rows.append(
                [
                    sanitize_cell_value(v)
                    for v in [
                        "Regional Coverage",
                        reg_entry.get("region"),
                        f"{reg_entry.get('state')} ({reg_entry.get('status')})",
                        ", ".join(reg_entry.get("clusters") or []),
                        f"Co:{reg_entry.get('companies_discovered', 0)} Owners:{reg_entry.get('owners_families_resolved', 0)} >=150Cr:{reg_entry.get('threshold_supported_prospects', 0)}",
                        f"Yield:{reg_entry.get('incremental_yield', 0)} Contacts:{reg_entry.get('contacts_located', 0)}",
                        "; ".join(reg_entry.get("access_limitations") or []),
                    ]
                ]
            )
        client.write_tab(spreadsheet_id, "Coverage and Usage", cov_rows)

        pub_record = {
            "run_id": run_id,
            "status": "published_verified" if verified else "published_with_discrepancies",
            "research_completed": True,
            "publication_succeeded": verified,
            "spreadsheet_id": spreadsheet_id,
            "spreadsheet_url": spreadsheet_url,
            "title": pkg.title,
            "primary_rows_written": len(primary_rows),
            "regional_tabs_written": regional_counts,
            "needs_review_rows_written": len(nr_rows),
            "contacts_rows_written": len(pkg.contacts),
            "evidence_rows_written": len(pkg.claims),
            "readback_verified": verified,
            "discrepancies": discrepancies,
            "published_at": utc_now(),
        }
        registry.register_run_spreadsheet(
            run_id=run_id,
            sector=pkg.sector,
            spreadsheet_id=spreadsheet_id,
            spreadsheet_url=spreadsheet_url or "",
            title=pkg.title,
            readback_verified=verified,
            publication_receipt=pub_record,
        )
        atomic_write_json(store.publication_path, pub_record)
        return pub_record
    except Exception as exc:
        failure_record = {
            "run_id": run_id,
            "status": "publication_failed",
            "research_completed": True,
            "publication_succeeded": False,
            "spreadsheet_id": spreadsheet_id,
            "spreadsheet_url": spreadsheet_url,
            "readback_verified": False,
            "error": str(exc),
            "failed_at": utc_now(),
        }
        atomic_write_json(store.publication_path, failure_record)
        raise
