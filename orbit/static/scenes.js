/**
 * Orbit Intelligence — Spatial Corridor Matrix, Telemetry Ticker & Floating Tooltip System
 * Modular, XSS-safe browser UI module exposing `window.OrbitScenes`.
 */
(function (global) {
  "use strict";

  const STYLE_ID = "orbit-scenes-styles";
  const TOOLTIP_ID = "orbit-floating-tooltip";

  /**
   * Escape HTML special characters so all dynamic strings are safe for HTML interpolation.
   * @param {unknown} value
   * @returns {string}
   */
  function esc(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  /**
   * Canonical India Capital Corridor data grouped by macro-region.
   */
  const CORRIDOR_GROUPS = Object.freeze([
    {
      region: "WEST",
      label: "West Corridor",
      hubs: [
        {
          id: "mumbai-pune-chakan",
          name: "Mumbai-Pune-Chakan",
          region: "West",
          state: "Maharashtra",
          clusters: ["Pune-Chakan", "Mumbai"],
          specialization: "Auto",
          tags: ["Auto", "Engineering"],
          summary: "OEM tier-1 suppliers, industrial machinery & multi-generational family promoters.",
        },
        {
          id: "vapi-ankleshwar-surat",
          name: "Vapi-Ankleshwar-Surat",
          region: "West",
          state: "Gujarat",
          clusters: ["Vapi-Ankleshwar", "Surat"],
          specialization: "Chemicals",
          tags: ["Chemicals", "Textiles"],
          summary: "Specialty chemicals, API intermediates & export-oriented textile family groups.",
        },
      ],
    },
    {
      region: "SOUTH",
      label: "South Corridor",
      hubs: [
        {
          id: "chennai-hosur-coimbatore",
          name: "Chennai-Hosur-Coimbatore",
          region: "South",
          state: "Tamil Nadu",
          clusters: ["Chennai-Hosur", "Coimbatore"],
          specialization: "Auto",
          tags: ["Auto", "Textiles", "Engineering"],
          summary: "Precision castings, EV/auto components & traditional textile industrialists.",
        },
        {
          id: "bengaluru-peenya",
          name: "Bengaluru-Peenya",
          region: "South",
          state: "Karnataka",
          clusters: ["Bengaluru-Peenya"],
          specialization: "Engineering",
          tags: ["Engineering", "Auto"],
          summary: "CNC precision tooling, aerospace sub-assemblies & founder liquidity pools.",
        },
        {
          id: "hyderabad-genome-valley",
          name: "Hyderabad-Genome Valley",
          region: "South",
          state: "Telangana",
          clusters: ["Hyderabad", "Genome Valley"],
          specialization: "Pharma",
          tags: ["Pharma", "Chemicals"],
          summary: "Bulk drugs, formulations, biologics promoters & dedicated family offices.",
        },
      ],
    },
    {
      region: "NORTH",
      label: "North Corridor",
      hubs: [
        {
          id: "ncr-manesar-faridabad",
          name: "NCR-Manesar-Faridabad",
          region: "North",
          state: "Haryana",
          clusters: ["Manesar-Faridabad", "NCR"],
          specialization: "Auto",
          tags: ["Auto", "Engineering"],
          summary: "Auto-ancillary clusters, industrial switchgear & NCR family investment vehicles.",
        },
      ],
    },
    {
      region: "EAST",
      label: "East Corridor",
      hubs: [
        {
          id: "kolkata-haldia",
          name: "Kolkata-Haldia",
          region: "East",
          state: "West Bengal",
          clusters: ["Kolkata-Haldia"],
          specialization: "Chemicals",
          tags: ["Chemicals", "Engineering"],
          summary: "Downstream petrochemicals, tea/logistics conglomerates & Marwari family wealth.",
        },
        {
          id: "odisha-rourkela",
          name: "Odisha-Rourkela",
          region: "East",
          state: "Odisha",
          clusters: ["Rourkela", "Jharsuguda"],
          specialization: "Engineering",
          tags: ["Engineering", "Chemicals"],
          summary: "Ferro-alloys, sponge iron, heavy engineering & regional mineral promoters.",
        },
      ],
    },
  ]);

  const DEFAULT_TICKER_ITEMS = Object.freeze([
    { label: "QUALIFICATION", value: ">₹150 Cr Net Worth / Controlled Net Assets" },
    { label: "PROVENANCE", value: "6-Level Contact Attribution" },
    { label: "PROVIDERS", value: "Firecrawl + Tavily + Spider + Hyperbrowser" },
    { label: "DELIVERY", value: "1 New 5-Tab Google Sheet Per Run" },
    { label: "GOVERNANCE", value: "Private Team Writer ACLs — Never Public" },
  ]);

  let tooltipBound = false;
  let activeTooltipTarget = null;
  let tooltipHideTimer = null;

  /**
   * Inject scoped component styles once for corridor matrix, ticker, and tooltips.
   */
  function mountStyles() {
    if (typeof document === "undefined") return;
    if (document.getElementById(STYLE_ID)) return;

    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
/* OrbitScenes Scoped Components */
.ticker-wrap {
  position: relative;
  display: flex;
  align-items: center;
  overflow: hidden;
  width: 100%;
  margin: 14px 0 18px;
  padding: 9px 0;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 12px;
  box-shadow: inset 0 1px 0 var(--specular, rgba(255, 255, 255, 0.04));
  -webkit-mask-image: linear-gradient(90deg, transparent 0%, #000 4%, #000 96%, transparent 100%);
  mask-image: linear-gradient(90deg, transparent 0%, #000 4%, #000 96%, transparent 100%);
}
.ticker-track {
  display: flex;
  align-items: center;
  width: max-content;
  will-change: transform;
  animation: tickerScroll 42s linear infinite;
}
.ticker-wrap:hover .ticker-track,
.ticker-wrap:focus-within .ticker-track {
  animation-play-state: paused;
}
.ticker-segment {
  display: flex;
  align-items: center;
  gap: 18px;
  padding-right: 18px;
  flex-shrink: 0;
}
.ticker-item {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
  font-size: 12px;
  color: var(--text);
}
.ticker-kicker {
  font-family: var(--mono);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--gold-dim);
  border: 1px solid var(--gold-border);
  color: var(--gold);
}
.ticker-value {
  color: var(--text);
  font-weight: 500;
}
.ticker-sep {
  color: var(--gold);
  opacity: 0.55;
  font-size: 10px;
  user-select: none;
}

@keyframes tickerScroll {
  0% { transform: translate3d(0, 0, 0); }
  100% { transform: translate3d(-50%, 0, 0); }
}

/* India Capital Corridor Matrix */
.corridor-matrix {
  display: flex;
  flex-direction: column;
  gap: 14px;
  width: 100%;
}
.corridor-matrix-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 14px;
  background: var(--panel-alt);
  border: 1px solid var(--border);
  border-radius: 10px;
}
.corridor-matrix-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text);
}
.corridor-matrix-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--gold);
  box-shadow: 0 0 10px var(--gold);
}
.corridor-matrix-meta {
  font-family: var(--mono);
  font-size: 11px;
  color: var(--muted);
}
.corridor-matrix-meta strong {
  color: var(--gold);
}
.corridor-groups {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
@media (max-width: 860px) {
  .corridor-groups {
    grid-template-columns: 1fr;
  }
}
.corridor-group {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 12px;
}
.corridor-group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--border);
}
.corridor-region-label {
  font-family: var(--mono);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--gold);
}
.corridor-region-count {
  font-family: var(--mono);
  font-size: 10px;
  color: var(--muted);
}
.corridor-hub-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 9px;
}
.corridor-hub {
  position: relative;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 13px;
  border-radius: 10px;
  background: var(--panel-alt);
  border: 1px solid var(--border);
  color: var(--text);
  cursor: pointer;
  user-select: none;
  text-align: left;
  transform-style: preserve-3d;
  transform: perspective(760px) rotateX(var(--tilt-x, 0deg)) rotateY(var(--tilt-y, 0deg)) translateY(0);
  transition:
    border-color 180ms ease,
    background-color 180ms ease,
    box-shadow 220ms ease,
    transform 200ms cubic-bezier(0.22, 1, 0.36, 1);
  outline: none;
}
.corridor-hub::before {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  opacity: 0;
  transition: opacity 220ms ease;
  background: radial-gradient(
    240px circle at var(--spot-x, 50%) var(--spot-y, 50%),
    var(--gold-dim),
    transparent 72%
  );
}
.corridor-hub:hover::before,
.corridor-hub:focus-visible::before,
.corridor-hub.is-selected::before {
  opacity: 1;
}
.corridor-hub:hover {
  border-color: var(--gold-border);
  box-shadow: 0 10px 26px rgba(0, 0, 0, 0.18);
}
.corridor-hub:focus-visible {
  border-color: var(--gold);
  box-shadow: 0 0 0 2px var(--gold-dim);
}
.corridor-hub.is-selected {
  background: linear-gradient(135deg, var(--gold-dim), var(--panel-alt) 78%);
  border-color: var(--gold-border);
  box-shadow: 0 8px 22px rgba(0, 0, 0, 0.16);
}
.corridor-hub-top {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}
.corridor-hub-name {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--text);
}
.corridor-hub-state {
  margin-top: 2px;
  font-family: var(--mono);
  font-size: 10.5px;
  color: var(--muted);
}
.corridor-state-badge {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 8px;
  border-radius: 999px;
  font-family: var(--mono);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  border: 1px solid var(--border);
  background: var(--panel);
  color: var(--muted);
  transition: color 180ms ease, border-color 180ms ease, background-color 180ms ease;
}
.corridor-hub.is-selected .corridor-state-badge {
  border-color: var(--gold-border);
  background: var(--gold-dim);
  color: var(--gold);
}
.corridor-badge-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
  opacity: 0.7;
}
.corridor-hub.is-selected .corridor-badge-dot {
  opacity: 1;
  box-shadow: 0 0 6px var(--gold);
}
.corridor-hub-tags {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.corridor-spec-tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 7px;
  border-radius: 6px;
  font-family: var(--mono);
  font-size: 10px;
  font-weight: 500;
  background: var(--panel);
  border: 1px solid var(--border);
  color: var(--muted);
}
.corridor-spec-tag.is-primary {
  color: var(--gold);
  border-color: var(--gold-border);
  background: var(--gold-dim);
}

