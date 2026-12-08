/* Interactive 4-Level India Geography Hierarchy Picker (India -> Region -> State/UT -> City) */
(function (global) {
  "use strict";

  const STYLE_ID = "orbit-hierarchy-styles";

  const REGION_META = {
    north: {
      key: "north",
      regionName: "North",
      label: "North India",
      color: "#4f8ff7",
      bg: "rgba(79, 143, 247, 0.12)",
      border: "rgba(79, 143, 247, 0.44)",
      glow: "rgba(79, 143, 247, 0.25)",
    },
    south: {
      key: "south",
      regionName: "South",
      label: "South India",
      color: "#34d399",
      bg: "rgba(52, 211, 153, 0.12)",
      border: "rgba(52, 211, 153, 0.44)",
      glow: "rgba(52, 211, 153, 0.25)",
    },
    west: {
      key: "west",
      regionName: "West",
      label: "West India",
      color: "#fb7a43",
      bg: "rgba(251, 122, 67, 0.12)",
      border: "rgba(251, 122, 67, 0.44)",
      glow: "rgba(251, 122, 67, 0.25)",
    },
    east: {
      key: "east",
      regionName: "East",
      label: "East India",
      color: "#a855f7",
      bg: "rgba(168, 85, 247, 0.12)",
      border: "rgba(168, 85, 247, 0.44)",
      glow: "rgba(168, 85, 247, 0.25)",
    },
  };

  const REGION_ORDER = ["north", "south", "west", "east"];

  const DEFAULT_GEOGRAPHY_TREE = [
    {
      key: "north",
      label: "North India",
      states: [
        { name: "Haryana", type: "STATE", cities: ["Gurugram", "Manesar-Faridabad", "Panipat", "Sonipat", "Ambala"] },
        { name: "Punjab", type: "STATE", cities: ["Ludhiana", "Jalandhar", "Amritsar", "Mohali", "Bathinda"] },
        { name: "Uttar Pradesh", type: "STATE", cities: ["Noida-Greater Noida", "Kanpur", "Lucknow", "Agra", "Varanasi", "Moradabad"] },
        { name: "Rajasthan", type: "STATE", cities: ["Jaipur", "Udaipur", "Jodhpur", "Bhiwadi-Neemrana", "Kota", "Bhilwara"] },
        { name: "Uttarakhand", type: "STATE", cities: ["Dehradun", "Haridwar-SIDCUL", "Rudrapur-Pantnagar", "Haldwani"] },
        { name: "Himachal Pradesh", type: "STATE", cities: ["Baddi-Barotiwala", "Solan", "Shimla", "Kala Amb"] },
        { name: "Delhi", type: "UT", cities: ["New Delhi", "Okhla Industrial Area", "Naraina-Bawana", "Patparganj"] },
        { name: "Chandigarh", type: "UT", cities: ["Chandigarh", "Chandigarh Industrial Area"] },
        { name: "Jammu and Kashmir", type: "UT", cities: ["Jammu-Bari Brahmana", "Srinagar", "Kathua"] },
        { name: "Ladakh", type: "UT", cities: ["Leh", "Kargil"] },
      ],
    },
    {
      key: "south",
      label: "South India",
      states: [
        { name: "Tamil Nadu", type: "STATE", cities: ["Chennai-Hosur", "Coimbatore", "Tiruppur", "Madurai", "Trichy", "Salem"] },
        { name: "Karnataka", type: "STATE", cities: ["Bengaluru-Peenya", "Mysuru", "Hubballi-Dharwad", "Mangaluru", "Belagavi"] },
        { name: "Telangana", type: "STATE", cities: ["Hyderabad", "Warangal", "Medak-Sangareddy", "Nizamabad"] },
        { name: "Andhra Pradesh", type: "STATE", cities: ["Visakhapatnam", "Vijayawada-Guntur", "Tirupati-Sri City", "Kakinada"] },
        { name: "Kerala", type: "STATE", cities: ["Kochi", "Thiruvananthapuram", "Kozhikode", "Thrissur"] },
        { name: "Puducherry", type: "UT", cities: ["Puducherry", "Karaikal"] },
        { name: "Andaman and Nicobar Islands", type: "UT", cities: ["Port Blair"] },
        { name: "Lakshadweep", type: "UT", cities: ["Kavaratti"] },
      ],
    },
    {
      key: "west",
      label: "West India",
      states: [
        { name: "Maharashtra", type: "STATE", cities: ["Mumbai", "Pune-Chakan", "Nashik", "Nagpur", "Aurangabad-Waluj", "Kolhapur"] },
        { name: "Gujarat", type: "STATE", cities: ["Ahmedabad-Sanand", "Vapi-Ankleshwar-Surat", "Rajkot", "Vadodara", "Morbi", "Jamnagar"] },
        { name: "Madhya Pradesh", type: "STATE", cities: ["Indore-Pithampur", "Bhopal-Mandideep", "Jabalpur", "Gwalior"] },
        { name: "Goa", type: "STATE", cities: ["Panaji", "Verna-Margao", "Vasco da Gama"] },
        { name: "Dadra and Nagar Haveli and Daman and Diu", type: "UT", cities: ["Silvassa", "Vapi-Daman", "Diu"] },
      ],
    },
    {
      key: "east",
      label: "East India",
      states: [
        { name: "West Bengal", type: "STATE", cities: ["Kolkata-Haldia", "Durgapur-Asansol", "Siliguri", "Howrah"] },
        { name: "Odisha", type: "STATE", cities: ["Bhubaneswar-Rourkela", "Cuttack", "Jharsuguda", "Paradeep"] },
        { name: "Jharkhand", type: "STATE", cities: ["Jamshedpur", "Ranchi", "Dhanbad-Bokaro"] },
        { name: "Bihar", type: "STATE", cities: ["Patna", "Muzaffarpur", "Bhagalpur", "Begusarai"] },
        { name: "Chhattisgarh", type: "STATE", cities: ["Raipur", "Bhilai-Durg", "Korba", "Bilaspur"] },
        { name: "Assam", type: "STATE", cities: ["Guwahati", "Dibrugarh", "Tinsukia", "Silchar"] },
        { name: "Sikkim", type: "STATE", cities: ["Gangtok", "Rangpo"] },
        { name: "Arunachal Pradesh", type: "STATE", cities: ["Itanagar", "Pasighat"] },
        { name: "Meghalaya", type: "STATE", cities: ["Shillong", "Byrnihat"] },
        { name: "Manipur", type: "STATE", cities: ["Imphal"] },
        { name: "Mizoram", type: "STATE", cities: ["Aizawl"] },
        { name: "Nagaland", type: "STATE", cities: ["Dimapur", "Kohima"] },
        { name: "Tripura", type: "STATE", cities: ["Agartala"] },
      ],
    },
  ];

  const uiStateMap = new WeakMap();

  function esc(val) {
    return String(val ?? "").replace(/[&<>"']/g, (c) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[c]));
  }

  function normRegionKey(val) {
    const raw = String(val ?? "").trim().toLowerCase();
    if (raw.startsWith("north")) return "north";
    if (raw.startsWith("south")) return "south";
    if (raw.startsWith("west")) return "west";
    if (raw.startsWith("east")) return "east";
    return raw || "north";
  }

  function normStateKey(val) {
    return String(val ?? "")
      .trim()
      .toLowerCase()
      .replace(/&/g, "and")
      .replace(/\s+/g, " ");
  }

  function normCityKey(val) {
    return String(val ?? "").trim().toLowerCase().replace(/\s+/g, " ");
  }

  function stateUid(regionKey, stateName) {
    return `${regionKey}::${normStateKey(stateName)}`;
  }

  function normalizeStateEntry(rawState) {
    if (!rawState) return null;
    if (typeof rawState === "string") {
      return { name: rawState.trim(), type: "STATE", cities: [] };
    }
    const name = String(rawState.name || rawState.state || rawState.label || "").trim();
    if (!name) return null;
    const rawType = String(rawState.type || rawState.kind || rawState.category || "").trim().toUpperCase();
    const isUt = rawState.is_ut === true || rawState.ut === true || rawType === "UT" || rawType === "UNION TERRITORY";
    const rawCities = rawState.cities || rawState.clusters || rawState.hubs || [];
    const seen = new Set();
    const cities = [];
    for (const c of Array.isArray(rawCities) ? rawCities : []) {
      const label = typeof c === "string" ? c.trim() : String(c?.name || c?.label || c?.city || "").trim();
      if (!label) continue;
      const ck = normCityKey(label);
      if (seen.has(ck)) continue;
      seen.add(ck);
      cities.push(label);
    }
    return {
      name,
      type: isUt ? "UT" : "STATE",
      cities,
    };
  }

  function normalizeGeographyTree(geographyTree) {
    const source = geographyTree && ((Array.isArray(geographyTree) && geographyTree.length) || (!Array.isArray(geographyTree) && Object.keys(geographyTree).length))
      ? geographyTree
      : DEFAULT_GEOGRAPHY_TREE;

    const bucket = new Map();
    for (const rk of REGION_ORDER) {
      bucket.set(rk, []);
    }

    const pushStates = (regionKey, rawList) => {
      if (!bucket.has(regionKey)) bucket.set(regionKey, []);
      const list = bucket.get(regionKey);
      const existingNames = new Set(list.map((s) => normStateKey(s.name)));
      for (const item of Array.isArray(rawList) ? rawList : []) {
        const st = normalizeStateEntry(item);
        if (!st) continue;
        const sk = normStateKey(st.name);
        if (existingNames.has(sk)) continue;
        existingNames.add(sk);
        list.push(st);
      }
    };

    const extractList = (container) => {
      if (!container) return [];
      if (Array.isArray(container)) return container;
      const raw = container.jurisdictions || container.states || container.items || container.territories;
      if (Array.isArray(raw)) return raw;
      if (raw && typeof raw === "object") {
        return Object.entries(raw).map(([k, item]) =>
          item && typeof item === "object" ? { name: item.name || k, ...item } : item
        );
      }
      return [];
    };

    if (Array.isArray(source)) {
      for (const reg of source) {
        if (!reg) continue;
        const rk = normRegionKey(reg.key || reg.id || reg.region || reg.name || reg.label);
        pushStates(rk, extractList(reg));
      }
    } else if (typeof source === "object") {
      const regionsSource = source.regions && typeof source.regions === "object" ? source.regions : source;
      if (Array.isArray(regionsSource)) {
        for (const reg of regionsSource) {
          if (!reg) continue;
          const rk = normRegionKey(reg.key || reg.id || reg.region || reg.name || reg.label);
          pushStates(rk, extractList(reg));
        }
      } else {
        for (const [k, val] of Object.entries(regionsSource)) {
          const rk = normRegionKey(k);
          pushStates(rk, extractList(val));
        }
      }
    }

    return REGION_ORDER.map((rk) => {
      const meta = REGION_META[rk];
      return {
        key: rk,
        regionName: meta.regionName,
        label: meta.label,
        meta,
        states: bucket.get(rk) || [],
      };
    });
  }

  function getUiState(containerEl) {
    let st = uiStateMap.get(containerEl);
    if (!st) {
      st = {
        activeRegion: "north",
        searchQuery: "",
        expandedStates: new Set(),
        customCities: new Map(), // stateUid -> string[]
      };
      uiStateMap.set(containerEl, st);
    }
    return st;
  }

  function getAllCitiesForState(stateObj, regionKey, selectedEntry, ui) {
    const uid = stateUid(regionKey, stateObj.name);
    const seen = new Set();
    const result = [];

    const addUnique = (city, isCustom) => {
      const label = String(city ?? "").trim();
      if (!label) return;
      const ck = normCityKey(label);
      if (seen.has(ck)) return;
      seen.add(ck);
      result.push({ label, isCustom });
    };

    for (const c of stateObj.cities) addUnique(c, false);
    for (const c of ui.customCities.get(uid) || []) addUnique(c, true);
    if (selectedEntry && Array.isArray(selectedEntry.clusters)) {
      for (const c of selectedEntry.clusters) addUnique(c, true);
    }
    return result;
  }

  function findSelectedIndex(list, regionKey, stateName) {
    const targetState = normStateKey(stateName);
    return list.findIndex((item) => {
      const sameState = normStateKey(item?.state) === targetState;
      if (!sameState) return false;
      return !item?.region || normRegionKey(item.region) === regionKey;
    });
  }

  function cloneSelectedRegions(selectedRegions) {
    if (!Array.isArray(selectedRegions)) return [];
    return selectedRegions
      .filter((item) => item && item.state)
      .map((item) => ({
        region: REGION_META[normRegionKey(item.region)]?.regionName || String(item.region || "North"),
        state: String(item.state),
        clusters: Array.isArray(item.clusters) ? [...item.clusters] : [],
      }));
  }

  function computeSummary(regions, selectedRegions, ui) {
    const selectedList = Array.isArray(selectedRegions) ? selectedRegions : [];
    let totalStates = 0;
    let armedStates = 0;
    let armedRegions = 0;
    const armedCityKeys = new Set();
    const regionStats = new Map();

    for (const reg of regions) {
      totalStates += reg.states.length;
      let regArmedStates = 0;
      for (const st of reg.states) {
        const idx = findSelectedIndex(selectedList, reg.key, st.name);
        const selEntry = idx >= 0 ? selectedList[idx] : null;
        const clusters = Array.isArray(selEntry?.clusters) ? selEntry.clusters : [];
        const isArmed = idx >= 0 && (clusters.length > 0 || st.cities.length === 0);
        if (isArmed) {
          regArmedStates += 1;
          armedStates += 1;
          for (const c of clusters) {
            armedCityKeys.add(`${reg.key}::${normStateKey(st.name)}::${normCityKey(c)}`);
          }
        } else if (idx >= 0 && clusters.length > 0) {
          for (const c of clusters) {
            armedCityKeys.add(`${reg.key}::${normStateKey(st.name)}::${normCityKey(c)}`);
          }
        }
      }
      if (regArmedStates > 0) armedRegions += 1;
      regionStats.set(reg.key, {
        totalStates: reg.states.length,
        armedStates: regArmedStates,
      });
    }

    // Include any extra selected cities outside tree if any exist
    for (const sel of selectedList) {
      const rk = normRegionKey(sel?.region);
      const sk = normStateKey(sel?.state);
      for (const c of Array.isArray(sel?.clusters) ? sel.clusters : []) {
        armedCityKeys.add(`${rk}::${sk}::${normCityKey(c)}`);
      }
    }

    return {
      totalRegions: regions.length,
      armedRegions,
      totalStates,
      armedStates,
      armedCities: armedCityKeys.size,
      regionStats,
    };
  }

  function mountStyles() {
    if (typeof document === "undefined") return;
    if (document.getElementById(STYLE_ID)) return;

    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
/* OrbitHierarchyPicker Scoped Styles */
.ohp-shell {
  display: flex;
  flex-direction: column;
  gap: 12px;
  color: var(--text);
  font-family: inherit;
}

.ohp-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 12px;
  background: var(--panel-alt);
  border: 1px solid var(--border);
  border-radius: 12px;
}

.ohp-breadcrumb {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 0.78rem;
}

.ohp-crumb-root {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 9px;
  border-radius: 7px;
  border: 1px solid var(--gold-border);
  background: var(--gold-dim);
  color: var(--gold);
  font-weight: 700;
  font-size: 0.74rem;
  font-family: var(--mono);
  cursor: pointer;
  transition: filter 0.15s ease;
}
.ohp-crumb-root:hover {
  filter: brightness(1.08);
}

.ohp-crumb-sep {
  color: var(--muted);
  font-family: var(--mono);
  font-size: 0.75rem;
}

.ohp-crumb-regions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}

.ohp-crumb-region {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 8px;
  border-radius: 7px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--muted);
  font-size: 0.75rem;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.15s ease;
}
.ohp-crumb-region:hover {
  color: var(--text);
  background: var(--panel);
  border-color: var(--border);
}
.ohp-crumb-region.is-active {
  color: var(--text);
  background: var(--panel);
  border-color: var(--rc-border, var(--gold-border));
}

.ohp-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
  display: inline-block;
}

.ohp-summary-actions {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
  margin-left: auto;
}

.ohp-summary-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--panel);
  border: 1px solid var(--border);
  color: var(--text);
  font-family: var(--mono);
  font-size: 0.71rem;
  white-space: nowrap;
}
.ohp-summary-pill strong {
  color: var(--gold);
  font-weight: 700;
}

