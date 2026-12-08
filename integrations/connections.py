"""Multi-provider connection manager (.env + global mcp_config.json) for 247 VC LP scouting.

Supports:
- Firecrawl (MCP OAuth/stdio or FIRECRAWL_API_KEY, 1,100 credits/month default ceiling)
- Tavily (MCP HTTP/stdio or TAVILY_API_KEY)
- Spider Crawl (MCP HTTP/stdio or SPIDER_API_KEY)
- Hyperbrowser (MCP HTTP/stdio or HYPERBROWSER_API_KEY, 5,000 credits/month default ceiling)
- Google Sheets (Antigravity `gsheets` plugin or GOOGLE_SHEETS_CREDENTIALS_PATH)

Raw API keys live ONLY in the git-ignored `.env` file (or outside the repo in
`~/.gemini/config/mcp_config.json` when explicitly requested) and are always masked in output.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any

from harness.state import atomic_write_json, atomic_write_text


@dataclass(frozen=True)
class ProviderSpec:
    provider_id: str
    display_name: str
    env_var: str
    mcp_server_key: str
    oauth_url: str | None
    npx_package: str | None
    default_monthly_credits: int | None
    notes: str


PROVIDERS: dict[str, ProviderSpec] = {
    "gemini": ProviderSpec(
        provider_id="gemini",
        display_name="Google Gemini (LLM)",
        env_var="GEMINI_API_KEY",
        mcp_server_key="gemini",
        oauth_url=None,
        npx_package=None,
        default_monthly_credits=None,
        notes="Powers Orbit multi-agent reasoning & extraction (gemini-2.5-flash / gemini-2.5-pro).",
    ),
    "groq": ProviderSpec(
        provider_id="groq",
        display_name="Groq (LLM)",
        env_var="GROQ_API_KEY",
        mcp_server_key="groq",
        oauth_url=None,
        npx_package=None,
        default_monthly_credits=None,
        notes="Ultra-fast LLM inference for Orbit agents (llama-3.3-70b-versatile / qwen-qwq-32b).",
    ),
    "firecrawl": ProviderSpec(
        provider_id="firecrawl",
        display_name="Firecrawl",
        env_var="FIRECRAWL_API_KEY",
        mcp_server_key="firecrawl",
        oauth_url="https://mcp.firecrawl.dev/v2/mcp-oauth",
        npx_package="firecrawl-mcp",
        default_monthly_credits=1100,
        notes="Search, scrape, map, crawl, PDF parsing (1,100 credits/month ceiling).",
    ),
    "tavily": ProviderSpec(
        provider_id="tavily",
        display_name="Tavily",
        env_var="TAVILY_API_KEY",
        mcp_server_key="tavily",
        oauth_url="https://mcp.tavily.com/mcp/",
        npx_package="tavily-mcp@latest",
        default_monthly_credits=None,
        notes="Web search & content extraction (`https://api.tavily.com` / Tavily MCP).",
    ),
    "spider": ProviderSpec(
        provider_id="spider",
        display_name="Spider Crawl",
        env_var="SPIDER_API_KEY",
        mcp_server_key="spider",
        oauth_url="https://mcp.spider.cloud/mcp",
        npx_package="spider-cloud-mcp",
        default_monthly_credits=None,
        notes="Fast web crawl, scrape, links & search (`https://api.spider.cloud` / Spider MCP).",
    ),
    "hyperbrowser": ProviderSpec(
        provider_id="hyperbrowser",
        display_name="Hyperbrowser",
        env_var="HYPERBROWSER_API_KEY",
        mcp_server_key="hyperbrowser",
        oauth_url="https://mcp.hyperbrowser.ai/mcp",
        npx_package="hyperbrowser-mcp",
        default_monthly_credits=5000,
        notes="Headless browser scraping & JS-heavy portals (5,000 credits/month ceiling).",
    ),
    "apollo": ProviderSpec(
        provider_id="apollo",
        display_name="Apollo.io",
        env_var="APOLLO_API_KEY",
        mcp_server_key="apollo",
        oauth_url=None,
        npx_package=None,
        default_monthly_credits=None,
        notes="B2B contact enrichment & verified email/phone lookup (`https://api.apollo.io`).",
    ),
    "signalhire": ProviderSpec(
        provider_id="signalhire",
        display_name="SignalHire",
        env_var="SIGNALHIRE_API_KEY",
        mcp_server_key="signalhire",
        oauth_url=None,
        npx_package=None,
        default_monthly_credits=None,
        notes="Direct email & phone number enrichment via LinkedIn and profile lookup.",
    ),
    "contactout": ProviderSpec(
        provider_id="contactout",
        display_name="ContactOut",
        env_var="CONTACTOUT_API_KEY",
        mcp_server_key="contactout",
        oauth_url=None,
        npx_package=None,
        default_monthly_credits=None,
        notes="Verified personal/work email & phone number enrichment API.",
    ),
    "lusha": ProviderSpec(
        provider_id="lusha",
        display_name="Lusha",
        env_var="LUSHA_API_KEY",
        mcp_server_key="lusha",
        oauth_url=None,
        npx_package=None,
        default_monthly_credits=None,
        notes="B2B direct-dial phone & verified email enrichment API.",
    ),
    "google_sheets": ProviderSpec(
        provider_id="google_sheets",
        display_name="Google Sheets",
        env_var="GOOGLE_SHEETS_CREDENTIALS_PATH",
        mcp_server_key="gsheets",
        oauth_url=None,
        npx_package=None,
        default_monthly_credits=None,
        notes="Antigravity `gsheets` plugin (recommended) or local OAuth/Service Account JSON path.",
    ),
}


def mask_secret(value: str | None) -> str:
    if not value:
        return ""
    s = value.strip()
    if len(s) <= 8:
        return "*" * len(s)
    return f"{s[:4]}...{s[-4:]}"


def load_dotenv(env_path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE .env file without modifying process environment globally."""
    if not env_path.exists():
        return {}
    result: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            result[key] = val
    return result


