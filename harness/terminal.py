"""Interactive Terminal UI for the 247 VC LP Scouting System (IDE & PowerShell friendly).

Provides a guided Connections & API Keys Hub for:
- Firecrawl (1,100 credits/month default)
- Tavily (API key / MCP)
- Spider Crawl (API key / MCP)
- Hyperbrowser (5,000 credits/month default)
- Google Sheets (Antigravity `gsheets` plugin or local credentials path)
"""

from __future__ import annotations

from dataclasses import dataclass
from getpass import getpass
from pathlib import Path
import subprocess
import sys
from typing import Any, Callable

try:
    from rich import box
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.tree import Tree

    RICH_AVAILABLE = True
except ImportError:  # pragma: no cover
    RICH_AVAILABLE = False
    Console = None  # type: ignore[assignment,misc]

from harness.budget import CreditLedger
from harness.orchestrator import (
    build_state_coverage_plan,
    generate_run_summary,
    init_scouting_run,
    load_structured_config,
    persist_run_limits,
    run_preflight,
)
from harness.publisher import prepare_publication_package, publish_run_to_sheets
from harness.registry import RegistryManager
from harness.source_routing import SourceRegistry
from harness.state import RunStateStore, read_json
from harness.validator import validate_run_records
from integrations.connections import (
    PROVIDERS,
    configure_provider_mcp,
    inspect_all_providers,
    mask_secret,
    save_dotenv_key,
)
from integrations.sheets_adapter import GSheetsCLIClient
from integrations.web_providers import verify_provider_api_key


def configure_firecrawl_mcp(mcp_config_path: Path, *, mode: str = "oauth") -> Path:
    """Backward-compatible wrapper around configure_provider_mcp for Firecrawl."""
    return configure_provider_mcp(mcp_config_path, provider_id="firecrawl", mode=mode)