.ohp-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 5px 10px;
  border-radius: 8px;
  font-size: 0.74rem;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.15s ease;
  white-space: nowrap;
}
.ohp-btn-gold {
  background: var(--gold-dim);
  border: 1px solid var(--gold-border);
  color: var(--gold);
}
.ohp-btn-gold:hover {
  filter: brightness(1.1);
  transform: translateY(-1px);
}
.ohp-btn-ghost {
  background: var(--panel);
  border: 1px solid var(--border);
  color: var(--muted);
}
.ohp-btn-ghost:hover {
  color: var(--text);
  border-color: var(--border-strong, var(--border));
}

.ohp-search-row {
  position: relative;
  display: flex;
  align-items: center;
}

.ohp-search-icon {
  position: absolute;
  left: 12px;
  color: var(--muted);
  pointer-events: none;
  display: flex;
  align-items: center;
}

.ohp-search-input {
  width: 100%;
  padding: 9px 76px 9px 36px;
  border-radius: 10px;
  background: var(--panel-alt);
  border: 1px solid var(--border);
  color: var(--text);
  font-size: 0.82rem;
  font-family: inherit;
  outline: none;
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}
.ohp-search-input:focus {
  border-color: var(--gold);
  box-shadow: 0 0 0 3px var(--gold-dim);
}
.ohp-search-input::placeholder {
  color: var(--muted);
}

