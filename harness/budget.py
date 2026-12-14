"""Thread/process-safe run budget tracker and persistent monthly Firecrawl CreditLedger."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harness.state import _ProcessFileLock, atomic_write_json, read_json, utc_now


class BudgetExceededError(RuntimeError):
    """Raised when a task or tool call would exceed the run's or monthly allowance."""


class CreditLedger:
    """Persistent cross-run ledger for Firecrawl (1,100/mo), Hyperbrowser (5,000/mo), Tavily, and Spider."""

    DEFAULT_CEILING = 1100
    DEFAULT_PROVIDER_CEILINGS = {
        "firecrawl": 1100,
        "hyperbrowser": 5000,
        "tavily": None,
        "spider": None,
    }

    def __init__(self, workspace_root: Path) -> None:
        self.ledger_path = workspace_root / "registry" / "credit_ledger.json"
        self._lock_path = workspace_root / "registry" / ".credit_ledger.lock"
        if not self.ledger_path.exists():
            initial = {
                "schema_version": "2.1.0",
                "provider": "firecrawl_mcp",
                "monthly_ceiling_credits": self.DEFAULT_CEILING,
                "provider_balance": {
                    "known": False,
                    "remaining_credits": None,
                    "last_checked": None,
                    "billing_cycle_note": "Billing cycle reset date is not assumed to be calendar day 1; reconcile with provider when available.",
                },
                "providers": {
                    pid: {
                        "monthly_ceiling_credits": ceil,
                        "actual_reported_credits": 0,
                        "estimated_credits": 0,
                        "reserved_credits": 0,
                        "reconciliation_adjustments": 0,
                        "remaining_allowance_estimate": ceil,
                    }
                    for pid, ceil in self.DEFAULT_PROVIDER_CEILINGS.items()
                },
                "totals": {
                    "actual_reported_credits": 0,
                    "estimated_credits": 0,
                    "reserved_credits": 0,
                    "reconciliation_adjustments": 0,
                    "remaining_allowance_estimate": self.DEFAULT_CEILING,
                },
                "runs": {},
                "reconciliation_log": [],
            }
            with _ProcessFileLock(self._lock_path):
                if not self.ledger_path.exists():
                    atomic_write_json(self.ledger_path, initial)

    def _ensure_providers_block(self, data: dict[str, Any]) -> None:
        providers = data.setdefault("providers", {})
        for pid, ceil in self.DEFAULT_PROVIDER_CEILINGS.items():
            if pid not in providers:
                providers[pid] = {
                    "monthly_ceiling_credits": ceil,
                    "actual_reported_credits": 0,
                    "estimated_credits": 0,
                    "reserved_credits": 0,
                    "reconciliation_adjustments": 0,
                    "remaining_allowance_estimate": ceil,
                }

    def snapshot(self) -> dict[str, Any]:
        with _ProcessFileLock(self._lock_path):
            data = read_json(self.ledger_path)
            self._ensure_providers_block(data)
            return data

    def set_provider_ceiling(self, provider_id: str, monthly_credits: int | None) -> dict[str, Any]:
        with _ProcessFileLock(self._lock_path):
            data = read_json(self.ledger_path)
            self._ensure_providers_block(data)
            p = data["providers"].setdefault(
                provider_id,
                {
                    "monthly_ceiling_credits": monthly_credits,
                    "actual_reported_credits": 0,
                    "estimated_credits": 0,
                    "reserved_credits": 0,
                    "reconciliation_adjustments": 0,
                    "remaining_allowance_estimate": monthly_credits,
                },
            )
            p["monthly_ceiling_credits"] = monthly_credits
            if monthly_credits is None:
                p["remaining_allowance_estimate"] = None
            else:
                used = (
                    int(p["actual_reported_credits"])
                    + int(p["estimated_credits"])
                    + int(p["reserved_credits"])
                    + int(p["reconciliation_adjustments"])
                )
                p["remaining_allowance_estimate"] = max(0, int(monthly_credits) - used)
            if provider_id == "firecrawl" and monthly_credits is not None:
                data["monthly_ceiling_credits"] = int(monthly_credits)
                self._recompute_remaining(data)
            atomic_write_json(self.ledger_path, data)
            return data

    def record_provider_usage(
        self,
        provider_id: str,
        *,
        actual_reported: int = 0,
        estimated: int = 0,
    ) -> dict[str, Any]:
        if provider_id == "firecrawl":
            return self.record_usage("shared", actual_reported=actual_reported, estimated=estimated)
        with _ProcessFileLock(self._lock_path):
            data = read_json(self.ledger_path)
            self._ensure_providers_block(data)
            p = data["providers"][provider_id]
            p["actual_reported_credits"] += int(actual_reported)
            p["estimated_credits"] += int(estimated)
            ceil = p.get("monthly_ceiling_credits")
            if ceil is not None:
                used = (
                    int(p["actual_reported_credits"])
                    + int(p["estimated_credits"])
                    + int(p["reserved_credits"])
                    + int(p["reconciliation_adjustments"])
                )
                p["remaining_allowance_estimate"] = max(0, int(ceil) - used)
            atomic_write_json(self.ledger_path, data)
            return data

    @staticmethod
    def _recompute_remaining(data: dict[str, Any]) -> int:
        totals = data["totals"]
        ceiling = int(data.get("monthly_ceiling_credits", CreditLedger.DEFAULT_CEILING))
        used = (
            int(totals["actual_reported_credits"])
            + int(totals["estimated_credits"])
            + int(totals["reserved_credits"])
            + int(totals["reconciliation_adjustments"])
        )
        rem = max(0, ceiling - used)
        totals["remaining_allowance_estimate"] = rem
        return rem

    def reserve_run_credits(self, run_id: str, credits: int) -> dict[str, Any]:
        """Reserve credits for a run atomically against the monthly ceiling."""
        with _ProcessFileLock(self._lock_path):
            data = read_json(self.ledger_path)
            rem = self._recompute_remaining(data)
            if credits > rem:
                raise BudgetExceededError(
                    f"Run '{run_id}' requested {credits} credits, exceeding remaining monthly allowance ({rem})."
                )
            run_entry = data["runs"].setdefault(
                run_id,
                {"actual_reported_credits": 0, "estimated_credits": 0, "reserved_credits": 0, "updated_at": utc_now()},
            )
            run_entry["reserved_credits"] += int(credits)
            run_entry["updated_at"] = utc_now()
            data["totals"]["reserved_credits"] += int(credits)
            self._recompute_remaining(data)
            atomic_write_json(self.ledger_path, data)
            return data

    def record_usage(
        self,
        run_id: str,
        *,
        actual_reported: int = 0,
        estimated: int = 0,
        release_reserved: int = 0,
    ) -> dict[str, Any]:
        """Record actual provider-reported vs. estimated credits separately and update remaining allowance."""
        with _ProcessFileLock(self._lock_path):
            data = read_json(self.ledger_path)
            run_entry = data["runs"].setdefault(
                run_id,
                {"actual_reported_credits": 0, "estimated_credits": 0, "reserved_credits": 0, "updated_at": utc_now()},
            )
            rel = min(int(release_reserved), int(run_entry["reserved_credits"]))
            run_entry["reserved_credits"] -= rel
            data["totals"]["reserved_credits"] = max(0, int(data["totals"]["reserved_credits"]) - rel)

            run_entry["actual_reported_credits"] += int(actual_reported)
            run_entry["estimated_credits"] += int(estimated)
            run_entry["updated_at"] = utc_now()

            data["totals"]["actual_reported_credits"] += int(actual_reported)
            data["totals"]["estimated_credits"] += int(estimated)
            self._recompute_remaining(data)
            atomic_write_json(self.ledger_path, data)
            return data

    def reconcile_provider_balance(
        self, remaining_credits: int, *, billing_cycle_note: str | None = None
    ) -> dict[str, Any]:
        """Reconcile ledger with an observed provider balance (accounting for external activity)."""
        with _ProcessFileLock(self._lock_path):
            data = read_json(self.ledger_path)
            current_est = self._recompute_remaining(data)
            delta = current_est - int(remaining_credits)
            data["totals"]["reconciliation_adjustments"] += delta
            data["provider_balance"] = {
                "known": True,
                "remaining_credits": int(remaining_credits),
                "last_checked": utc_now(),
                "billing_cycle_note": billing_cycle_note
                or data["provider_balance"].get("billing_cycle_note"),
            }
            data["reconciliation_log"].append(
                {
                    "timestamp": utc_now(),
                    "observed_remaining": int(remaining_credits),
                    "adjustment_applied": delta,
                }
            )
            self._recompute_remaining(data)
            atomic_write_json(self.ledger_path, data)
            return data