/* Floating Animate-UI-style Tooltip */
.orbit-tooltip {
  position: fixed;
  top: 0;
  left: 0;
  z-index: 9999;
  max-width: min(300px, calc(100vw - 24px));
  padding: 7px 11px;
  border-radius: 8px;
  background: var(--panel-alt);
  border: 1px solid var(--gold-border);
  color: var(--text);
  font-size: 11.5px;
  line-height: 1.45;
  box-shadow: 0 12px 30px rgba(0, 0, 0, 0.28);
  backdrop-filter: blur(10px);
  pointer-events: none;
  opacity: 0;
  transform: translateY(4px) scale(0.97);
  transition:
    opacity 150ms cubic-bezier(0.22, 1, 0.36, 1),
    transform 160ms cubic-bezier(0.22, 1, 0.36, 1);
}
.orbit-tooltip.is-visible {
  opacity: 1;
  transform: translateY(0) scale(1);
}

@media (prefers-reduced-motion: reduce) {
  .ticker-track {
    animation: none;
  }
  .corridor-hub,
  .orbit-tooltip {
    transition: none;
  }
}
`;
    document.head.appendChild(style);
  }

  /**
   * Determine whether a corridor hub is represented inside `selectedRegions`.
   * Supports `Array<{ region, state, clusters }>`, `Array<string>`, or `Set<string>`.
   * @param {object} hub
   * @param {Array|Set|null|undefined} selectedRegions
   * @returns {boolean}
   */
  function isHubSelected(hub, selectedRegions) {
    if (!selectedRegions) return false;
    const list = selectedRegions instanceof Set ? Array.from(selectedRegions) : Array.isArray(selectedRegions) ? selectedRegions : [];
    const hubClusters = new Set((hub.clusters || []).map((c) => String(c).toLowerCase()));
    const hubState = String(hub.state || "").toLowerCase();
    const hubId = String(hub.id || "").toLowerCase();
    const hubName = String(hub.name || "").toLowerCase();

    return list.some((entry) => {
      if (typeof entry === "string") {
        const val = entry.toLowerCase();
        return val === hubId || val === hubName || val === hubState || hubClusters.has(val);
      }
      if (!entry || typeof entry !== "object") return false;
      const entryId = String(entry.id || "").toLowerCase();
      if (entryId && entryId === hubId) return true;

      const entryState = String(entry.state || "").toLowerCase();
      const entryRegion = String(entry.region || "").toLowerCase();
      const entryClusters = Array.isArray(entry.clusters)
        ? entry.clusters.map((c) => String(c).toLowerCase())
        : [];

      const clusterOverlap = entryClusters.some((c) => hubClusters.has(c));
      if (clusterOverlap) return true;

      if (entryState && entryState === hubState) {
        if (!entryRegion || entryRegion === String(hub.region || "").toLowerCase()) {
          return entryClusters.length === 0;
        }
      }
      return false;
    });
  }

  /**
   * Toggle a hub entry inside a standalone array/Set if no external handler owns mutation.
   * @param {object} hub
   * @param {Array|Set} selectedRegions
   */
  function toggleHubInCollection(hub, selectedRegions) {
    if (selectedRegions instanceof Set) {
      if (selectedRegions.has(hub.id)) selectedRegions.delete(hub.id);
      else selectedRegions.add(hub.id);
      return;
    }
    if (!Array.isArray(selectedRegions)) return;

    const hubClusters = new Set((hub.clusters || []).map((c) => String(c).toLowerCase()));
    const idx = selectedRegions.findIndex((entry) => {
      if (typeof entry === "string") {
        const val = entry.toLowerCase();
        return val === hub.id || val === hub.name.toLowerCase();
      }
      if (!entry || typeof entry !== "object") return false;
      if (entry.id && entry.id === hub.id) return true;
      const entryState = String(entry.state || "").toLowerCase();
      const entryClusters = Array.isArray(entry.clusters) ? entry.clusters : [];
      return entryState === hub.state.toLowerCase() && entryClusters.some((c) => hubClusters.has(String(c).toLowerCase()));
    });

    if (idx >= 0) {
      selectedRegions.splice(idx, 1);
    } else {
      selectedRegions.push({
        id: hub.id,
        region: hub.region,
        state: hub.state,
        clusters: hub.clusters.slice(),
      });
    }
  }

  /**
   * Attach pointer spotlight (`data-spotlight`) and subtle 3D tilt (`data-tilt`) handlers.
   * @param {HTMLElement} rootEl
   */
  function bindSpatialInteractions(rootEl) {
    if (!rootEl) return;
    const reduceMotion =
      typeof global.matchMedia === "function" &&
      global.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const tiles = rootEl.querySelectorAll("[data-spotlight], [data-tilt]");
    tiles.forEach((tile) => {
      tile.addEventListener("pointermove", (ev) => {
        const rect = tile.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const x = ev.clientX - rect.left;
        const y = ev.clientY - rect.top;

        if (tile.hasAttribute("data-spotlight")) {
          tile.style.setProperty("--spot-x", `${x.toFixed(1)}px`);
          tile.style.setProperty("--spot-y", `${y.toFixed(1)}px`);
        }
        if (tile.hasAttribute("data-tilt") && !reduceMotion) {
          const nx = (x / rect.width) - 0.5;
          const ny = (y / rect.height) - 0.5;
          const tiltY = (nx * 6).toFixed(2);
          const tiltX = (-ny * 6).toFixed(2);
          tile.style.setProperty("--tilt-x", `${tiltX}deg`);
          tile.style.setProperty("--tilt-y", `${tiltY}deg`);
        }
      });

      tile.addEventListener("pointerleave", () => {
        tile.style.setProperty("--tilt-x", "0deg");
        tile.style.setProperty("--tilt-y", "0deg");
      });
    });
  }

  /**
   * Update visual selection classes and counts inside a rendered matrix without destroying DOM.
   * @param {HTMLElement} containerEl
   * @param {Array|Set|null|undefined} selectedRegions
   */
  function syncMatrixSelectionUI(containerEl, selectedRegions) {
    if (!containerEl) return;
    const hubMap = new Map();
    CORRIDOR_GROUPS.forEach((group) => {
      group.hubs.forEach((hub) => hubMap.set(hub.id, hub));
    });

    let totalSelected = 0;
    containerEl.querySelectorAll(".corridor-hub[data-hub-id]").forEach((hubEl) => {
      const hub = hubMap.get(hubEl.getAttribute("data-hub-id"));
      if (!hub) return;
      const selected = isHubSelected(hub, selectedRegions);
      if (selected) totalSelected += 1;
      hubEl.classList.toggle("is-selected", selected);
      hubEl.setAttribute("aria-pressed", selected ? "true" : "false");
      const badgeText = hubEl.querySelector(".corridor-badge-text");
      if (badgeText) badgeText.textContent = selected ? "Active" : "Select";
    });

    const countEl = containerEl.querySelector("[data-corridor-selected-count]");
    if (countEl) countEl.textContent = String(totalSelected);
  }

  /**
   * 1. Render the interactive India Capital Corridor Matrix grouped across WEST, SOUTH, NORTH, EAST.
   * @param {HTMLElement} containerEl
   * @param {Array|Set} [selectedRegions]
   * @param {Function} [onToggleCorridor]
   */
  function renderCorridorMatrix(containerEl, selectedRegions, onToggleCorridor) {
    if (!containerEl) return;
    mountStyles();

    const hubIndex = new Map();
    let totalHubs = 0;
    let initialSelected = 0;

    const groupsHtml = CORRIDOR_GROUPS.map((group) => {
      const hubsHtml = group.hubs
        .map((hub) => {
          totalHubs += 1;
          hubIndex.set(hub.id, hub);
          const selected = isHubSelected(hub, selectedRegions);
          if (selected) initialSelected += 1;
          const tooltipText = `${hub.name} (${hub.state}) — ${hub.summary}`;
          const tagsHtml = hub.tags
            .map(
              (tag, idx) =>
                `<span class="corridor-spec-tag ${idx === 0 ? "is-primary" : ""}">${esc(tag)}</span>`
            )
            .join("");

          return `
            <div
              class="corridor-hub ${selected ? "is-selected" : ""}"
              role="button"
              tabindex="0"
              aria-pressed="${selected ? "true" : "false"}"
              data-spotlight="true"
              data-tilt="true"
              data-hub-id="${esc(hub.id)}"
              data-tooltip="${esc(tooltipText)}"
            >
              <div class="corridor-hub-top">
                <div>
                  <div class="corridor-hub-name">${esc(hub.name)}</div>
                  <div class="corridor-hub-state">${esc(hub.state)} · ${esc(hub.clusters.join(" / "))}</div>
                </div>
                <span class="corridor-state-badge">
                  <span class="corridor-badge-dot" aria-hidden="true"></span>
                  <span class="corridor-badge-text">${selected ? "Active" : "Select"}</span>
                </span>
              </div>
              <div class="corridor-hub-tags">${tagsHtml}</div>
            </div>
          `;
        })
        .join("");

      return `
        <section class="corridor-group" aria-label="${esc(group.label)}">
          <div class="corridor-group-head">
            <span class="corridor-region-label">${esc(group.region)}</span>
            <span class="corridor-region-count">${esc(group.hubs.length)} ${group.hubs.length === 1 ? "HUB" : "HUBS"}</span>
          </div>
          <div class="corridor-hub-grid">${hubsHtml}</div>
        </section>
      `;
    }).join("");

    containerEl.innerHTML = `
      <div class="corridor-matrix">
        <div class="corridor-matrix-head">
          <div class="corridor-matrix-title">
            <span class="corridor-matrix-dot" aria-hidden="true"></span>
            <span>India Capital Corridor Matrix</span>
          </div>
          <div class="corridor-matrix-meta">
            <strong data-corridor-selected-count>${esc(initialSelected)}</strong> / ${esc(totalHubs)} corridors armed
          </div>
        </div>
        <div class="corridor-groups">${groupsHtml}</div>
      </div>
    `;

    bindSpatialInteractions(containerEl);

    const handleActivate = (hubEl) => {
      const hub = hubIndex.get(hubEl.getAttribute("data-hub-id"));
      if (!hub) return;
      const wasSelected = isHubSelected(hub, selectedRegions);
      const nextSelected = !wasSelected;

      const payload = {
        id: hub.id,
        name: hub.name,
        region: hub.region,
        state: hub.state,
        clusters: hub.clusters.slice(),
        specialization: hub.specialization,
        tags: hub.tags.slice(),
      };

      if (typeof onToggleCorridor === "function") {
        const result = onToggleCorridor(payload, nextSelected, hubEl);
        if (result === false) return;
        // Re-sync in case callback mutated `selectedRegions` without re-rendering containerEl.
        if (containerEl.contains(hubEl)) {
          if (isHubSelected(hub, selectedRegions) !== wasSelected) {
            syncMatrixSelectionUI(containerEl, selectedRegions);
          } else {
            // Fallback visual toggle when callback tracks selection outside `selectedRegions` ref.
            hubEl.classList.toggle("is-selected", nextSelected);
            hubEl.setAttribute("aria-pressed", nextSelected ? "true" : "false");
            const badgeText = hubEl.querySelector(".corridor-badge-text");
            if (badgeText) badgeText.textContent = nextSelected ? "Active" : "Select";
            const activeCount = containerEl.querySelectorAll(".corridor-hub.is-selected").length;
            const countEl = containerEl.querySelector("[data-corridor-selected-count]");
            if (countEl) countEl.textContent = String(activeCount);
          }
        }
      } else {
        toggleHubInCollection(hub, selectedRegions);
        syncMatrixSelectionUI(containerEl, selectedRegions);
      }
    };

    containerEl.querySelectorAll(".corridor-hub[data-hub-id]").forEach((hubEl) => {
      hubEl.addEventListener("click", () => handleActivate(hubEl));
      hubEl.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          handleActivate(hubEl);
        }
      });
    });
  }

  /**
   * 2. Render an animated Policy v2.0.0 & live platform telemetry ticker marquee.
   * @param {HTMLElement} containerEl
   * @param {object} [stats]
   */
  function renderTelemetryTicker(containerEl, stats) {
    if (!containerEl) return;
    mountStyles();

    const items = DEFAULT_TICKER_ITEMS.map((item) => ({
      label: item.label,
      value: item.value,
    }));

    if (stats && typeof stats === "object") {
      if (stats.activeRuns !== undefined && stats.activeRuns !== null) {
        items.push({ label: "ACTIVE RUNS", value: `${stats.activeRuns} live scouting job(s)` });
      }
      if (stats.verifiedProspects !== undefined && stats.verifiedProspects !== null) {
        items.push({ label: "VERIFIED LPs", value: `${stats.verifiedProspects} qualified prospects` });
      }
      if (stats.creditsRemaining !== undefined && stats.creditsRemaining !== null) {
        items.push({ label: "FIRECRAWL POOL", value: `${stats.creditsRemaining} credits remaining` });
      }
      if (Array.isArray(stats.items)) {
        stats.items.forEach((extra) => {
          if (typeof extra === "string" && extra.trim()) {
            items.push({ label: "TELEMETRY", value: extra.trim() });
          } else if (extra && typeof extra === "object" && extra.value) {
            items.push({ label: extra.label || "TELEMETRY", value: extra.value });
          }
        });
      }
    }

    const segmentHtml = items
      .map(
        (item) => `
          <span class="ticker-item">
            <span class="ticker-kicker">${esc(item.label)}</span>
            <span class="ticker-value">${esc(item.value)}</span>
          </span>
          <span class="ticker-sep" aria-hidden="true">◆</span>
        `
      )
      .join("");

    containerEl.innerHTML = `
      <div class="ticker-wrap" role="region" aria-label="Platform telemetry ticker">
        <div class="ticker-track">
          <div class="ticker-segment">${segmentHtml}</div>
          <div class="ticker-segment" aria-hidden="true">${segmentHtml}</div>
        </div>
      </div>
    `;
  }

  /**
   * Ensure the shared floating tooltip element exists in document.body.
   * @returns {HTMLElement|null}
   */
  function ensureTooltipEl() {
    if (typeof document === "undefined") return null;
    let tip = document.getElementById(TOOLTIP_ID);
    if (!tip) {
      tip = document.createElement("div");
      tip.id = TOOLTIP_ID;
      tip.className = "orbit-tooltip";
      tip.setAttribute("role", "tooltip");
      tip.setAttribute("aria-hidden", "true");
      document.body.appendChild(tip);
    }
    return tip;
  }

  /**
   * Position and display the floating tooltip near a target element without overflowing viewport edges.
   * @param {HTMLElement} target
   */
  function showTooltipFor(target) {
    const text = target ? target.getAttribute("data-tooltip") : "";
    if (!text) return;

    const tip = ensureTooltipEl();
    if (!tip) return;

    if (tooltipHideTimer) {
      global.clearTimeout(tooltipHideTimer);
      tooltipHideTimer = null;
    }

    if (activeTooltipTarget && activeTooltipTarget !== target) {
      activeTooltipTarget.removeAttribute("aria-describedby");
    }

    activeTooltipTarget = target;
    target.setAttribute("aria-describedby", TOOLTIP_ID);

    tip.textContent = text;
    tip.setAttribute("aria-hidden", "false");
    tip.classList.remove("is-visible");

    // Measure off-frame before revealing so placement clamps accurately.
    tip.style.left = "0px";
    tip.style.top = "0px";

    const targetRect = target.getBoundingClientRect();
    const tipRect = tip.getBoundingClientRect();
    const pad = 12;
    const gap = 8;

    let left = targetRect.left + targetRect.width / 2 - tipRect.width / 2;
    const maxLeft = Math.max(pad, global.innerWidth - tipRect.width - pad);
    left = Math.min(Math.max(pad, left), maxLeft);

    let top = targetRect.top - tipRect.height - gap;
    if (top < pad) {
      top = Math.min(
        targetRect.bottom + gap,
        Math.max(pad, global.innerHeight - tipRect.height - pad)
      );
    }

    tip.style.left = `${Math.round(left)}px`;
    tip.style.top = `${Math.round(top)}px`;

    global.requestAnimationFrame(() => {
      if (activeTooltipTarget === target) {
        tip.classList.add("is-visible");
      }
    });
  }

  /**
   * Hide the active floating tooltip.
   */
  function hideTooltip() {
    const tip = typeof document !== "undefined" ? document.getElementById(TOOLTIP_ID) : null;
    if (activeTooltipTarget) {
      activeTooltipTarget.removeAttribute("aria-describedby");
      activeTooltipTarget = null;
    }
    if (!tip) return;
    tip.classList.remove("is-visible");
    tip.setAttribute("aria-hidden", "true");
  }

  /**
   * 3. Mount lightweight accessible Animate-UI-style floating tooltip controller driven by [data-tooltip].
   */
  function mountTooltipSystem() {
    if (typeof document === "undefined") return;
    mountStyles();
    ensureTooltipEl();

    if (tooltipBound) return;
    tooltipBound = true;

    document.addEventListener("mouseover", (ev) => {
      const el = ev.target && typeof ev.target.closest === "function" ? ev.target.closest("[data-tooltip]") : null;
      if (el) {
        showTooltipFor(el);
      }
    });

    document.addEventListener("mouseout", (ev) => {
      if (!activeTooltipTarget) return;
      const related = ev.relatedTarget;
      if (related && activeTooltipTarget.contains(related)) return;
      const fromTooltipEl = ev.target && typeof ev.target.closest === "function" ? ev.target.closest("[data-tooltip]") : null;
      if (fromTooltipEl === activeTooltipTarget) {
        tooltipHideTimer = global.setTimeout(hideTooltip, 40);
      }
    });

    document.addEventListener("focusin", (ev) => {
      const el = ev.target && typeof ev.target.closest === "function" ? ev.target.closest("[data-tooltip]") : null;
      if (el) showTooltipFor(el);
    });

    document.addEventListener("focusout", (ev) => {
      if (!activeTooltipTarget) return;
      const el = ev.target && typeof ev.target.closest === "function" ? ev.target.closest("[data-tooltip]") : null;
      if (el === activeTooltipTarget) hideTooltip();
    });

    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") hideTooltip();
    });

    global.addEventListener("scroll", hideTooltip, { passive: true, capture: true });
    global.addEventListener("resize", hideTooltip, { passive: true });
  }

  global.OrbitScenes = Object.freeze({
    mountStyles,
    renderCorridorMatrix,
    renderTelemetryTicker,
    mountTooltipSystem,
  });
})(window);
