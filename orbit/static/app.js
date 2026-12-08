const state = {
  overview: null,
  runs: [],
  selectedRunId: null,
  selectedRun: null,
  activeSubtab: "prospects",
  passcode: localStorage.getItem("orbit_passcode") || "",
  theme: localStorage.getItem("orbit_theme") || "obsidian",
  pollTimer: null,
  selectedRegions: [
    { region: "West", state: "Maharashtra", clusters: ["Pune-Chakan"] },
    { region: "South", state: "Tamil Nadu", clusters: ["Chennai-Hosur"] },
    { region: "North", state: "Haryana", clusters: ["Manesar-Faridabad"] },
  ],
};

const PRESET_REGIONS = [
  { region: "West", state: "Maharashtra", clusters: ["Pune-Chakan"] },
  { region: "West", state: "Gujarat", clusters: ["Vapi-Ankleshwar"] },
  { region: "South", state: "Tamil Nadu", clusters: ["Chennai-Hosur"] },
  { region: "South", state: "Karnataka", clusters: ["Bengaluru-Peenya"] },
  { region: "North", state: "Haryana", clusters: ["Manesar-Faridabad"] },
  { region: "South", state: "Telangana", clusters: ["Hyderabad"] },
];

const KEY_GROUPS = [
  {
    kicker: "STAGE 01 · REASONING",
    title: "Reasoning LLM Engines (Choose Gemini or Groq)",
    subtitle: "Your team can connect either Google Gemini or Groq (or both) and choose models per run.",
    items: [
      { id: "GEMINI_API_KEY", label: "Google Gemini API Key", testId: "gemini", placeholder: "AIza...", kind: "password", note: "Supports gemini-2.5-flash & gemini-2.5-pro" },
      { id: "GROQ_API_KEY", label: "Groq API Key", testId: "groq", placeholder: "gsk_...", kind: "password", note: "Supports llama-3.3-70b-versatile & qwen-qwq-32b" },
    ],
  },
  {
    kicker: "STAGE 02 · PUBLIC WEB",
    title: "Public Web Discovery & Crawl Providers",
    subtitle: "Requests coalesce in-flight, share run caches across parallel agents, and enforce credit ceilings.",
    items: [
      { id: "FIRECRAWL_API_KEY", label: "Firecrawl API Key", testId: "firecrawl", placeholder: "fc_...", kind: "password", note: "Monthly ceiling: 1,100 credits" },
      { id: "TAVILY_API_KEY", label: "Tavily API Key", testId: "tavily", placeholder: "tvly-...", kind: "password", note: "Targeted web search & extraction" },
      { id: "SPIDER_API_KEY", label: "Spider Crawl API Key", testId: "spider", placeholder: "sk-...", kind: "password", note: "High-speed directory & site crawl" },
      { id: "HYPERBROWSER_API_KEY", label: "Hyperbrowser API Key", testId: "hyperbrowser", placeholder: "hb_...", kind: "password", note: "Monthly ceiling: 5,000 credits" },
    ],
  },
  {
    kicker: "STAGE 03 · PRIVATE SHEETS",
    title: "Google Sheets Cloud Delivery (5-Tab Output + Private Team Share)",
    subtitle: "Service Account JSON creates one new 5-tab sheet per run; Private Team Share Emails grant Writer access ONLY to your team (never public).",
    items: [
      { id: "GOOGLE_SERVICE_ACCOUNT_JSON", label: "Google Sheets Service Account JSON", testId: "google_sheets", placeholder: '{"type":"service_account","client_email":...}', kind: "sa_json", note: "Enable Sheets API v4 + Drive API v3 in Google Cloud" },
      { id: "GOOGLE_SHARE_EMAILS", label: "Private Team Share Emails (comma-separated)", testId: null, placeholder: "analyst@247vc.in, partner@247vc.in", kind: "text", note: "Automatically granted private Writer permission on created sheets" },
    ],
  },
];