def save_dotenv_key(env_path: Path, key: str, value: str | None) -> None:
    """Atomically set or remove a single key in the local git-ignored .env file."""
    existing = load_dotenv(env_path)
    if value is None or not value.strip():
        existing.pop(key, None)
    else:
        existing[key] = value.strip()
    lines = [
        "# Local untracked credentials for 247 VC LP Scouting (NEVER commit this file)",
        *[f"{k}={v}" for k, v in sorted(existing.items())],
    ]
    atomic_write_text(env_path, "\n".join(lines) + "\n")


def get_effective_credentials(workspace_root: Path) -> dict[str, str]:
    """Merge local .env with current process environment (process env takes precedence)."""
    env_vals = load_dotenv(workspace_root / ".env")
    merged = dict(env_vals)
    for spec in PROVIDERS.values():
        if os.environ.get(spec.env_var):
            merged[spec.env_var] = os.environ[spec.env_var]
    return merged


def read_mcp_servers(mcp_config_path: Path) -> dict[str, Any]:
    if not mcp_config_path.exists() or mcp_config_path.stat().st_size == 0:
        return {}
    try:
        data = json.loads(mcp_config_path.read_text(encoding="utf-8"))
        return dict(data.get("mcpServers") or {})
    except Exception:
        return {}


def configure_provider_mcp(
    mcp_config_path: Path,
    *,
    provider_id: str,
    mode: str = "oauth",
    api_key: str | None = None,
) -> Path:
    """Safely add/update one provider in ~/.gemini/config/mcp_config.json preserving all others."""
    if provider_id not in PROVIDERS or provider_id == "google_sheets":
        raise ValueError(f"Unsupported MCP web provider: {provider_id}")
    spec = PROVIDERS[provider_id]

    existing: dict[str, Any] = {}
    if mcp_config_path.exists() and mcp_config_path.stat().st_size > 0:
        existing = json.loads(mcp_config_path.read_text(encoding="utf-8"))
    servers = existing.setdefault("mcpServers", {})

    if mode == "oauth":
        if not spec.oauth_url:
            raise ValueError(f"Provider '{provider_id}' has no hosted OAuth MCP URL.")
        servers[spec.mcp_server_key] = {"url": spec.oauth_url}
    elif mode == "keyless" and provider_id == "firecrawl":
        servers[spec.mcp_server_key] = {"url": "https://mcp.firecrawl.dev/v2/mcp"}
    elif mode == "stdio":
        if not spec.npx_package:
            raise ValueError(f"Provider '{provider_id}' has no npx MCP package.")
        env_val = api_key.strip() if api_key and api_key.strip() else f"${{{spec.env_var}}}"
        servers[spec.mcp_server_key] = {
            "command": "npx",
            "args": ["-y", spec.npx_package],
            "env": {spec.env_var: env_val},
        }
    elif mode == "http_api_key":
        if not api_key or not api_key.strip():
            raise ValueError(f"API key is required for http_api_key mode on '{provider_id}'.")
        key_clean = api_key.strip()
        if provider_id == "tavily":
            servers[spec.mcp_server_key] = {
                "url": f"https://mcp.tavily.com/mcp/?tavilyApiKey={key_clean}"
            }
        elif provider_id == "spider":
            servers[spec.mcp_server_key] = {
                "url": "https://mcp.spider.cloud/mcp",
                "headers": {"Authorization": f"Bearer {key_clean}"},
            }
        elif provider_id == "firecrawl":
            servers[spec.mcp_server_key] = {
                "url": "https://mcp.firecrawl.dev/v2/mcp",
                "headers": {"Authorization": f"Bearer {key_clean}"},
            }
        else:
            raise ValueError(f"Provider '{provider_id}' does not support http_api_key; use stdio or oauth.")
    else:
        raise ValueError(f"Unsupported MCP configuration mode '{mode}' for '{provider_id}'.")

    atomic_write_json(mcp_config_path, existing)
    return mcp_config_path


def inspect_all_providers(
    workspace_root: Path,
    mcp_config_path: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Return non-secret connection status across Firecrawl, Tavily, Spider, Hyperbrowser, and Google Sheets."""
    cfg_path = mcp_config_path or (Path.home() / ".gemini" / "config" / "mcp_config.json")
    servers = read_mcp_servers(cfg_path)
    creds = get_effective_credentials(workspace_root)
    server_keys_lower = {k.lower(): k for k in servers}

    statuses: dict[str, dict[str, Any]] = {}
    for pid, spec in PROVIDERS.items():
        env_val = creds.get(spec.env_var, "")
        mcp_match = next(
            (orig for low, orig in server_keys_lower.items() if spec.mcp_server_key in low),
            None,
        )
        statuses[pid] = {
            "provider_id": pid,
            "display_name": spec.display_name,
            "env_var": spec.env_var,
            "api_key_configured": bool(env_val),
            "masked_key": mask_secret(env_val) if pid != "google_sheets" else env_val,
            "mcp_configured": bool(mcp_match),
            "mcp_server_name": mcp_match,
            "default_monthly_credits": spec.default_monthly_credits,
            "notes": spec.notes,
        }
    return statuses