.ohp-search-right {
  position: absolute;
  right: 8px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.ohp-search-clear {
  border: 1px solid var(--border);
  background: var(--panel);
  color: var(--muted);
  border-radius: 6px;
  padding: 2px 7px;
  font-size: 0.72rem;
  font-family: var(--mono);
  cursor: pointer;
}
.ohp-search-clear:hover {
  color: var(--text);
  border-color: var(--gold-border);
}

.ohp-region-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}
@media (max-width: 1020px) {
  .ohp-region-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 560px) {
  .ohp-region-grid {
    grid-template-columns: 1fr;
  }
}

.ohp-region-card {
  display: flex;
  flex-direction: column;
  gap: 9px;
  padding: 11px 12px;
  border-radius: 12px;
  background: var(--panel-alt);
  border: 1px solid var(--border);
  cursor: pointer;
  transition: transform 0.15s ease, border-color 0.15s ease, background 0.15s ease, box-shadow 0.15s ease;
  position: relative;
  text-align: left;
}
.ohp-region-card:hover {
  border-color: var(--rc-border);
  background: var(--panel-hover, var(--panel));
  transform: translateY(-1px);
}
.ohp-region-card.is-active {
  border-color: var(--rc-color);
  background: linear-gradient(155deg, var(--rc-bg), var(--panel-alt));
  box-shadow: 0 0 0 1px var(--rc-border), 0 8px 22px var(--rc-glow);
}

