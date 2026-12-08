const state = {
  overview: null,
  selectedRunId: null,
  selectedRun: null,
  activeSubtab: "prospects",
  passcode: localStorage.getItem("orbit_passcode") || "",
};

const KEY_SPECS = [
  { id: "GEMINI_API_KEY", label: "Google Gemini API Key (LLM)", testId: "gemini", placeholder: "AIza...", kind: "password" },
  { id: "GROQ_API_KEY", label: "Groq API Key (LLM)", testId: "groq", placeholder: "gsk_...", kind: "password" },
  { id: "FIRECRAWL_API_KEY", label: "Firecrawl API Key (1,100 credits/mo)", testId: "firecrawl", placeholder: "fc_...", kind: "password" },
  { id: "TAVILY_API_KEY", label: "Tavily API Key", testId: "tavily", placeholder: "tvly-...", kind: "password" },
  { id: "SPIDER_API_KEY", label: "Spider Crawl API Key", testId: "spider", placeholder: "sk-...", kind: "password" },
  { id: "HYPERBROWSER_API_KEY", label: "Hyperbrowser API Key (5,000 credits/mo)", testId: "hyperbrowser", placeholder: "hb_...", kind: "password" },
  { id: "GOOGLE_SERVICE_ACCOUNT_JSON", label: "Google Sheets Service Account JSON", testId: "google_sheets", placeholder: '{"type":"service_account","client_email":...}', kind: "textarea" },
];

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.passcode) headers["X-Orbit-Passcode"] = state.passcode;
  const res = await fetch(path, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

function esc(val) {
  return String(val ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function populateModels() {
  const prov = document.getElementById("run-llm-provider").value;
  const sel = document.getElementById("run-llm-model");
  const models = (state.overview?.supported_models || {})[prov] || [];
  sel.innerHTML = models.map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join("");
}

function renderBanner() {
  const ov = state.overview;
  if (!ov) return;
  const keys = ov.keys || {};
  const llmReady = keys.GEMINI_API_KEY?.configured || keys.GROQ_API_KEY?.configured;
  const webReady = keys.FIRECRAWL_API_KEY?.configured || keys.TAVILY_API_KEY?.configured || keys.SPIDER_API_KEY?.configured;
  const sheetsReady = keys.GOOGLE_SERVICE_ACCOUNT_JSON?.configured;
  document.getElementById("passcode-box").hidden = !ov.auth_required;
  document.getElementById("banner").innerHTML = `
    <div>
      <strong>247 VC</strong> · Target ₹${ov.fund.target_fund_size_inr_crore} Cr · Min Commitment ₹${ov.fund.min_lp_commitment_inr_crore} Cr ·
      <span class="badge ok">Qualification &gt; ₹150 Cr Net Worth / Controlled Net Assets</span>
    </div>
    <div class="actions">
      <span class="badge ${llmReady ? "ok" : "warn"}">LLM (Gemini/Groq): ${llmReady ? "Ready" : "Add Key"}</span>
      <span class="badge ${webReady ? "ok" : "warn"}">Web Search/Crawl: ${webReady ? "Ready" : "Add Key"}</span>
      <span class="badge ${sheetsReady ? "ok" : "warn"}">Google Sheets SA: ${sheetsReady ? "Ready" : "Optional / Unset"}</span>
    </div>
  `;
}

function renderCreditLedger() {
  const ov = state.overview;
  if (!ov) return;
  const providers = ov.credit_ledger?.providers || {};
  const rows = [
    ["Firecrawl", providers.firecrawl],
    ["Hyperbrowser", providers.hyperbrowser],
    ["Tavily", providers.tavily],
    ["Spider Crawl", providers.spider],
  ].map(([name, p]) => {
    const ceil = p?.monthly_ceiling_credits;
    const rem = p?.remaining_allowance_estimate;
    const badge = ceil != null ? `${rem} / ${ceil} remaining` : "No ceiling set";
    return `<div class="run-item"><span>${esc(name)}</span><span class="badge ${ceil != null ? "ok" : "warn"}">${esc(badge)}</span></div>`;
  });
  document.getElementById("credit-summary").innerHTML = rows.join("");
}

function renderKeysGrid() {
  const keys = state.overview?.keys || {};
  const html = KEY_SPECS.map((spec) => {
    const info = keys[spec.id] || { configured: false, masked: "", source: "unset" };
    const inputEl = spec.kind === "textarea"
      ? `<textarea id="inp-${spec.id}" placeholder='${esc(spec.placeholder)}'></textarea>`
      : `<input type="password" id="inp-${spec.id}" placeholder="${esc(spec.placeholder)}" />`;
    return `
      <div class="key-card">
        <div class="key-head">
          <strong>${esc(spec.label)}</strong>
          <span class="badge ${info.configured ? "ok" : "warn"}">${info.configured ? esc(info.masked) : "Not set"}</span>
        </div>
        ${inputEl}
        <div class="actions">
          <button class="btn-sm" onclick="saveOneKey('${spec.id}')">Save</button>
          <button class="btn-sm" onclick="testOneKey('${spec.id}', '${spec.testId}')">Test Key</button>
          <button class="btn-sm btn-danger" onclick="clearOneKey('${spec.id}')">Clear</button>
          <span id="msg-${spec.id}" class="status-msg"></span>
        </div>
      </div>
    `;
  }).join("");
  document.getElementById("keys-grid").innerHTML = html;
}

window.saveOneKey = async (keyId) => {
  const msg = document.getElementById(`msg-${keyId}`);
  const val = document.getElementById(`inp-${keyId}`).value.trim();
  if (!val) { msg.textContent = "Paste a value first."; return; }
  msg.textContent = "Saving...";
  try {
    const res = await api("/api/keys", { method: "POST", body: JSON.stringify({ keys: { [keyId]: val } }) });
    state.overview.keys = res.keys;
    renderBanner();
    renderKeysGrid();
    document.getElementById(`msg-${keyId}`).textContent = "Saved securely.";
  } catch (e) {
    msg.textContent = e.message;
  }
};

window.clearOneKey = async (keyId) => {
  const msg = document.getElementById(`msg-${keyId}`);
  try {
    const res = await api(`/api/keys/${keyId}`, { method: "DELETE" });
    state.overview.keys = res.keys;
    renderBanner();
    renderKeysGrid();
    document.getElementById(`msg-${keyId}`).textContent = "Cleared.";
  } catch (e) {
    msg.textContent = e.message;
  }
};

window.testOneKey = async (keyId, provider) => {
  const msg = document.getElementById(`msg-${keyId}`);
  const val = document.getElementById(`inp-${keyId}`).value.trim() || null;
  msg.textContent = "Testing...";
  try {
    const res = await api("/api/keys/test", { method: "POST", body: JSON.stringify({ provider, api_key: val }) });
    msg.textContent = res.ok ? `OK: ${res.detail}` : `ERR: ${res.detail}`;
  } catch (e) {
    msg.textContent = e.message;
  }
};

async function loadRuns() {
  const data = await api("/api/runs");
  const list = data.runs || [];
  if (!list.length) {
    document.getElementById("runs-list").innerHTML = `<p class="muted">No Orbit runs launched yet.</p>`;
    return;
  }
  document.getElementById("runs-list").innerHTML = list.map((r) => `
    <div class="run-item" onclick="openRun('${esc(r.run_id)}')">
      <div>
        <strong>${esc(r.sector)}</strong> <span class="muted">(${esc(r.run_id)})</span><br />
        <span class="muted">LLM: ${esc(r.llm_provider || "-")} / ${esc(r.llm_model || "-")} · Prospects: ${(r.candidates || []).length}</span>
      </div>
      <span class="badge ${r.status === "completed" ? "ok" : "warn"}">${esc(r.status)}</span>
    </div>
  `).join("");
}

window.openRun = async (runId) => {
  state.selectedRunId = runId;
  switchTab("inspector");
  await refreshInspector();
};

async function refreshInspector() {
  if (!state.selectedRunId) return;
  const run = await api(`/api/runs/${state.selectedRunId}`);
  state.selectedRun = run;
  document.getElementById("insp-title").textContent = `${run.sector} — ${run.run_id}`;
  document.getElementById("insp-meta").textContent = `Status: ${run.status} | LLM: ${run.llm_provider} (${run.llm_model}) | Candidates: ${(run.candidates || []).length} | Contacts: ${(run.contacts || []).length}`;
  document.getElementById("insp-sheet-link").innerHTML = run.spreadsheet_url
    ? `Google Sheet: <a href="${esc(run.spreadsheet_url)}" target="_blank">${esc(run.spreadsheet_url)}</a> (Read-back verified: ${run.publication?.readback_verified})`
    : `No Google Sheet published yet (status: ${esc(run.publication?.status || "pending")}).`;
  renderInspectorSubtab();
}

function renderInspectorSubtab() {
  const run = state.selectedRun;
  if (!run) return;
  const el = document.getElementById("insp-body");
  if (state.activeSubtab === "prospects") {
    const rows = (run.candidates || []).map((p) => `
      <tr>
        <td><strong>${esc(p.priority_assessment?.priority)}</strong><br/><span class="muted">${esc(p.review_status)}</span></td>
        <td><strong>${esc(p.person_or_family)}</strong><br/><span class="muted">${esc(p.business_or_group)}</span></td>
        <td>${esc(p.capital_qualification?.qualification_basis)} (${esc(p.capital_qualification?.financial_metric)}: ${esc(p.capital_qualification?.amount ?? "N/A")} ${esc(p.capital_qualification?.currency)})<br/><span class="muted">${esc(p.capital_qualification?.accounting_basis)} · ${esc(p.capital_qualification?.qualification_status)}</span></td>
        <td>${esc(p.discovery_route)}<br/><span class="muted">${esc(p.regional_connection)}</span></td>
        <td>${esc(p.evidence_confidence)}</td>
      </tr>
    `).join("");
    el.innerHTML = `<div class="table-wrap"><table><thead><tr><th>Priority</th><th>Person / Business</th><th>₹150 Cr Qualification</th><th>Discovery Route</th><th>Confidence</th></tr></thead><tbody>${rows || "<tr><td colspan='5'>No prospects yet.</td></tr>"}</tbody></table></div>`;
  } else if (state.activeSubtab === "contacts") {
    const rows = (run.contacts || []).map((c) => `
      <tr>
        <td>${esc(c.contact_person)}<br/><span class="muted">${esc(c.designation)}</span></td>
        <td><span class="badge ok">${esc(c.contact_type)}</span></td>
        <td>${esc(c.email || "")}<br/>${esc(c.phone || "")}<br/>${esc(c.linkedin || "")}</td>
        <td>${esc(c.relationship_evidence)}</td>
        <td>${esc(c.exact_source)}</td>
      </tr>
    `).join("");
    el.innerHTML = `<div class="table-wrap"><table><thead><tr><th>Contact</th><th>Type</th><th>Channels</th><th>Relationship Evidence</th><th>Source</th></tr></thead><tbody>${rows || "<tr><td colspan='5'>No contacts extracted yet.</td></tr>"}</tbody></table></div>`;
  } else if (state.activeSubtab === "evidence") {
    const rows = (run.claims || []).map((c) => `
      <tr>
        <td>${esc(c.claim_type)}</td>
        <td>${esc(c.field)}: ${esc(c.value)}</td>
        <td>${esc(c.supporting_excerpt)}</td>
        <td>${esc(c.underlying_source_group)}</td>
      </tr>
    `).join("");
    el.innerHTML = `<div class="table-wrap"><table><thead><tr><th>Type</th><th>Claim</th><th>Excerpt</th><th>Source Group</th></tr></thead><tbody>${rows || "<tr><td colspan='4'>No claims yet.</td></tr>"}</tbody></table></div>`;
  } else {
    const covRows = (run.coverage?.regions || []).map((r) => `
      <tr>
        <td>${esc(r.region)} / ${esc(r.state)}</td>
        <td>${esc((r.clusters || []).join(", "))}</td>
        <td>${esc(r.status)}</td>
        <td>Companies: ${r.companies_discovered} | Yield: ${r.incremental_yield}</td>
        <td>${esc((r.access_limitations || []).join("; "))}</td>
      </tr>
    `).join("");
    const taskRows = (run.tasks || []).map((t) => `
      <tr><td>${esc(t.task_id)}</td><td>${esc(t.role)}</td><td>${esc(t.pass_name)}</td><td>${esc(t.status)}</td></tr>
    `).join("");
    el.innerHTML = `
      <h3>Regional Coverage</h3>
      <div class="table-wrap"><table><thead><tr><th>Region / State</th><th>Clusters</th><th>Status</th><th>Metrics</th><th>Limitations</th></tr></thead><tbody>${covRows || "<tr><td colspan='5'>No coverage plan.</td></tr>"}</tbody></table></div>
      <h3 class="mt">Task DAG</h3>
      <div class="table-wrap"><table><thead><tr><th>Task ID</th><th>Role</th><th>Pass</th><th>Status</th></tr></thead><tbody>${taskRows}</tbody></table></div>
    `;
  }
}

function switchTab(name) {
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
}

async function init() {
  document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  document.querySelectorAll(".subtab").forEach((b) => b.addEventListener("click", () => {
    state.activeSubtab = b.dataset.sub;
    document.querySelectorAll(".subtab").forEach((x) => x.classList.toggle("active", x === b));
    renderInspectorSubtab();
  }));
  document.getElementById("run-llm-provider").addEventListener("change", populateModels);
  document.getElementById("refresh-run-btn").addEventListener("click", refreshInspector);
  document.getElementById("save-passcode-btn").addEventListener("click", () => {
    state.passcode = document.getElementById("passcode-input").value;
    localStorage.setItem("orbit_passcode", state.passcode);
    boot();
  });

  document.getElementById("publish-run-btn").addEventListener("click", async () => {
    if (!state.selectedRunId) return;
    try {
      const pub = await api(`/api/runs/${state.selectedRunId}/publish`, { method: "POST" });
      alert(`Published: ${pub.status} | Readback verified: ${pub.readback_verified}`);
      await refreshInspector();
    } catch (e) {
      alert(e.message);
    }
  });

  document.getElementById("new-run-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const statusEl = document.getElementById("launch-status");
    statusEl.textContent = "Launching...";
    try {
      const regions = document.getElementById("run-regions").value.split(",").map((s) => {
        const parts = s.split(":").map((x) => x.trim()).filter(Boolean);
        return parts.length >= 2 ? { region: parts[0], state: parts[1], clusters: parts.slice(2) } : null;
      }).filter(Boolean);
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
          regions,
          execute_immediately: true,
        }),
      });
      statusEl.textContent = `Started ${run.run_id}`;
      await loadRuns();
      await openRun(run.run_id);
    } catch (err) {
      statusEl.textContent = err.message;
    }
  });

  await boot();
}

async function boot() {
  state.overview = await api("/api/overview");
  populateModels();
  renderBanner();
  renderCreditLedger();
  renderKeysGrid();
  await loadRuns();
  const src = await api("/api/sources");
  const rows = Object.values(src.sources || {}).map((s) => `
    <tr><td><strong>${esc(s.source_id)}</strong></td><td>${esc(s.access_state)}</td><td>${esc(s.public_availability)}</td><td>${esc(s.fallback_route)}</td><td>${esc(s.purpose)}</td></tr>
  `).join("");
  document.getElementById("sources-table-wrap").innerHTML = `<table><thead><tr><th>Source</th><th>Access State</th><th>Availability</th><th>Fallback</th><th>Purpose</th></tr></thead><tbody>${rows}</tbody></table>`;
}

init().catch((err) => {
  document.getElementById("banner").innerHTML = `<span class="badge warn">${esc(err.message)}</span>`;
});
