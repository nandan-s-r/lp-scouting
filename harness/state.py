"""Atomic file-backed run state, cross-process locking, barriers, and task provenance."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import Any


VALID_TASK_STATUSES = {
    "queued",
    "running",
    "waiting",
    "completed",
    "failed",
    "needs_review",
    "cancelled",
}

ACTIVE_TASK_STATUSES = {"queued", "running", "waiting"}

_WRITE_LOCK = threading.RLock()


class _ProcessFileLock:
    """Thread + cross-process lock using atomic O_CREAT|O_EXCL lockfile."""

    def __init__(
        self, lock_path: Path, timeout_seconds: float = 10.0, stale_seconds: float = 30.0
    ) -> None:
        self.lock_path = lock_path
        self.timeout_seconds = timeout_seconds
        self.stale_seconds = stale_seconds
        self._fd: int | None = None

    def __enter__(self) -> "_ProcessFileLock":
        _WRITE_LOCK.acquire()
        try:
            self.lock_path.parent.mkdir(parents=True, exist_ok=True)
            deadline = time.monotonic() + self.timeout_seconds
            while True:
                try:
                    self._fd = os.open(
                        str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR
                    )
                    os.write(self._fd, f"{os.getpid()}:{time.time()}".encode("ascii"))
                    return self
                except FileExistsError:
                    try:
                        age = time.time() - self.lock_path.stat().st_mtime
                        if age > self.stale_seconds:
                            self.lock_path.unlink(missing_ok=True)
                            continue
                    except OSError:
                        pass
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            f"Timed out waiting for process lock '{self.lock_path}'."
                        )
                    time.sleep(0.02)
        except BaseException:
            if self._fd is not None:
                try:
                    os.close(self._fd)
                except OSError:
                    pass
                self._fd = None
            _WRITE_LOCK.release()
            raise

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        try:
            if self._fd is not None:
                os.close(self._fd)
                self._fd = None
            self.lock_path.unlink(missing_ok=True)
        finally:
            _WRITE_LOCK.release()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _replace_with_retry(src: str, dst: Path, retries: int = 8) -> None:
    """Retry os.replace briefly on Windows WinError 5 (transient AV/reader file handle)."""
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == retries - 1:
                raise
            time.sleep(0.02 * (attempt + 1))


def atomic_write_json(path: Path, data: Any) -> None:
    """Write JSON atomically via temp file + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _WRITE_LOCK:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, ensure_ascii=False)
            _replace_with_retry(tmp_name, path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _WRITE_LOCK:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
            _replace_with_retry(tmp_name, path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


class RunStateStore:
    """Manages per-run directories under runs/<run_id>/ with process-safe barriers and provenance."""

    def __init__(self, workspace_root: Path, run_id: str) -> None:
        self.workspace_root = workspace_root
        self.run_id = run_id
        self.run_dir = workspace_root / "runs" / run_id
        self.tasks_dir = self.run_dir / "tasks"
        self.evidence_dir = self.run_dir / "evidence"
        self.candidates_dir = self.run_dir / "candidates"
        self.entities_dir = self.run_dir / "entities"
        self.contacts_dir = self.run_dir / "contacts"
        self.reviews_dir = self.run_dir / "reviews"
        self.cache_dir = self.run_dir / "cache"
        self.jobs_dir = self.run_dir / "jobs"
        self._state_lock_path = self.run_dir / ".state.lock"

    def ensure_dirs(self) -> None:
        for directory in (
            self.run_dir,
            self.tasks_dir,
            self.evidence_dir,
            self.candidates_dir,
            self.entities_dir,
            self.contacts_dir,
            self.reviews_dir,
            self.cache_dir,
            self.jobs_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    @property
    def assignment_path(self) -> Path:
        return self.run_dir / "assignment.json"

    @property
    def plan_path(self) -> Path:
        return self.run_dir / "plan.json"

    @property
    def coverage_path(self) -> Path:
        return self.run_dir / "coverage.json"

    @property
    def budget_path(self) -> Path:
        return self.run_dir / "budget.json"

    @property
    def publication_path(self) -> Path:
        return self.run_dir / "publication.json"

    @property
    def summary_path(self) -> Path:
        return self.run_dir / "summary.md"

    def save_assignment(self, assignment: dict[str, Any]) -> None:
        self.ensure_dirs()
        atomic_write_json(self.assignment_path, assignment)

    def load_assignment(self) -> dict[str, Any]:
        data = read_json(self.assignment_path)
        if data is None:
            raise FileNotFoundError(f"Missing assignment.json for run '{self.run_id}'.")
        return data

    def save_plan(self, plan: dict[str, Any]) -> None:
        atomic_write_json(self.plan_path, plan)

    def load_plan(self) -> dict[str, Any] | None:
        return read_json(self.plan_path)

    def save_coverage(self, coverage: dict[str, Any]) -> None:
        atomic_write_json(self.coverage_path, coverage)

    def load_coverage(self) -> dict[str, Any] | None:
        return read_json(self.coverage_path)

    def task_path(self, task_id: str) -> Path:
        return self.tasks_dir / f"{task_id}.json"

    def list_tasks(self) -> list[dict[str, Any]]:
        if not self.tasks_dir.exists():
            return []
        tasks = [read_json(p) for p in sorted(self.tasks_dir.glob("*.json"))]
        return [t for t in tasks if t is not None]

    def find_task_by_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        for task in self.list_tasks():
            if task.get("idempotency_key") == idempotency_key:
                return task
        return None

    def upsert_task(self, task: dict[str, Any]) -> dict[str, Any]:
        """Save task idempotently by idempotency_key or task_id and link parent if present."""
        status = task.get("status")
        if status not in VALID_TASK_STATUSES:
            raise ValueError(f"Invalid task status: {status}")
        with _ProcessFileLock(self._state_lock_path):
            existing = self.find_task_by_idempotency_key(task["idempotency_key"])
            if existing and existing["task_id"] != task["task_id"]:
                return existing
            task.setdefault("child_task_ids", [])
            task.setdefault("tool_calls", [])
            task.setdefault("require_children_complete", True)
            task["updated_at"] = utc_now()
            atomic_write_json(self.task_path(task["task_id"]), task)

            parent_id = task.get("parent_task_id")
            if parent_id and self.task_path(parent_id).exists():
                parent = self.load_task(parent_id)
                children = list(parent.get("child_task_ids") or [])
                if task["task_id"] not in children:
                    children.append(task["task_id"])
                    parent["child_task_ids"] = children
                    parent["updated_at"] = utc_now()
                    atomic_write_json(self.task_path(parent_id), parent)
            return task

    def register_child_task(self, parent_task_id: str, child_task: dict[str, Any]) -> dict[str, Any]:
        """Register a child task under a parent coordinator/task with barrier enforcement."""
        child_task["parent_task_id"] = parent_task_id
        return self.upsert_task(child_task)

    def load_task(self, task_id: str) -> dict[str, Any]:
        data = read_json(self.task_path(task_id))
        if data is None:
            raise FileNotFoundError(f"Task '{task_id}' not found in run '{self.run_id}'.")
        return data

    def record_tool_call(
        self,
        task_id: str,
        tool: str,
        status: str,
        *,
        source_id: str | None = None,
        detail: str | None = None,
    ) -> dict[str, Any]:
        """Append tool-call and source provenance onto a task atomically."""
        with _ProcessFileLock(self._state_lock_path):
            task = self.load_task(task_id)
            calls = list(task.get("tool_calls") or [])
            calls.append(
                {
                    "tool": tool,
                    "timestamp": utc_now(),
                    "status": status,
                    "source_id": source_id,
                    "detail": detail,
                }
            )
            task["tool_calls"] = calls
            if source_id:
                sids = list(task.get("source_ids") or [])
                if source_id not in sids:
                    sids.append(source_id)
                task["source_ids"] = sids
            task["updated_at"] = utc_now()
            atomic_write_json(self.task_path(task_id), task)
            return task

    def claim_task(self, task_id: str) -> dict[str, Any]:
        """Transition a queued/waiting task to running after verifying dependency & child barriers."""
        with _ProcessFileLock(self._state_lock_path):
            task = self.load_task(task_id)
            if task["status"] == "completed":
                return task
            if task["status"] not in {"queued", "waiting"}:
                raise ValueError(
                    f"Cannot claim task '{task_id}' in status '{task['status']}'."
                )
            if task["attempt_count"] >= task["max_attempts"]:
                task["status"] = "failed"
                task["error_details"] = "Max attempts reached before claim."
                task["updated_at"] = utc_now()
                atomic_write_json(self.task_path(task_id), task)
                raise ValueError(f"Task '{task_id}' exceeded max_attempts.")

            deps = task.get("dependencies") or []
            for dep_id in deps:
                dep = self.load_task(dep_id)
                if dep["status"] != "completed":
                    raise ValueError(
                        f"Task '{task_id}' dependency '{dep_id}' is '{dep['status']}', not completed."
                    )
                # Ensure any child tasks owned by that dependency have finished too
                for child_id in dep.get("child_task_ids") or []:
                    child = self.load_task(child_id)
                    if child["status"] in ACTIVE_TASK_STATUSES:
                        raise ValueError(
                            f"Task '{task_id}' blocked: dependency '{dep_id}' has unfinished child '{child_id}' ({child['status']})."
                        )

            task["status"] = "running"
            task["attempt_count"] += 1
            task["started_at"] = task.get("started_at") or utc_now()
            task["updated_at"] = utc_now()
            atomic_write_json(self.task_path(task_id), task)
            return task

    def complete_task(
        self,
        task_id: str,
        *,
        checkpoint: dict[str, Any] | None = None,
        usage_actual: dict[str, int] | None = None,
        output_path: str | None = None,
    ) -> dict[str, Any]:
        """Mark task completed only if all child tasks have reached terminal states."""
        with _ProcessFileLock(self._state_lock_path):
            task = self.load_task(task_id)
            if task.get("require_children_complete", True):
                unfinished = []
                for child_id in task.get("child_task_ids") or []:
                    child = self.load_task(child_id)
                    if child["status"] in ACTIVE_TASK_STATUSES:
                        unfinished.append(f"{child_id}:{child['status']}")
                if unfinished:
                    raise ValueError(
                        f"Cannot complete '{task_id}' while child tasks remain active: {', '.join(unfinished)}"
                    )

            task["status"] = "completed"
            task["completed_at"] = utc_now()
            task["updated_at"] = utc_now()
            task["error_details"] = None
            if checkpoint is not None:
                task["checkpoint"] = checkpoint
            if usage_actual is not None:
                task["usage_actual"] = usage_actual
            if output_path is not None:
                task["output_path"] = output_path
            atomic_write_json(self.task_path(task_id), task)
            return task

    def fail_task(
        self,
        task_id: str,
        error_details: str,
        *,
        checkpoint: dict[str, Any] | None = None,
        needs_review: bool = False,
        retryable: bool = True,
    ) -> dict[str, Any]:
        with _ProcessFileLock(self._state_lock_path):
            task = self.load_task(task_id)
            if checkpoint is not None:
                task["checkpoint"] = checkpoint
            task["error_details"] = error_details
            task["updated_at"] = utc_now()
            if needs_review:
                task["status"] = "needs_review"
            elif retryable and task["attempt_count"] < task["max_attempts"]:
                task["status"] = "waiting"
            else:
                task["status"] = "failed"
            atomic_write_json(self.task_path(task_id), task)
            return task

    def cancel_task(self, task_id: str, reason: str = "Cancelled") -> dict[str, Any]:
        with _ProcessFileLock(self._state_lock_path):
            task = self.load_task(task_id)
            if task["status"] == "completed":
                return task
            task["status"] = "cancelled"
            task["error_details"] = reason
            task["updated_at"] = utc_now()
            atomic_write_json(self.task_path(task_id), task)
            return task

    def resume_interrupted_tasks(self) -> dict[str, list[str]]:
        """Recover tasks left in 'running' state after interruption without discarding completed work."""
        requeued: list[str] = []
        preserved_completed: list[str] = []
        waiting_ready: list[str] = []
        with _ProcessFileLock(self._state_lock_path):
            for task in self.list_tasks():
                tid = task["task_id"]
                if task["status"] == "completed":
                    preserved_completed.append(tid)
                elif task["status"] == "running":
                    if task["attempt_count"] < task["max_attempts"]:
                        task["status"] = "waiting"
                        task["error_details"] = "Recovered from interrupted running state."
                        task["updated_at"] = utc_now()
                        atomic_write_json(self.task_path(tid), task)
                        requeued.append(tid)
                    else:
                        task["status"] = "failed"
                        task["error_details"] = "Interrupted and max_attempts exhausted."
                        task["updated_at"] = utc_now()
                        atomic_write_json(self.task_path(tid), task)
                elif task["status"] in {"queued", "waiting"}:
                    waiting_ready.append(tid)
        return {
            "preserved_completed": preserved_completed,
            "recovered_from_running": requeued,
            "pending_or_waiting": waiting_ready,
        }

    def save_entity(self, entity: dict[str, Any]) -> None:
        atomic_write_json(self.entities_dir / f"{entity['entity_id']}.json", entity)

    def load_entities(self) -> list[dict[str, Any]]:
        if not self.entities_dir.exists():
            return []
        return [
            d for p in sorted(self.entities_dir.glob("*.json")) if (d := read_json(p)) is not None
        ]

    def save_candidate(self, prospect: dict[str, Any]) -> None:
        atomic_write_json(self.candidates_dir / f"{prospect['prospect_id']}.json", prospect)

    def load_candidates(self) -> list[dict[str, Any]]:
        if not self.candidates_dir.exists():
            return []
        return [
            d
            for p in sorted(self.candidates_dir.glob("*.json"))
            if (d := read_json(p)) is not None
        ]

    def save_claim(self, claim: dict[str, Any]) -> None:
        atomic_write_json(self.evidence_dir / f"{claim['claim_id']}.json", claim)

    def load_claims(self) -> list[dict[str, Any]]:
        if not self.evidence_dir.exists():
            return []
        return [
            d for p in sorted(self.evidence_dir.glob("*.json")) if (d := read_json(p)) is not None
        ]

    def save_review(self, decision: dict[str, Any]) -> None:
        atomic_write_json(self.reviews_dir / f"{decision['decision_id']}.json", decision)

    def load_reviews(self) -> list[dict[str, Any]]:
        if not self.reviews_dir.exists():
            return []
        return [
            d for p in sorted(self.reviews_dir.glob("*.json")) if (d := read_json(p)) is not None
        ]

    def save_contact(self, contact: dict[str, Any]) -> None:
        atomic_write_json(self.contacts_dir / f"{contact['contact_id']}.json", contact)

    def load_contacts(self) -> list[dict[str, Any]]:
        if not self.contacts_dir.exists():
            return []
        return [
            d for p in sorted(self.contacts_dir.glob("*.json")) if (d := read_json(p)) is not None
        ]