.ohp-region-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.ohp-region-title {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 0.83rem;
  font-weight: 700;
  color: var(--text);
}

.ohp-region-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.ohp-region-armed {
  font-family: var(--mono);
  font-size: 0.7rem;
  color: var(--muted);
}
.ohp-region-armed.has-armed {
  color: var(--rc-color);
  font-weight: 600;
}

.ohp-region-action {
  padding: 3px 9px;
  border-radius: 6px;
  font-size: 0.69rem;
  font-weight: 600;
  font-family: var(--mono);
  cursor: pointer;
  border: 1px solid var(--rc-border);
  background: var(--rc-bg);
  color: var(--text);
  transition: all 0.14s ease;
}
.ohp-region-action:hover {
  filter: brightness(1.12);
}
.ohp-region-action.is-clear {
  border-color: var(--border);
  background: var(--panel);
  color: var(--muted);
}
.ohp-region-action.is-clear:hover {
  color: var(--text);
  border-color: var(--gold-border);
}

.ohp-states-wrap {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.ohp-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 2px 2px 6px;
  border-bottom: 1px solid var(--border);
}

.ohp-section-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 0.82rem;
  font-weight: 700;
  color: var(--text);
}

.ohp-section-meta {
  font-family: var(--mono);
  font-size: 0.7rem;
  color: var(--muted);
}

.ohp-states-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px;
  align-items: start;
}
@media (max-width: 860px) {
  .ohp-states-grid {
    grid-template-columns: 1fr;
  }
}

.ohp-state-card {
  background: var(--panel-alt);
  border: 1px solid var(--border);
  border-radius: 11px;
  overflow: hidden;
  transition: border-color 0.16s ease, background 0.16s ease;
}
.ohp-state-card.is-armed {
  border-color: var(--gold-border);
  background: linear-gradient(160deg, var(--gold-dim), var(--panel-alt));
}
.ohp-state-card.is-partial {
  border-color: var(--gold-border);
}

.ohp-state-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 9px 11px;
}

.ohp-state-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 1;
}

.ohp-state-toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 6px;
  border: 1px solid var(--border-strong, var(--border));
  background: var(--panel);
  color: transparent;
  cursor: pointer;
  flex-shrink: 0;
  padding: 0;
  transition: all 0.14s ease;
}
.ohp-state-toggle:hover {
  border-color: var(--gold-border);
}
.ohp-state-toggle.is-checked {
  background: var(--gold);
  border-color: var(--gold);
  color: var(--bg);
}
.ohp-state-toggle.is-partial {
  background: var(--gold-dim);
  border-color: var(--gold-border);
  color: var(--gold);
}

.ohp-state-name-btn {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  flex: 1;
  background: none;
  border: none;
  padding: 0;
  text-align: left;
  color: var(--text);
  font-size: 0.81rem;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
}
.ohp-state-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ohp-type-badge {
  font-family: var(--mono);
  font-size: 0.6rem;
  font-weight: 700;
  letter-spacing: 0.05em;
  padding: 2px 5px;
  border-radius: 4px;
  flex-shrink: 0;
}
.ohp-type-badge.is-state {
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid var(--border);
  color: var(--muted);
}
.ohp-type-badge.is-ut {
  background: var(--gold-dim);
  border: 1px solid var(--gold-border);
  color: var(--gold);
}

.ohp-state-right {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.ohp-city-count {
  font-family: var(--mono);
  font-size: 0.68rem;
  color: var(--muted);
  padding: 2px 6px;
  border-radius: 999px;
  background: var(--panel);
  border: 1px solid var(--border);
}
.ohp-city-count.has-selected {
  color: var(--gold);
  border-color: var(--gold-border);
  background: var(--gold-dim);
}

.ohp-expand-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: var(--panel);
  color: var(--muted);
  cursor: pointer;
  padding: 0;
  transition: all 0.14s ease;
}
.ohp-expand-btn:hover {
  color: var(--text);
  border-color: var(--gold-border);
}
.ohp-expand-btn svg {
  transition: transform 0.16s ease;
}
.ohp-expand-btn.is-open svg {
  transform: rotate(180deg);
}

.ohp-state-body {
  padding: 9px 11px 11px;
  border-top: 1px solid var(--border);
  background: var(--panel);
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.ohp-city-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.ohp-city-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 9px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--panel-alt);
  color: var(--muted);
  font-size: 0.74rem;
  font-weight: 500;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.14s ease;
}
.ohp-city-chip:hover {
  color: var(--text);
  border-color: var(--border-strong, var(--border));
}
.ohp-city-chip.is-selected {
  background: var(--gold-dim);
  border-color: var(--gold-border);
  color: var(--text);
  font-weight: 600;
}
.ohp-city-chip.is-match {
  box-shadow: 0 0 0 1px var(--gold);
}

.ohp-chip-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
  opacity: 0.45;
}
.ohp-city-chip.is-selected .ohp-chip-dot {
  background: var(--gold);
  opacity: 1;
}

.ohp-add-city-row {
  display: flex;
  gap: 6px;
  align-items: center;
}

