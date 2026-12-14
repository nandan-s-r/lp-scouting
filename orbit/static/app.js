const FALLBACK_MODELS = {
  gemini: ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
  groq: ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "qwen-qwq-32b", "mixtral-8x7b-32768"],
};

const state = {
  overview: null,
  runs: [],
  selectedRunId: null,
  selectedRun: null,
  activeSubtab: "prospects",
  passcode: localStorage.getItem("orbit_passcode") || "",
  theme: localStorage.getItem("orbit_theme") || "obsidian",
  introDismissed: false,
  pollTimer: null,
  selectedRegions: [
    { region: "West India", state: "Maharashtra", clusters: ["Mumbai", "Pune", "Chakan"] },
    { region: "South India", state: "Tamil Nadu", clusters: ["Chennai", "Hosur", "Coimbatore"] },
    { region: "North India", state: "Haryana", clusters: ["Gurugram", "Manesar", "Faridabad"] },
  ],
};

const PRESET_REGIONS = [
  { region: "West India", state: "Maharashtra", clusters: ["Mumbai", "Pune", "Chakan"] },
  { region: "West India", state: "Gujarat", clusters: ["Ahmedabad", "Vapi", "Ankleshwar", "Rajkot"] },
  { region: "South India", state: "Tamil Nadu", clusters: ["Chennai", "Hosur", "Coimbatore"] },
  { region: "South India", state: "Karnataka", clusters: ["Bengaluru", "Peenya"] },
  { region: "North India", state: "Haryana", clusters: ["Gurugram", "Manesar", "Faridabad"] },
  { region: "South India", state: "Telangana", clusters: ["Hyderabad", "Genome Valley"] },
];

const KEY_GROUPS = [
  {
    kicker: "STAGE 01 · REASONING",
    title: "Reasoning LLM Engines (Choose Gemini or Groq)",
    subtitle: "Connect Google Gemini or Groq (or both) and choose models per mission.",
    items: [
      { id: "GEMINI_API_KEY", label: "Google Gemini API Key", testId: "gemini", placeholder: "AIza...", kind: "password", note: "Supports gemini-2.5-flash & gemini-2.5-pro" },
      { id: "GROQ_API_KEY", label: "Groq API Key", testId: "groq", placeholder: "gsk_...", kind: "password", note: "Supports llama-3.3-70b-versatile & qwen-qwq-32b" },
    ],
  },
  {
    kicker: "STAGE 02 · PUBLIC WEB",
    title: "Public Web Discovery & Crawl Providers",
    subtitle: "In-flight requests coalesce across parallel agents and respect monthly credit ceilings.",
    items: [
      { id: "FIRECRAWL_API_KEY", label: "Firecrawl API Key", testId: "firecrawl", placeholder: "fc_...", kind: "password", note: "Monthly ceiling: 1,100 credits" },
      { id: "TAVILY_API_KEY", label: "Tavily API Key", testId: "tavily", placeholder: "tvly-...", kind: "password", note: "Targeted web search & extraction" },
      { id: "SPIDER_API_KEY", label: "Spider Crawl API Key", testId: "spider", placeholder: "sk-...", kind: "password", note: "High-speed directory & site crawl" },
      { id: "HYPERBROWSER_API_KEY", label: "Hyperbrowser API Key", testId: "hyperbrowser", placeholder: "hb_...", kind: "password", note: "Monthly ceiling: 5,000 credits" },
    ],
  },
  {
    kicker: "STAGE 03 · CONTACT ENRICHMENT",
    title: "Contact Scraping & Enrichment (Apollo · SignalHire · ContactOut · Lusha)",
    subtitle: "Automatically scrapes verified emails and direct phone numbers for discovered promoters and decision makers.",
    items: [
      { id: "APOLLO_API_KEY", label: "Apollo.io API Key", testId: "apollo", placeholder: "ap_...", kind: "password", note: "Auto-scrapes verified work/personal emails & direct numbers via /people/match" },
      { id: "SIGNALHIRE_API_KEY", label: "SignalHire API Key", testId: "signalhire", placeholder: "sh_...", kind: "password", note: "Auto-scrapes candidate emails & mobile numbers via SignalHire REST API" },
      { id: "CONTACTOUT_API_KEY", label: "ContactOut API Key", testId: "contactout", placeholder: "co_...", kind: "password", note: "Auto-scrapes LinkedIn emails & phone numbers via ContactOut API" },
      { id: "LUSHA_API_KEY", label: "Lusha API Key", testId: "lusha", placeholder: "lu_...", kind: "password", note: "Auto-scrapes B2B emails & direct dials via Lusha v3 enrich" },
    ],
  },
  {
    kicker: "STAGE 04 · PRIVATE SHEETS",
    title: "Google Sheets Cloud Delivery (5-Tab Output + Private Team Share)",
    subtitle: "Service Account JSON creates one new 5-tab sheet per run; Private Team Share Emails grant Writer access ONLY to your team (never public).",
    items: [
      { id: "GOOGLE_SERVICE_ACCOUNT_JSON", label: "Google Sheets Service Account JSON", testId: "google_sheets", placeholder: '{"type":"service_account","client_email":...}', kind: "sa_json", note: "Enable Sheets API v4 + Drive API v3 in Google Cloud" },
      { id: "GOOGLE_SHARE_EMAILS", label: "Private Team Share Emails (comma-separated)", testId: null, placeholder: "analyst@247vc.in, partner@247vc.in", kind: "text", note: "Automatically granted private Writer permission on created sheets" },
    ],
  },
];

const TAB_TITLES = {
  overview: ["Command Center", "Real-time orbital view of India LP scouting clusters, provider budgets, and multi-agent pipelines."],
  launchpad: ["Launchpad & Runs", "Compose parallel India LP missions across Gemini, Groq, and regional manufacturing clusters."],
  inspector: ["Run Inspector", "Audit 5-pass execution, >₹150 Cr qualification, separate Contacts, and Google Sheets read-back."],
  connections: ["API & Team Vault", "Fernet-encrypted BYOK credential vault with masked reads and private Drive ACLs."],
  sources: ["Policy & Sources", "Interactive ₹150 Cr qualification rule checker and open-web fallback routing table."],
};