class BudgetTracker:
    """Process-safe, persistent per-run budget ledger synchronized with optional CreditLedger."""

    KEYS = ("searches", "pages", "crawls", "credits", "tasks")

    def __init__(
        self,
        budget_path: Path,
        limits: dict[str, int] | None = None,
        *,
        credit_ledger: CreditLedger | None = None,
        run_id: str | None = None,
    ) -> None:
        self.budget_path = budget_path
        self._lock_path = budget_path.parent / f".{budget_path.name}.lock"
        self.credit_ledger = credit_ledger
        self.run_id = run_id or budget_path.parent.name
        if not self.budget_path.exists():
            if limits is None:
                raise ValueError("Budget limits must be explicitly provided when creating a run.")
            initial = {
                "limits": {
                    "searches": int(limits["max_searches"]),
                    "pages": int(limits["max_pages"]),
                    "crawls": int(limits["max_crawls"]),
                    "credits": int(limits["max_credits"]),
                    "tasks": int(limits["max_tasks"]),
                },
                "consumed": {k: 0 for k in self.KEYS},
                "actual_reported_credits": 0,
                "estimated_credits": 0,
                "reserved": {k: 0 for k in self.KEYS},
                "reservations": {},
                "updated_at": utc_now(),
            }
            with _ProcessFileLock(self._lock_path):
                if not self.budget_path.exists():
                    atomic_write_json(self.budget_path, initial)

    def snapshot(self) -> dict[str, Any]:
        with _ProcessFileLock(self._lock_path):
            return read_json(self.budget_path)

    def remaining(self) -> dict[str, int]:
        with _ProcessFileLock(self._lock_path):
            data = read_json(self.budget_path)
            return {
                k: max(0, data["limits"][k] - data["consumed"][k] - data["reserved"][k])
                for k in self.KEYS
            }

    def reserve(
        self,
        task_id: str,
        *,
        searches: int = 0,
        pages: int = 0,
        crawls: int = 0,
        credits: int = 0,
        tasks: int = 1,
    ) -> dict[str, int]:
        """Atomically reserve budget for a concurrent task before execution."""
        req = {
            "searches": searches,
            "pages": pages,
            "crawls": crawls,
            "credits": credits,
            "tasks": tasks,
        }
        with _ProcessFileLock(self._lock_path):
            data = read_json(self.budget_path)
            if task_id in data["reservations"]:
                return data["reservations"][task_id]
            for k, amount in req.items():
                avail = data["limits"][k] - data["consumed"][k] - data["reserved"][k]
                if amount > avail:
                    raise BudgetExceededError(
                        f"Cannot reserve {amount} {k} for task '{task_id}': only {avail} remaining."
                    )
            if self.credit_ledger and credits > 0:
                self.credit_ledger.reserve_run_credits(self.run_id, credits)
            for k, amount in req.items():
                data["reserved"][k] += amount
            data["reservations"][task_id] = req
            data["updated_at"] = utc_now()
            atomic_write_json(self.budget_path, data)
            return req

    def commit_reservation(
        self,
        task_id: str,
        *,
        searches: int = 0,
        pages: int = 0,
        crawls: int = 0,
        credits: int = 0,
        credits_reported: bool = False,
        tasks: int = 1,
    ) -> dict[str, Any]:
        actual = {
            "searches": searches,
            "pages": pages,
            "crawls": crawls,
            "credits": credits,
            "tasks": tasks,
        }
        with _ProcessFileLock(self._lock_path):
            data = read_json(self.budget_path)
            res = data["reservations"].pop(task_id, None)
            reserved_credits = 0
            if res is not None:
                reserved_credits = int(res.get("credits", 0))
                for k in self.KEYS:
                    data["reserved"][k] = max(0, data["reserved"][k] - res[k])
            for k, amt in actual.items():
                if data["consumed"][k] + data["reserved"][k] + amt > data["limits"][k]:
                    raise BudgetExceededError(
                        f"Committing {amt} {k} for '{task_id}' exceeds limit {data['limits'][k]}."
                    )
                data["consumed"][k] += amt
            if credits_reported:
                data["actual_reported_credits"] = data.get("actual_reported_credits", 0) + credits
            else:
                data["estimated_credits"] = data.get("estimated_credits", 0) + credits
            if self.credit_ledger and (credits > 0 or reserved_credits > 0):
                self.credit_ledger.record_usage(
                    self.run_id,
                    actual_reported=credits if credits_reported else 0,
                    estimated=0 if credits_reported else credits,
                    release_reserved=reserved_credits,
                )
            data["updated_at"] = utc_now()
            atomic_write_json(self.budget_path, data)
            return data

    def release_reservation(self, task_id: str) -> None:
        with _ProcessFileLock(self._lock_path):
            data = read_json(self.budget_path)
            res = data["reservations"].pop(task_id, None)
            if res is not None:
                for k in self.KEYS:
                    data["reserved"][k] = max(0, data["reserved"][k] - res[k])
                if self.credit_ledger and res.get("credits", 0) > 0:
                    self.credit_ledger.record_usage(
                        self.run_id, release_reserved=int(res["credits"])
                    )
                data["updated_at"] = utc_now()
                atomic_write_json(self.budget_path, data)

    def consume(
        self,
        *,
        searches: int = 0,
        pages: int = 0,
        crawls: int = 0,
        credits: int = 0,
        credits_reported: bool = False,
        tasks: int = 0,
        record_firecrawl_ledger: bool = True,
    ) -> dict[str, Any]:
        """Direct atomic consumption check (distinguishing reported vs. estimated credits)."""
        req = {
            "searches": searches,
            "pages": pages,
            "crawls": crawls,
            "credits": credits,
            "tasks": tasks,
        }
        with _ProcessFileLock(self._lock_path):
            data = read_json(self.budget_path)
            reserved = data.get("reserved", {})
            for k, amt in req.items():
                if data["consumed"][k] + reserved.get(k, 0) + amt > data["limits"][k]:
                    raise BudgetExceededError(
                        f"Budget limit reached for '{k}': consumed={data['consumed'][k]}, "
                        f"reserved={reserved.get(k, 0)}, requested={amt}, limit={data['limits'][k]}."
                    )
            for k, amt in req.items():
                data["consumed"][k] += amt
            if credits_reported:
                data["actual_reported_credits"] = data.get("actual_reported_credits", 0) + credits
            else:
                data["estimated_credits"] = data.get("estimated_credits", 0) + credits
            if self.credit_ledger and credits > 0 and record_firecrawl_ledger:
                self.credit_ledger.record_usage(
                    self.run_id,
                    actual_reported=credits if credits_reported else 0,
                    estimated=0 if credits_reported else credits,
                )
            data["updated_at"] = utc_now()
            atomic_write_json(self.budget_path, data)
            return data