const TAB_TITLES = {
  launchpad: ["Launchpad & Runs", "Orchestrate multi-agent India LP scouting across Gemini, Groq, and public-web providers."],
  inspector: ["Run Inspector", "Audit 5-pass execution, >₹150 Cr qualification, separate Contacts, and Google Sheets read-back."],
  connections: ["Connections & Vault", "Fernet-encrypted BYOK credential vault with masked reads and private Drive ACLs."],
  sources: ["Sources & Rules", "Open-web routing table with automatic fallback when login, payment, or CAPTCHA occurs."],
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
    toast("Clipboard access unavailable in this context.", "err");
  }
};

function applyTheme(theme) {
  state.theme = theme;
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("orbit_theme", theme);
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.passcode) headers["X-Orbit-Passcode"] = state.passcode;
  const res = await fetch(path, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

function switchTab(name) {
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
  const [title, sub] = TAB_TITLES[name] || ["Orbit", ""];
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-subtitle").textContent = sub;
}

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
  const models = (state.overview?.supported_models || {})[prov] || [];
  sel.innerHTML = models.map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join("");
}

function renderSidebarReadiness() {
  const keys = state.overview?.keys || {};
  const llmOk = keys.GEMINI_API_KEY?.configured || keys.GROQ_API_KEY?.configured;
  const webOk = keys.FIRECRAWL_API_KEY?.configured || keys.TAVILY_API_KEY?.configured || keys.SPIDER_API_KEY?.configured || keys.HYPERBROWSER_API_KEY?.configured;
  const sheetsOk = keys.GOOGLE_SERVICE_ACCOUNT_JSON?.configured;

  const configuredCount = Object.entries(keys).filter(([k, v]) => !k.startsWith("DEFAULT_") && v?.configured).length;
  document.getElementById("nav-key-count").textContent = String(configuredCount);
  document.getElementById("nav-run-count").textContent = String(state.runs.length);
  document.getElementById("passcode-box").hidden = !state.overview?.auth_required;

  document.getElementById("readiness-list").innerHTML = [
    ["LLM (Gemini / Groq)", llmOk],
    ["Web Discovery APIs", webOk],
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
    <div class="kpi-card">
      <div class="kpi-label"><span>Firecrawl Allowance</span><span class="kpi-pill">${fcPct}%</span></div>
      <div class="kpi-val">${fc.remaining_allowance_estimate} / ${fc.monthly_ceiling_credits}</div>
      <div class="progress-track"><div class="progress-fill" style="width:${fcPct}%"></div></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label"><span>Hyperbrowser Allowance</span><span class="kpi-pill">${hbPct}%</span></div>
      <div class="kpi-val">${hb.remaining_allowance_estimate} / ${hb.monthly_ceiling_credits}</div>
      <div class="progress-track"><div class="progress-fill" style="width:${hbPct}%"></div></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label"><span>Scouting Missions</span><span class="kpi-pill">v2.0.0</span></div>
      <div class="kpi-val">${state.runs.length}</div>
      <div class="muted">1 new 5-tab Sheet per run</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label"><span>Prospects Qualified</span><span class="kpi-pill">&gt;₹150 Cr</span></div>
      <div class="kpi-val">${totalProspects}</div>
      <div class="muted">Verified India LP candidates</div>
    </div>
  `;
}

function renderRegionChips() {
  const all = [...PRESET_REGIONS];
  for (const r of state.selectedRegions) {
    if (!all.some((x) => x.state === r.state && x.region === r.region)) all.push(r);
  }
  document.getElementById("region-chips").innerHTML = all
    .map((r, idx) => {
      const selected = state.selectedRegions.some((s) => s.state === r.state && s.region === r.region);
      return `
        <div class="chip ${selected ? "selected" : ""}" onclick="toggleRegion(${idx})">
          <span class="chip-region">${esc(r.region.toUpperCase())}</span>
          <span>${esc(r.state)} · ${esc((r.clusters || []).join("/"))}</span>
        </div>`;
    })
    .join("");
}

window.toggleRegion = (idx) => {
  const all = [...PRESET_REGIONS];
  for (const r of state.selectedRegions) {
    if (!all.some((x) => x.state === r.state && x.region === r.region)) all.push(r);
  }
  const target = all[idx];
  const existsIdx = state.selectedRegions.findIndex((s) => s.state === target.state && s.region === target.region);
  if (existsIdx >= 0) state.selectedRegions.splice(existsIdx, 1);
  else state.selectedRegions.push(target);
  renderRegionChips();
};

function renderVault() {
  const keys = state.overview?.keys || {};
  document.getElementById("keys-sections").innerHTML = KEY_GROUPS.map(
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
                  <input type="password" id="inp-${item.id}" placeholder="${esc(item.placeholder)}" />
                  <button type="button" class="btn btn-ghost btn-sm" onclick="toggleReveal('${item.id}', this)">Show</button>
                </div>
              `;
            }
            return `
              <div class="key-card">
                <div class="key-head">
                  <strong>${esc(item.label)}</strong>
                  <span class="badge ${info.configured ? "ok" : "warn"}">${info.configured ? esc(info.masked) : "Not set"}</span>
                </div>
                <div class="key-sub">${esc(item.note)}</div>
                ${inputHtml}
                <div class="actions">
                  <button class="btn btn-ghost btn-sm" onclick="saveOneKey('${item.id}')">Save</button>
                  ${item.testId ? `<button class="btn btn-ghost btn-sm" onclick="testOneKey('${item.id}', '${item.testId}')">Test Key</button>` : ""}
                  <button class="btn btn-danger btn-sm" onclick="clearOneKey('${item.id}')">Clear</button>
                  <span id="msg-${item.id}" class="status-msg"></span>
                </div>
              </div>
            `;
          })
          .join("")}
      </div>
    </div>
  `
  ).join("");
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
  const val = document.getElementById(`inp-${keyId}`).value.trim();
  if (!val) { toast("Enter a value before saving.", "err"); return; }
  try {
    const res = await api("/api/keys", { method: "POST", body: JSON.stringify({ keys: { [keyId]: val } }) });
    state.overview.keys = res.keys;
    renderSidebarReadiness();
    renderVault();
    toast(`Saved ${keyId} securely.`);
  } catch (e) {
    toast(e.message, "err");
  }
};

window.clearOneKey = async (keyId) => {
  try {
    const res = await api(`/api/keys/${keyId}`, { method: "DELETE" });
    state.overview.keys = res.keys;
    renderSidebarReadiness();
    renderVault();
    toast(`Cleared ${keyId}.`);
  } catch (e) {
    toast(e.message, "err");
  }
};

window.testOneKey = async (keyId, provider) => {
  const msg = document.getElementById(`msg-${keyId}`);
  const val = document.getElementById(`inp-${keyId}`)?.value.trim() || null;
  msg.textContent = "Testing...";
  try {
    const res = await api("/api/keys/test", { method: "POST", body: JSON.stringify({ provider, api_key: val }) });
    msg.textContent = res.detail;
    toast(res.detail, res.ok ? "ok" : "err");
  } catch (e) {
    msg.textContent = e.message;
    toast(e.message, "err");
  }
};

function renderRunsList() {
  const el = document.getElementById("runs-list");
  if (!state.runs.length) {
    el.innerHTML = `<p class="muted">No scouting missions yet. Pick a preset or compose a sector run on the left.</p>`;
    return;
  }
  el.innerHTML = state.runs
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
}

function stopRunPolling() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
  document.getElementById("insp-live-pill").hidden = true;
}

window.openRun = async (runId) => {
  state.selectedRunId = runId;
  switchTab("inspector");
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
  document.getElementById("insp-meta").textContent = `Status: ${run.status} · LLM: ${run.llm_provider} (${run.llm_model}) · Candidates: ${(run.candidates || []).length} · Contacts: ${(run.contacts || []).length}`;
  renderStepper(run);

  if (run.status === "running" || run.status === "queued") {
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
  if (run.spreadsheet_url) {
    sheetEl.innerHTML = `<span>Google Sheet (Private Team ACL): <a href="${esc(run.spreadsheet_url)}" target="_blank" rel="noopener">${esc(run.spreadsheet_url)}</a></span><span class="badge ${run.publication?.readback_verified ? "ok" : "warn"}">Read-back: ${run.publication?.readback_verified}</span>`;
  } else {
    sheetEl.innerHTML = `<span>Google Sheet: Not published yet (${esc(run.publication?.status || "add Service Account JSON in Vault to publish")})</span><span class="badge gold">5-tab ready</span>`;
  }
  renderInspectorBody();
}

function renderInspectorBody() {
  const run = state.selectedRun;
  if (!run) {
    document.getElementById("insp-body").innerHTML = `<p class="muted">Select a run from Launchpad to view records.</p>`;
    return;
  }
  const el = document.getElementById("insp-body");
  const q = (document.getElementById("insp-search").value || "").toLowerCase();
  const filt = document.getElementById("insp-filter").value;

  if (state.activeSubtab === "prospects") {
    const items = (run.candidates || []).filter((p) => {
      const hay = `${p.person_or_family} ${p.business_or_group} ${p.business_geography}`.toLowerCase();
      if (q && !hay.includes(q)) return false;
      if (filt === "P1") return p.priority_assessment?.priority === "P1";
      if (filt !== "all") return p.review_status === filt;
      return true;
    });
    const rows = items
      .map(
        (p) => `
      <tr class="clickable" onclick="openProspectDrawer('${esc(p.prospect_id)}')">
        <td><span class="badge gold">${esc(p.priority_assessment?.priority)}</span><div class="run-meta-line">${esc(p.review_status)}</div></td>
        <td><strong>${esc(p.person_or_family)}</strong><div class="run-meta-line">${esc(p.business_or_group)}</div></td>
        <td>${esc(p.capital_qualification?.qualification_basis)}<div class="run-meta-line">${esc(p.capital_qualification?.financial_metric)}: ${esc(p.capital_qualification?.amount ?? "N/A")} ${esc(p.capital_qualification?.currency)} (${esc(p.capital_qualification?.accounting_basis)})</div></td>
        <td>${esc(p.discovery_route)}<div class="run-meta-line">${esc(p.regional_connection)}</div></td>
        <td><span class="badge ${p.evidence_confidence === "High" ? "ok" : "warn"}">${esc(p.evidence_confidence)}</span></td>
      </tr>
    `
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
        <td>
          ${c.email ? `<button class="copy-pill" onclick="copyText('${esc(c.email)}', 'Email')">${esc(c.email)}</button>` : ""}
          ${c.phone ? `<button class="copy-pill" onclick="copyText('${esc(c.phone)}', 'Phone')">${esc(c.phone)}</button>` : ""}
          ${c.linkedin ? `<button class="copy-pill" onclick="copyText('${esc(c.linkedin)}', 'LinkedIn')">LinkedIn</button>` : ""}
        </td>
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
              ${c.email ? `<button class="copy-pill" onclick="copyText('${esc(c.email)}', 'Email')">${esc(c.email)}</button>` : ""}
              ${c.phone ? `<button class="copy-pill" onclick="copyText('${esc(c.phone)}', 'Phone')">${esc(c.phone)}</button>` : ""}
              ${c.linkedin ? `<button class="copy-pill" onclick="copyText('${esc(c.linkedin)}', 'LinkedIn')">LinkedIn</button>` : ""}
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

async function boot() {
  state.overview = await api("/api/overview");
  const runsRes = await api("/api/runs");
  state.runs = runsRes.runs || [];
  populateModels();
  renderSidebarReadiness();
  renderKpis();
  renderRegionChips();
  renderRunsList();
  renderVault();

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

  document.getElementById("theme-toggle-btn").addEventListener("click", () => {
    applyTheme(state.theme === "obsidian" ? "ivory" : "obsidian");
  });

  document.querySelectorAll(".nav-btn").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  document.getElementById("quick-keys-btn").addEventListener("click", () => switchTab("connections"));
  document.getElementById("drawer-close").addEventListener("click", closeDrawer);
  document.getElementById("drawer-backdrop").addEventListener("click", closeDrawer);

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeDrawer();
    if (e.key === "/" && document.activeElement?.tagName !== "INPUT" && document.activeElement?.tagName !== "TEXTAREA") {
      const search = document.getElementById("insp-search");
      if (search && document.getElementById("tab-inspector").classList.contains("active")) {
        e.preventDefault();
        search.focus();
      }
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
      await openRun(run.run_id);
    } catch (err) {
      statusEl.textContent = err.message;
      toast(err.message, "err");
    }
  });

  await boot();
}

init().catch((err) => toast(err.message, "err"));