function esc(val) {
  return String(val ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function toast(msg, type = "ok") {
  const stack = document.getElementById("toast-stack");
  const node = document.createElement("div");
  node.className = `toast ${type}`;
  node.textContent = msg;
  stack.appendChild(node);
  setTimeout(() => node.remove(), 4200);
}

window.copyText = async (value, label = "Copied") => {
  if (!value) return;
  try {
    await navigator.clipboard.writeText(value);
    toast(`${label}: ${value}`);
  } catch {
    toast("Clipboard access unavailable in this browser context.", "err");
  }
};

function applyTheme(theme) {
  state.theme = theme;
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("orbit_theme", theme);
}

/* AMBIENT CONSTELLATION CANVAS */
function initStarfield() {
  const canvas = document.getElementById("orbit-starfield");
  if (!canvas || !canvas.getContext) return;
  const ctx = canvas.getContext("2d");
  const nodes = Array.from({ length: 34 }, (_, i) => ({
    x: Math.random() * window.innerWidth,
    y: Math.random() * window.innerHeight,
    vx: (Math.random() - 0.5) * 0.25,
    vy: (Math.random() - 0.5) * 0.25,
    r: 1.1 + (i % 3) * 0.55,
    gold: i % 3 === 0,
  }));

  function resize() {
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
  }
  resize();
  window.addEventListener("resize", resize);

  function frame() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      a.x += a.vx;
      a.y += a.vy;
      if (a.x < 0 || a.x > canvas.width) a.vx *= -1;
      if (a.y < 0 || a.y > canvas.height) a.vy *= -1;

      ctx.beginPath();
      ctx.arc(a.x, a.y, a.r, 0, Math.PI * 2);
      ctx.fillStyle = a.gold ? "rgba(255,255,255,0.28)" : "rgba(161,161,170,0.16)";
      ctx.fill();

      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        const dx = a.x - b.x;
        const dy = a.y - b.y;
        const d2 = dx * dx + dy * dy;
        if (d2 < 24000) {
          ctx.beginPath();
          ctx.moveTo(a.x, a.y);
          ctx.lineTo(b.x, b.y);
          ctx.strokeStyle = `rgba(255,255,255,${(1 - d2 / 24000) * 0.055})`;
          ctx.lineWidth = 0.7;
          ctx.stroke();
        }
      }
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.passcode) headers["X-Orbit-Passcode"] = state.passcode;
  const res = await fetch(path, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401) {
    document.getElementById("passcode-box").hidden = false;
    document.getElementById("unlock-overlay").hidden = false;
    throw new Error(data.detail || "Team passcode required to unlock Orbit.");
  }
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

window.switchTab = (name) => {
  if (name !== "inspector") stopRunPolling();
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
  const [title, sub] = TAB_TITLES[name] || ["Orbit", ""];
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-subtitle").textContent = sub;
  window.scrollTo({ top: 0, behavior: "smooth" });
  window.OrbitMotion?.updateSlidingIndicator?.("#nav-tabs", ".nav-btn.active");
};

window.quickScoutCorridor = (region, stateName, cluster) => {
  if (!state.selectedRegions.some((r) => r.state === stateName)) {
    state.selectedRegions.push({ region, state: stateName, clusters: [cluster] });
  }
  renderRegionChips();
  window.switchTab("launchpad");
  document.getElementById("run-sector")?.focus();
  toast(`Focused corridor: ${stateName} (${cluster})`);
};

function syncLlmProviderUi(provider) {
  const sel = document.getElementById("run-llm-provider");
  sel.value = provider;
  document.querySelectorAll("#llm-provider-cards .llm-card").forEach((c) => {
    c.classList.toggle("active", c.dataset.provider === provider);
  });
  populateModels();
}

function populateModels() {
  const prov = document.getElementById("run-llm-provider").value;
  const sel = document.getElementById("run-llm-model");
  const models = (state.overview?.supported_models || FALLBACK_MODELS)[prov] || [];
  sel.innerHTML = models.map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join("");
}

function ringSvg(pct, color = "var(--gold)") {
  const r = 18;
  const c = 2 * Math.PI * r;
  const clamped = Math.max(0, Math.min(100, pct));
  const offset = c - (clamped / 100) * c;
  return `
    <div class="kpi-ring">
      <svg width="46" height="46" viewBox="0 0 46 46">
        <circle cx="23" cy="23" r="${r}" stroke="var(--border)" stroke-width="4" fill="none" />
        <circle class="kpi-ring-arc" cx="23" cy="23" r="${r}" stroke="${color}" stroke-width="4" fill="none" stroke-linecap="round"
          stroke-dasharray="${c.toFixed(1)}" style="--ring-circumference:${c.toFixed(1)};--ring-target:${offset.toFixed(1)};stroke-dashoffset:${offset.toFixed(1)};" />
      </svg>
      <span class="kpi-ring-pct">${clamped}%</span>
    </div>
  `;
}

function renderSidebarReadiness() {
  const keys = state.overview?.keys || {};
  const llmOk = Boolean(keys.GEMINI_API_KEY?.configured || keys.GROQ_API_KEY?.configured);
  const webOk = Boolean(keys.FIRECRAWL_API_KEY?.configured || keys.TAVILY_API_KEY?.configured || keys.SPIDER_API_KEY?.configured || keys.HYPERBROWSER_API_KEY?.configured);
  const enrichOk = Boolean(keys.APOLLO_API_KEY?.configured || keys.SIGNALHIRE_API_KEY?.configured || keys.CONTACTOUT_API_KEY?.configured || keys.LUSHA_API_KEY?.configured);
  const sheetsOk = Boolean(keys.GOOGLE_SERVICE_ACCOUNT_JSON?.configured);

  const configuredCount = Object.entries(keys).filter(([k, v]) => !k.startsWith("DEFAULT_") && v?.configured).length;
  document.getElementById("nav-key-count").textContent = String(configuredCount);
  document.getElementById("nav-run-count").textContent = String(state.runs.length);
  document.getElementById("passcode-box").hidden = !state.overview?.auth_required;

  document.getElementById("readiness-list").innerHTML = [
    ["LLM (Gemini / Groq)", llmOk],
    ["Web Discovery APIs", webOk],
    ["Contact Enrichers", enrichOk],
    ["Google Sheets SA", sheetsOk],
  ]
    .map(
      ([label, ok]) =>
        `<div class="ready-row"><span><span class="dot ${ok ? "ok" : "warn"}"></span>${esc(label)}</span><span>${ok ? "Ready" : "Unset"}</span></div>`
    )
    .join("");
}

function renderKpis() {
  const providers = state.overview?.credit_ledger?.providers || {};
  const fc = providers.firecrawl || { remaining_allowance_estimate: 1100, monthly_ceiling_credits: 1100 };
  const hb = providers.hyperbrowser || { remaining_allowance_estimate: 5000, monthly_ceiling_credits: 5000 };
  const fcPct = Math.round(((fc.remaining_allowance_estimate || 0) / Math.max(1, fc.monthly_ceiling_credits || 1100)) * 100);
  const hbPct = Math.round(((hb.remaining_allowance_estimate || 0) / Math.max(1, hb.monthly_ceiling_credits || 5000)) * 100);
  const totalProspects = state.runs.reduce((acc, r) => acc + (r.candidates || []).length, 0);

  document.getElementById("kpi-grid").innerHTML = `
    <div class="kpi-card" data-spotlight data-tilt>
      <div class="kpi-info">
        <div class="kpi-label">Firecrawl Allowance</div>
        <div class="kpi-val"><span data-count-up="${fc.remaining_allowance_estimate}">${fc.remaining_allowance_estimate}</span> / ${fc.monthly_ceiling_credits}</div>
        <div class="muted">Shared run cache enabled</div>
      </div>
      ${ringSvg(fcPct, "var(--gold)")}
    </div>
    <div class="kpi-card" data-spotlight data-tilt>
      <div class="kpi-info">
        <div class="kpi-label">Hyperbrowser Allowance</div>
        <div class="kpi-val"><span data-count-up="${hb.remaining_allowance_estimate}">${hb.remaining_allowance_estimate}</span> / ${hb.monthly_ceiling_credits}</div>
        <div class="muted">Monthly scraping quota</div>
      </div>
      ${ringSvg(hbPct, "var(--cyan)")}
    </div>
    <div class="kpi-card" data-spotlight data-tilt>
      <div class="kpi-info">
        <div class="kpi-label">Scouting Missions</div>
        <div class="kpi-val"><span data-count-up="${state.runs.length}">${state.runs.length}</span></div>
        <div class="muted">1 new 5-tab Sheet per run</div>
      </div>
      ${ringSvg(Math.min(100, Math.max(12, state.runs.length * 20)), "var(--green)")}
    </div>
    <div class="kpi-card" data-spotlight data-tilt>
      <div class="kpi-info">
        <div class="kpi-label">Prospects Qualified</div>
        <div class="kpi-val"><span data-count-up="${totalProspects}">${totalProspects}</span></div>
        <div class="muted">&gt;₹150 Cr verified threshold</div>
      </div>
      ${ringSvg(Math.min(100, Math.max(15, totalProspects * 10)), "var(--gold)")}
    </div>
  `;
  window.OrbitMotion?.rebindDynamic?.(document.getElementById("kpi-grid"));
}

function canonRegion(r) {
  const s = String(r || "").trim().toLowerCase();
  if (s.startsWith("north")) return "North India";
  if (s.startsWith("south")) return "South India";
  if (s.startsWith("west")) return "West India";
  if (s.startsWith("east")) return "East India";
  return String(r || "").trim();
}

function renderScenesUI() {
  const tickerEl = document.getElementById("telemetry-ticker");
  const matrixEl = document.getElementById("overview-corridor-matrix");
  const mapEl = document.getElementById("overview-india-map");
  const fcRem = state.overview?.credit_ledger?.providers?.firecrawl?.remaining_allowance_estimate ?? 1100;
  const totalProspects = state.runs.reduce((acc, r) => acc + (r.candidates || []).length, 0);

  if (tickerEl && window.OrbitScenes?.renderTelemetryTicker) {
    window.OrbitScenes.renderTelemetryTicker(tickerEl, {
      activeRuns: state.runs.length,
      verifiedProspects: totalProspects,
      creditsRemaining: fcRem,
    });
  }
  if (mapEl && window.OrbitIndiaMap?.render) {
    window.OrbitIndiaMap.render(mapEl, state.selectedRegions, {
      onToggleCity: (citySpec) => {
        const regName = canonRegion(citySpec.region);
        const stLower = citySpec.state.toLowerCase();
        const idx = state.selectedRegions.findIndex(
          (s) => s.state.toLowerCase() === stLower || stLower.includes(s.state.toLowerCase())
        );
        let clusters = Array.isArray(citySpec.clusters) && citySpec.clusters.length ? citySpec.clusters : [];
        if (!clusters.length) {
          const jur = state.overview?.geography_tree?.regions?.[regName]?.jurisdictions || {};
          const match = Object.values(jur).find((j) => String(j.name || "").toLowerCase() === stLower);
          clusters = match?.cities?.length ? [...match.cities] : [citySpec.state];
        }
        let added = false;
        if (idx >= 0) {
          state.selectedRegions.splice(idx, 1);
        } else {
          state.selectedRegions.push({
            region: regName,
            state: citySpec.state,
            clusters,
          });
          added = true;
        }
        renderRegionChips();
        renderScenesUI();
        toast(`${added ? "Armed" : "Disarmed"} ${citySpec.state} (${clusters.slice(0, 3).join(", ")}${clusters.length > 3 ? "…" : ""})`);
      },
      onStageRegion: (regionKey, citiesInRegion) => {
        let addedCount = 0;
        const regName = canonRegion(regionKey);
        citiesInRegion.forEach((c) => {
          const st = c.state.split("/")[0].trim();
          const exists = state.selectedRegions.some((s) => s.state.toLowerCase() === st.toLowerCase());
          if (!exists) {
            state.selectedRegions.push({ region: regName, state: st, clusters: [c.label] });
            addedCount += 1;
          }
        });
        renderRegionChips();
        renderScenesUI();
        toast(addedCount ? `Staged ${addedCount} states in ${regName}.` : `${regName} corridors already armed.`);
      },
      onLaunch: () => {
        window.switchTab("launchpad");
        document.getElementById("run-sector")?.focus();
      },
    });
    window.OrbitMotion?.rebindDynamic?.(mapEl);
  }
  if (matrixEl && window.OrbitScenes?.renderCorridorMatrix) {
    window.OrbitScenes.renderCorridorMatrix(matrixEl, state.selectedRegions, (corridor, selected) => {
      const regName = canonRegion(corridor.region);
      const idx = state.selectedRegions.findIndex((s) => s.state.toLowerCase() === corridor.state.toLowerCase());
      if (selected && idx < 0) {
        state.selectedRegions.push({ region: regName, state: corridor.state, clusters: corridor.clusters });
      } else if (!selected && idx >= 0) {
        state.selectedRegions.splice(idx, 1);
      }
      renderRegionChips();
      renderScenesUI();
      toast(`${selected ? "Staged" : "Removed"} corridor: ${corridor.state} (${corridor.clusters.join(", ")})`);
    });
    window.OrbitMotion?.rebindDynamic?.(matrixEl);
  }
}

function renderBudgetMeter() {
  const box = document.getElementById("budget-meter-box");
  if (!box) return;
  const maxC = Number(document.getElementById("run-max-credits")?.value || 120);
  const fcRem = state.overview?.credit_ledger?.providers?.firecrawl?.remaining_allowance_estimate ?? 1100;
  const pct = Math.min(100, Math.round((maxC / Math.max(1, fcRem)) * 100));
  box.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;">
      <span>Run Credit Allocation vs. Remaining Monthly Firecrawl Pool (${fcRem} cr)</span>
      <strong style="font-family:var(--mono);color:var(--gold);">${maxC} cr (${pct}%)</strong>
    </div>
    <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
  `;
}

function renderRegionChips() {
  const all = [...PRESET_REGIONS];
  for (const r of state.selectedRegions) {
    if (!all.some((x) => x.state === r.state)) all.push(r);
  }
  document.getElementById("region-chips").innerHTML = all
    .map((r, idx) => {
      const activeEntry = state.selectedRegions.find((s) => s.state === r.state);
      const selected = Boolean(activeEntry);
      const citiesLabel = (activeEntry?.clusters || r.clusters || []).slice(0, 3).join(", ");
      const extraCount = Math.max(0, (activeEntry?.clusters || r.clusters || []).length - 3);
      return `
        <div class="chip ${selected ? "selected" : ""}" onclick="toggleRegion(${idx})">
          <span class="chip-region">${esc(String(r.region || "").replace(" India", "").toUpperCase())}</span>
          <span>${esc(r.state)} · ${esc(citiesLabel)}${extraCount ? ` +${extraCount}` : ""}</span>
        </div>`;
    })
    .join("");
  renderHierarchyPicker();
}

function renderHierarchyPicker() {
  const mount = document.getElementById("hierarchy-picker-mount");
  if (!mount || !window.OrbitHierarchyPicker?.render) return;
  window.OrbitHierarchyPicker.render(
    mount,
    state.overview?.geography_tree || null,
    state.selectedRegions,
    (nextSelected) => {
      state.selectedRegions = Array.isArray(nextSelected) ? nextSelected : [];
      renderRegionChips();
      renderScenesUI();
    }
  );
}

window.toggleRegion = (idx) => {
  const all = [...PRESET_REGIONS];
  for (const r of state.selectedRegions) {
    if (!all.some((x) => x.state === r.state)) all.push(r);
  }
  const target = all[idx];
  const existsIdx = state.selectedRegions.findIndex((s) => s.state === target.state);
  if (existsIdx >= 0) state.selectedRegions.splice(existsIdx, 1);
  else state.selectedRegions.push({ ...target, region: canonRegion(target.region) });
  renderRegionChips();
  renderScenesUI();
};

function renderVault(preserveDrafts = true) {
  const wrap = document.getElementById("keys-sections");
  const draftValues = {};
  const draftMsgs = {};
  if (preserveDrafts && wrap) {
    wrap.querySelectorAll("[id^='inp-']").forEach((el) => {
      if (el.value) draftValues[el.id] = el.value;
    });
    wrap.querySelectorAll("[id^='msg-']").forEach((el) => {
      if (el.textContent) draftMsgs[el.id] = el.textContent;
    });
  }
  const keys = state.overview?.keys || {};
  wrap.innerHTML = KEY_GROUPS.map(
    (grp) => `
    <div class="card card-elevated">
      <div class="card-kicker">${esc(grp.kicker)}</div>
      <h2>${esc(grp.title)}</h2>
      <p class="muted">${esc(grp.subtitle)}</p>
      <div class="keys-grid">
        ${grp.items
          .map((item) => {
            const info = keys[item.id] || { configured: false, masked: "", source: "unset" };
            let inputHtml = "";
            if (item.kind === "sa_json") {
              inputHtml = `
                <textarea id="inp-${item.id}" placeholder='${esc(item.placeholder)}'></textarea>
                <div class="dropzone" id="drop-${item.id}" onclick="document.getElementById('file-${item.id}').click()" ondragover="handleJsonDragOver(event, '${item.id}')" ondragleave="handleJsonDragLeave('${item.id}')" ondrop="handleJsonDrop(event, '${item.id}')">
                  Drop Service Account <strong>.json</strong> file here, or click to browse
                  <input type="file" id="file-${item.id}" accept=".json,application/json" hidden onchange="loadSaFile(event, '${item.id}')" />
                </div>
              `;
            } else if (item.kind === "text") {
              inputHtml = `<input type="text" id="inp-${item.id}" placeholder="${esc(item.placeholder)}" value="${info.configured ? esc(info.masked) : ""}" />`;
            } else {
              inputHtml = `
                <div class="secret-input-row">
                  <input type="password" id="inp-${item.id}" autocomplete="new-password" placeholder="${esc(item.placeholder)}" />
                  <button type="button" class="btn btn-ghost btn-sm" onclick="toggleReveal('${item.id}', this)">Show</button>
                </div>
              `;
            }
            return `
              <form class="key-card" data-spotlight onsubmit="return false;">
                <div class="key-head">
                  <strong>${esc(item.label)}</strong>
                  <span class="badge ${info.configured ? "ok" : "warn"}">${info.configured ? esc(info.masked) : "Not set"}</span>
                </div>
                <div class="key-sub">${esc(item.note)}</div>
                ${inputHtml}
                <div class="actions">
                  <button type="button" class="btn btn-ghost btn-sm" onclick="saveOneKey('${item.id}')">Save</button>
                  ${item.testId ? `<button type="button" class="btn btn-ghost btn-sm" onclick="testOneKey('${item.id}', '${item.testId}')">Test Key</button>` : ""}
                  <button type="button" class="btn btn-danger btn-sm" onclick="clearOneKey('${item.id}')">Clear</button>
                  <span id="msg-${item.id}" class="status-msg"></span>
                </div>
              </form>
            `;
          })
          .join("")}
      </div>
    </div>
  `
  ).join("");
  if (preserveDrafts) {
    Object.entries(draftValues).forEach(([id, v]) => {
      const el = document.getElementById(id);
      if (el && !el.value) el.value = v;
    });
    Object.entries(draftMsgs).forEach(([id, text]) => {
      const el = document.getElementById(id);
      if (el && !el.textContent) el.textContent = text;
    });
  }
}

window.toggleReveal = (keyId, btn) => {
  const inp = document.getElementById(`inp-${keyId}`);
  if (!inp) return;
  const isPw = inp.type === "password";
  inp.type = isPw ? "text" : "password";
  btn.textContent = isPw ? "Hide" : "Show";
};

function readJsonFileInto(file, keyId) {
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    document.getElementById(`inp-${keyId}`).value = String(reader.result || "");
    toast(`Loaded ${file.name} — click Save to encrypt into Orbit Vault.`);
  };
  reader.readAsText(file);
}

window.loadSaFile = (event, keyId) => readJsonFileInto(event.target.files?.[0], keyId);
window.handleJsonDragOver = (event, keyId) => {
  event.preventDefault();
  document.getElementById(`drop-${keyId}`)?.classList.add("drag");
};
window.handleJsonDragLeave = (keyId) => {
  document.getElementById(`drop-${keyId}`)?.classList.remove("drag");
};
window.handleJsonDrop = (event, keyId) => {
  event.preventDefault();
  document.getElementById(`drop-${keyId}`)?.classList.remove("drag");
  readJsonFileInto(event.dataTransfer?.files?.[0], keyId);
};

window.saveOneKey = async (keyId) => {
  const inp = document.getElementById(`inp-${keyId}`);
  const val = inp?.value.trim() || "";
  if (!val) { toast("Enter a value before saving.", "err"); return; }
  try {
    const res = await api("/api/keys", { method: "POST", body: JSON.stringify({ keys: { [keyId]: val } }) });
    state.overview = { ...(state.overview || {}), keys: res.keys };
    if (inp) inp.value = "";
    renderSidebarReadiness();
    renderVault();
    const msgEl = document.getElementById(`msg-${keyId}`);
    if (msgEl) msgEl.textContent = "Saved.";
    toast(`Saved ${keyId} securely.`);
  } catch (e) {
    toast(e.message, "err");
  }
};

window.clearOneKey = async (keyId) => {
  try {
    const res = await api(`/api/keys/${keyId}`, { method: "DELETE" });
    state.overview = { ...(state.overview || {}), keys: res.keys };
    renderSidebarReadiness();
    renderVault();
    toast(`Cleared ${keyId}.`);
  } catch (e) {
    toast(e.message, "err");
  }
};

window.testOneKey = async (keyId, provider) => {
  const msg = document.getElementById(`msg-${keyId}`);
  const inp = document.getElementById(`inp-${keyId}`);
  const val = inp?.value.trim() || null;
  msg.textContent = "Verifying...";
  try {
    const res = await api("/api/keys/test", { method: "POST", body: JSON.stringify({ provider, api_key: val }) });
    if (res.ok && val) {
      const saved = await api("/api/keys", { method: "POST", body: JSON.stringify({ keys: { [keyId]: val } }) });
      state.overview = { ...(state.overview || {}), keys: saved.keys };
      if (inp) inp.value = "";
      renderSidebarReadiness();
      renderVault();
      const updatedMsg = document.getElementById(`msg-${keyId}`);
      if (updatedMsg) updatedMsg.textContent = `${res.detail} Saved.`;
      toast(`${res.detail} Saved securely.`, "ok");
      return;
    }
    msg.textContent = res.detail;
    toast(res.detail, res.ok ? "ok" : "err");
  } catch (e) {
    msg.textContent = e.message;
    toast(e.message, "err");
  }
};

function renderRunsList() {
  const renderHtml = (runs) =>
    runs
      .map(
        (r) => `
        <div class="run-item" onclick="openRun('${esc(r.run_id)}')">
          <div>
            <strong>${esc(r.sector)}</strong>
            <div class="run-meta-line">${esc(r.run_id)} · ${esc(r.llm_provider || "-")}/${esc(r.llm_model || "-")} · ${(r.candidates || []).length} prospects</div>
          </div>
          <span class="badge ${r.status === "completed" ? "ok" : r.status === "failed" ? "warn" : "info"}">${esc(r.status)}</span>
        </div>
      `
      )
      .join("");

  const empty = `<p class="muted">No scouting missions yet. Launch a sector mission in Launchpad to begin.</p>`;
  const el = document.getElementById("runs-list");
  if (el) el.innerHTML = state.runs.length ? renderHtml(state.runs) : empty;

  const preview = document.getElementById("overview-runs-preview");
  if (preview) preview.innerHTML = state.runs.length ? renderHtml(state.runs.slice(0, 4)) : empty;
}

function stopRunPolling() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
  const pill = document.getElementById("insp-live-pill");
  if (pill) pill.hidden = true;
}

window.openRun = async (runId) => {
  state.selectedRunId = runId;
  window.switchTab("inspector");
  await refreshInspector();
};

function renderStepper(run) {
  const tasks = run?.tasks || [];
  const statusOf = (tid) => tasks.find((t) => t.task_id === tid)?.status || "queued";
  const steps = [
    ["Pass 0", "Intake & Plan", statusOf("task_01_plan")],
    ["Pass 1", "Discovery", statusOf("task_02_discovery_coord")],
    ["Pass 2", "Resolution", statusOf("task_03_entity_resolution")],
    ["Pass 3", "Enrichment", statusOf("task_04_evidence_coord")],
    ["Pass 4", "Verify & Critic", statusOf("task_06_independent_critic")],
    ["Pass 5", "Sheets + Readback", statusOf("task_08_sheets_publish")],
  ];
  document.getElementById("insp-stepper").innerHTML = steps
    .map(([num, name, st]) => {
      const cls = st === "completed" ? "done" : st === "running" ? "active" : st === "needs_review" || st === "failed" ? "warn" : "";
      return `<div class="step-node ${cls}"><div class="step-num">${esc(num)} · ${esc(st)}</div><div class="step-name">${esc(name)}</div></div>`;
    })
    .join("");
}

async function refreshInspector() {
  if (!state.selectedRunId) return;
  const run = await api(`/api/runs/${state.selectedRunId}`);
  state.selectedRun = run;
  document.getElementById("insp-kicker").textContent = `RUN DOSSIER · ${run.run_id}`;
  document.getElementById("insp-title").textContent = `${run.sector}`;
  document.getElementById("insp-meta").textContent = `Status: ${run.status} · LLM: ${run.llm_provider} (${run.llm_model}) · Candidates: ${(run.candidates || []).length} · Contacts: ${(run.contacts || []).length}${run.error ? ` · Error: ${run.error}` : ""}`;
  renderStepper(run);

  const isRunning = run.status === "queued" || String(run.status || "").startsWith("running");
  if (isRunning) {
    document.getElementById("insp-live-pill").hidden = false;
    if (!state.pollTimer) {
      state.pollTimer = setInterval(() => {
        refreshInspector().catch(() => stopRunPolling());
      }, 2500);
    }
  } else {
    stopRunPolling();
  }

  const sheetEl = document.getElementById("insp-sheet-link");
  const regCounts = run.publication?.regional_tabs_written;
  const regSummary = regCounts
    ? `North (${regCounts.North ?? 0}) · East (${regCounts.East ?? 0}) · South (${regCounts.South ?? 0}) · West (${regCounts.West ?? 0})`
    : "North · East · South · West split";
  if (run.spreadsheet_url) {
    sheetEl.innerHTML = `<span>Google Sheet (Private Team ACL): <a href="${esc(run.spreadsheet_url)}" target="_blank" rel="noopener">${esc(run.spreadsheet_url)}</a></span><div style="display:flex;gap:6px;flex-wrap:wrap;"><span class="badge info">${esc(regSummary)}</span><span class="badge ${run.publication?.readback_verified ? "ok" : "warn"}">Read-back: ${run.publication?.readback_verified}</span></div>`;
  } else {
    sheetEl.innerHTML = `<span>Google Sheet: Not published yet (${esc(run.publication?.status || "add Service Account JSON in Vault to publish")})</span><span class="badge gold">${esc(regSummary)}</span>`;
  }
  renderInspectorBody();
}

function renderContactChannels(c) {
  const emails = [...new Set([...(Array.isArray(c.all_emails) ? c.all_emails : []), ...(c.email ? [c.email] : [])].filter(Boolean))];
  const phones = [...new Set([...(Array.isArray(c.all_phones) ? c.all_phones : []), ...(c.phone ? [c.phone] : [])].filter(Boolean))];
  const sources = Array.isArray(c.enrichment_sources) ? c.enrichment_sources.filter(Boolean) : [];
  const pills = [
    ...emails.map((em) => `<button class="copy-pill" onclick="copyText('${esc(em)}', 'Email')">${esc(em)}</button>`),
    ...phones.map((ph) => `<button class="copy-pill" onclick="copyText('${esc(ph)}', 'Phone')">${esc(ph)}</button>`),
    ...(c.linkedin ? [`<button class="copy-pill" onclick="copyText('${esc(c.linkedin)}', 'LinkedIn')">LinkedIn</button>`] : []),
  ].join("");
  const badges = sources.map((src) => `<span class="badge info">${esc(src)}</span>`).join(" ");
  return `${pills}${badges ? `<div style="margin-top:4px;">${badges}</div>` : ""}`;
}

function renderInspectorBody() {
  const run = state.selectedRun;
  if (!run) {
    document.getElementById("insp-body").innerHTML = `<p class="muted">Select a run from Command Center or Launchpad to view records.</p>`;
    return;
  }
  const el = document.getElementById("insp-body");
  const q = (document.getElementById("insp-search").value || "").toLowerCase();
  const filt = document.getElementById("insp-filter").value;

  if (state.activeSubtab === "prospects") {
    const items = (run.candidates || [])
      .filter((p) => {
        const hay = `${p.person_or_family} ${p.business_or_group} ${p.business_geography}`.toLowerCase();
        if (q && !hay.includes(q)) return false;
        if (filt === "P1") return p.priority_assessment?.priority === "P1";
        if (filt !== "all") return p.review_status === filt;
        return true;
      })
      .slice()
      .sort((a, b) => (a.priority_assessment?.rank ?? 999999) - (b.priority_assessment?.rank ?? 999999));
    const rows = items
      .map(
        (p) => {
          const pa = p.priority_assessment || {};
          const rankTxt = pa.rank ? `#${pa.rank} · ` : "";
          const scoreTxt = typeof pa.score === "number" ? ` (${pa.score}/100)` : "";
          return `
      <tr class="clickable" onclick="openProspectDrawer('${esc(p.prospect_id)}')">
        <td><span class="badge gold">${esc(rankTxt)}${esc(pa.priority || "P2")}${esc(scoreTxt)}</span><div class="run-meta-line">${esc(p.review_status)}</div></td>
        <td><strong>${esc(p.person_or_family)}</strong><div class="run-meta-line">${esc(p.business_or_group)}</div></td>
        <td>${esc(p.capital_qualification?.qualification_basis)}<div class="run-meta-line">${esc(p.capital_qualification?.financial_metric)}: ${esc(p.capital_qualification?.amount ?? "N/A")} ${esc(p.capital_qualification?.currency)} (${esc(p.capital_qualification?.accounting_basis)})</div></td>
        <td>${esc(p.discovery_route)}<div class="run-meta-line">${esc(p.regional_connection)}</div></td>
        <td><span class="badge ${p.evidence_confidence === "High" ? "ok" : "warn"}">${esc(p.evidence_confidence)}</span></td>
      </tr>
    `;
        }
      )
      .join("");
    el.innerHTML = `<div class="table-wrap"><table><thead><tr><th>Priority</th><th>Person / Business</th><th>₹150 Cr Qualification</th><th>Discovery Route</th><th>Confidence</th></tr></thead><tbody>${rows || "<tr><td colspan='5'>No matching prospects.</td></tr>"}</tbody></table></div>`;
  } else if (state.activeSubtab === "contacts") {
    const rows = (run.contacts || [])
      .map(
        (c) => `
      <tr>
        <td><strong>${esc(c.contact_person)}</strong><div class="run-meta-line">${esc(c.designation)}</div></td>
        <td><span class="badge ok">${esc(c.contact_type)}</span></td>
        <td>${renderContactChannels(c)}</td>
        <td>${esc(c.relationship_evidence)}</td>
        <td>${esc(c.exact_source)}</td>
      </tr>
    `
      )
      .join("");
    el.innerHTML = `<div class="table-wrap"><table><thead><tr><th>Contact</th><th>Type</th><th>Channels (click to copy)</th><th>Relationship Evidence</th><th>Source</th></tr></thead><tbody>${rows || "<tr><td colspan='5'>No contacts extracted yet.</td></tr>"}</tbody></table></div>`;
  } else if (state.activeSubtab === "evidence") {
    const rows = (run.claims || [])
      .map(
        (c) => `
      <tr>
        <td><span class="badge info">${esc(c.claim_type)}</span></td>
        <td><strong>${esc(c.field)}</strong>: ${esc(c.value)}</td>
        <td>${esc(c.supporting_excerpt)}</td>
        <td>${esc(c.underlying_source_group)}</td>
      </tr>
    `
      )
      .join("");
    el.innerHTML = `<div class="table-wrap"><table><thead><tr><th>Type</th><th>Claim</th><th>Excerpt</th><th>Source Group</th></tr></thead><tbody>${rows || "<tr><td colspan='4'>No claims yet.</td></tr>"}</tbody></table></div>`;
  } else {
    const covRows = (run.coverage?.regions || [])
      .map(
        (r) => `
      <tr>
        <td>${esc(r.region)} / ${esc(r.state)}</td>
        <td>${esc((r.clusters || []).join(", "))}</td>
        <td><span class="badge info">${esc(r.status)}</span></td>
        <td>Companies: ${r.companies_discovered} · Yield: ${r.incremental_yield}</td>
        <td>${esc((r.access_limitations || []).join("; "))}</td>
      </tr>
    `
      )
      .join("");
    const taskRows = (run.tasks || []).map((t) => `<tr><td>${esc(t.task_id)}</td><td>${esc(t.role)}</td><td>${esc(t.pass_name)}</td><td><span class="badge info">${esc(t.status)}</span></td></tr>`).join("");
    el.innerHTML = `
      <h3>State &amp; Cluster Coverage</h3>
      <div class="table-wrap"><table><thead><tr><th>Region / State</th><th>Clusters</th><th>Status</th><th>Yield</th><th>Access Limitations</th></tr></thead><tbody>${covRows || "<tr><td colspan='5'>No coverage plan.</td></tr>"}</tbody></table></div>
      <h3 class="mt">Task Execution Graph</h3>
      <div class="table-wrap"><table><thead><tr><th>Task ID</th><th>Role</th><th>Pass</th><th>Status</th></tr></thead><tbody>${taskRows}</tbody></table></div>
    `;
  }
}