.ohp-city-input {
  flex: 1;
  min-width: 0;
  padding: 5px 9px;
  border-radius: 7px;
  background: var(--panel-alt);
  border: 1px solid var(--border);
  color: var(--text);
  font-size: 0.74rem;
  font-family: inherit;
  outline: none;
}
.ohp-city-input:focus {
  border-color: var(--gold);
  box-shadow: 0 0 0 2px var(--gold-dim);
}
.ohp-city-input::placeholder {
  color: var(--muted);
}

.ohp-add-btn {
  padding: 5px 10px;
  border-radius: 7px;
  background: var(--panel-alt);
  border: 1px solid var(--border);
  color: var(--gold);
  font-size: 0.72rem;
  font-weight: 600;
  font-family: var(--mono);
  cursor: pointer;
  transition: all 0.14s ease;
}
.ohp-add-btn:hover {
  background: var(--gold-dim);
  border-color: var(--gold-border);
}

.ohp-empty {
  padding: 18px;
  text-align: center;
  border-radius: 11px;
  border: 1px dashed var(--border);
  background: var(--panel-alt);
  color: var(--muted);
  font-size: 0.8rem;
}
`;
    document.head.appendChild(style);
  }

  function renderCheckIcon(kind) {
    if (kind === "checked") {
      return `<svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M3.5 8.5L6.5 11.5L12.5 4.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
    }
    if (kind === "partial") {
      return `<svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4 8H12" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>`;
    }
    return "";
  }

  function renderChevronIcon() {
    return `<svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4 6L8 10L12 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  }

  function renderSearchIcon() {
    return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="11" cy="11" r="7" stroke="currentColor" stroke-width="2"/><path d="M20 20L16.65 16.65" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`;
  }

  function buildRegionsHtml(regions, summary, ui, searchActive) {
    return regions
      .map((reg) => {
        const stats = summary.regionStats.get(reg.key) || { totalStates: reg.states.length, armedStates: 0 };
        const isActive = !searchActive && ui.activeRegion === reg.key;
        const allArmed = stats.totalStates > 0 && stats.armedStates === stats.totalStates;
        const hasArmed = stats.armedStates > 0;
        return `
          <div
            class="ohp-region-card${isActive ? " is-active" : ""}"
            role="button"
            tabindex="0"
            data-ohp-region="${esc(reg.key)}"
            style="--rc-color:${esc(reg.meta.color)};--rc-bg:${esc(reg.meta.bg)};--rc-border:${esc(reg.meta.border)};--rc-glow:${esc(reg.meta.glow)};"
          >
            <div class="ohp-region-top">
              <span class="ohp-region-title">
                <span class="ohp-dot" style="background:${esc(reg.meta.color)};"></span>
                <span>${esc(reg.label)} · ${esc(stats.totalStates)}</span>
              </span>
            </div>
            <div class="ohp-region-bottom">
              <span class="ohp-region-armed${hasArmed ? " has-armed" : ""}">${esc(stats.armedStates)}/${esc(stats.totalStates)} armed</span>
              <button
                type="button"
                class="ohp-region-action${allArmed || hasArmed ? " is-clear" : ""}"
                data-ohp-region-toggle="${esc(reg.key)}"
                title="${allArmed ? "Clear region" : "Arm entire region"}"
              >${allArmed ? "Clear" : hasArmed ? "Clear" : "Arm All"}</button>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function buildStateCardHtml(reg, stateObj, selectedList, ui, queryLower) {
    const uid = stateUid(reg.key, stateObj.name);
    const selIdx = findSelectedIndex(selectedList, reg.key, stateObj.name);
    const selEntry = selIdx >= 0 ? selectedList[selIdx] : null;
    const allCities = getAllCitiesForState(stateObj, reg.key, selEntry, ui);

    const selectedCitySet = new Set(
      (Array.isArray(selEntry?.clusters) ? selEntry.clusters : []).map((c) => normCityKey(c))
    );

    const selectedCount = allCities.filter((c) => selectedCitySet.has(normCityKey(c.label))).length;
    const totalCount = allCities.length;
    const isFullyArmed = selIdx >= 0 && (totalCount === 0 || selectedCount === totalCount);
    const isPartial = !isFullyArmed && selectedCount > 0;

    const matchingCities = queryLower
      ? allCities.filter((c) => c.label.toLowerCase().includes(queryLower))
      : [];
    const stateMatchesQuery = !queryLower || stateObj.name.toLowerCase().includes(queryLower);
    const isExpanded = ui.expandedStates.has(uid) || (Boolean(queryLower) && matchingCities.length > 0 && !stateMatchesQuery);

    const checkKind = isFullyArmed ? "checked" : isPartial ? "partial" : "empty";
    const toggleClass = isFullyArmed ? " is-checked" : isPartial ? " is-partial" : "";
    const cardClass = isFullyArmed ? " is-armed" : isPartial ? " is-partial" : "";
    const typeClass = stateObj.type === "UT" ? "is-ut" : "is-state";

    const chipsHtml = allCities.length
      ? allCities
          .map((c) => {
            const isSel = selectedCitySet.has(normCityKey(c.label));
            const isMatch = Boolean(queryLower) && c.label.toLowerCase().includes(queryLower);
            return `
              <button
                type="button"
                class="ohp-city-chip${isSel ? " is-selected" : ""}${isMatch ? " is-match" : ""}"
                data-ohp-city-toggle="${esc(uid)}"
                data-city-name="${esc(c.label)}"
                aria-pressed="${isSel ? "true" : "false"}"
              >
                <span class="ohp-chip-dot" aria-hidden="true"></span>
                <span>${esc(c.label)}</span>
              </button>
            `;
          })
          .join("")
      : `<span class="ohp-section-meta">No preset hubs — add a custom city below.</span>`;

    return `
      <div class="ohp-state-card${cardClass}" data-ohp-state-card="${esc(uid)}">
        <div class="ohp-state-head">
          <div class="ohp-state-left">
            <button
              type="button"
              class="ohp-state-toggle${toggleClass}"
              data-ohp-state-toggle="${esc(uid)}"
              aria-pressed="${isFullyArmed || isPartial ? "true" : "false"}"
              title="${isFullyArmed || isPartial ? "Disarm state" : "Arm all cities in state"}"
            >${renderCheckIcon(checkKind)}</button>
            <button
              type="button"
              class="ohp-state-name-btn"
              data-ohp-state-expand="${esc(uid)}"
              aria-expanded="${isExpanded ? "true" : "false"}"
            >
              <span class="ohp-state-name">${esc(stateObj.name)}</span>
              <span class="ohp-type-badge ${typeClass}">${esc(stateObj.type)}</span>
            </button>
          </div>
          <div class="ohp-state-right">
            <span class="ohp-city-count${selectedCount > 0 ? " has-selected" : ""}">${esc(selectedCount)}/${esc(totalCount)}</span>
            <button
              type="button"
              class="ohp-expand-btn${isExpanded ? " is-open" : ""}"
              data-ohp-state-expand="${esc(uid)}"
              aria-expanded="${isExpanded ? "true" : "false"}"
              title="${isExpanded ? "Collapse cities" : "Expand cities"}"
            >${renderChevronIcon()}</button>
          </div>
        </div>
        ${
          isExpanded
            ? `
          <div class="ohp-state-body">
            <div class="ohp-city-chips">${chipsHtml}</div>
            <div class="ohp-add-city-row">
              <input
                type="text"
                class="ohp-city-input"
                data-ohp-city-input="${esc(uid)}"
                placeholder="+ Add city"
                aria-label="Add custom city in ${esc(stateObj.name)}"
              />
              <button
                type="button"
                class="ohp-add-btn"
                data-ohp-city-add="${esc(uid)}"
              >+ Add city</button>
            </div>
          </div>
        `
            : ""
        }
      </div>
    `;
  }

  function buildStatesSectionHtml(regions, selectedList, ui) {
    const queryLower = ui.searchQuery.trim().toLowerCase();

    if (queryLower) {
      const blocks = [];
      for (const reg of regions) {
        const matched = reg.states.filter((st) => {
          if (st.name.toLowerCase().includes(queryLower)) return true;
          const selIdx = findSelectedIndex(selectedList, reg.key, st.name);
          const selEntry = selIdx >= 0 ? selectedList[selIdx] : null;
          const cities = getAllCitiesForState(st, reg.key, selEntry, ui);
          return cities.some((c) => c.label.toLowerCase().includes(queryLower));
        });
        if (!matched.length) continue;

        blocks.push(`
          <div class="ohp-region-section">
            <div class="ohp-section-head">
              <span class="ohp-section-title">
                <span class="ohp-dot" style="background:${esc(reg.meta.color)};"></span>
                <span>${esc(reg.label)}</span>
              </span>
              <span class="ohp-section-meta">${esc(matched.length)} matching ${matched.length === 1 ? "territory" : "territories"}</span>
            </div>
            <div class="ohp-states-grid" style="margin-top:9px;">
              ${matched.map((st) => buildStateCardHtml(reg, st, selectedList, ui, queryLower)).join("")}
            </div>
          </div>
        `);
      }

      if (!blocks.length) {
        return `<div class="ohp-empty">No states, union territories, or cities match "${esc(ui.searchQuery.trim())}".</div>`;
      }
      return blocks.join("");
    }

    const activeReg = regions.find((r) => r.key === ui.activeRegion) || regions[0];
    if (!activeReg) return "";

    return `
      <div class="ohp-region-section">
        <div class="ohp-section-head">
          <span class="ohp-section-title">
            <span class="ohp-dot" style="background:${esc(activeReg.meta.color)};"></span>
            <span>${esc(activeReg.label)} — States &amp; Union Territories</span>
          </span>
          <span class="ohp-section-meta">${esc(activeReg.states.length)} territories · click state to expand cities</span>
        </div>
        <div class="ohp-states-grid" style="margin-top:9px;">
          ${activeReg.states.map((st) => buildStateCardHtml(activeReg, st, selectedList, ui, "")).join("")}
        </div>
      </div>
    `;
  }

  function render(containerEl, geographyTree, selectedRegions, onChangeSelected) {
    if (!containerEl) return;
    mountStyles();

    const ui = getUiState(containerEl);
    ui.renderToken = (ui.renderToken || 0) + 1;
    const myToken = ui.renderToken;
    const regions = normalizeGeographyTree(geographyTree);
    let currentSelected = cloneSelectedRegions(selectedRegions);

    if (!regions.some((r) => r.key === ui.activeRegion) && regions.length) {
      ui.activeRegion = regions[0].key;
    }

    // Build quick lookup map for state resolution
    const stateIndex = new Map();
    for (const reg of regions) {
      for (const st of reg.states) {
        stateIndex.set(stateUid(reg.key, st.name), { reg, st });
      }
    }

    const emitChange = (nextList) => {
      currentSelected = nextList;
      if (typeof onChangeSelected === "function") {
        onChangeSelected(cloneSelectedRegions(nextList));
      }
      if (ui.renderToken === myToken) {
        refreshAll();
      }
    };

    const armEntireState = (list, reg, st) => {
      const idx = findSelectedIndex(list, reg.key, st.name);
      const selEntry = idx >= 0 ? list[idx] : null;
      const allCities = getAllCitiesForState(st, reg.key, selEntry, ui).map((c) => c.label);
      const nextItem = {
        region: reg.regionName,
        state: st.name,
        clusters: allCities,
      };
      if (idx >= 0) list[idx] = nextItem;
      else list.push(nextItem);
    };

    const disarmState = (list, reg, st) => {
      const idx = findSelectedIndex(list, reg.key, st.name);
      if (idx >= 0) list.splice(idx, 1);
    };

    const handleSelectAllIndia = () => {
      const next = [];
      for (const reg of regions) {
        for (const st of reg.states) {
          const idx = findSelectedIndex(currentSelected, reg.key, st.name);
          const selEntry = idx >= 0 ? currentSelected[idx] : null;
          const allCities = getAllCitiesForState(st, reg.key, selEntry, ui).map((c) => c.label);
          next.push({
            region: reg.regionName,
            state: st.name,
            clusters: allCities,
          });
        }
      }
      emitChange(next);
    };

    const handleClearAll = () => {
      emitChange([]);
    };

    const handleToggleRegionAll = (regionKey) => {
      const reg = regions.find((r) => r.key === regionKey);
      if (!reg) return;
      const next = cloneSelectedRegions(currentSelected);
      const hasAnyArmed = reg.states.some((st) => findSelectedIndex(next, reg.key, st.name) >= 0);

      for (const st of reg.states) {
        if (hasAnyArmed) {
          disarmState(next, reg, st);
        } else {
          armEntireState(next, reg, st);
        }
      }
      emitChange(next);
    };

    const handleToggleState = (uid) => {
      const entry = stateIndex.get(uid);
      if (!entry) return;
      const { reg, st } = entry;
      const next = cloneSelectedRegions(currentSelected);
      const idx = findSelectedIndex(next, reg.key, st.name);
      if (idx >= 0) {
        disarmState(next, reg, st);
      } else {
        armEntireState(next, reg, st);
      }
      emitChange(next);
    };

    const handleToggleCity = (uid, cityName) => {
      const entry = stateIndex.get(uid);
      if (!entry) return;
      const { reg, st } = entry;
      const next = cloneSelectedRegions(currentSelected);
      const idx = findSelectedIndex(next, reg.key, st.name);
      const targetKey = normCityKey(cityName);

      if (idx < 0) {
        next.push({
          region: reg.regionName,
          state: st.name,
          clusters: [cityName],
        });
      } else {
        const clusters = Array.isArray(next[idx].clusters) ? [...next[idx].clusters] : [];
        const cIdx = clusters.findIndex((c) => normCityKey(c) === targetKey);
        if (cIdx >= 0) {
          clusters.splice(cIdx, 1);
          if (clusters.length === 0) {
            next.splice(idx, 1);
          } else {
            next[idx] = { region: reg.regionName, state: st.name, clusters };
          }
        } else {
          clusters.push(cityName);
          next[idx] = { region: reg.regionName, state: st.name, clusters };
        }
      }
      emitChange(next);
    };

    const handleAddCustomCity = (uid, rawValue) => {
      const entry = stateIndex.get(uid);
      if (!entry) return;
      const trimmed = String(rawValue ?? "").trim();
      if (!trimmed) return;

      const { reg, st } = entry;
      const next = cloneSelectedRegions(currentSelected);
      const idx = findSelectedIndex(next, reg.key, st.name);
      const selEntry = idx >= 0 ? next[idx] : null;
      const existingAll = getAllCitiesForState(st, reg.key, selEntry, ui);
      const matchExisting = existingAll.find((c) => normCityKey(c.label) === normCityKey(trimmed));
      const cityToUse = matchExisting ? matchExisting.label : trimmed;

      if (!matchExisting) {
        const customList = ui.customCities.get(uid) || [];
        customList.push(cityToUse);
        ui.customCities.set(uid, customList);
      }

      if (idx < 0) {
        next.push({
          region: reg.regionName,
          state: st.name,
          clusters: [cityToUse],
        });
      } else {
        const clusters = Array.isArray(next[idx].clusters) ? [...next[idx].clusters] : [];
        if (!clusters.some((c) => normCityKey(c) === normCityKey(cityToUse))) {
          clusters.push(cityToUse);
          next[idx] = { region: reg.regionName, state: st.name, clusters };
        }
      }

      ui.expandedStates.add(uid);
      emitChange(next);
    };

    const bindDynamicListeners = () => {
      containerEl.querySelectorAll("[data-ohp-region]").forEach((card) => {
        const activate = () => {
          const rk = card.getAttribute("data-ohp-region");
          if (!rk) return;
          ui.activeRegion = rk;
          if (ui.searchQuery.trim()) {
            ui.searchQuery = "";
            const searchInput = containerEl.querySelector("[data-ohp-search]");
            if (searchInput) searchInput.value = "";
          }
          refreshAll();
        };
        card.addEventListener("click", (ev) => {
          if (ev.target.closest("[data-ohp-region-toggle]")) return;
          activate();
        });
        card.addEventListener("keydown", (ev) => {
          if (ev.target.closest("[data-ohp-region-toggle]")) return;
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            activate();
          }
        });
      });

      containerEl.querySelectorAll("[data-ohp-region-toggle]").forEach((btn) => {
        btn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          const rk = btn.getAttribute("data-ohp-region-toggle");
          if (rk) handleToggleRegionAll(rk);
        });
      });

      containerEl.querySelectorAll("[data-ohp-state-toggle]").forEach((btn) => {
        btn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          const uid = btn.getAttribute("data-ohp-state-toggle");
          if (uid) handleToggleState(uid);
        });
      });

      containerEl.querySelectorAll("[data-ohp-state-expand]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const uid = btn.getAttribute("data-ohp-state-expand");
          if (!uid) return;
          if (ui.expandedStates.has(uid)) ui.expandedStates.delete(uid);
          else ui.expandedStates.add(uid);
          refreshBody();
        });
      });

      containerEl.querySelectorAll("[data-ohp-city-toggle]").forEach((chip) => {
        chip.addEventListener("click", () => {
          const uid = chip.getAttribute("data-ohp-city-toggle");
          const cityName = chip.getAttribute("data-city-name");
          if (uid && cityName) handleToggleCity(uid, cityName);
        });
      });

      containerEl.querySelectorAll("[data-ohp-city-add]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const uid = btn.getAttribute("data-ohp-city-add");
          if (!uid) return;
          const inp = btn.closest(".ohp-add-city-row")?.querySelector(".ohp-city-input");
          if (inp) handleAddCustomCity(uid, inp.value);
        });
      });

      containerEl.querySelectorAll("[data-ohp-city-input]").forEach((inp) => {
        inp.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter") {
            ev.preventDefault();
            const uid = inp.getAttribute("data-ohp-city-input");
            if (uid) handleAddCustomCity(uid, inp.value);
          }
        });
      });
    };

    const refreshHeaderAndCrumbs = (summary) => {
      const summaryEl = containerEl.querySelector("[data-ohp-summary]");
      if (summaryEl) {
        summaryEl.innerHTML = `<strong>${esc(summary.armedRegions)}/${esc(summary.totalRegions)}</strong> regions · <strong>${esc(summary.armedStates)}/${esc(summary.totalStates)}</strong> states &amp; UTs · <strong>${esc(summary.armedCities)}</strong> cities`;
      }

      const searchActive = Boolean(ui.searchQuery.trim());
      containerEl.querySelectorAll("[data-ohp-crumb-region]").forEach((btn) => {
        const rk = btn.getAttribute("data-ohp-crumb-region");
        btn.classList.toggle("is-active", !searchActive && ui.activeRegion === rk);
      });

      const clearSearchBtn = containerEl.querySelector("[data-ohp-search-clear]");
      if (clearSearchBtn) {
        clearSearchBtn.hidden = !searchActive;
      }
    };

    const refreshBody = () => {
      const summary = computeSummary(regions, currentSelected, ui);
      const searchActive = Boolean(ui.searchQuery.trim());
      refreshHeaderAndCrumbs(summary);

      const regionGridEl = containerEl.querySelector("[data-ohp-region-grid]");
      if (regionGridEl) {
        regionGridEl.innerHTML = buildRegionsHtml(regions, summary, ui, searchActive);
      }

      const statesWrapEl = containerEl.querySelector("[data-ohp-states-wrap]");
      if (statesWrapEl) {
        statesWrapEl.innerHTML = buildStatesSectionHtml(regions, currentSelected, ui);
      }

      bindDynamicListeners();
    };

    const refreshAll = () => {
      refreshBody();
    };

    const initialSummary = computeSummary(regions, currentSelected, ui);
    const searchActive = Boolean(ui.searchQuery.trim());

    const crumbsHtml = regions
      .map((reg) => {
        const active = !searchActive && ui.activeRegion === reg.key;
        return `
          <button
            type="button"
            class="ohp-crumb-region${active ? " is-active" : ""}"
            data-ohp-crumb-region="${esc(reg.key)}"
            style="--rc-border:${esc(reg.meta.border)};"
          >
            <span class="ohp-dot" style="background:${esc(reg.meta.color)};"></span>
            <span>${esc(reg.regionName)}</span>
          </button>
        `;
      })
      .join(`<span class="ohp-crumb-sep">/</span>`);

    containerEl.innerHTML = `
      <div class="ohp-shell">
        <div class="ohp-topbar">
          <div class="ohp-breadcrumb" aria-label="Geography hierarchy breadcrumb">
            <button type="button" class="ohp-crumb-root" data-ohp-crumb-india>India</button>
            <span class="ohp-crumb-sep">→</span>
            <span class="ohp-crumb-regions">${crumbsHtml}</span>
          </div>
          <div class="ohp-summary-actions">
            <span class="ohp-summary-pill" data-ohp-summary>
              <strong>${esc(initialSummary.armedRegions)}/${esc(initialSummary.totalRegions)}</strong> regions · <strong>${esc(initialSummary.armedStates)}/${esc(initialSummary.totalStates)}</strong> states &amp; UTs · <strong>${esc(initialSummary.armedCities)}</strong> cities
            </span>
            <button type="button" class="ohp-btn ohp-btn-gold" data-ohp-select-all>Select All India (${esc(initialSummary.totalStates)})</button>
            <button type="button" class="ohp-btn ohp-btn-ghost" data-ohp-clear-all>Clear All</button>
          </div>
        </div>

        <div class="ohp-search-row">
          <span class="ohp-search-icon">${renderSearchIcon()}</span>
          <input
            type="search"
            class="ohp-search-input"
            data-ohp-search
            value="${esc(ui.searchQuery)}"
            placeholder="Search states, UTs, or major cities..."
            aria-label="Search states, UTs, or major cities"
          />
          <span class="ohp-search-right">
            <button type="button" class="ohp-search-clear" data-ohp-search-clear ${searchActive ? "" : "hidden"}>Clear</button>
          </span>
        </div>

        <div class="ohp-region-grid" data-ohp-region-grid>
          ${buildRegionsHtml(regions, initialSummary, ui, searchActive)}
        </div>

        <div class="ohp-states-wrap" data-ohp-states-wrap>
          ${buildStatesSectionHtml(regions, currentSelected, ui)}
        </div>
      </div>
    `;

    // Bind persistent shell controls
    const indiaBtn = containerEl.querySelector("[data-ohp-crumb-india]");
    if (indiaBtn) {
      indiaBtn.addEventListener("click", () => {
        ui.searchQuery = "";
        const searchInput = containerEl.querySelector("[data-ohp-search]");
        if (searchInput) searchInput.value = "";
        refreshAll();
      });
    }

    containerEl.querySelectorAll("[data-ohp-crumb-region]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rk = btn.getAttribute("data-ohp-crumb-region");
        if (!rk) return;
        ui.activeRegion = rk;
        if (ui.searchQuery.trim()) {
          ui.searchQuery = "";
          const searchInput = containerEl.querySelector("[data-ohp-search]");
          if (searchInput) searchInput.value = "";
        }
        refreshAll();
      });
    });

    const selectAllBtn = containerEl.querySelector("[data-ohp-select-all]");
    if (selectAllBtn) selectAllBtn.addEventListener("click", handleSelectAllIndia);

    const clearAllBtn = containerEl.querySelector("[data-ohp-clear-all]");
    if (clearAllBtn) clearAllBtn.addEventListener("click", handleClearAll);

    const searchInput = containerEl.querySelector("[data-ohp-search]");
    if (searchInput) {
      searchInput.addEventListener("input", () => {
        ui.searchQuery = searchInput.value;
        refreshBody();
      });
    }

    const clearSearchBtn = containerEl.querySelector("[data-ohp-search-clear]");
    if (clearSearchBtn && searchInput) {
      clearSearchBtn.addEventListener("click", () => {
        ui.searchQuery = "";
        searchInput.value = "";
        searchInput.focus();
        refreshBody();
      });
    }

    bindDynamicListeners();
  }

  global.OrbitHierarchyPicker = Object.freeze({
    render,
    mountStyles,
  });
})(window);
