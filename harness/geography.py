"""Canonical India geography taxonomy and region/state expansion utilities (Policy v2.0.0)."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any


CANONICAL_REGIONS: tuple[str, ...] = (
    "North India",
    "South India",
    "West India",
    "East India",
)

EXPECTED_STATE_COUNT = 28
EXPECTED_UT_COUNT = 8
EXPECTED_JURISDICTION_COUNT = 36

_DEFAULT_WORKSPACE_ROOT = Path(__file__).resolve().parent.parent

_REGION_ALIASES: dict[str, str] = {
    "north": "North India",
    "north india": "North India",
    "north_india": "North India",
    "south": "South India",
    "south india": "South India",
    "south_india": "South India",
    "west": "West India",
    "west india": "West India",
    "west_india": "West India",
    "east": "East India",
    "east india": "East India",
    "east_india": "East India",
}


def _normalize_key(value: str) -> str:
    cleaned = value.strip().lower().replace("&", " and ")
    return re.sub(r"\s+", " ", cleaned)


def _resolve_workspace_root(workspace_root: Path | None) -> Path:
    return Path(workspace_root) if workspace_root is not None else _DEFAULT_WORKSPACE_ROOT


def normalize_region_name(region_name: str) -> str:
    """Normalize short or variant region names to one of the 4 canonical India regions."""
    key = _normalize_key(region_name).replace("_", " ")
    # Collapse spaces again in case underscores became spaces
    key = re.sub(r"\s+", " ", key)
    canonical = _REGION_ALIASES.get(key)
    if canonical is None:
        raise ValueError(
            f"Unknown India region {region_name!r}. Expected one of: {', '.join(CANONICAL_REGIONS)}."
        )
    return canonical


def load_india_geography(workspace_root: Path | None = None) -> dict[str, Any]:
    """Load the India geography taxonomy from registry/india_geography.json."""
    root = _resolve_workspace_root(workspace_root)
    geo_path = root / "registry" / "india_geography.json"
    if not geo_path.exists() and workspace_root is not None:
        fallback_path = _DEFAULT_WORKSPACE_ROOT / "registry" / "india_geography.json"
        if fallback_path.exists():
            geo_path = fallback_path
    if not geo_path.exists():
        raise FileNotFoundError(f"India geography registry not found at '{geo_path}'.")
    return json.loads(geo_path.read_text(encoding="utf-8"))


def validate_india_geography(tree: dict[str, Any]) -> dict[str, int]:
    """Validate strict completeness and uniqueness of the 28 States + 8 UTs across 4 regions."""
    if not isinstance(tree, dict):
        raise ValueError("Geography tree must be a JSON object.")

    regions = tree.get("regions")
    if not isinstance(regions, dict):
        raise ValueError("Geography tree must contain a 'regions' mapping.")

    region_keys = set(regions.keys())
    expected_region_keys = set(CANONICAL_REGIONS)
    if region_keys != expected_region_keys:
        raise ValueError(
            f"Regions mismatch: expected {sorted(expected_region_keys)}, got {sorted(region_keys)}."
        )

    seen_jurisdictions: set[str] = set()
    state_count = 0
    ut_count = 0
    total_cities = 0

    for region_name in CANONICAL_REGIONS:
        region_block = regions[region_name]
        if not isinstance(region_block, dict):
            raise ValueError(f"Region '{region_name}' must be an object.")
        jurisdictions = region_block.get("jurisdictions")
        if not isinstance(jurisdictions, dict) or not jurisdictions:
            raise ValueError(f"Region '{region_name}' must define a non-empty 'jurisdictions' mapping.")

        for j_name, j_data in jurisdictions.items():
            if not isinstance(j_data, dict):
                raise ValueError(f"Jurisdiction '{j_name}' in '{region_name}' must be an object.")
            if j_data.get("name") != j_name:
                raise ValueError(
                    f"Jurisdiction key '{j_name}' does not match name '{j_data.get('name')}'."
                )

            norm_j = _normalize_key(j_name)
            if norm_j in seen_jurisdictions:
                raise ValueError(f"Duplicate jurisdiction detected: '{j_name}'.")
            seen_jurisdictions.add(norm_j)

            j_type = j_data.get("type")
            if j_type == "state":
                state_count += 1
            elif j_type == "ut":
                ut_count += 1
            else:
                raise ValueError(
                    f"Jurisdiction '{j_name}' has invalid type {j_type!r}; expected 'state' or 'ut'."
                )

            cities = j_data.get("cities")
            if not isinstance(cities, list) or not cities:
                raise ValueError(f"Jurisdiction '{j_name}' must have a non-empty 'cities' list.")

            seen_cities: set[str] = set()
            for city in cities:
                if not isinstance(city, str) or not city.strip():
                    raise ValueError(f"Jurisdiction '{j_name}' contains invalid city entry {city!r}.")
                norm_city = _normalize_key(city)
                if norm_city in seen_cities:
                    raise ValueError(f"Duplicate city '{city}' in jurisdiction '{j_name}'.")
                seen_cities.add(norm_city)
            total_cities += len(cities)

    total_jurisdictions = state_count + ut_count
    if state_count != EXPECTED_STATE_COUNT:
        raise ValueError(f"Expected {EXPECTED_STATE_COUNT} states, found {state_count}.")
    if ut_count != EXPECTED_UT_COUNT:
        raise ValueError(f"Expected {EXPECTED_UT_COUNT} union territories, found {ut_count}.")
    if total_jurisdictions != EXPECTED_JURISDICTION_COUNT:
        raise ValueError(
            f"Expected {EXPECTED_JURISDICTION_COUNT} unique jurisdictions, found {total_jurisdictions}."
        )

    return {
        "regions": len(regions),
        "states": state_count,
        "union_territories": ut_count,
        "total_jurisdictions": total_jurisdictions,
        "total_cities": total_cities,
    }


def _build_state_index(
    tree: dict[str, Any],
) -> dict[str, tuple[str, str, list[str]]]:
    """Return normalized_state_key -> (canonical_region, canonical_state, cities)."""
    index: dict[str, tuple[str, str, list[str]]] = {}
    regions = tree.get("regions") or {}
    for region_name, region_block in regions.items():
        jurisdictions = (region_block or {}).get("jurisdictions") or {}
        for state_name, j_data in jurisdictions.items():
            cities = list((j_data or {}).get("cities") or [])
            index[_normalize_key(state_name)] = (region_name, state_name, cities)
    return index


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        cleaned = str(item).strip()
        if not cleaned:
            continue
        key = _normalize_key(cleaned)
        if key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def get_cities_for_state(state_name: str, workspace_root: Path | None = None) -> list[str]:
    """Return the canonical industrial clusters and business cities for an Indian State or UT."""
    tree = load_india_geography(workspace_root)
    index = _build_state_index(tree)
    entry = index.get(_normalize_key(state_name))
    if entry is None:
        raise ValueError(f"Unknown Indian state or union territory: {state_name!r}.")
    return list(entry[2])


def get_region_for_state(state_name: str, workspace_root: Path | None = None) -> str:
    """Return the canonical region ('North India', 'South India', 'West India', or 'East India') for a State/UT."""
    tree = load_india_geography(workspace_root)
    index = _build_state_index(tree)
    entry = index.get(_normalize_key(state_name))
    if entry is None:
        raise ValueError(f"Unknown Indian state or union territory: {state_name!r}.")
    return entry[0]


def resolve_all_cities_for_state(
    state_name: str,
    *,
    existing_clusters: list[str] | None = None,
    workspace_root: Path | None = None,
) -> list[str]:
    """Return ALL canonical cities for a State/UT merged with any custom clusters (deduplicated)."""
    canonical: list[str] = []
    try:
        canonical = get_cities_for_state(state_name, workspace_root)
    except Exception:
        canonical = []
    merged = _dedupe_preserve_order(list(canonical) + list(existing_clusters or []))
    return merged or ([state_name.strip()] if state_name.strip() else [])


def resolve_region_short_name(
    prospect: dict[str, Any],
    *,
    coverage_regions: list[dict[str, Any]] | None = None,
    workspace_root: Path | None = None,
) -> str:
    """Resolve a prospect to 'North', 'East', 'South', or 'West' using State/UT/City geography."""
    try:
        tree = load_india_geography(workspace_root)
        regions_map = tree.get("regions") or {}
    except Exception:
        regions_map = {}

    haystack = " ".join(
        str(prospect.get(k) or "")
        for k in ("regional_connection", "business_geography", "residence_base")
    ).lower()

    # 1. Exact/word-boundary State or UT match first
    for region_name, region_data in regions_map.items():
        short = region_name.replace(" India", "").strip()
        for state_name in (region_data.get("jurisdictions") or {}):
            if re.search(rf"\b{re.escape(state_name.lower())}\b", haystack):
                return short

    # 2. Match any city/cluster in the prospect geography text
    for region_name, region_data in regions_map.items():
        short = region_name.replace(" India", "").strip()
        for j_data in (region_data.get("jurisdictions") or {}).values():
            for city in j_data.get("cities") or []:
                token = str(city).split("-")[0].strip().lower()
                if len(token) >= 4 and re.search(rf"\b{re.escape(token)}\b", haystack):
                    return short

    # 3. Match run coverage entries
    for cov in coverage_regions or []:
        st = str(cov.get("state") or "").lower()
        clusters = [str(c).lower() for c in (cov.get("clusters") or [])]
        if (st and re.search(rf"\b{re.escape(st)}\b", haystack)) or any(
            c and len(c.split("-")[0].strip()) >= 3 and re.search(rf"\b{re.escape(c.split('-')[0].strip())}\b", haystack)
            for c in clusters
        ):
            try:
                return normalize_region_name(str(cov.get("region") or "")).replace(" India", "").strip()
            except Exception:
                pass

    for token, short in (("north", "North"), ("east", "East"), ("south", "South"), ("west", "West")):
        if re.search(rf"\b{token}\b", haystack):
            return short
    return "West"


def expand_selected_regions(
    selections: list[dict[str, Any]],
    workspace_root: Path | None = None,
    *,
    include_all_state_cities: bool = False,
) -> list[dict[str, Any]]:
    """Normalize region names and expand cluster lists (all state cities when empty or `include_all_state_cities=True`)."""
    if not selections:
        return []

    tree = load_india_geography(workspace_root)
    validate_india_geography(tree)
    state_index = _build_state_index(tree)
    regions_map = tree["regions"]

    ordered_states: list[str] = []
    merged_by_state: dict[str, dict[str, Any]] = {}

    def _upsert(region_name: str, state_name: str, clusters: list[str], extra: dict[str, Any]) -> None:
        if state_name not in merged_by_state:
            entry = dict(extra)
            entry["region"] = region_name
            entry["state"] = state_name
            entry["clusters"] = _dedupe_preserve_order(clusters)
            merged_by_state[state_name] = entry
            ordered_states.append(state_name)
        else:
            existing = merged_by_state[state_name]
            existing["clusters"] = _dedupe_preserve_order(
                list(existing.get("clusters") or []) + list(clusters)
            )
            for key, val in extra.items():
                if key not in ("region", "state", "clusters") and key not in existing:
                    existing[key] = val

    for raw in selections:
        if not isinstance(raw, dict):
            raise ValueError(f"Selection entry must be a dict, got {type(raw).__name__}.")

        raw_region = str(raw.get("region") or "").strip()
        raw_state = str(raw.get("state") or "").strip()
        raw_clusters = _dedupe_preserve_order(list(raw.get("clusters") or []))

        if raw_state:
            entry = state_index.get(_normalize_key(raw_state))
            if entry is None:
                raise ValueError(f"Unknown Indian state or union territory: {raw_state!r}.")
            canonical_region, canonical_state, default_cities = entry
            if raw_region:
                normalized_region = normalize_region_name(raw_region)
                if normalized_region != canonical_region:
                    raise ValueError(
                        f"State '{canonical_state}' belongs to '{canonical_region}', not '{normalized_region}'."
                    )
            if include_all_state_cities:
                clusters = _dedupe_preserve_order(list(default_cities) + raw_clusters)
            else:
                clusters = raw_clusters if raw_clusters else list(default_cities)
            _upsert(canonical_region, canonical_state, clusters, raw)
        elif raw_region:
            canonical_region = normalize_region_name(raw_region)
            jurisdictions = regions_map[canonical_region]["jurisdictions"]
            for state_name, j_data in jurisdictions.items():
                _upsert(canonical_region, state_name, list(j_data["cities"]), raw)
        else:
            raise ValueError("Selection entry must specify at least 'state' or 'region'.")

    return [merged_by_state[state_name] for state_name in ordered_states]
