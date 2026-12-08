"""Command-line interface for the 247 VC LP Scouting Harness (Policy v2.0.0)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from harness.budget import CreditLedger
from harness.dedup import resolve_run_entities
from harness.orchestrator import (
    generate_run_summary,
    init_scouting_run,
    next_ready_tasks,
    persist_run_limits,
    run_preflight,
)
from harness.publisher import prepare_publication_package
from harness.registry import RegistryManager
from harness.source_routing import SourceRegistry
from harness.state import RunStateStore, read_json
from harness.terminal import TerminalApp
from harness.validator import validate_run_records


def _build_parser() -> argparse.ArgumentParser:
    common_root = argparse.ArgumentParser(add_help=False)
    common_root.add_argument("--workspace", default=".", help="Workspace root path")

    common_sub = argparse.ArgumentParser(add_help=False)
    common_sub.add_argument("--workspace", default=argparse.SUPPRESS, help="Workspace root path")

    parser = argparse.ArgumentParser(prog="python -m harness.cli", parents=[common_root])
    sub = parser.add_subparsers(dest="command", required=True)

    pf_p = sub.add_parser("preflight", parents=[common_sub], help="Probe live connectivity and load context")
    pf_p.add_argument("--no-live-probe", action="store_true", help="Skip live CLI/network probes")

    term_p = sub.add_parser("terminal", parents=[common_sub], help="Launch interactive 247 VC LP Scouting Terminal")
    term_p.add_argument("--no-live-probe", action="store_true", help="Skip live CLI/network probes")
    term_p.add_argument(
        "--view",
        choices=["interactive", "dashboard", "architecture", "sources"],
        default="interactive",
        help="Run interactive menu or render a single view",
    )

    limits_p = sub.add_parser("set-limits", parents=[common_sub], help="Persist approved per-run limits in context/config.json")
    limits_p.add_argument("--max-searches", type=int, required=True)
    limits_p.add_argument("--max-pages", type=int, required=True)
    limits_p.add_argument("--max-crawls", type=int, default=0)
    limits_p.add_argument("--max-credits", type=int, required=True)
    limits_p.add_argument("--monthly-reserve", type=int, default=250)
    limits_p.add_argument("--target-prospects", type=int, default=None)

    sub.add_parser("source-status", parents=[common_sub], help="Inspect source registry and access states")
    sub.add_parser("credit-status", parents=[common_sub], help="Inspect persistent monthly Firecrawl credit ledger")

    rec_p = sub.add_parser("reconcile-credits", parents=[common_sub], help="Reconcile ledger with observed provider balance")
    rec_p.add_argument("--remaining-credits", type=int, required=True)
    rec_p.add_argument("--cycle-note", default=None)

    init_p = sub.add_parser("init-run", parents=[common_sub], help="Initialize a bounded LP scouting run")
    init_p.add_argument("--sector", required=True)
    init_p.add_argument("--prompt", required=True)
    init_p.add_argument("--target-group", default=None)
    init_p.add_argument("--mode", default="sector_scouting")
    init_p.add_argument("--max-searches", type=int, default=None)
    init_p.add_argument("--max-pages", type=int, default=None)
    init_p.add_argument("--max-crawls", type=int, default=None)
    init_p.add_argument("--max-credits", type=int, default=None)
    init_p.add_argument("--max-tasks", type=int, default=50)
    init_p.add_argument("--target-prospects", type=int, default=None)
    init_p.add_argument("--run-id", default=None)

    for cmd in ("resume-run", "next-tasks", "dedup-check", "validate-run", "prepare-publish", "verify-publish", "summary", "coverage"):
        p = sub.add_parser(cmd, parents=[common_sub])
        p.add_argument("--run-id", required=True)

    claim_p = sub.add_parser("claim-task", parents=[common_sub])
    claim_p.add_argument("--run-id", required=True)
    claim_p.add_argument("--task-id", required=True)

    comp_p = sub.add_parser("complete-task", parents=[common_sub])
    comp_p.add_argument("--run-id", required=True)
    comp_p.add_argument("--task-id", required=True)
    comp_p.add_argument("--checkpoint", default=None)
    comp_p.add_argument("--output-path", default=None)

    fail_p = sub.add_parser("fail-task", parents=[common_sub])
    fail_p.add_argument("--run-id", required=True)
    fail_p.add_argument("--task-id", required=True)
    fail_p.add_argument("--error", required=True)
    fail_p.add_argument("--needs-review", action="store_true")
    fail_p.add_argument("--no-retry", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    ws = Path(args.workspace).resolve()

    if args.command == "preflight":
        print(json.dumps(run_preflight(ws, probe_live=not args.no_live_probe), indent=2))
        return 0

    if args.command == "terminal":
        app = TerminalApp(ws, probe_live=not args.no_live_probe)
        if args.view == "dashboard":
            app.render_dashboard()
            return 0
        if args.view == "architecture":
            app.render_architecture()
            return 0
        if args.view == "sources":
            app.action_inspect_sources()
            return 0
        return app.run_interactive()

    if args.command == "set-limits":
        cfg = persist_run_limits(
            ws,
            max_searches=args.max_searches,
            max_pages=args.max_pages,
            max_crawls=args.max_crawls,
            max_credits=args.max_credits,
            target_prospects=args.target_prospects,
            monthly_reserve=args.monthly_reserve,
        )
        print(json.dumps(cfg["credit_policy"]["approved_per_run_policy"], indent=2))
        return 0

    if args.command == "source-status":
        print(json.dumps(SourceRegistry(ws).load(), indent=2))
        return 0

    if args.command == "credit-status":
        print(json.dumps(CreditLedger(ws).snapshot(), indent=2))
        return 0

    if args.command == "reconcile-credits":
        res = CreditLedger(ws).reconcile_provider_balance(
            args.remaining_credits, billing_cycle_note=args.cycle_note
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "init-run":
        assignment = init_scouting_run(
            ws,
            sector=args.sector,
            prompt=args.prompt,
            mode=args.mode,
            target_group=args.target_group,
            max_searches=args.max_searches,
            max_pages=args.max_pages,
            max_crawls=args.max_crawls,
            max_credits=args.max_credits,
            max_tasks=args.max_tasks,
            target_prospects=args.target_prospects,
            run_id=args.run_id,
        )
        print(json.dumps(assignment, indent=2))
        return 0

    store = RunStateStore(ws, args.run_id)

    if args.command == "coverage":
        print(json.dumps(store.load_coverage() or {"run_id": args.run_id, "regions": []}, indent=2))
        return 0

    if args.command == "resume-run":
        recovery = store.resume_interrupted_tasks()
        ready = [t["task_id"] for t in next_ready_tasks(store)]
        print(json.dumps({"recovery": recovery, "ready_tasks": ready}, indent=2))
        return 0

    if args.command == "next-tasks":
        print(json.dumps(next_ready_tasks(store), indent=2))
        return 0

    if args.command == "claim-task":
        print(json.dumps(store.claim_task(args.task_id), indent=2))
        return 0

    if args.command == "complete-task":
        cp = json.loads(args.checkpoint) if args.checkpoint else None
        print(
            json.dumps(
                store.complete_task(args.task_id, checkpoint=cp, output_path=args.output_path),
                indent=2,
            )
        )
        return 0

    if args.command == "fail-task":
        res = store.fail_task(
            args.task_id,
            args.error,
            needs_review=args.needs_review,
            retryable=not args.no_retry,
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "dedup-check":
        assignment = store.load_assignment()
        report = resolve_run_entities(
            store,
            RegistryManager(ws),
            sector=assignment["sector"],
            cross_run_policy=assignment.get("cross_run_policy", "flag_and_retain"),
        )
        print(
            json.dumps(
                {
                    "counts": report.counts,
                    "merged_entity_map": report.merged_entity_map,
                    "namesake_alerts": report.namesake_alerts,
                    "prior_run_overlaps": report.prior_run_overlaps,
                    "cross_sector_overlaps": report.cross_sector_overlaps,
                },
                indent=2,
            )
        )
        return 0

    if args.command == "validate-run":
        res = validate_run_records(ws, store)
        print(
            json.dumps(
                {
                    "valid": res.valid,
                    "issues": [i.__dict__ for i in res.issues],
                },
                indent=2,
            )
        )
        return 0 if res.valid else 2

    if args.command == "prepare-publish":
        pkg = prepare_publication_package(ws, args.run_id)
        print(
            json.dumps(
                {
                    "run_id": pkg.run_id,
                    "sector": pkg.sector,
                    "title": pkg.title,
                    "existing_run_spreadsheet_id": pkg.existing_run_spreadsheet_id,
                    "prior_runs_count": len(pkg.prior_runs),
                    "primary_count": len(pkg.primary_candidates),
                    "needs_review_count": len(pkg.needs_review_candidates),
                    "contacts_count": len(pkg.contacts),
                    "claims_count": len(pkg.claims),
                    "counts": pkg.counts,
                },
                indent=2,
            )
        )
        return 0

    if args.command == "verify-publish":
        pub = read_json(store.publication_path)
        if not pub:
            print(json.dumps({"verified": False, "error": "No publication.json recorded yet."}))
            return 2
        print(json.dumps(pub, indent=2))
        return 0 if pub.get("readback_verified") else 2

    if args.command == "summary":
        print(generate_run_summary(ws, args.run_id))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