window.openProspectDrawer = (prospectId) => {
  const run = state.selectedRun;
  if (!run) return;
  const p = (run.candidates || []).find((x) => x.prospect_id === prospectId);
  if (!p) return;
  const contacts = (run.contacts || []).filter((c) => c.prospect_id === prospectId);
  const claims = (run.claims || []).filter((c) => c.prospect_id === prospectId || (p.claim_ids || []).includes(c.claim_id));
  const cq = p.capital_qualification || {};

  document.getElementById("drawer-kicker").textContent = `${p.prospect_id} · ${p.review_status} · ${p.priority_assessment?.priority || ""}`;
  document.getElementById("drawer-title").textContent = `${p.person_or_family} — ${p.business_or_group}`;
  document.getElementById("drawer-body").innerHTML = `
    <div class="detail-box">
      <h4>₹150 Crore Capital Qualification</h4>
      <div class="detail-kv">
        <span>Basis</span><strong>${esc(cq.qualification_basis)} (${esc(cq.qualification_status)})</strong>
        <span>Metric</span><div>${esc(cq.financial_metric)} (${esc(cq.accounting_basis)})</div>
        <span>Amount</span><strong>${esc(cq.amount ?? "Not verified")} ${esc(cq.currency)}</strong>
        <span>Ownership</span><div>${esc(cq.ownership_or_control_evidence)}</div>
        <span>Limitations</span><div>${esc(cq.limitations)}</div>
      </div>
    </div>
    <div class="detail-box">
      <h4>Discovery &amp; Visibility</h4>
      <div class="detail-kv">
        <span>Route</span><div>${esc(p.discovery_route)}</div>
        <span>Region</span><div>${esc(p.regional_connection)}</div>
        <span>Visibility</span><div>${esc(p.visibility_assessment)} — ${esc(p.visibility_assessment_basis)}</div>
        <span>Liquidity</span><div>${esc(p.liquidity_evidence)}</div>
        <span>Investing</span><div>${esc(p.investment_activity)}</div>
      </div>
    </div>
    <div class="detail-box">
      <h4>Contacts (${contacts.length})</h4>
      ${contacts
        .map(
          (c) => `
          <div style="margin-bottom:10px;">
            <strong>${esc(c.contact_person)}</strong> (${esc(c.designation)}) <span class="badge ok">${esc(c.contact_type)}</span>
            <div style="margin:5px 0;">
              ${renderContactChannels(c)}
            </div>
            <div class="muted">${esc(c.relationship_evidence)}</div>
          </div>`
        )
        .join("") || "<p class='muted'>No contacts verified yet.</p>"}
    </div>
    <div class="detail-box">
      <h4>Evidence Claims (${claims.length})</h4>
      ${claims.map((c) => `<div style="margin-bottom:8px;"><span class="badge info">${esc(c.claim_type)}</span> <strong>${esc(c.field)}</strong>: ${esc(c.value)}<div class="muted">${esc(c.supporting_excerpt)}</div></div>`).join("") || "<p class='muted'>No claims linked.</p>"}
    </div>
  `;
  document.getElementById("drawer-backdrop").hidden = false;
  document.getElementById("prospect-drawer").hidden = false;
};

