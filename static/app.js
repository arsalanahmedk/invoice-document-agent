"use strict";
const $ = (s) => document.querySelector(s);
const state = { docs: [], metrics: null, filter: "all", search: "", selected: null };

const esc = (v) => String(v ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (v, cur) => v == null ? "—" :
  `${cur ? cur + " " : ""}${Number(v).toLocaleString("en-US",
    { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const pct = (v) => v == null ? "—" : `${(v * 100).toFixed(1)}%`;
const statusLabel = { auto_approved: "Auto-approved", exception: "Exception",
                      approved: "Approved", rejected: "Rejected" };

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.hidden = false;
  requestAnimationFrame(() => t.classList.add("is-show"));
  setTimeout(() => { t.classList.remove("is-show"); setTimeout(() => t.hidden = true, 220); }, 3400);
}

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

async function refresh(selectId) {
  const [metrics, docs] = await Promise.all([
    api("/api/metrics"), api("/api/documents")]);
  state.metrics = metrics;
  state.docs = docs.documents;
  renderMetrics();
  renderDocs();
  if (selectId) await selectDoc(selectId);
  else if (state.selected) await selectDoc(state.selected, true);
}

function renderMetrics() {
  const m = state.metrics;
  $("#m-stp").textContent = pct(m.straight_through_rate);
  $("#m-stp-bar").style.width = `${m.straight_through_rate * 100}%`;
  $("#m-stp-sub").textContent =
    `${m.auto_approved} of ${m.total_documents} auto-approved, no human touch`;
  $("#m-acc").textContent = pct(m.sample_field_accuracy);
  $("#m-acc-bar").style.width = `${(m.sample_field_accuracy || 0) * 100}%`;
  $("#m-time").textContent = m.avg_processing_ms < 1000
    ? `${m.avg_processing_ms.toFixed(1)} ms` : `${(m.avg_processing_ms / 1000).toFixed(2)} s`;
  $("#m-value").textContent = money(m.approved_value);
  $("#m-value-sub").textContent =
    `${m.auto_approved + m.approved} approved · ${m.exceptions} in queue · ${m.rejected} rejected`;
  $("#nav-doc-count").textContent = m.total_documents;
  $("#nav-exc-count").textContent = m.exceptions;
  const reasons = Object.entries(m.exceptions_by_reason || {});
  $("#reason-strip").innerHTML = reasons.length
    ? reasons.map(([code, n]) =>
        `<span class="reason-chip">${esc(code)} × ${n}</span>`).join("")
    : "";
}

function visibleDocs() {
  return state.docs.filter((d) => {
    if (state.filter !== "all" && d.status !== state.filter) return false;
    if (!state.search) return true;
    const hay = [d.fields.vendor, d.fields.invoice_no, d.fields.po_reference,
                 d.filename, d.status].join(" ").toLowerCase();
    return hay.includes(state.search);
  });
}

function renderDocs() {
  const docs = visibleDocs();
  $("#doc-empty").hidden = docs.length > 0;
  $("#doc-list").innerHTML = docs.map((d) => {
    const f = d.fields;
    return `<li><button class="doc ${d.id === state.selected ? "is-selected" : ""}"
        data-doc="${esc(d.id)}" type="button">
      <span>
        <span class="doc-vendor">${esc(f.vendor || "Unknown vendor")}</span>
        <span class="doc-meta" style="display:block">${esc(f.invoice_no || "no invoice no")} ·
          ${esc(f.po_reference || "no PO")} · ${esc(f.issue_date || "")} ·
          ${d.processing_ms} ms</span>
      </span>
      <span class="doc-side">
        <span class="doc-amount">${money(f.total, f.currency)}</span>
        <span class="chip chip--${esc(d.status)}">${statusLabel[d.status] || esc(d.status)}</span>
      </span>
      ${d.issues.length ? `<span class="doc-issues">${d.issues.map((i) =>
        `<span class="issue-tag">${esc(i.code)}</span>`).join("")}</span>` : ""}
    </button></li>`;
  }).join("");
  document.querySelectorAll("[data-doc]").forEach((el) =>
    el.addEventListener("click", () => selectDoc(el.dataset.doc)));
}

const FIELD_ROWS = [
  ["vendor", "Vendor"], ["invoice_no", "Invoice no"], ["issue_date", "Issue date"],
  ["due_date", "Due date"], ["po_reference", "PO reference"], ["currency", "Currency"],
  ["subtotal", "Subtotal", "money"], ["tax", "Tax", "money"],
  ["tax_rate", "Tax rate", "rate"], ["total", "Total", "money"],
];

async function selectDoc(id, keepScroll) {
  state.selected = id;
  renderDocs();
  const d = await api(`/api/documents/${encodeURIComponent(id)}`);
  const f = d.fields;
  const issueFields = new Set(d.issues.map((i) => i.field));
  const fieldRows = FIELD_ROWS.map(([key, label, kind]) => {
    let v = f[key];
    if (kind === "money") v = money(v, f.currency);
    else if (kind === "rate") v = v == null ? "—" : `${v}%`;
    else v = v ?? "—";
    const conf = d.confidence[key];
    return `<div class="field ${issueFields.has(key) ? "is-issue" : ""}">
      <span class="field-name">${label}</span>
      <span class="field-value">${esc(v)}${conf != null && conf > 0
        ? `<span class="conf">${Math.round(conf * 100)}%</span>` : ""}</span></div>`;
  }).join("");
  const items = (f.line_items || []).length ? `
    <table class="items"><thead><tr><th>Item</th><th>Qty</th><th>Unit</th><th>Amount</th></tr></thead>
    <tbody>${f.line_items.map((i) => `<tr><td>${esc(i.description)}</td>
      <td>${esc(i.quantity)}</td><td>${money(i.unit_price)}</td>
      <td>${money(i.amount)}</td></tr>`).join("")}</tbody></table>` : "";

  const correctable = ["vendor", "invoice_no", "po_reference", "subtotal", "tax", "total"];
  const correction = d.status === "exception" ? `
    <div class="correct">
      <h3>Reviewer correction</h3>
      <p>Fix the fields, re-validate, then approve — or reject the document outright.
         Every action is written to the audit trail.</p>
      <div class="correct-grid">
        ${correctable.map((k) => `<label>${k.replace("_", " ")}
          <input data-correct="${k}" value="${esc(f[k] ?? "")}"></label>`).join("")}
      </div>
      <div class="correct-actions">
        <button class="btn btn--danger" id="reject-btn" type="button">Reject</button>
        <button class="btn btn--ghost" id="approve-anyway-btn" type="button">Approve as-is</button>
        <button class="btn btn--ok" id="correct-btn" type="button">Save correction &amp; re-validate</button>
      </div>
    </div>` : "";

  $("#detail-empty").hidden = true;
  const detail = $("#detail");
  detail.hidden = false;
  detail.innerHTML = `
    <div class="detail-head">
      <div class="detail-head-row">
        <div>
          <h2>${esc(f.vendor || "Unknown vendor")}</h2>
          <p class="detail-sub">${esc(f.invoice_no || "")} · ${esc(d.filename)} ·
            extracted via ${esc(d.method)} · ${d.processing_ms} ms</p>
        </div>
        <div>
          <p class="detail-total">${money(f.total, f.currency)}</p>
          <span class="chip chip--${esc(d.status)}">${statusLabel[d.status]}</span>
        </div>
      </div>
    </div>
    ${d.issues.length ? `<div class="issues"><h3>Why this needs a human</h3>
      <ul>${d.issues.map((i) =>
        `<li><code>${esc(i.code)}</code> ${esc(i.message)}</li>`).join("")}</ul></div>` : ""}
    <div class="detail-grid">
      <div class="detail-col"><h3>Extracted fields</h3>${fieldRows}${items}</div>
      <div class="detail-col"><h3>Source document</h3>
        <div class="source">${esc(d.source_text)}</div></div>
    </div>
    ${correction}
    <div class="audit"><h3>Audit trail</h3>
      <ol class="audit-list">${d.audit.map((a) => `<li>
        <span class="audit-event">${esc(a.event.replace(/_/g, " "))}</span>
        <span class="audit-meta"> · ${esc(a.actor)} · ${esc(a.ts.replace("T", " ").replace("+00:00", " UTC"))}</span>
        <p class="audit-detail">${esc(a.detail)}</p></li>`).join("")}</ol>
    </div>`;

  const numeric = new Set(["subtotal", "tax", "total"]);
  const correctBtn = $("#correct-btn");
  if (correctBtn) correctBtn.addEventListener("click", async () => {
    const corrections = {};
    document.querySelectorAll("[data-correct]").forEach((input) => {
      const key = input.dataset.correct;
      let v = input.value.trim();
      if (numeric.has(key)) v = v === "" ? null : Number(v);
      if (v !== "" && v !== f[key]) corrections[key] = v;
    });
    try {
      const updated = await api(`/api/documents/${encodeURIComponent(id)}/correct`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ corrections }) });
      toast(updated.status === "approved"
        ? "Correction accepted — document approved."
        : `Still ${updated.issues.length} issue(s) open.`);
      await refresh(id);
    } catch (e) { toast(e.message); }
  });
  const decide = async (decision) => {
    try {
      await api(`/api/documents/${encodeURIComponent(id)}/decision`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision }) });
      toast(`Document ${decision}.`);
      await refresh(id);
    } catch (e) { toast(e.message); }
  };
  const rejectBtn = $("#reject-btn");
  if (rejectBtn) rejectBtn.addEventListener("click", () => decide("rejected"));
  const approveBtn = $("#approve-anyway-btn");
  if (approveBtn) approveBtn.addEventListener("click", () => decide("approved"));
  if (!keepScroll && window.innerWidth <= 1100)
    $("#detail-panel").scrollIntoView({ behavior: "smooth", block: "start" });
}

/* filters, nav, search */
document.querySelectorAll(".tab").forEach((tab) =>
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("is-active"));
    tab.classList.add("is-active");
    state.filter = tab.dataset.filter;
    renderDocs();
  }));
document.querySelectorAll(".nav-item").forEach((item) =>
  item.addEventListener("click", () => {
    document.querySelectorAll(".nav-item").forEach((n) => n.classList.remove("is-active"));
    item.classList.add("is-active");
    const view = item.dataset.view;
    if (view === "settings") {
      $("#settings-panel").scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    const filter = view === "exceptions" ? "exception" : "all";
    document.querySelector(`.tab[data-filter="${filter}"]`).click();
    $("#docs-title").textContent = view === "exceptions" ? "Exception queue" : "Documents";
    const target = view === "audit" ? $("#detail-panel") : $("#documents-panel");
    target.scrollIntoView({ behavior: "smooth", block: "start" });
  }));
$("#search").addEventListener("input", (e) => {
  state.search = e.target.value.trim().toLowerCase();
  renderDocs();
});

/* upload + paste */
async function uploadFile(file) {
  const form = new FormData();
  form.append("file", file);
  try {
    const doc = await api("/api/documents/upload", { method: "POST", body: form });
    toast(doc.status === "auto_approved"
      ? "Invoice auto-approved — all checks passed."
      : `Queued for review: ${doc.issues.map((i) => i.code).join(", ")}`);
    state.filter = "all";
    document.querySelector('.tab[data-filter="all"]').click();
    await refresh(doc.id);
  } catch (e) { toast(e.message); }
}
$("#upload-btn").addEventListener("click", () => $("#file-input").click());
$("#file-input").addEventListener("change", (e) => {
  if (e.target.files[0]) uploadFile(e.target.files[0]);
  e.target.value = "";
});
const dz = $("#dropzone");
["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => {
  e.preventDefault(); dz.classList.add("is-drag");
}));
["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => {
  e.preventDefault(); dz.classList.remove("is-drag");
}));
dz.addEventListener("drop", (e) => {
  const file = e.dataTransfer.files[0];
  if (file) uploadFile(file);
});
dz.addEventListener("click", (e) => {
  if (e.target.id !== "paste-toggle") $("#file-input").click();
});
$("#paste-toggle").addEventListener("click", () => {
  $("#paste-box").hidden = false;
  $("#paste-text").focus();
});
$("#paste-cancel").addEventListener("click", () => $("#paste-box").hidden = true);
$("#paste-submit").addEventListener("click", async () => {
  const text = $("#paste-text").value;
  if (!text.trim()) { toast("Paste invoice text first."); return; }
  try {
    const doc = await api("/api/documents/text", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }) });
    $("#paste-box").hidden = true;
    $("#paste-text").value = "";
    toast(doc.status === "auto_approved"
      ? "Invoice auto-approved — all checks passed."
      : `Queued for review: ${doc.issues.map((i) => i.code).join(", ")}`);
    await refresh(doc.id);
  } catch (e) { toast(e.message); }
});
$("#reset-btn").addEventListener("click", async () => {
  await api("/api/reset", { method: "POST" });
  state.selected = null;
  $("#detail").hidden = true;
  $("#detail-empty").hidden = false;
  toast("Sample set reset — 15 fictional invoices reprocessed.");
  await refresh();
});


/* settings: Gemini key (server memory only) + database mode */
function renderSettings(s) {
  const gemini = s.mode === "gemini";
  const extractionLabel = gemini ? "Extraction: Gemini" : "Extraction: Local rules";
  for (const id of ["#badge-extraction", "#settings-mode-badge"]) {
    const el = $(id);
    el.textContent = extractionLabel;
    el.classList.toggle("is-gemini", gemini);
  }
  const dbBadge = $("#badge-database");
  dbBadge.textContent = s.database === "postgres"
    ? "Database: Postgres" : "Database: In-memory";
  dbBadge.classList.toggle("is-postgres", s.database === "postgres");
  dbBadge.classList.toggle("is-warn", Boolean(s.database_warning));
  $("#mode-note").textContent = (gemini
    ? "Extraction: Gemini (local fallback). "
    : "Extraction: local rules (no API key). ")
    + (s.database === "postgres" ? "Persisted in Postgres. " : "In-memory store. ")
    + "Fictional sample data.";
  $("#key-status").textContent = gemini
    ? `Gemini key set (${s.key_masked}, from ${s.key_source === "env"
        ? "GEMINI_API_KEY env var" : "Settings — server memory only"}).`
    : "No key set — local-rules extraction.";
  $("#database-status").innerHTML = s.database_warning
    ? esc(s.database_warning)
    : s.database === "postgres"
      ? "Postgres connected via <code>DATABASE_URL</code> — documents, decisions " +
        "and the audit trail persist across restarts."
      : "In-memory — documents reset to the 15 samples on restart. Set " +
        "<code>DATABASE_URL</code> (e.g. a free Neon Postgres) on the server to " +
        "persist documents, decisions and the audit trail.";
}

async function loadSettings() {
  renderSettings(await api("/api/settings"));
}

function keyResult(ok, detail) {
  const el = $("#key-result");
  el.hidden = false;
  el.className = `settings-result ${ok ? "is-ok" : "is-fail"}`;
  el.textContent = detail;
}

$("#key-save-btn").addEventListener("click", async () => {
  const input = $("#gemini-key-input");
  const key = input.value.trim();
  if (!key) { keyResult(false, "Paste a Gemini API key first."); return; }
  try {
    const s = await api("/api/settings/gemini-key", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ api_key: key }) });
    input.value = "";  // never keep the key sitting in the page
    renderSettings(s);
    keyResult(true, `Key saved in server memory (${s.key_masked}). ` +
      "New uploads now extract via Gemini with local fallback.");
    toast("Gemini mode on — key held in server memory only.");
  } catch (e) { keyResult(false, e.message); }
});
$("#key-clear-btn").addEventListener("click", async () => {
  try {
    const s = await api("/api/settings/gemini-key", { method: "DELETE" });
    $("#gemini-key-input").value = "";
    renderSettings(s);
    keyResult(true, s.mode === "gemini"
      ? "Settings key cleared — the GEMINI_API_KEY env var key is still active."
      : "Key cleared — back to local-rules extraction.");
  } catch (e) { keyResult(false, e.message); }
});
$("#key-test-btn").addEventListener("click", async () => {
  const btn = $("#key-test-btn");
  const pasted = $("#gemini-key-input").value.trim();
  btn.disabled = true;
  btn.textContent = "Testing…";
  try {
    const r = await api("/api/settings/test-key", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(pasted ? { api_key: pasted } : {}) });
    keyResult(r.ok, (pasted ? "Pasted key (not saved): " : "Saved key: ") + r.detail);
  } catch (e) { keyResult(false, e.message); }
  btn.disabled = false;
  btn.textContent = "Test key";
});

/* boot */
(async () => {
  try {
    await loadSettings();
    await refresh();
    const firstException = state.docs.find((d) => d.status === "exception");
    if (firstException) await selectDoc(firstException.id, true);
  } catch (e) { toast(`Could not load: ${e.message}`); }
})();