@dataclass
class TerminalApp:
    """Guided terminal interface for understanding, connecting, running, and verifying LP scouting."""

    workspace_root: Path
    probe_live: bool = True
    input_fn: Callable[[str], str] = input
    secret_input_fn: Callable[[str], str] | None = None
    mcp_config_path: Path | None = None

    def __post_init__(self) -> None:
        self.workspace_root = self.workspace_root.resolve()
        if self.mcp_config_path is None:
            self.mcp_config_path = Path.home() / ".gemini" / "config" / "mcp_config.json"
        self.console = Console() if RICH_AVAILABLE else None

    def _print(self, msg: Any) -> None:
        if self.console is not None:
            self.console.print(msg)
        else:
            print(msg)

    def _ask(self, prompt: str, default: str = "") -> str:
        suffix = f" [{default}]" if default else ""
        raw = self.input_fn(f"{prompt}{suffix}: ").strip()
        return raw if raw else default

    def _ask_secret(self, prompt: str) -> str:
        if self.secret_input_fn is not None:
            return self.secret_input_fn(f"{prompt}: ").strip()
        if sys.stdin is not None and sys.stdin.isatty():
            return getpass(f"{prompt} (input hidden): ").strip()
        return self.input_fn(f"{prompt}: ").strip()

    def _ask_int(self, prompt: str, default: int) -> int:
        while True:
            raw = self._ask(prompt, str(default))
            try:
                val = int(raw)
                if val >= 0:
                    return val
            except ValueError:
                pass
            self._print("[red]Please enter a valid non-negative integer.[/red]" if RICH_AVAILABLE else "Please enter a valid non-negative integer.")

    def render_dashboard(self) -> dict[str, Any]:
        """Gather live system status across all 5 providers and render an overview screen."""
        pf = run_preflight(self.workspace_root, probe_live=self.probe_live)
        cfg = load_structured_config(self.workspace_root)
        ledger = CreditLedger(self.workspace_root).snapshot()
        reg = RegistryManager(self.workspace_root).load_sectors()
        providers = inspect_all_providers(self.workspace_root, self.mcp_config_path)

        if not RICH_AVAILABLE:
            print("=== 247 VC LP SCOUTING TERMINAL (Policy v2.0.0) ===")
            for pid, pinfo in providers.items():
                print(
                    f" - {pinfo['display_name']}: key={'SET' if pinfo['api_key_configured'] else 'unset'} | "
                    f"mcp={'SET' if pinfo['mcp_configured'] else 'unset'}"
                )
            return pf

        fund = cfg["fund"]
        cap = cfg["credit_policy"]["approved_per_run_policy"]
        cap_text = (
            f"Approved: {cap.get('per_run_cap')} credits/run (Reserve: {cap.get('monthly_reserve')})"
            if cap.get("status") == "confirmed"
            else f"[yellow]UNSET[/yellow] (Proposed: {cap.get('proposed_per_run_cap')} credits/run, Reserve: {cap.get('proposed_monthly_reserve')})"
        )

        header = Panel.fit(
            f"[bold cyan]247 VC — India LP Scouting Terminal[/bold cyan]  [dim](Policy v{pf['policy_version']})[/dim]\n"
            f"Target Fund: [bold]₹{fund['target_fund_size_inr_crore']} Cr[/bold] · "
            f"Min Commitment: [bold]₹{fund['min_lp_commitment_inr_crore']} Cr[/bold] · "
            f"Qualification: [bold green]> ₹150 Cr Net Worth or Controlled Company Net Assets[/bold green]\n"
            f"Per-Run Credit Policy: {cap_text} · Runs: {len(pf['existing_runs'])} · Registered Run Sheets: {len(reg.get('runs') or {})}",
            border_style="cyan",
        )
        self._print(header)

        status_tbl = Table(title="Connected Providers & Monthly Credit Ceilings", box=box.ROUNDED, expand=True)
        status_tbl.add_column("Provider", style="bold")
        status_tbl.add_column("API Key / Auth (.env)")
        status_tbl.add_column("MCP / Plugin")
        status_tbl.add_column("Monthly Credits Remaining")
        status_tbl.add_column("Details")

        ledger_providers = ledger.get("providers") or {}
        for pid in ("firecrawl", "tavily", "spider", "hyperbrowser", "google_sheets"):
            pinfo = providers[pid]
            if pid == "google_sheets":
                auth_col = (
                    "[bold green]CONNECTED (gsheets)[/bold green]"
                    if pf["google_sheets_connected"]
                    else (f"[yellow]CRED PATH SET[/yellow]" if pinfo["api_key_configured"] else "[red]NEEDS CHECK[/red]")
                )
                mcp_col = "[green]gsheets plugin[/green]" if pf["google_sheets_connected"] else "[yellow]see detail[/yellow]"
                cred_col = "N/A"
                detail_col = pf["google_sheets_detail"][:75]
            else:
                auth_col = f"[green]{pinfo['masked_key']}[/green]" if pinfo["api_key_configured"] else "[dim]not set[/dim]"
                if pid == "firecrawl" and pf["firecrawl_connected"]:
                    mcp_col = "[bold green]ACTIVE IN SESSION[/bold green]"
                elif pinfo["mcp_configured"]:
                    mcp_col = f"[cyan]configured ({pinfo['mcp_server_name']})[/cyan]"
                else:
                    mcp_col = "[dim]not configured[/dim]"

                lp = ledger_providers.get(pid) or {}
                ceil = lp.get("monthly_ceiling_credits")
                rem = lp.get("remaining_allowance_estimate")
                cred_col = f"[cyan]{rem} / {ceil}[/cyan]" if ceil is not None else "[dim]unset[/dim]"
                detail_col = pinfo["notes"]
            status_tbl.add_row(pinfo["display_name"], auth_col, mcp_col, cred_col, detail_col)

        self._print(status_tbl)
        return pf

    def action_connections_hub(self) -> dict[str, Any]:
        """Interactive hub to connect Firecrawl, Tavily, Spider Crawl, Hyperbrowser, and Google Sheets."""
        env_path = self.workspace_root / ".env"
        ledger = CreditLedger(self.workspace_root)
        while True:
            statuses = inspect_all_providers(self.workspace_root, self.mcp_config_path)
            self._print("\n[bold cyan]Connections & API Keys Hub[/bold cyan]  [dim](Keys saved only to git-ignored .env & optional ~/.gemini/config/mcp_config.json)[/dim]" if RICH_AVAILABLE else "\nConnections & API Keys Hub")
            self._print(f"1) Firecrawl      (key: {statuses['firecrawl']['masked_key'] or 'not set'}, mcp: {'yes' if statuses['firecrawl']['mcp_configured'] else 'no'}, ceiling: 1,100/mo)")
            self._print(f"2) Tavily         (key: {statuses['tavily']['masked_key'] or 'not set'}, mcp: {'yes' if statuses['tavily']['mcp_configured'] else 'no'})")
            self._print(f"3) Spider Crawl   (key: {statuses['spider']['masked_key'] or 'not set'}, mcp: {'yes' if statuses['spider']['mcp_configured'] else 'no'})")
            self._print(f"4) Hyperbrowser   (key: {statuses['hyperbrowser']['masked_key'] or 'not set'}, mcp: {'yes' if statuses['hyperbrowser']['mcp_configured'] else 'no'}, ceiling: 5,000/mo)")
            self._print(f"5) Google Sheets  (creds path: {statuses['google_sheets']['masked_key'] or 'using gsheets plugin'})")
            self._print("6) Test saved API keys (live ping)")
            self._print("7) Set/Update monthly credit ceiling for a provider")
            self._print("0) Back to main menu")

            choice = self._ask("Choose provider or action", "0")
            pid_map = {"1": "firecrawl", "2": "tavily", "3": "spider", "4": "hyperbrowser"}
            if choice == "0":
                return inspect_all_providers(self.workspace_root, self.mcp_config_path)

            if choice in pid_map:
                pid = pid_map[choice]
                spec = PROVIDERS[pid]
                self._print(f"\nConfiguring {spec.display_name} ({spec.env_var}):")
                self._print("  a) Save API key to local .env AND register local stdio MCP (`npx`)")
                self._print("  b) Register hosted OAuth MCP only (no API key stored)")
                self._print("  c) Save API key to local .env only (no mcp_config.json edit)")
                self._print("  d) Clear saved API key from .env")
                sub = self._ask("Select", "a").lower()

                if sub == "d":
                    save_dotenv_key(env_path, spec.env_var, None)
                    self._print(f"Cleared {spec.env_var} from .env.")
                elif sub == "b":
                    configure_provider_mcp(self.mcp_config_path, provider_id=pid, mode="oauth")
                    self._print(f"Configured hosted OAuth MCP for {spec.display_name} in {self.mcp_config_path}.")
                elif sub in {"a", "c"}:
                    key = self._ask_secret(f"Paste {spec.env_var}")
                    if not key:
                        self._print("Empty key — nothing saved.")
                        continue
                    save_dotenv_key(env_path, spec.env_var, key)
                    self._print(f"Saved {spec.env_var} ({mask_secret(key)}) to git-ignored .env.")
                    if sub == "a":
                        configure_provider_mcp(
                            self.mcp_config_path,
                            provider_id=pid,
                            mode="stdio",
                            api_key=key,
                        )
                        self._print(
                            f"Registered `{spec.mcp_server_key}` in {self.mcp_config_path}. "
                            f"Reload MCP Servers in Antigravity to activate its tools."
                        )
            elif choice == "5":
                self._print("\nGoogle Sheets Connection:")
                self._print("  - Recommended: Antigravity `gsheets` plugin (`antigravity-plugins-official/plugin/gsheets`).")
                self._print("  - Optional: Save a local Google OAuth/Service Account JSON file path in `.env`.")
                path_val = self._ask("Enter local credentials JSON path (blank to keep gsheets plugin only)", "")
                save_dotenv_key(env_path, "GOOGLE_SHEETS_CREDENTIALS_PATH", path_val or None)
                self._print("Updated Google Sheets local setting in .env.")
            elif choice == "6":
                for pid in ("firecrawl", "tavily", "spider", "hyperbrowser"):
                    res = verify_provider_api_key(self.workspace_root, pid)
                    self._print(f" - {PROVIDERS[pid].display_name}: {'OK' if res['ok'] else 'SKIP/ERR'} — {res['detail']}")
            elif choice == "7":
                pid = self._ask("Provider ID (firecrawl/hyperbrowser/tavily/spider)", "hyperbrowser").lower()
                if pid not in {"firecrawl", "hyperbrowser", "tavily", "spider"}:
                    self._print("Unknown provider.")
                    continue
                default_ceil = PROVIDERS[pid].default_monthly_credits or 1000
                ceil = self._ask_int(f"Monthly credit ceiling for {pid}", default_ceil)
                ledger.set_provider_ceiling(pid, ceil)
                self._print(f"Updated {pid} monthly credit ceiling to {ceil}.")

    def render_architecture(self) -> None:
        if not RICH_AVAILABLE:
            print("Pipeline: Pass 0 Intake -> Pass 1 Discovery -> Pass 2 Resolution -> Pass 3 Enrichment -> Pass 4 Verify & Critic -> Pass 5 Prioritize & Publish")
            return

        tree = Tree("[bold cyan]247 VC Multi-Agent Architecture (Lead + 3 Coordinators + 14 Specialists)[/bold cyan]")
        lead = tree.add("[bold]Lead Orchestrator[/bold] (`agents/lead-orchestrator.md`) — assignment, DAG, credit ledger, checkpoints, handover")
        disc = lead.add("[bold green]A. Discovery Coordinator[/bold green] — state/region coverage & lesser-known priority")
        for s in (
            "1. Industry & Cluster Scout",
            "2. Promoter & Family Scout",
            "3. Family Office & Allocator Scout",
            "4. Exit & Liquidity Scout",
        ):
            disc.add(s)

        ev = lead.add("[bold yellow]B. Evidence Coordinator[/bold yellow] — parallel enrichment after entity resolution")
        for s in (
            "5. Corporate Identity / MCA Researcher",
            "6. Ownership & Financial Researcher (> ₹150 Cr rule)",
            "7. Investment Activity Researcher",
            "8. Professional Profile & Contact Researcher (6-level fallback)",
            "9. Document Extraction Specialist",
        ):
            ev.add(s)

        qd = lead.add("[bold magenta]C. Quality & Delivery Coordinator[/bold magenta] — verification, critique & 5-tab Sheets")
        for s in (
            "10. Entity Resolution Specialist (namesakes & prior-run overlap)",
            "11. Verification Specialist (source independence & conflicts)",
            "12. Independent Critic (adversarial audit, max 2 follow-up loops)",
            "13. Prioritization Specialist (priority separate from confidence)",
            "14. Sheets Publisher (new sheet per run + read-back verification)",
        ):
            qd.add(s)

        self._print(tree)
        rules = Panel(
            "[bold]5-Pass Execution Flow:[/bold]\n"
            "Pass 0: Intake, live probes & state/region coverage plan\n"
            "Pass 1: Parallel Discovery (`Region -> State -> Cluster -> Business -> Owner/Family`)\n"
            "Pass 2: Entity Resolution (aliases, namesakes, prior-run overlap flags)\n"
            "Pass 3: Parallel Evidence Enrichment (`> ₹150 Cr` net worth or net assets + 6-level contacts)\n"
            "Pass 4: Verification Specialist -> Independent Critic (bounded follow-ups)\n"
            "Pass 5: Prioritization -> Google Sheets Publisher (`Prospects`, `Needs Review`, `Contacts`, `Evidence`, `Coverage and Usage`) + Read-Back",
            title="Workflow & Guardrails",
            border_style="blue",
        )
        self._print(rules)

    def action_configure_limits(self) -> dict[str, Any]:
        ledger = CreditLedger(self.workspace_root).snapshot()
        self._print(
            f"\nMonthly Firecrawl Ceiling: {ledger['monthly_ceiling_credits']} credits | "
            f"Remaining Est.: {ledger['totals']['remaining_allowance_estimate']}"
        )
        max_credits = self._ask_int("Approved per-run credit cap", 120)
        max_searches = self._ask_int("Max searches per run", 8)
        max_pages = self._ask_int("Max scraped pages per run", 20)
        max_crawls = self._ask_int("Max bounded crawls per run", 0)
        reserve = self._ask_int("Monthly reserve buffer credits", 250)
        tp_raw = self._ask("Target prospects per run (blank to leave unset)", "")
        target_prospects = int(tp_raw) if tp_raw.isdigit() else None

        cfg = persist_run_limits(
            self.workspace_root,
            max_searches=max_searches,
            max_pages=max_pages,
            max_crawls=max_crawls,
            max_credits=max_credits,
            monthly_reserve=reserve,
            target_prospects=target_prospects,
        )
        self._print("Saved approved credit policy to context/config.json.")
        return cfg

    def action_reconcile_credits(self) -> dict[str, Any]:
        rem = self._ask_int("Observed provider remaining credits", 1100)
        note = self._ask("Billing cycle note (optional)", "Observed from provider dashboard")
        res = CreditLedger(self.workspace_root).reconcile_provider_balance(
            rem, billing_cycle_note=note
        )
        self._print(f"Reconciled ledger. Remaining allowance estimate: {res['totals']['remaining_allowance_estimate']}")
        return res

    def action_init_run_wizard(self) -> dict[str, Any]:
        sector = self._ask("Prospect sector (e.g. Automotive, Specialty Chemicals, Textiles)")
        if not sector:
            raise ValueError("Sector is required.")
        target_group = self._ask("Target group focus (optional, blank for balanced)", "") or None
        prompt = self._ask(
            "Assignment prompt",
            f"Scout lesser-known {sector} LP prospects across India.",
        )
        regions_raw = self._ask(
            "States/clusters to cover (comma-separated Region:State:Cluster)",
            "West:Maharashtra:Pune-Chakan,South:Tamil Nadu:Chennai-Hosur,North:Haryana:Manesar-Faridabad",
        )

        cfg = load_structured_config(self.workspace_root)
        saved_cap = (cfg.get("parameters") or {}).get("approved_per_run_credit_cap", {}).get("value")
        if isinstance(saved_cap, dict):
            max_s = saved_cap["max_searches"]
            max_p = saved_cap["max_pages"]
            max_c = saved_cap["max_credits"]
            max_cr = saved_cap.get("max_crawls", 0)
        else:
            self._print("Per-run credit cap is unset — enter bounded limits for this run:")
            max_c = self._ask_int("Run max credits", 120)
            max_s = self._ask_int("Run max searches", 8)
            max_p = self._ask_int("Run max pages", 20)
            max_cr = self._ask_int("Run max crawls", 0)

        assignment = init_scouting_run(
            self.workspace_root,
            sector=sector,
            prompt=prompt,
            target_group=target_group,
            max_searches=max_s,
            max_pages=max_p,
            max_crawls=max_cr,
            max_credits=max_c,
        )
        store = RunStateStore(self.workspace_root, assignment["run_id"])
        region_specs = []
        for item in regions_raw.split(","):
            parts = [p.strip() for p in item.split(":") if p.strip()]
            if len(parts) >= 2:
                region_specs.append(
                    {"region": parts[0], "state": parts[1], "clusters": parts[2:] or [parts[1]]}
                )
        if region_specs:
            build_state_coverage_plan(store, sector=sector, regions=region_specs)

        self._print(f"\nInitialized run: {assignment['run_id']}")
        self._print(f"Spreadsheet title (created on publish): {assignment['spreadsheet_title']}")
        self._print(
            f"Antigravity IDE prompt to execute:\n"
            f'  "Run LP scouting workflow for run_id={assignment["run_id"]} in {sector} across India."'
        )
        return assignment

    def action_inspect_run(self, run_id: str | None = None) -> None:
        runs_dir = self.workspace_root / "runs"
        runs = sorted([p.name for p in runs_dir.iterdir() if p.is_dir()]) if runs_dir.exists() else []
        if not runs:
            self._print("No runs found under runs/ yet.")
            return
        if not run_id:
            self._print(f"Available runs: {', '.join(runs)}")
            run_id = self._ask("Enter run_id", runs[-1])
        store = RunStateStore(self.workspace_root, run_id)
        assignment = store.load_assignment()
        tasks = store.list_tasks()
        candidates = store.load_candidates()
        contacts = store.load_contacts()
        claims = store.load_claims()
        validation = validate_run_records(self.workspace_root, store)
        pub = read_json(store.publication_path)

        if RICH_AVAILABLE:
            tbl = Table(title=f"Run `{run_id}` — {assignment['sector']} ({assignment['mode']})", box=box.ROUNDED)
            tbl.add_column("Task ID")
            tbl.add_column("Role")
            tbl.add_column("Pass")
            tbl.add_column("Status")
            tbl.add_column("Attempts")
            for t in tasks:
                tbl.add_row(
                    t["task_id"],
                    t["role"],
                    t.get("pass_name", ""),
                    t["status"],
                    f"{t['attempt_count']}/{t['max_attempts']}",
                )
            self._print(tbl)
        else:
            for t in tasks:
                print(f"  {t['task_id']} ({t['role']}): {t['status']}")

        self._print(
            f"Candidates: {len(candidates)} | Contacts: {len(contacts)} | Claims: {len(claims)} | "
            f"Validation: {'PASS' if validation.valid else f'FAIL ({len(validation.issues)} issues)'}"
        )
        if pub:
            self._print(
                f"Sheets Publication: {pub.get('status')} | Readback={pub.get('readback_verified')} | URL={pub.get('spreadsheet_url')}"
            )
        summary_text = generate_run_summary(self.workspace_root, run_id)
        self._print(f"Updated summary at: runs/{run_id}/summary.md ({len(summary_text.splitlines())} lines)")

    def action_inspect_sources(self) -> None:
        sources = SourceRegistry(self.workspace_root).load().get("sources", {})
        if not RICH_AVAILABLE:
            for sid, s in sources.items():
                print(f"{sid}: {s.get('access_state')} -> fallback {s.get('fallback_route')}")
            return
        tbl = Table(title="Public Source Routes (registry/sources.json)", box=box.ROUNDED, expand=True)
        tbl.add_column("Source ID", style="bold")
        tbl.add_column("Access State")
        tbl.add_column("Availability")
        tbl.add_column("Fallback")
        tbl.add_column("Purpose")
        for sid, s in sources.items():
            tbl.add_row(
                sid,
                str(s.get("access_state", "untested")),
                str(s.get("public_availability", "")),
                str(s.get("fallback_route", "")),
                str(s.get("purpose", ""))[:80],
            )
        self._print(tbl)

    def action_publish_run(self, run_id: str | None = None) -> None:
        runs_dir = self.workspace_root / "runs"
        runs = sorted([p.name for p in runs_dir.iterdir() if p.is_dir()]) if runs_dir.exists() else []
        if not runs:
            self._print("No runs available to publish.")
            return
        if not run_id:
            self._print(f"Available runs: {', '.join(runs)}")
            run_id = self._ask("Enter run_id to publish", runs[-1])
        pkg = prepare_publication_package(self.workspace_root, run_id)
        self._print(
            f"Prepared package for `{run_id}` -> Title: {pkg.title} | "
            f"Prospects: {len(pkg.primary_candidates)} | Needs Review: {len(pkg.needs_review_candidates)} | "
            f"Contacts: {len(pkg.contacts)} | Claims: {len(pkg.claims)}"
        )
        confirm = self._ask("Write to live Google Sheets and run read-back verification? (yes/no)", "no")
        if confirm.lower() not in {"y", "yes"}:
            self._print("Dry-run check complete; no Google Sheets write executed.")
            return
        client = GSheetsCLIClient()
        res = publish_run_to_sheets(self.workspace_root, run_id, client)
        self._print(f"Published: {res['status']} | Readback={res['readback_verified']} | URL={res['spreadsheet_url']}")

    def action_run_tests(self) -> int:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/test_lp_system.py", "-v"],
            cwd=str(self.workspace_root),
            check=False,
        )
        return proc.returncode

    def run_interactive(self) -> int:
        while True:
            self.render_dashboard()
            self._print(
                "\n[bold]Menu:[/bold] "
                "[1] Connections & API Keys Hub (Firecrawl/Tavily/Spider/Hyperbrowser/Sheets)  "
                "[2] Approve Credit Limits  "
                "[3] Reconcile Credits  "
                "[4] Architecture & Rules  "
                "[5] Start New Run  "
                "[6] Inspect / Resume / Validate Run  "
                "[7] View Source Routes  "
                "[8] Publish Run to Google Sheets  "
                "[9] Run Self-Tests  "
                "[0] Exit"
                if RICH_AVAILABLE
                else "\nMenu: [1] Connections & API Keys Hub [2] Credit Limits [3] Reconcile Credits [4] Architecture [5] New Run [6] Inspect Run [7] Sources [8] Publish Sheets [9] Tests [0] Exit"
            )
            choice = self._ask("Choose action", "0")
            try:
                if choice == "0":
                    return 0
                if choice == "1":
                    self.action_connections_hub()
                elif choice == "2":
                    self.action_configure_limits()
                elif choice == "3":
                    self.action_reconcile_credits()
                elif choice == "4":
                    self.render_architecture()
                elif choice == "5":
                    self.action_init_run_wizard()
                elif choice == "6":
                    self.action_inspect_run()
                elif choice == "7":
                    self.action_inspect_sources()
                elif choice == "8":
                    self.action_publish_run()
                elif choice == "9":
                    self.action_run_tests()
                else:
                    self._print("Invalid selection.")
            except Exception as exc:
                self._print(f"[red]Error: {exc}[/red]" if RICH_AVAILABLE else f"Error: {exc}")
            self._ask("\nPress Enter to continue", "")


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="python -m harness.terminal")
    parser.add_argument("--workspace", default=".", help="Workspace root path")
    parser.add_argument("--no-live-probe", action="store_true", help="Skip live CLI/network probes")
    parser.add_argument(
        "--view",
        choices=["interactive", "dashboard", "architecture", "sources"],
        default="interactive",
        help="Run interactive menu or print a single screen and exit",
    )
    args = parser.parse_args(argv)

    app = TerminalApp(Path(args.workspace), probe_live=not args.no_live_probe)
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


if __name__ == "__main__":
    sys.exit(main())