function closeDrawer() {
  document.getElementById("drawer-backdrop").hidden = true;
  document.getElementById("prospect-drawer").hidden = true;
}

function evaluateRuleSimulator() {
  const metric = document.getElementById("sim-metric")?.value || "net_worth";
  const amt = Number(document.getElementById("sim-amount")?.value || 0);
  const res = document.getElementById("sim-result");
  if (!res) return;

  if (metric === "revenue" || metric === "valuation") {
    res.innerHTML = `<span class="badge warn">REJECTED PROXY</span> <div class="mt-sm">Policy v2.0.0 strictly forbids substituting ${metric} (${amt} Cr) for Net Worth or Controlled Company Net Assets.</div>`;
    return;
  }
  if (amt > 150) {
    res.innerHTML = `<span class="badge ok">QUALIFIED LP (&gt;₹150 Cr)</span> <div class="mt-sm">₹${amt} Cr ${metric.replace(/_/g, " ")} clears the 247 VC minimum capital threshold.</div>`;
  } else {
    res.innerHTML = `<span class="badge warn">NEEDS REVIEW (≤₹150 Cr)</span> <div class="mt-sm">₹${amt} Cr does not exceed ₹150 Cr; route to Needs Review unless verified family net worth clears threshold.</div>`;
  }
}

