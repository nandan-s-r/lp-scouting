"""FastAPI web server for Orbit — 247 VC LP Scouting Platform (Render-ready)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from harness.budget import CreditLedger
from harness.geography import expand_selected_regions, load_india_geography, validate_india_geography
from harness.orchestrator import (
    build_state_coverage_plan,
    init_scouting_run,
    load_structured_config,
    persist_run_limits,
)
from harness.publisher import publish_run_to_sheets
from harness.source_routing import SourceRegistry
from harness.state import RunStateStore
from integrations.contact_enrichment import ENRICHMENT_ENV_MAP, verify_enrichment_key
from integrations.sheets_adapter import GoogleAPISheetsClient
from integrations.web_providers import verify_provider_api_key
from orbit.db import MANAGED_KEYS, OrbitDB
from orbit.llm_router import DEFAULT_MODELS, SUPPORTED_MODELS, test_llm_key
from orbit.runner import enrich_run_contacts, execute_orbit_run, sync_run_snapshot_to_db


WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"


class KeysPayload(BaseModel):
    keys: dict[str, str | None]


class TestKeyPayload(BaseModel):
    provider: str
    api_key: str | None = None
    model: str | None = None


class CreditPolicyPayload(BaseModel):
    max_credits: int
    max_searches: int
    max_pages: int
    max_crawls: int = 0
    monthly_reserve: int = 250
    target_prospects: int | None = None


class ReconcilePayload(BaseModel):
    provider_id: str = "firecrawl"
    remaining_credits: int
    cycle_note: str | None = None


class RegionSpec(BaseModel):
    region: str
    state: str
    clusters: list[str]


class CreateRunPayload(BaseModel):
    sector: str
    prompt: str | None = None
    target_group: str | None = None
    llm_provider: str = "gemini"
    llm_model: str | None = None
    max_credits: int | None = None
    max_searches: int | None = None
    max_pages: int | None = None
    regions: list[RegionSpec] | None = None
    execute_immediately: bool = True


def create_orbit_app(
    workspace_root: Path = WORKSPACE_ROOT,
    database_url: str | None = None,
) -> FastAPI:
    app = FastAPI(title="Orbit — 247 VC LP Scouting Platform", version="2.0.0")
    db = OrbitDB(workspace_root, database_url=database_url)
    executor = ThreadPoolExecutor(max_workers=3)
    app.state.db = db
    app.state.workspace_root = workspace_root
    app.state.executor = executor

    def _check_access(x_orbit_passcode: str | None = Header(default=None)) -> None:
        required = os.environ.get("ORBIT_ACCESS_PASSWORD", "").strip()
        if required and x_orbit_passcode != required:
            raise HTTPException(status_code=401, detail="Invalid or missing Orbit team passcode.")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "service": "orbit"}

    @app.get("/api/auth/status")
    def auth_status(x_orbit_passcode: str | None = Header(default=None)) -> dict[str, Any]:
        required = os.environ.get("ORBIT_ACCESS_PASSWORD", "").strip()
        return {
            "auth_required": bool(required),
            "unlocked": (not required) or (x_orbit_passcode == required),
        }

    @app.get("/api/overview", dependencies=[Depends(_check_access)])
    def overview() -> dict[str, Any]:
        cfg = load_structured_config(workspace_root)
        ledger = CreditLedger(workspace_root).snapshot()
        geo_tree = load_india_geography(workspace_root)
        return {
            "platform": "Orbit",
            "policy_version": cfg.get("policy_version", "2.0.0"),
            "fund": cfg.get("fund"),
            "capital_qualification_rule": cfg.get("capital_qualification_rule"),
            "credit_policy": cfg.get("credit_policy"),
            "credit_ledger": ledger,
            "keys": db.get_masked_keys(),
            "supported_models": SUPPORTED_MODELS,
            "geography_tree": geo_tree,
            "auth_required": bool(os.environ.get("ORBIT_ACCESS_PASSWORD", "").strip()),
        }

    @app.get("/api/geography", dependencies=[Depends(_check_access)])
    def get_geography() -> dict[str, Any]:
        tree = load_india_geography(workspace_root)
        return {"geography": tree, "summary": validate_india_geography(tree)}

    @app.get("/api/keys", dependencies=[Depends(_check_access)])
    def get_keys() -> dict[str, Any]:
        return {"keys": db.get_masked_keys(), "supported_models": SUPPORTED_MODELS}

    @app.post("/api/keys", dependencies=[Depends(_check_access)])
    def save_keys(payload: KeysPayload) -> dict[str, Any]:
        updated = []
        for k, v in payload.keys.items():
            if k not in MANAGED_KEYS:
                raise HTTPException(status_code=400, detail=f"Unsupported key '{k}'.")
            if k == "GOOGLE_SERVICE_ACCOUNT_JSON" and v and v.strip():
                try:
                    parsed = json.loads(v.strip())
                    if not isinstance(parsed, dict) or "client_email" not in parsed:
                        raise ValueError("Missing client_email in Service Account JSON.")
                except Exception as exc:
                    raise HTTPException(status_code=400, detail=f"Invalid Google Service Account JSON: {exc}") from exc
            db.set_key(k, v)
            updated.append(k)
        return {"updated": updated, "keys": db.get_masked_keys()}

    @app.delete("/api/keys/{key_name}", dependencies=[Depends(_check_access)])
    def delete_key(key_name: str) -> dict[str, Any]:
        if key_name not in MANAGED_KEYS:
            raise HTTPException(status_code=404, detail=f"Unknown key '{key_name}'.")
        db.set_key(key_name, None)
        return {"deleted": key_name, "keys": db.get_masked_keys()}

    @app.post("/api/keys/test", dependencies=[Depends(_check_access)])
    def test_key(payload: TestKeyPayload) -> dict[str, Any]:
        prov = payload.provider.lower().strip()
        effective = db.get_effective_keys()

        if prov in {"gemini", "groq"}:
            env_name = "GEMINI_API_KEY" if prov == "gemini" else "GROQ_API_KEY"
            key = payload.api_key or effective.get(env_name, "")
            return test_llm_key(prov, key, model=payload.model)

        if prov in {"firecrawl", "tavily", "spider", "hyperbrowser"}:
            if payload.api_key:
                # Temporarily test supplied key via env override without persisting if untested
                env_map = {
                    "firecrawl": "FIRECRAWL_API_KEY",
                    "tavily": "TAVILY_API_KEY",
                    "spider": "SPIDER_API_KEY",
                    "hyperbrowser": "HYPERBROWSER_API_KEY",
                }
                prev = os.environ.get(env_map[prov])
                os.environ[env_map[prov]] = payload.api_key.strip()
                try:
                    return verify_provider_api_key(workspace_root, prov)
                finally:
                    if prev is None:
                        os.environ.pop(env_map[prov], None)
                    else:
                        os.environ[env_map[prov]] = prev
            return verify_provider_api_key(workspace_root, prov)

        if prov in ENRICHMENT_ENV_MAP:
            env_name = ENRICHMENT_ENV_MAP[prov]
            key = payload.api_key or effective.get(env_name, "")
            return verify_enrichment_key(prov, key)

        if prov == "google_sheets":
            raw = payload.api_key or effective.get("GOOGLE_SERVICE_ACCOUNT_JSON", "")
            if not raw:
                return {"ok": False, "detail": "No Google Service Account JSON configured."}
            try:
                info = json.loads(raw)
                GoogleAPISheetsClient(info)
                return {"ok": True, "detail": f"Service Account ready ({info.get('client_email')})."}
            except Exception as exc:
                return {"ok": False, "detail": f"Invalid Service Account credentials: {exc}"}

        raise HTTPException(status_code=400, detail=f"Unknown provider '{payload.provider}'.")

    @app.post("/api/credits/policy", dependencies=[Depends(_check_access)])
    def update_credit_policy(payload: CreditPolicyPayload) -> dict[str, Any]:
        cfg = persist_run_limits(
            workspace_root,
            max_searches=payload.max_searches,
            max_pages=payload.max_pages,
            max_crawls=payload.max_crawls,
            max_credits=payload.max_credits,
            monthly_reserve=payload.monthly_reserve,
            target_prospects=payload.target_prospects,
        )
        return {"credit_policy": cfg["credit_policy"]}

    @app.post("/api/credits/reconcile", dependencies=[Depends(_check_access)])
    def reconcile_credits(payload: ReconcilePayload) -> dict[str, Any]:
        ledger = CreditLedger(workspace_root)
        if payload.provider_id == "firecrawl":
            return ledger.reconcile_provider_balance(
                payload.remaining_credits, billing_cycle_note=payload.cycle_note
            )
        return ledger.set_provider_ceiling(payload.provider_id, payload.remaining_credits)

    @app.get("/api/sources", dependencies=[Depends(_check_access)])
    def list_sources() -> dict[str, Any]:
        return SourceRegistry(workspace_root).load()

    @app.get("/api/runs", dependencies=[Depends(_check_access)])
    def list_runs() -> dict[str, Any]:
        return {"runs": db.list_runs()}

    @app.post("/api/runs", dependencies=[Depends(_check_access)])
    def start_run(payload: CreateRunPayload) -> dict[str, Any]:
        llm_prov = payload.llm_provider.lower().strip()
        if llm_prov not in {"gemini", "groq"}:
            raise HTTPException(status_code=400, detail="llm_provider must be 'gemini' or 'groq'.")

        keys = db.get_effective_keys()
        if payload.execute_immediately:
            needed_llm = "GEMINI_API_KEY" if llm_prov == "gemini" else "GROQ_API_KEY"
            if not keys.get(needed_llm):
                raise HTTPException(
                    status_code=400,
                    detail=f"Missing {needed_llm}. Add it in Orbit Connections before launching a live run.",
                )
            if not any(keys.get(k) for k in ("FIRECRAWL_API_KEY", "TAVILY_API_KEY", "SPIDER_API_KEY")):
                raise HTTPException(
                    status_code=400,
                    detail="Add at least one search provider key (Firecrawl, Tavily, or Spider) in Orbit Connections first.",
                )

        try:
            assignment = init_scouting_run(
                workspace_root,
                sector=payload.sector,
                prompt=payload.prompt or f"Scout lesser-known {payload.sector} LP prospects across India.",
                target_group=payload.target_group,
                max_searches=payload.max_searches,
                max_pages=payload.max_pages,
                max_credits=payload.max_credits,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        store = RunStateStore(workspace_root, assignment["run_id"])
        if payload.regions:
            expanded_regions = expand_selected_regions(
                [r.model_dump() for r in payload.regions],
                workspace_root,
                include_all_state_cities=True,
            )
            build_state_coverage_plan(
                store,
                sector=payload.sector,
                regions=expanded_regions,
            )

        snapshot = sync_run_snapshot_to_db(
            workspace_root,
            db,
            assignment["run_id"],
            status="queued" if payload.execute_immediately else "initialized",
            llm_provider=llm_prov,
            llm_model=payload.llm_model or DEFAULT_MODELS[llm_prov],
        )
        if payload.execute_immediately:
            executor.submit(
                execute_orbit_run,
                workspace_root,
                db,
                assignment["run_id"],
                llm_provider=llm_prov,
                llm_model=payload.llm_model,
            )
        return snapshot

    @app.get("/api/runs/{run_id}", dependencies=[Depends(_check_access)])
    def get_run(run_id: str) -> dict[str, Any]:
        snap = db.get_run(run_id)
        if snap is not None:
            return snap
        try:
            return sync_run_snapshot_to_db(workspace_root, db, run_id, status="loaded_from_disk")
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.") from exc

    @app.post("/api/runs/{run_id}/publish", dependencies=[Depends(_check_access)])
    def publish_run(run_id: str) -> dict[str, Any]:
        keys = db.get_effective_keys()
        sa_raw = keys.get("GOOGLE_SERVICE_ACCOUNT_JSON", "")
        share_emails = [
            e.strip()
            for e in (keys.get("GOOGLE_SHARE_EMAILS") or "").split(",")
            if e.strip()
        ]
        if not sa_raw:
            raise HTTPException(
                status_code=400,
                detail="Configure GOOGLE_SERVICE_ACCOUNT_JSON in Orbit Connections to publish from Render.",
            )
        try:
            client = GoogleAPISheetsClient(json.loads(sa_raw), share_emails=share_emails)
            pub = publish_run_to_sheets(workspace_root, run_id, client)
            sync_run_snapshot_to_db(workspace_root, db, run_id, status="published")
            return pub
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/runs/{run_id}/enrich-contacts", dependencies=[Depends(_check_access)])
    def enrich_contacts_endpoint(run_id: str) -> dict[str, Any]:
        try:
            return enrich_run_contacts(workspace_root, db, run_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(
                str(STATIC_DIR / "index.html"),
                headers={
                    "Cache-Control": "no-store, no-cache, must-revalidate",
                    "Pragma": "no-cache",
                },
            )

    return app


app = create_orbit_app()
