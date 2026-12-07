"""Persistent per-run Google Spreadsheet registry and cross-run entity registry (Policy v2.0.0)."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from harness.state import _ProcessFileLock, atomic_write_json, read_json, utc_now


def normalize_sector(sector: str) -> str:
    cleaned = sector.strip().lower()
    cleaned = re.sub(r"\b(sector|industry|india|across india)\b", "", cleaned)
    cleaned = re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_")
    return cleaned or "general"


class RegistryManager:
    """Manages registry/sectors.json (1 sector -> N runs, 1 run -> 1 spreadsheet) and registry/entities.json."""

    def __init__(self, workspace_root: Path) -> None:
        self.workspace_root = workspace_root
        self.sectors_path = workspace_root / "registry" / "sectors.json"
        self.entities_path = workspace_root / "registry" / "entities.json"
        self._sectors_lock = workspace_root / "registry" / ".sectors.lock"
        self._entities_lock = workspace_root / "registry" / ".entities.lock"

    def load_sectors(self) -> dict[str, Any]:
        data = read_json(
            self.sectors_path,
            {"schema_version": "2.0.0", "policy_version": "2.0.0", "sectors": {}, "runs": {}},
        )
        data.setdefault("sectors", {})
        data.setdefault("runs", {})
        return data

    def get_run_spreadsheet(self, run_id: str) -> dict[str, Any] | None:
        """Return the spreadsheet registered specifically for this run_id (for retry/resume reuse)."""
        return self.load_sectors()["runs"].get(run_id)

    def get_sector_entry(self, sector: str) -> dict[str, Any] | None:
        norm = normalize_sector(sector)
        return self.load_sectors()["sectors"].get(norm)

    def list_prior_runs_for_sector(
        self, sector: str, *, exclude_run_id: str | None = None
    ) -> list[dict[str, Any]]:
        norm = normalize_sector(sector)
        data = self.load_sectors()
        sector_entry = data["sectors"].get(norm) or {}
        run_ids = sector_entry.get("run_ids") or []
        results = []
        for rid in run_ids:
            if exclude_run_id and rid == exclude_run_id:
                continue
            run_rec = data["runs"].get(rid)
            if run_rec:
                results.append(run_rec)
        return results

    def register_run_spreadsheet(
        self,
        *,
        run_id: str,
        sector: str,
        spreadsheet_id: str,
        spreadsheet_url: str,
        title: str,
        schema_version: str = "2.0.0",
        readback_verified: bool = False,
        publication_receipt: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Idempotently bind one run_id to one Google spreadsheet while supporting multiple runs per sector."""
        norm = normalize_sector(sector)
        with _ProcessFileLock(self._sectors_lock):
            data = self.load_sectors()
            existing_run = data["runs"].get(run_id)
            if (
                existing_run
                and existing_run.get("spreadsheet_id")
                and existing_run["spreadsheet_id"] != spreadsheet_id
            ):
                raise ValueError(
                    f"Run '{run_id}' already maps to spreadsheet '{existing_run['spreadsheet_id']}'. "
                    f"Retry/resume must reuse the same spreadsheet."
                )

            run_entry = {
                "run_id": run_id,
                "sector_display": sector.strip(),
                "normalized_sector": norm,
                "spreadsheet_id": spreadsheet_id,
                "spreadsheet_url": spreadsheet_url,
                "title": title,
                "schema_version": schema_version,
                "readback_verified": readback_verified,
                "publication_receipt": publication_receipt or (existing_run or {}).get("publication_receipt"),
                "created_at": (existing_run or {}).get("created_at") or utc_now(),
                "updated_at": utc_now(),
            }
            data["runs"][run_id] = run_entry

            sector_entry = data["sectors"].get(norm) or {
                "sector_display": sector.strip(),
                "normalized_sector": norm,
                "run_ids": [],
            }
            run_ids = list(sector_entry.get("run_ids") or [])
            if run_id not in run_ids:
                run_ids.append(run_id)
            sector_entry["run_ids"] = run_ids
            sector_entry["latest_run_id"] = run_id
            sector_entry["updated_at"] = utc_now()
            data["sectors"][norm] = sector_entry

            atomic_write_json(self.sectors_path, data)
            return run_entry

    def load_entities_registry(self) -> dict[str, Any]:
        data = read_json(
            self.entities_path,
            {"schema_version": "2.0.0", "entities": {}, "aliases": {}, "families": {}},
        )
        data.setdefault("entities", {})
        data.setdefault("aliases", {})
        data.setdefault("families", {})
        return data

    def save_entities_registry(self, data: dict[str, Any]) -> None:
        with _ProcessFileLock(self._entities_lock):
            atomic_write_json(self.entities_path, data)