async function boot() {
  // Always render baseline UI first so nothing looks blank
  populateModels();
  renderSidebarReadiness();
  renderKpis();
  renderScenesUI();
  renderBudgetMeter();
  renderRegionChips();
  renderRunsList();
  renderVault();
  evaluateRuleSimulator();
  window.OrbitMotion?.rebindDynamic?.();

  const authInfo = await fetch("/api/auth/status", {
    headers: state.passcode ? { "X-Orbit-Passcode": state.passcode } : {},
  })
    .then((r) => r.json())
    .catch(() => ({ auth_required: false, unlocked: true }));

  document.getElementById("passcode-box").hidden = !authInfo.auth_required;
  if (authInfo.auth_required && !authInfo.unlocked) {
    if (!state.introDismissed) {
      document.getElementById("entry-landing").hidden = false;
      document.getElementById("unlock-overlay").hidden = true;
    } else {
      document.getElementById("entry-landing").hidden = true;
      document.getElementById("unlock-overlay").hidden = false;
      document.getElementById("unlock-input")?.focus();
    }
    return;
  }
  document.getElementById("entry-landing").hidden = true;
  document.getElementById("unlock-overlay").hidden = true;

  state.overview = await api("/api/overview");
  const runsRes = await api("/api/runs");
  state.runs = runsRes.runs || [];
  populateModels();
  renderSidebarReadiness();
  renderKpis();
  renderScenesUI();
  renderBudgetMeter();
  renderRegionChips();
  renderRunsList();
  renderVault();
  window.OrbitMotion?.rebindDynamic?.();

  const src = await api("/api/sources");
  const rows = Object.values(src.sources || {})
    .map(
      (s) => `
    <tr><td><strong>${esc(s.source_id)}</strong></td><td><span class="badge info">${esc(s.access_state)}</span></td><td>${esc(s.public_availability)}</td><td>${esc(s.fallback_route)}</td><td>${esc(s.purpose)}</td></tr>
  `
    )
    .join("");
  document.getElementById("sources-table-wrap").innerHTML = `<div class="table-wrap"><table><thead><tr><th>Source</th><th>Access State</th><th>Availability</th><th>Fallback</th><th>Purpose</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

async function init() {
  applyTheme(state.theme);
  initStarfield();
  window.OrbitScenes?.mountTooltipSystem?.();
  window.OrbitMotion?.initAll?.();

  document.getElementById("theme-toggle-btn").addEventListener("click", () => {
    applyTheme(state.theme === "obsidian" ? "ivory" : "obsidian");
  });

  document.querySelectorAll(".nav-btn").forEach((b) => b.addEventListener("click", () => window.switchTab(b.dataset.tab)));
  document.getElementById("quick-keys-btn").addEventListener("click", () => window.switchTab("connections"));
  document.getElementById("top-new-run-btn").addEventListener("click", () => window.switchTab("launchpad"));
  document.getElementById("hero-launch-btn").addEventListener("click", () => window.switchTab("launchpad"));
  document.getElementById("hero-vault-btn").addEventListener("click", () => window.switchTab("connections"));
  document.getElementById("drawer-close").addEventListener("click", closeDrawer);
  document.getElementById("drawer-backdrop").addEventListener("click", closeDrawer);

  document.getElementById("unlock-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const overlay = document.getElementById("unlock-overlay");
    const card = overlay?.querySelector(".unlock-card");
    const btn = document.getElementById("unlock-submit-btn");
    const errEl = document.getElementById("unlock-error");
    errEl.textContent = "";
    card?.classList.remove("is-shake");
    state.passcode = document.getElementById("unlock-input").value;
    localStorage.setItem("orbit_passcode", state.passcode);
    if (btn) btn.textContent = "Verifying…";
    try {
      const authRes = await fetch("/api/auth/status", {
        headers: state.passcode ? { "X-Orbit-Passcode": state.passcode } : {},
      }).then((r) => r.json());
      if (authRes.auth_required && !authRes.unlocked) {
        if (btn) btn.textContent = "Unlock Workspace →";
        errEl.textContent = "Invalid passcode.";
        void card?.offsetWidth;
        card?.classList.add("is-shake");
        document.getElementById("unlock-input")?.select();
        return;
      }
      if (btn) btn.textContent = "Access Granted";
      overlay?.classList.add("is-unlocking");
      setTimeout(async () => {
        overlay?.classList.remove("is-unlocking");
        await boot();
        toast("Orbit workspace unlocked.");
      }, 260);
    } catch (err) {
      if (btn) btn.textContent = "Unlock Workspace →";
      errEl.textContent = err.message;
      card?.classList.add("is-shake");
    }
  });

  document.getElementById("enter-orbit-btn").addEventListener("click", () => {
    const landing = document.getElementById("entry-landing");
    if (!landing || landing.hidden) return;
    state.introDismissed = true;
    landing.classList.add("is-exiting");
    setTimeout(() => {
      landing.hidden = true;
      landing.classList.remove("is-exiting");
      document.getElementById("unlock-overlay").hidden = false;
      document.getElementById("unlock-input")?.focus();
    }, 280);
  });

  document.addEventListener("keydown", (e) => {
    const landing = document.getElementById("entry-landing");
    if (e.key === "Enter" && landing && !landing.hidden) {
      e.preventDefault();
      document.getElementById("enter-orbit-btn")?.click();
      return;
    }
    if (e.key === "Escape") closeDrawer();
    const inField = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
    if (inField) return;
    const map = { "1": "overview", "2": "launchpad", "3": "inspector", "4": "connections", "5": "sources" };
    if (map[e.key]) window.switchTab(map[e.key]);
    if (e.key === "/" && document.getElementById("tab-inspector").classList.contains("active")) {
      e.preventDefault();
      document.getElementById("insp-search")?.focus();
    }
  });

  document.querySelectorAll("#sector-presets .preset-pill").forEach((btn) =>
    btn.addEventListener("click", () => {
      document.getElementById("run-sector").value = btn.dataset.sector || "";
      document.getElementById("run-target-group").value = btn.dataset.group || "";
      toast(`Loaded preset: ${btn.dataset.sector}`);
    })
  );

  document.querySelectorAll("#llm-provider-cards .llm-card").forEach((card) =>
    card.addEventListener("click", () => syncLlmProviderUi(card.dataset.provider))
  );

  document.querySelectorAll(".subtab").forEach((b) =>
    b.addEventListener("click", () => {
      state.activeSubtab = b.dataset.sub;
      document.querySelectorAll(".subtab").forEach((x) => x.classList.toggle("active", x === b));
      renderInspectorBody();
    })
  );
  document.getElementById("run-llm-provider").addEventListener("change", (e) => syncLlmProviderUi(e.target.value));
  document.getElementById("run-max-credits").addEventListener("input", renderBudgetMeter);
  document.getElementById("sim-metric").addEventListener("change", evaluateRuleSimulator);
  document.getElementById("sim-amount").addEventListener("input", evaluateRuleSimulator);
  document.getElementById("insp-search").addEventListener("input", renderInspectorBody);
  document.getElementById("insp-filter").addEventListener("change", renderInspectorBody);
  document.getElementById("refresh-run-btn").addEventListener("click", refreshInspector);
  document.getElementById("refresh-runs-list-btn").addEventListener("click", boot);

  document.getElementById("add-region-btn").addEventListener("click", () => {
    const raw = document.getElementById("custom-region-input").value.trim();
    const parts = raw.split(":").map((x) => x.trim()).filter(Boolean);
    if (parts.length < 2) {
      toast("Use Region:State:Cluster format (e.g. East:Odisha:Rourkela).", "err");
      return;
    }
    state.selectedRegions.push({ region: parts[0], state: parts[1], clusters: parts.slice(2).length ? parts.slice(2) : [parts[1]] });
    document.getElementById("custom-region-input").value = "";
    renderRegionChips();
  });

  document.getElementById("save-passcode-btn").addEventListener("click", () => {
    state.passcode = document.getElementById("passcode-input").value;
    localStorage.setItem("orbit_passcode", state.passcode);
    boot().then(() => toast("Workspace unlocked.")).catch((e) => toast(e.message, "err"));
  });

  document.getElementById("enrich-contacts-btn").addEventListener("click", async (e) => {
    if (!state.selectedRunId) {
      toast("Select a run first.", "err");
      return;
    }
    const btn = e.currentTarget;
    const prevLabel = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Scraping...";
    try {
      const res = await api(`/api/runs/${state.selectedRunId}/enrich-contacts`, { method: "POST" });
      const numOf = (val) => (Array.isArray(val) ? val.length : Number(val || 0));
      const contactsCount = numOf(res.contacts_enriched ?? res.enriched_contacts ?? res.enriched_count ?? res.enriched ?? res.contacts);
      const emailsCount = numOf(res.emails_found ?? res.emails_added ?? res.emails_count ?? res.emails);
      const phonesCount = numOf(res.phones_found ?? res.phones_added ?? res.phones_count ?? res.phones);
      toast(`Enriched ${contactsCount} contacts / ${emailsCount} emails / ${phonesCount} phones`);
      state.activeSubtab = "contacts";
      document.querySelectorAll(".subtab").forEach((x) => x.classList.toggle("active", x.dataset.sub === "contacts"));
      await refreshInspector();
    } catch (err) {
      toast(err.message, "err");
    } finally {
      btn.disabled = false;
      btn.textContent = prevLabel;
    }
  });

  document.getElementById("publish-run-btn").addEventListener("click", async () => {
    if (!state.selectedRunId) return;
    try {
      const pub = await api(`/api/runs/${state.selectedRunId}/publish`, { method: "POST" });
      toast(`Published: ${pub.status} (Read-back verified: ${pub.readback_verified})`);
      await refreshInspector();
    } catch (e) {
      toast(e.message, "err");
    }
  });

  document.getElementById("new-run-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const statusEl = document.getElementById("launch-status");
    statusEl.textContent = "Launching...";
    try {
      const run = await api("/api/runs", {
        method: "POST",
        body: JSON.stringify({
          sector: document.getElementById("run-sector").value.trim(),
          target_group: document.getElementById("run-target-group").value.trim() || null,
          prompt: document.getElementById("run-prompt").value.trim() || null,
          llm_provider: document.getElementById("run-llm-provider").value,
          llm_model: document.getElementById("run-llm-model").value,
          max_credits: Number(document.getElementById("run-max-credits").value),
          max_searches: Number(document.getElementById("run-max-searches").value),
          max_pages: Number(document.getElementById("run-max-pages").value),
          regions: state.selectedRegions,
          execute_immediately: true,
        }),
      });
      statusEl.textContent = "";
      toast(`Launched ${run.run_id}`);
      await boot();
      await window.openRun(run.run_id);
    } catch (err) {
      statusEl.textContent = err.message;
      toast(err.message, "err");
    }
  });

  await boot();
}

init().catch((err) => toast(err.message, "err"));
