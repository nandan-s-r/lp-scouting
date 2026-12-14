"""PostgreSQL / SQLite persistence and Fernet-encrypted BYOK key vault for Orbit."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet
from sqlalchemy import Column, DateTime, String, Text, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from integrations.connections import get_effective_credentials, mask_secret


Base = declarative_base()

MANAGED_KEYS = (
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "FIRECRAWL_API_KEY",
    "TAVILY_API_KEY",
    "SPIDER_API_KEY",
    "HYPERBROWSER_API_KEY",
    "APOLLO_API_KEY",
    "SIGNALHIRE_API_KEY",
    "CONTACTOUT_API_KEY",
    "LUSHA_API_KEY",
    "GOOGLE_SERVICE_ACCOUNT_JSON",
    "GOOGLE_SHARE_EMAILS",
    "DEFAULT_LLM_PROVIDER",
    "DEFAULT_LLM_MODEL",
)

NON_SECRET_KEYS = {"DEFAULT_LLM_PROVIDER", "DEFAULT_LLM_MODEL", "GOOGLE_SHARE_EMAILS"}


class OrbitSecretRow(Base):
    __tablename__ = "orbit_secrets"

    key_name = Column(String(128), primary_key=True)
    encrypted_value = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class OrbitRunRow(Base):
    __tablename__ = "orbit_runs"

    run_id = Column(String(128), primary_key=True)
    sector = Column(String(128), nullable=False)
    status = Column(String(64), nullable=False)
    llm_provider = Column(String(64), nullable=True)
    llm_model = Column(String(128), nullable=True)
    spreadsheet_url = Column(Text, nullable=True)
    snapshot_json = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


def _utc_dt() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_db_url(raw_url: str | None, workspace_root: Path) -> str:
    if not raw_url or not raw_url.strip():
        db_file = (workspace_root / "orbit" / "orbit.db").resolve()
        return f"sqlite:///{db_file.as_posix()}"
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://") and "+psycopg" not in url:
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def _get_fernet(workspace_root: Path) -> Fernet:
    raw_secret = os.environ.get("ORBIT_SECRET_KEY", "").strip()
    if not raw_secret:
        key_file = workspace_root / "orbit" / ".orbit_secret.key"
        if key_file.exists():
            raw_secret = key_file.read_text(encoding="utf-8").strip()
        else:
            key_file.parent.mkdir(parents=True, exist_ok=True)
            raw_secret = Fernet.generate_key().decode("ascii")
            key_file.write_text(raw_secret, encoding="utf-8")
    digest = hashlib.sha256(raw_secret.encode("utf-8")).digest()
    fernet_key = base64.urlsafe_b64encode(digest)
    return Fernet(fernet_key)


class OrbitDB:
    """Thread-safe DB wrapper for encrypted BYOK secrets and run snapshots."""

    def __init__(self, workspace_root: Path, database_url: str | None = None) -> None:
        self.workspace_root = workspace_root.resolve()
        self.db_url = _normalize_db_url(
            database_url or os.environ.get("DATABASE_URL"), self.workspace_root
        )
        connect_args = {"check_same_thread": False} if self.db_url.startswith("sqlite") else {}
        self.engine = create_engine(self.db_url, connect_args=connect_args, pool_pre_ping=True, future=True)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self._fernet = _get_fernet(self.workspace_root)

    def set_key(self, key_name: str, value: str | None) -> None:
        if key_name not in MANAGED_KEYS:
            raise ValueError(f"Unsupported Orbit setting key: {key_name}")
        with self.Session() as session:
            row = session.get(OrbitSecretRow, key_name)
            if value is None or not value.strip():
                if row is not None:
                    session.delete(row)
                    session.commit()
                return
            token = self._fernet.encrypt(value.strip().encode("utf-8")).decode("ascii")
            if row is None:
                row = OrbitSecretRow(key_name=key_name, encrypted_value=token, updated_at=_utc_dt())
                session.add(row)
            else:
                row.encrypted_value = token
                row.updated_at = _utc_dt()
            session.commit()

    def get_effective_keys(self) -> dict[str, str]:
        """Merge local .env / env vars with Orbit DB encrypted keys (DB overrides env)."""
        merged = get_effective_credentials(self.workspace_root)
        for env_key in MANAGED_KEYS:
            if os.environ.get(env_key):
                merged[env_key] = os.environ[env_key].strip()
        with self.Session() as session:
            for row in session.query(OrbitSecretRow).all():
                try:
                    val = self._fernet.decrypt(row.encrypted_value.encode("ascii")).decode("utf-8")
                    if val:
                        merged[row.key_name] = val
                except Exception:
                    pass
        return merged

    def get_masked_keys(self) -> dict[str, dict[str, Any]]:
        """Return safe non-secret summary for UI rendering."""
        effective = self.get_effective_keys()
        with self.Session() as session:
            db_keys = {r.key_name for r in session.query(OrbitSecretRow.key_name).all()}

        out: dict[str, dict[str, Any]] = {}
        for k in MANAGED_KEYS:
            val = effective.get(k, "")
            if k in NON_SECRET_KEYS:
                display = val
            elif k == "GOOGLE_SERVICE_ACCOUNT_JSON" and val:
                try:
                    sa = json.loads(val)
                    display = sa.get("client_email") or "Service Account JSON configured"
                except Exception:
                    display = "Invalid JSON"
            else:
                display = mask_secret(val)
            out[k] = {
                "configured": bool(val),
                "masked": display,
                "source": "orbit_vault" if k in db_keys else ("env" if val else "unset"),
            }
        return out

    def save_run_snapshot(
        self,
        *,
        run_id: str,
        sector: str,
        status: str,
        llm_provider: str | None,
        llm_model: str | None,
        spreadsheet_url: str | None,
        snapshot: dict[str, Any],
    ) -> None:
        with self.Session() as session:
            row = session.get(OrbitRunRow, run_id)
            payload = json.dumps(snapshot, ensure_ascii=False)
            if row is None:
                row = OrbitRunRow(
                    run_id=run_id,
                    sector=sector,
                    status=status,
                    llm_provider=llm_provider,
                    llm_model=llm_model,
                    spreadsheet_url=spreadsheet_url,
                    snapshot_json=payload,
                    updated_at=_utc_dt(),
                )
                session.add(row)
            else:
                row.status = status
                row.llm_provider = llm_provider
                row.llm_model = llm_model
                row.spreadsheet_url = spreadsheet_url or row.spreadsheet_url
                row.snapshot_json = payload
                row.updated_at = _utc_dt()
            session.commit()

    def list_runs(self) -> list[dict[str, Any]]:
        with self.Session() as session:
            rows = session.query(OrbitRunRow).order_by(OrbitRunRow.updated_at.desc()).all()
            return [json.loads(r.snapshot_json) for r in rows]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self.Session() as session:
            row = session.get(OrbitRunRow, run_id)
            return json.loads(row.snapshot_json) if row else None
