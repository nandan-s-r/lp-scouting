/* Interactive Dark India Capital Map with Region-Coded Glowing Capsule Beacons */
(function (global) {
  "use strict";

  const REGION_META = {
    west: { label: "West Belt", color: "#fb7a43", glow: "rgba(249, 115, 22, 0.58)", hi: "#fed7aa" },
    south: { label: "South Belt", color: "#34d399", glow: "rgba(52, 211, 153, 0.58)", hi: "#a7f3d0" },
    north: { label: "North Belt", color: "#4f8ff7", glow: "rgba(59, 130, 246, 0.58)", hi: "#bfdbfe" },
    east: { label: "East Belt", color: "#a855f7", glow: "rgba(168, 85, 247, 0.58)", hi: "#e9d5ff" },
  };

  function esc(v) {
    return String(v ?? "").replace(/[&<>"']/g, (c) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[c]));
  }

  const LABEL_POS = {
    "Jaipur-Bhiwadi": "left",
    "Rajkot": "left",
    "Ahmedabad-Sanand": "top",
    "Mumbai": "left",
    "Pune-Chakan": "right",
    "Jamshedpur": "top",
    "Kolkata-Haldia": "right",
    "Bengaluru-Peenya": "left",
    "Chennai-Hosur": "right",
    "Coimbatore": "right",
    "Kochi": "left",
  };

  function mountMapStyles() {
    if (document.getElementById("orbit-india-map-styles")) return;
    const style = document.createElement("style");
    style.id = "orbit-india-map-styles";
    style.textContent = `
      .india-map-shell { display: grid; grid-template-columns: minmax(320px, 1.18fr) minmax(260px, 0.82fr); gap: 18px; align-items: stretch; }
      @media (max-width: 980px) { .india-map-shell { grid-template-columns: 1fr; } }
      .india-map-stage {
        position: relative; border-radius: 14px; border: 1px solid var(--border); overflow: hidden;
        background: radial-gradient(circle at 52% 48%, #141519 0%, #0b0b0e 76%, #070709 100%);
        box-shadow: inset 0 1px 0 rgba(255,255,255,0.04), 0 14px 36px rgba(0,0,0,0.42);
      }
      .india-map-toolbar {
        position: relative; z-index: 4; display: flex; justify-content: space-between;
        align-items: center; gap: 8px; padding: 12px 14px 4px; flex-wrap: wrap;
      }
      .map-filter-pills { display: flex; gap: 6px; flex-wrap: wrap; }
      .map-pill {
        display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px;
        border-radius: 999px; font-size: 0.72rem; font-family: var(--mono);
        background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.1);
        color: #a1a1aa; cursor: pointer; transition: all 0.16s ease;
      }
      .map-pill:hover { border-color: rgba(255,255,255,0.28); color: #fff; }
      .map-pill.active { background: rgba(255,255,255,0.12); border-color: rgba(255,255,255,0.34); color: #fafafa; }
      .map-pill-dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; flex-shrink: 0; }
      .india-canvas-wrap { position: relative; width: 100%; max-width: 560px; margin: 6px auto 10px; aspect-ratio: 708 / 770; user-select: none; }
      .india-svg-geo { width: 100%; height: 100%; display: block; }
      .india-states-group { filter: drop-shadow(0 12px 26px rgba(0,0,0,0.68)); }
      .india-state {
        fill: url(#indiaLandGrad); stroke: rgba(255, 255, 255, 0.16); stroke-width: 0.72;
        cursor: pointer; transition: fill 0.18s ease, stroke 0.18s ease, opacity 0.18s ease;
      }
      .india-state:hover { fill: #2c2e35; stroke: rgba(255, 255, 255, 0.45); stroke-width: 1.05; }
      .india-state.dimmed { opacity: 0.35; }
      .india-state.armed[data-region="north"] { fill: rgba(59, 130, 246, 0.18); stroke: rgba(96, 165, 250, 0.50); }
      .india-state.armed[data-region="west"] { fill: rgba(249, 115, 22, 0.17); stroke: rgba(251, 146, 60, 0.50); }
      .india-state.armed[data-region="south"] { fill: rgba(16, 185, 129, 0.17); stroke: rgba(52, 211, 153, 0.50); }
      .india-state.armed[data-region="east"] { fill: rgba(168, 85, 247, 0.17); stroke: rgba(192, 132, 252, 0.50); }
      .india-neighbor { fill: #111216; stroke: rgba(255, 255, 255, 0.08); stroke-width: 0.75; pointer-events: none; }
      .india-sea-label {
        font-family: var(--serif), Georgia, serif; font-style: italic; font-size: 15px;
        fill: rgba(161, 161, 170, 0.28); letter-spacing: 0.06em; pointer-events: none;
      }
      .india-geo-label { font-family: var(--mono); font-size: 10.5px; fill: rgba(161, 161, 170, 0.28); letter-spacing: 0.1em; pointer-events: none; }
      .india-arc {
        fill: none; stroke: rgba(255, 255, 255, 0.24); stroke-width: 1.1;
        stroke-dasharray: 4 5; animation: orbitArcFlow 14s linear infinite;
      }
      @keyframes orbitArcFlow { to { stroke-dashoffset: -120; } }
      .india-pin-layer { position: absolute; inset: 0; z-index: 3; pointer-events: none; }
      .india-pin {
        position: absolute; transform: translate(-50%, -50%); pointer-events: auto;
        background: none; border: none; padding: 0; cursor: pointer;
        z-index: 2;
        transition: transform 0.2s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.2s ease;
      }
      .india-pin:hover, .india-pin:focus-visible { transform: translate(-50%, -50%) scale(1.16); z-index: 9; outline: none; }
      .india-pin.dimmed { opacity: 0.22; }
      .pin-capsule {
        width: 26px; height: 17px; border-radius: 999px; display: grid; place-items: center;
        background: rgba(23, 26, 33, 0.92); border: 1px solid rgba(255, 255, 255, 0.16);
        box-shadow: 0 5px 14px rgba(0, 0, 0, 0.65); transition: all 0.2s ease;
      }
      .india-pin.armed .pin-capsule {
        border-color: rgba(255, 255, 255, 0.82);
        box-shadow: 0 0 0 2px rgba(255, 255, 255, 0.16), 0 6px 18px rgba(0, 0, 0, 0.78);
      }
      .pin-orb { width: 9.5px; height: 9.5px; border-radius: 50%; position: relative; }
      .pin-orb::after {
        content: ""; position: absolute; inset: -4px; border-radius: 50%;
        border: 1px solid currentColor; opacity: 0.48;
        animation: orbitPinHalo 2.6s ease-in-out infinite;
        animation-delay: inherit;
      }
      @keyframes orbitPinHalo {
        0%, 100% { transform: scale(0.92); opacity: 0.48; }
        50% { transform: scale(1.42); opacity: 0.08; }
      }
      .pin-name {
        position: absolute;
        font-size: 0.62rem; font-weight: 600; color: #f1f5f9;
        text-shadow: 0 1px 4px rgba(0,0,0,0.98), 0 0 8px rgba(0,0,0,0.95);
        white-space: nowrap; letter-spacing: 0.01em; pointer-events: none;
      }
      .pin-pos-bottom .pin-name { top: calc(100% + 2px); left: 50%; transform: translateX(-50%); }
      .pin-pos-top .pin-name { bottom: calc(100% + 2px); left: 50%; transform: translateX(-50%); }
      .pin-pos-left .pin-name { right: calc(100% + 5px); top: 50%; transform: translateY(-50%); }
      .pin-pos-right .pin-name { left: calc(100% + 5px); top: 50%; transform: translateY(-50%); }
      .india-pin.armed .pin-name { color: #ffffff; }
      .arc-tracer { fill: #fafafa; opacity: 0.85; filter: drop-shadow(0 0 4px rgba(255,255,255,0.65)); pointer-events: none; }
      .india-side-card {
        display: flex; flex-direction: column; gap: 12px;
        background: var(--panel-alt); border: 1px solid var(--border); border-radius: 16px; padding: 16px;
      }
      .india-region-actions { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; }
      .region-quick-btn {
        display: flex; align-items: center; justify-content: space-between; gap: 8px;
        padding: 8px 10px; border-radius: 10px; border: 1px solid var(--border);
        background: var(--panel); color: var(--text); font-size: 0.77rem; font-weight: 600;
        cursor: pointer; font-family: inherit; transition: all 0.16s ease;
      }
      .region-quick-btn:hover { border-color: var(--gold-border); background: var(--gold-dim); }
      .india-armed-list { display: flex; flex-direction: column; gap: 7px; max-height: 290px; overflow-y: auto; padding-right: 2px; }
      .armed-hub-row {
        display: flex; justify-content: space-between; align-items: center; gap: 8px;
        padding: 8px 10px; border-radius: 10px; border: 1px solid var(--border);
        background: var(--panel); font-size: 0.77rem;
      }
      .armed-hub-sub { font-size: 0.7rem; color: var(--muted); font-family: var(--mono); margin-top: 2px; }
    `;
    document.head.appendChild(style);
  }

  function isCitySelected(city, selectedRegions) {
    const list = Array.isArray(selectedRegions) ? selectedRegions : [];
    const cityFirst = city.label.split("-")[0].toLowerCase();
    const stateFirst = city.state.toLowerCase().split("/")[0].trim();
    return list.some((sel) => {
      const st = String(sel.state || "").toLowerCase();
      const clusters = (sel.clusters || []).join(" ").toLowerCase();
      return (
        (st && (city.state.toLowerCase().includes(st) || st.includes(stateFirst))) ||
        clusters.includes(cityFirst)
      );
    });
  }

  function renderIndiaMap(containerEl, selectedRegions, opts = {}) {
    const geo = global.ORBIT_INDIA_GEO;
    if (!containerEl || !geo) return;
    mountMapStyles();

    const states = geo.states || [];
    const cities = geo.cities || [];
    const w = geo.width || 680;
    const h = geo.height || 734.2;
    const activeFilter = containerEl.dataset.mapFilter || "all";
    const armedCities = cities.filter((c) => isCitySelected(c, selectedRegions));
    const selectedStateSet = new Set((selectedRegions || []).map((s) => String(s.state || "").toLowerCase()));
    const armedStatesCount = states.filter((st) => selectedStateSet.has(st.name.toLowerCase())).length;

    const arcSource = armedCities.length >= 2
      ? armedCities
      : cities.filter((c) => ["Mumbai", "Delhi NCR-Manesar", "Hyderabad", "Bengaluru-Peenya", "Chennai-Hosur"].includes(c.label));
    const arcsHtml = arcSource
      .slice(0, -1)
      .map((a, i) => {
        const b = arcSource[i + 1];
        const mx = ((a.x + b.x) / 2).toFixed(1);
        const my = (Math.min(a.y, b.y) - 34).toFixed(1);
        const pathD = `M${a.x},${a.y} Q${mx},${my} ${b.x},${b.y}`;
        const dur = (3.4 + (i % 3) * 0.7).toFixed(1);
        return `
          <g>
            <path class="india-arc" d="${pathD}" />
            <circle class="arc-tracer" r="2.3">
              <animateMotion dur="${dur}s" repeatCount="indefinite" path="${pathD}" />
            </circle>
          </g>`;
      })
      .join("");

    const neighborSvg = (geo.neighbor_paths || [])
      .map((n) => `<path class="india-neighbor" d="${esc(n.d)}" />`)
      .join("");

    const statesSvg = states
      .map((st, sIdx) => {
        const armed = selectedStateSet.has(st.name.toLowerCase());
        const dimmed = activeFilter !== "all" && st.region !== activeFilter;
        const regLabel = `${st.region.charAt(0).toUpperCase() + st.region.slice(1)} India`;
        return `<path class="india-state${armed ? " armed" : ""}${dimmed ? " dimmed" : ""}" role="button" tabindex="0" aria-label="${esc(st.name)} (${esc(regLabel)})" aria-pressed="${armed ? "true" : "false"}" data-state-idx="${sIdx}" data-region="${esc(st.region)}" data-tooltip="${esc(st.name)} (${esc(regLabel)}) — Click to arm/disarm state" d="${esc(st.d)}" />`;
      })
      .join("");

    const pinsHtml = cities
      .map((city, idx) => {
        const meta = REGION_META[city.region] || REGION_META.west;
        const armed = isCitySelected(city, selectedRegions);
        const dimmed = activeFilter !== "all" && city.region !== activeFilter;
        const leftPct = (((city.x + 14) / 708) * 100).toFixed(2);
        const topPct = (((city.y + 16) / 770) * 100).toFixed(2);
        const pos = LABEL_POS[city.label] || "bottom";
        const tip = `${city.label} (${city.state}) — ${city.spec}`;
        const shortName = city.label.split("-")[0];
        const delay = ((idx * 0.27) % 2.4).toFixed(2);
        return `
          <button type="button" class="india-pin pin-pos-${pos}${armed ? " armed" : ""}${dimmed ? " dimmed" : ""}"
            data-city-idx="${idx}" data-tooltip="${esc(tip)}" aria-pressed="${armed ? "true" : "false"}"
            style="left:${leftPct}%;top:${topPct}%;">
            <span class="pin-capsule">
              <span class="pin-orb" style="color:${meta.color};animation-delay:${delay}s;background:radial-gradient(circle at 35% 30%, ${meta.hi}, ${meta.color});box-shadow:0 0 12px ${meta.glow};"></span>
            </span>
            <span class="pin-name">${esc(shortName)}</span>
          </button>`;
      })
      .join("");

    const armedRows = armedCities
      .map((c) => {
        const meta = REGION_META[c.region] || REGION_META.west;
        return `
          <div class="armed-hub-row">
            <div>
              <strong>${esc(c.label)}</strong>
              <div class="armed-hub-sub">${esc(c.state)} · ${esc(c.spec)}</div>
            </div>
            <span class="map-pill-dot" style="background:${meta.color};box-shadow:0 0 8px ${meta.glow};"></span>
          </div>`;
      })
      .join("") || `<p class="muted">Click any glowing city beacon on the map to stage it for scouting.</p>`;

    containerEl.innerHTML = `
      <div class="india-map-shell">
        <div class="india-map-stage">
          <div class="india-map-toolbar">
            <div class="map-filter-pills">
              <button type="button" class="map-pill ${activeFilter === "all" ? "active" : ""}" data-map-filter="all">All India (${cities.length})</button>
              <button type="button" class="map-pill ${activeFilter === "west" ? "active" : ""}" data-map-filter="west"><span class="map-pill-dot" style="background:#fb7a43"></span>West</button>
              <button type="button" class="map-pill ${activeFilter === "south" ? "active" : ""}" data-map-filter="south"><span class="map-pill-dot" style="background:#34d399"></span>South</button>
              <button type="button" class="map-pill ${activeFilter === "north" ? "active" : ""}" data-map-filter="north"><span class="map-pill-dot" style="background:#4f8ff7"></span>North</button>
              <button type="button" class="map-pill ${activeFilter === "east" ? "active" : ""}" data-map-filter="east"><span class="map-pill-dot" style="background:#a855f7"></span>East</button>
            </div>
            <span class="badge gold">${armedStatesCount} / ${states.length} states · ${armedCities.length} hubs armed</span>
          </div>
          <div class="india-canvas-wrap">
            <svg class="india-svg-geo" viewBox="-14 -16 708 770" preserveAspectRatio="xMidYMid meet">
              <defs>
                <linearGradient id="indiaLandGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                  <stop offset="0%" stop-color="#262830" />
                  <stop offset="55%" stop-color="#1f2027" />
                  <stop offset="100%" stop-color="#17181d" />
                </linearGradient>
              </defs>
              ${neighborSvg}
              <g class="india-states-group">${statesSvg}</g>
              <text class="india-sea-label" x="42" y="520">Arabian Sea</text>
              <text class="india-sea-label" x="462" y="530">Bay of Bengal</text>
              <text class="india-geo-label" x="385" y="160">NEPAL</text>
              ${arcsHtml}
            </svg>
            <div class="india-pin-layer">${pinsHtml}</div>
          </div>
        </div>
        <div class="india-side-card">
          <div>
            <div class="card-kicker">GEOGRAPHIC CLUSTER CONTROL</div>
            <h3 style="margin:4px 0 4px;font-size:0.98rem;">Regional Corridor Selection</h3>
            <p class="muted">Color-coded industrial belts: North (Blue), West (Orange), South (Emerald), and East (Violet). Click any beacon or stage a region below.</p>
          </div>
          <div class="india-region-actions">
            <button type="button" class="region-quick-btn" data-stage-region="west"><span><span class="map-pill-dot" style="background:#fb7a43;margin-right:6px;"></span>Stage West</span><span>+</span></button>
            <button type="button" class="region-quick-btn" data-stage-region="south"><span><span class="map-pill-dot" style="background:#34d399;margin-right:6px;"></span>Stage South</span><span>+</span></button>
            <button type="button" class="region-quick-btn" data-stage-region="north"><span><span class="map-pill-dot" style="background:#4f8ff7;margin-right:6px;"></span>Stage North</span><span>+</span></button>
            <button type="button" class="region-quick-btn" data-stage-region="east"><span><span class="map-pill-dot" style="background:#a855f7;margin-right:6px;"></span>Stage East</span><span>+</span></button>
          </div>
          <div class="side-label" style="margin-bottom:0;">Armed Industrial Hubs (${armedCities.length})</div>
          <div class="india-armed-list">${armedRows}</div>
          <button type="button" class="btn btn-primary border-beam" id="map-scout-launch-btn" data-magnet style="margin-top:auto;">Launch Mission with Armed Clusters →</button>
        </div>
      </div>`;

    containerEl.querySelectorAll("[data-map-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        containerEl.dataset.mapFilter = btn.dataset.mapFilter;
        renderIndiaMap(containerEl, selectedRegions, opts);
      });
    });

    containerEl.querySelectorAll(".india-state").forEach((poly) => {
      const activateState = () => {
        const st = states[Number(poly.dataset.stateIdx)];
        if (st && typeof opts.onToggleCity === "function") {
          opts.onToggleCity({
            region: st.region.charAt(0).toUpperCase() + st.region.slice(1) + " India",
            state: st.name,
            clusters: [],
            spec: "Full state & industrial clusters",
          });
        }
      };
      poly.addEventListener("click", activateState);
      poly.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          activateState();
        }
      });
    });

    containerEl.querySelectorAll(".india-pin").forEach((pin) => {
      pin.addEventListener("click", () => {
        const c = cities[Number(pin.dataset.cityIdx)];
        if (c && typeof opts.onToggleCity === "function") {
          opts.onToggleCity({
            region: c.region.charAt(0).toUpperCase() + c.region.slice(1),
            state: c.state.split("/")[0].trim(),
            clusters: [c.label],
            spec: c.spec,
          });
        }
      });
    });

    containerEl.querySelectorAll("[data-stage-region]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rKey = btn.dataset.stageRegion;
        const matches = cities.filter((c) => c.region === rKey);
        if (typeof opts.onStageRegion === "function") {
          opts.onStageRegion(rKey, matches);
        }
      });
    });

    const launchBtn = containerEl.querySelector("#map-scout-launch-btn");
    if (launchBtn && typeof opts.onLaunch === "function") {
      launchBtn.addEventListener("click", opts.onLaunch);
    }
  }

  global.OrbitIndiaMap = Object.freeze({
    render: renderIndiaMap,
    regions: REGION_META,
  });
})(window);
