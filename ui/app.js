"use strict";

const byId = id => document.getElementById(id);
const classifications = ["PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED", "CITADEL"];
const viewTitles = {
  overview: "Command Center", vaults: "Vaults", compartments: "Compartments", documents: "Documents",
  search: "Search", analyst: "Analyst", intelligence: "Intelligence", evidence: "Evidence", graph: "Graph",
  timeline: "Timeline", board: "Intelligence Board", dossiers: "Dossiers", notebook: "Notebook", missions: "Missions", firewall: "Firewall",
  activity: "Activity", automation: "Automation", terminal: "Terminal", courier: "Courier",
  recovery: "Recovery", diagnostics: "Diagnostics", settings: "Settings",
};
const preferences = { density: ["comfortable", "compact"], motion: ["system", "reduced"] };
const diagnosticRecommendations = {
  review_index_then_rebuild: "Review the search index, then rebuild it if needed.",
  verify_backup_before_recovery: "Verify an encrypted backup before recovering evidence.",
  compare_external_checkpoint: "Compare the activity ledger with an independently stored checkpoint.",
  run_vault_verification_cli: "Run vault verification from the CLI.",
  verify_an_encrypted_backup: "Verify an encrypted backup.",
};
const scopedFields = ["vault-title", "context-compartment", "scope", "context-provider",
  "context-jobs", "context-approvals", "context-storage"];
let token = "";

let session = null;
let view = "overview";
let compartmentOptions = [];
let displayedScope = null;
let transportOffline = false;
let intelligenceKind = "claim";
let generation = 0;
let editorMode = "record";
let editorPrevious = "";
let archiveIntakeAvailable = false;
let backupDiagnosticsAvailable = false;
let pending = false;
let idle;
let idleDeadline = 0;
let idleMillis = 300000;
let lockOnHidden = false;
let authorizationRevoked = false;
let verifyingProtection = false;
let sessionRequests = new AbortController();
let activeGifPlayback;
let gifPreviewRequest;
let activeSearch;

function notice(message) {
  const dialogNotice = document.querySelector("dialog[open] [data-dialog-notice]");
  const outsideMessage = dialogNotice ? "" : message;
  if (dialogNotice) dialogNotice.textContent = message;
  byId("announcement").textContent = outsideMessage;
  byId("notice").textContent = outsideMessage;
  byId("notice").hidden = !outsideMessage;
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function labeledField(labelText, control, id) {
  const field = element("div");
  const label = element("label", labelText);
  label.htmlFor = id;
  control.id = id;
  field.append(label, control);
  return field;
}

function setPreference(key, value, save) {
  if (!preferences[key].includes(value)) value = preferences[key][0];
  document.body.dataset[key] = value;
  if (save) {
    try { localStorage.setItem("citadel-" + key, value); } catch {}
  }
}

function expandNavigation(expanded) {
  byId("nav-toggle").setAttribute("aria-expanded", String(expanded));
  byId("workstation-nav").parentElement.dataset.nav = expanded ? "expanded" : "collapsed";
}

byId("nav-toggle").addEventListener("click", event => {
  expandNavigation(event.currentTarget.getAttribute("aria-expanded") !== "true");
});

byId("workstation-nav").addEventListener("keydown", event => {
  const toggle = byId("nav-toggle");
  if (event.key !== "Escape" || toggle.getAttribute("aria-expanded") !== "true" ||
      !toggle.getClientRects().length) return;
  event.preventDefault();
  expandNavigation(false);
  toggle.focus();
});

for (const key of Object.keys(preferences)) {
  let value;
  try { value = localStorage.getItem("citadel-" + key); } catch {}
  setPreference(key, value, false);
}

function resetIdle() {
  if (!session) return;
  clearTimeout(idle);
  idleDeadline = Date.now() + idleMillis;
  idle = setTimeout(lock, idleMillis);
}

async function api(operation, fields = {}, access = session, signal) {
  if (!token) throw new Error("Connect with the access code printed by Citadel.");
  const response = await fetch("/api/v1/operations", {
    method: "POST",
    signal: signal ?? sessionRequests.signal,
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
    body: JSON.stringify({ operation, ...access, ...fields }),
  });
  const envelope = await response.json();
  if (!response.ok || !envelope.ok) {
    throw Object.assign(new Error(envelope.error ?? "Operation failed."), {
      status: response.status, code: envelope.code, retryAfter: response.headers.get("Retry-After"),
    });
  }
  return envelope.result;
}

async function run(work) {
  if (pending) return;
  pending = true;
  const previousFocus = document.activeElement;
  const accessPanel = byId("access");
  const workstation = byId("workstation");
  accessPanel.inert = true;
  workstation.inert = true;
  notice("");
  try {
    if (activeGifPlayback || gifPreviewRequest) {
      const marker = generation;
      activeGifPlayback?.();
      await waitForGifPreview();
      if (marker !== generation) return;
    }
    await work();
  } catch (error) {
    if (error.status === 403 && (!error.code || error.code === "authorization_required")) revokeWorkstation();
    else if (error.name !== "AbortError") notice(error.message);
  } finally {
    accessPanel.inert = false;
    workstation.inert = false;
    pending = false;
    if (document.activeElement === document.body && previousFocus?.isConnected &&
        previousFocus.getClientRects().length && !previousFocus.disabled) previousFocus.focus();
  }
}

async function waitForGifPreview() {
  // A frame request already in the listener must release its gate before a foreground operation.
  try { await gifPreviewRequest; } catch {}
}

function lock() {
  releaseDocumentMedia();
  generation++;
  sessionRequests.abort();
  sessionRequests = new AbortController();
  activeSearch?.abort();
  session = null;
  compartmentOptions = [];
  displayedScope = null;
  clearTimeout(idle);
  idleDeadline = 0;
  byId("editor").close();
  editorPrevious = "";
  byId("layout-editor").close();
  byId("layout-editor").replaceChildren();
  for (const form of document.querySelectorAll("form")) form.reset();
  byId("results").replaceChildren();
  byId("search-summary").textContent = "";
  byId("compartment").replaceChildren();
  for (const id of scopedFields) {
    byId(id).textContent = "";
    byId(id).removeAttribute("title");
  }
  delete byId("scope").dataset.level;
  byId("skip-workspace").hidden = true;
  expandNavigation(false);
  byId("compartment-setup").open = false;
  byId("workstation").hidden = true;
  byId("access").hidden = false;
  byId("lock-state").textContent = "LOCKED";
  byId("lock").disabled = true;
  byId("lockdown").disabled = true;
  byId("passphrase").focus();
  notice("");
}
byId("lock").addEventListener("click", lock);
byId("cancel-search").addEventListener("click", () => activeSearch?.abort());
byId("skip-workspace").addEventListener("click", event => {
  event.preventDefault();
  byId("view-title").focus();
});
window.addEventListener("pagehide", lock);

function revokeWorkstation() {
  authorizationRevoked = true;
  token = "";
  lock();
  byId("unlock").querySelector("button").disabled = true;
  byId("create-vault").querySelector("button").disabled = true;
  notice("Workstation authorization ended. Start a new Citadel listener and open its workstation.");
}

async function refreshProtection() {
  const status = await api("protection-status", {}, null);
  idleMillis = status.idle_seconds * 1000;
  lockOnHidden = status.lock_on_hidden;
  transportOffline = status.offline;
  byId("network").textContent = transportOffline ? "OFFLINE" : "LOCAL LINKS";
  if (displayedScope) byId("context-provider").textContent = providerCaption(displayedScope);
}

async function checkProtection() {
  if (!session || verifyingProtection || authorizationRevoked) return;
  if (Date.now() >= idleDeadline || (lockOnHidden && document.hidden)) {
    lock();
    return;
  }
  verifyingProtection = true;
  try {
    await refreshProtection();
  } catch (error) {
    if (error.status === 403) revokeWorkstation();
  } finally {
    verifyingProtection = false;
  }
}

function userActivity() {
  if (session && Date.now() >= idleDeadline) { lock(); return; }
  resetIdle();
}

for (const event of ["pointerdown", "keydown"]) document.addEventListener(event, userActivity);
document.addEventListener("visibilitychange", checkProtection);
window.addEventListener("focus", checkProtection);
setInterval(checkProtection, 1000);

byId("lockdown").addEventListener("click", async () => {
  if (!session) return;
  const current = session;
  lock();
  try {
    await api("vault-lockdown", { confirmed: true }, current);
    revokeWorkstation();
    notice("Vault locked down. Open the URL from a new Citadel listener to unlock it.");
  } catch (error) {
    if (error.status === 403) revokeWorkstation();
    else notice("Vault lockdown could not be confirmed. The workstation is locked.");
  }
});

async function vaults() {
  const select = byId("vault");
  const result = await api("vault-list", {}, null);
  select.replaceChildren();
  for (const id of result.vaults) {
    const option = element("option", id);
    option.value = id;
    select.append(option);
  }
  if (!select.options.length) select.append(element("option", "No vaults"));
  select.required = result.vaults.length > 0;
  byId("unlock").querySelector("button").disabled = result.vaults.length === 0;
}

async function openVault(vault, passphrase) {
  const marker = ++generation;
  const access = { vault, passphrase };
  const info = await api("vault-unlock", { confirmed: true }, access);
  if (marker !== generation) return;
  session = access;
  resetIdle();
  view = "overview";
  byId("passphrase").value = "";
  try {
    await compartments();
  } catch (error) {
    if (session === access) lock();
    throw error;
  }
  if (session !== access) return;
  byId("vault-title").textContent = info.name;
  byId("workstation").hidden = false;
  byId("skip-workspace").hidden = false;
  byId("access").hidden = true;
  byId("lock-state").textContent = "UNLOCKED";
  byId("lock").disabled = false;
  byId("lockdown").disabled = false;
}

byId("unlock").addEventListener("submit", event => {
  event.preventDefault();
  const password = byId("passphrase");
  const passphrase = password.value;
  password.value = "";
  run(() => openVault(byId("vault").value, passphrase)).then(focusUnlockedWorkspace);
});

byId("create-vault").addEventListener("submit", event => {
  event.preventDefault();
  run(async () => {
    const passphrase = byId("new-passphrase").value;
    if (passphrase !== byId("confirm-passphrase").value) throw new Error("Passphrases differ.");
    const name = byId("vault-name").value;
    event.target.reset();
    const result = await api("vault-create", { name, passphrase }, null);
    await vaults();
    byId("vault").value = result.vault;
    await openVault(result.vault, passphrase);
  }).then(focusUnlockedWorkspace);
});

function focusUnlockedWorkspace() {
  if (session) byId("view-title").focus();
}

async function compartments(preferred) {
  const marker = generation;
  const selected = byId("compartment");
  const { compartments: items } = await api("compartments");
  if (marker !== generation) return;
  selected.replaceChildren();
  compartmentOptions = items;
  for (const item of items) {
    const option = element("option", item.name + (item.locked ? " (locked)" : ""));
    option.value = item.id;
    option.dataset.level = item.classification;
    option.disabled = item.locked;
    selected.append(option);
  }
  if (preferred) selected.value = preferred;
  if (!selected.value) {
    const available = [...selected.options].find(option => !option.disabled);
    selected.value = available?.value ?? "";
  }
  await render();
}

byId("create-compartment").addEventListener("submit", event => {
  event.preventDefault();
  run(async () => {
    const result = await api("compartment-create", {
      name: byId("compartment-name").value,
      classification: Number(byId("compartment-level").value),
    });
    if (!session) return;
    event.target.reset();
    byId("compartment-setup").open = false;
    await compartments(result.id);
  });
});

function renderMarks(target, text, ranges = [], shift = 0) {
  const characters = Array.from(text);
  let position = 0;
  for (const range of ranges) {
    const start = range.start + shift;
    const end = range.end + shift;
    if (!Number.isInteger(start) || !Number.isInteger(end) ||
        start < position || end <= start || end > characters.length) continue;
    target.append(document.createTextNode(characters.slice(position, start).join("")));
    target.append(element("mark", characters.slice(start, end).join("")));
    position = end;
  }
  target.append(document.createTextNode(characters.slice(position).join("")));
}

async function openRecord(id, source) {
  let heading;
  await run(async () => { heading = await inspect(id, undefined, source); });
  if (heading?.isConnected) heading.focus();
}

function row(item, description = "", clickable = true, classification = true) {
  const line = element("div", undefined, "row");
  const title = element(clickable ? "button" : "strong");
  if (item.field === "title") renderMarks(title, item.title, item.highlights, item.offset);
  else title.textContent = item.title;
  if (clickable) {
    title.type = "button";
    title.addEventListener("click", () => openRecord(item.id, item.source));
  }
  const tag = classification ? classifications[item.classification] + " · " + item.kind : item.kind;
  const label = element("span", tag, "tag");
  if (classification) label.dataset.level = item.classification;
  line.append(title, label);
  if (description && item.field !== "title") {
    const excerpt = element("p");
    renderMarks(excerpt, description, item.highlights);
    line.append(excerpt);
  }
  if (item.field === "body" && Number.isInteger(item.source?.line_start)) {
    const { line_start: first, line_end: last } = item.source;
    line.append(element("p", first === last ? `Line ${first}` : `Lines ${first}–${last}`, "muted"));
  } else if (item.field === "body" && item.source?.part) {
    line.append(element("p", item.source.part, "muted"));
  }
  return line;
}

const missionPlanLabels = {
  scope: "Scope", required_inputs: "Required inputs", assigned_workflows: "Workflow plan",
  research_questions: "Research questions", evidence_requirements: "Evidence requirements",
  acceptance_criteria: "Acceptance criteria", approval_requirements: "Approval requirements",
  findings: "Findings", deliverables: "Deliverables",
};

function missionField(form, title, value, multiline = false) {
  const label = element("label", title);
  const input = element(multiline ? "textarea" : "input");
  input.value = value;
  label.append(input);
  form.append(label);
  return input;
}

function missionSubmit(form, text, submit) {
  const button = element("button", text, "quiet");
  button.type = "submit";
  form.append(button);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submit();
  });
}

function renderMission(mission, compartment, marker) {
  const pane = section("Mission plan");
  pane.classList.add("mission-plan");
  pane.append(facts([
    ["Status", caption(mission.status)],
    ["Tasks resolved", mission.tasks.filter(task => ["completed", "cancelled"].includes(task.status)).length +
      " / " + mission.tasks.length],
  ]));
  for (const [key, name] of Object.entries(missionPlanLabels)) {
    if (mission.plan[key]) pane.append(element("h3", name), element("p", mission.plan[key]));
  }
  const assigned = mission.workflows.filter(job => job.selected);
  if (assigned.length) {
    const list = element("ul");
    for (const job of assigned) list.append(element("li", job.name + (job.last_status ? " · " + caption(job.last_status) : "")));
    pane.append(element("h3", "Linked workflows"), list);
  }
  if (mission.references.length) {
    const refs = element("details");
    refs.append(element("summary", "Linked evidence"));
    for (const id of mission.references) refs.append(action(id, () => run(() => inspect(id, true))));
    pane.append(refs);
  }
  const change = (fields) => run(async () => {
    const updated = await api("mission-update", { compartment, id: mission.id, ...fields });
    if (marker !== generation) return;
    await render();
    if (session && compartment === byId("compartment").value) await inspect(updated.id, true);
  });
  if (mission.transitions.length) {
    const transitions = element("div", undefined, "actions");
    for (const status of mission.transitions) {
      transitions.append(action("Set " + caption(status).toLowerCase(), () => change({ action: "transition", status })));
    }
    pane.append(transitions);
  }
  if (mission.editable) {
    const edit = element("details");
    const form = element("form", undefined, "annotation-form mission-form");
    const objective = missionField(form, "Objective", mission.objective, true);
    const fields = Object.entries(missionPlanLabels).map(([key, label]) =>
      [key, missionField(form, label, mission.plan[key] ?? "", true)]);
    const refs = missionField(form, "Evidence record IDs", mission.references.join("\n"), true);
    const workflowInputs = [];
    if (mission.workflows.length) {
      const jobs = element("fieldset");
      jobs.append(element("legend", "Link existing workflows"));
      for (const job of mission.workflows) {
        const label = element("label", job.name);
        const check = element("input");
        check.type = "checkbox";
        check.checked = job.selected;
        label.prepend(check);
        jobs.append(label);
        workflowInputs.push([job.id, check]);
      }
      form.append(jobs);
    }
    missionSubmit(form, "Save mission plan", () => change({
      action: "plan", objective: objective.value,
      plan: Object.fromEntries(fields.map(([key, input]) => [key, input.value])),
      references: refs.value.trim().split(/\s+/).filter(Boolean),
      workflow_ids: workflowInputs.filter(([, check]) => check.checked).map(([id]) => id),
    }));
    edit.append(element("summary", "Edit mission plan"), form);
    pane.append(edit);
  }

  pane.append(element("h3", "Tasks"));
  for (const task of mission.tasks) {
    const details = element("details");
    details.append(element("summary", task.title + " · " + caption(task.status)));
    if (task.assignee) details.append(element("p", "Assigned to " + task.assignee));
    if (mission.editable) {
      const form = element("form", undefined, "annotation-form");
      const title = missionField(form, "Task title", task.title);
      title.required = true;
      const assignee = missionField(form, "Assignee", task.assignee);
      const label = element("label", "Task status");
      const select = element("select");
      for (const status of ["pending", "in-progress", "completed", "cancelled"]) {
        const option = element("option", caption(status));
        option.value = status;
        option.disabled = mission.status !== "active" && status !== task.status &&
          ["in-progress", "completed"].includes(status);
        select.append(option);
      }
      select.value = task.status;
      label.append(select);
      form.append(label);
      missionSubmit(form, "Save task", () => change({ action: "task-update",
        task: { id: task.id, title: title.value, assignee: assignee.value, status: select.value } }));
      details.append(form);
    }
    pane.append(details);
  }
  if (mission.editable && mission.tasks.length < 24) {
    const add = element("details");
    const form = element("form", undefined, "annotation-form");
    const title = missionField(form, "New task title", "");
    title.required = true;
    const assignee = missionField(form, "New task assignee", "");
    missionSubmit(form, "Add task", () => change({ action: "task-add",
      task: { title: title.value, assignee: assignee.value } }));
    add.append(element("summary", "Add a task"), form);
    pane.append(add);
  }
  const history = element("details");
  history.append(element("summary", "Execution history"));
  for (const entry of mission.history) {
    const label = (entry.event ? caption(entry.event) : "Created") + " · " + caption(entry.status) +
      " · " + new Date(entry.timestamp_ms).toLocaleString();
    history.append(entry.id === mission.id ? element("p", label) :
      action(label, () => run(() => inspect(entry.id, true))));
  }
  if (mission.history_truncated) history.append(element("p", "Showing the latest 32 revisions.", "muted"));
  pane.append(history);
  return pane;
}

async function inspect(id, initial, source) {
  const marker = generation;
  const compartment = byId("compartment").value;
  const item = await api("inspect", { compartment, id, include_model: true, include_examination: true });
  if (marker !== generation) return;
  const article = element("article", undefined, "record-view");
  const heading = element("h2", item.title);
  decorateWithIcon(heading, recordIcons.get(item.kind));
  heading.tabIndex = -1;
  article.append(heading);
  if (item.model) {
    const { content_class: kind, provenance, revision } = item.model;
    const meta = element("div", undefined, "record-model");
    meta.append(element("span", caption(kind)), element("span", caption(provenance?.origin ?? "Unknown origin")));
    if (revision) meta.append(element("span", "Revision " + revision.ordinal));
    article.append(meta);
  }
  if (item.examination) {
    const verify = element("button", "Verify original", "quiet");
    decorateWithIcon(verify, "fingerprint");
    verify.type = "button";
    verify.addEventListener("click", () => run(async () => {
      await api("evidence-verify", { compartment, id });
      if (marker === generation) notice("Original verified.");
    }));
    const controls = element("div", undefined, "actions record-actions");
    controls.append(verify, action("Import text version", () => openEditor("text", item)),
      action("Import file version", () => openEditor("file", item)),
      action("Start conversation", () => run(() => saveConversation(compartment, {
        title: "Conversation · " + Array.from(item.title).slice(0, 40).join(""), subject: item.id
      }))));
    article.append(controls, renderDocumentExamination(item, compartment, marker, initial, source));
  } else if (item.kind === "conversation") {
    const conversation = await api("conversation-read", {compartment, id});
    if (marker !== generation) return;
    article.append(renderConversation(conversation, compartment, marker));
  } else if (item.information_origin === "analyst-report-draft") article.append(renderAnalystDraft(item));
  else if (item.report_review) article.append(renderReport(item, compartment, marker));
  else {
    article.append(element("p", item.body || "No text available."));
    if (item.kind === "mission") {
      const mission = await api("mission-read", { compartment, id });
      if (marker !== generation) return;
      article.append(renderMission(mission, compartment, marker),
        action("Start conversation", () => run(() => saveConversation(compartment, {
          title: "Conversation · " + Array.from(item.title).slice(0, 40).join(""), subject: item.id
        }))));
    }
    if (item.information_origin === "overwatch-projection" && item.details?.source_document) {
      article.append(action("Open Overwatch source packet", () => run(() => inspect(item.details.source_document))));
    }
    if (item.overwatch_evidence) {
      const evidence = section("Matched Overwatch evidence");
      populateRows(evidence, item.overwatch_evidence.evidence.map(document => row(document)),
        "No signed evidence packets are linked to this finding.");
      article.append(evidence);
    }
  }
  releaseDocumentMedia();
  byId("results").querySelector(".record-view")?.remove();
  byId("results").prepend(article);
  if (initial) heading.focus();
  return heading;
}

async function retrieveSearch(query, compartment, mode, offset) {
  const controller = new AbortController();
  activeSearch = controller;
  byId("cancel-search").hidden = false;
  const { signal } = controller;
  const access = session;
  const fields = { compartment, query, mode, offset };
  try {
    try {
      return await api("search", fields, access, signal);
    } catch (error) {
      if (signal.aborted) throw signal.reason;
      if (error.status !== 429 || !["busy", "rate_limited"].includes(error.code) ||
          !/^[1-3]$/.test(error.retryAfter)) throw error;
      byId("search-summary").textContent = "Workstation busy. Retrying search.";
      await new Promise((resolve, reject) => {
        const cancel = () => { clearTimeout(timer); reject(signal.reason); };
        const timer = setTimeout(() => {
          signal.removeEventListener("abort", cancel);
          resolve();
        }, Number(error.retryAfter) * 1000);
        signal.addEventListener("abort", cancel, { once: true });
      });
      return await api("search", fields, access, signal);
    }
  } catch (error) {
    if (session === access) byId("search-summary").textContent = error.name === "AbortError" ? "Search canceled." : "";
    throw error;
  } finally {
    activeSearch = undefined;
    byId("cancel-search").hidden = true;
  }
}

function searchPaging(result, query, mode) {
  const pages = element("div", undefined, "search-pages");
  const previous = element("button", "Previous", "quiet");
  const next = element("button", "Next", "quiet");
  previous.type = "button";
  next.type = "button";
  previous.disabled = result.offset === 0;
  next.disabled = result.offset + result.limit >= result.total;
  previous.addEventListener("click", () => run(() => render(query, result.offset - result.limit, mode)));
  next.addEventListener("click", () => run(() => render(query, result.offset + result.limit, mode)));
  pages.append(previous, element("span",
    `${result.offset + 1}–${Math.min(result.offset + result.limit, result.total)} of ${result.total}`), next);
  return pages;
}

function terminalField(spec) {
  let input;
  if (spec.type === "classification") {
    input = element("select");
    for (const [index, caption] of classifications.entries()) {
      const option = element("option", caption);
      option.value = index;
      input.append(option);
    }
    input.value = "1";
  } else if (spec.type === "text") {
    input = element("textarea");
    input.rows = 7;
    input.maxLength = 8192;
  } else {
    input = element("input");
    const limits = { id: 24, "optional-id": 24, query: 300, title: 180 };
    if (spec.type === "file-bytes") input.type = "file";
    else input.maxLength = limits[spec.type];
    if (spec.type.endsWith("id")) input.pattern = "[A-Za-z0-9_\\-]{24}";
  }
  input.id = "terminal-input-" + spec.name;
  input.name = spec.name;
  input.required = spec.type !== "optional-id";
  input.autocomplete = "off";
  const caption = element("label", spec.label);
  caption.htmlFor = input.id;
  return [caption, input];
}

async function encodeSelectedFile(file) {
  if (!file || file.size === 0 || file.size > 262144) {
    throw new Error("Select a non-empty document up to 256 KiB.");
  }
  const bytes = new Uint8Array(await file.arrayBuffer());
  let encoded = "";
  for (let start = 0; start < bytes.length; start += 16384) {
    encoded += String.fromCharCode(...bytes.subarray(start, start + 16384));
  }
  return btoa(encoded);
}

function terminalReview(plan) {
  const panel = element("section", undefined, "panel terminal-review");
  const facts = element("dl");
  const entries = [
    ["Command", plan.command],
    ["Category", plan.category === "approved-workflow" ? "Approved workflow" : "Application command"],
    ["Origin", plan.origin === "agent-proposal" ? "Agent proposal · operator approval required" : "Operator"],
    ["Working scope", plan.working_directory],
    ["Permissions", plan.permissions.join(", ")],
    ["Accessible files", plan.accessible_files.join(", ") || "None"],
    ["Expected output", plan.expected_output],
    ["Network", "Disabled"],
    ["Approval expires", new Date(plan.expires_ms).toLocaleTimeString()],
  ];
  for (const [label, value] of entries) facts.append(element("dt", label), element("dd", value));
  const input = element("details");
  input.append(element("summary", "Reviewed arguments"),
    element("pre", JSON.stringify(plan.arguments, null, 2)), element("p", plan.sha256, "mono"));
  const approve = element("button", "Run approved command");
  approve.type = "button";
  panel.append(element("h2", "Review command"), facts, approve, input);
  return [panel, approve];
}

async function showTerminal(compartment, marker, target) {
  const { commands } = await api("terminal-commands", { compartment });
  if (marker !== generation) return;
  const panel = element("div", undefined, "terminal");
  const form = element("form", undefined, "panel");
  const select = element("select");
  const commandLabel = element("label", "Command");
  select.id = "terminal-command";
  commandLabel.htmlFor = select.id;
  for (const item of commands) {
    const option = element("option", item.label);
    option.value = item.id;
    select.append(option);
  }
  const origin = element("select");
  const originLabel = element("label", "Proposal source");
  origin.id = "terminal-origin";
  originLabel.htmlFor = origin.id;
  for (const [value, label] of [["operator", "Operator"], ["agent-proposal", "Agent proposal"]]) {
    const option = element("option", label);
    option.value = value;
    origin.append(option);
  }
  const fields = element("div", undefined, "terminal-fields");
  const stage = element("div");
  const review = element("button", "Review command");
  review.type = "submit";
  function populate() {
    const command = commands.find(item => item.id === select.value);
    fields.replaceChildren(...command.fields.filter(field => field.type !== "filename").flatMap(terminalField));
    stage.replaceChildren();
  }
  select.addEventListener("change", populate);
  form.addEventListener("input", () => stage.replaceChildren());
  populate();
  form.append(commandLabel, select, originLabel, origin, fields, review);
  panel.append(form, stage, element("p", "Use your system terminal for local shell commands.", "terminal-note"));
  target.append(panel);
  form.addEventListener("submit", event => {
    event.preventDefault();
    run(async () => {
      stage.replaceChildren();
      const args = Object.fromEntries(new FormData(form));
      if ("classification" in args) args.classification = Number(args.classification);
      if (args.source instanceof File) {
        const file = args.source;
        args.filename = file.name;
        args.source = await encodeSelectedFile(file);
        if (marker !== generation) return;
      }
      const input = { compartment, action: select.value, origin: origin.value, arguments: args };
      const plan = await api("terminal-plan", input);
      if (marker !== generation) return;
      const [card, approve] = terminalReview(plan);
      stage.replaceChildren(card);
      approve.focus();
      approve.addEventListener("click", () => run(async () => {
        approve.disabled = true;
        const status = element("p", "Running…", "mono");
        card.append(status);
        let result;
        try {
          result = await api("terminal-run", { ...input,
            plan_id: plan.id, plan_sha256: plan.sha256, confirmed: true });
        } catch (error) {
          status.textContent = "Execution result unavailable. Review again to submit a new request.";
          throw error;
        }
        if (marker !== generation) return;
        const finish = element("section", undefined, "panel terminal-result");
        const evidence = element("details");
        evidence.append(element("summary", "Signed evidence receipt"),
          element("pre", JSON.stringify(result.receipt, null, 2)));
        finish.append(element("h2", "Execution result"),
          element("p", `${result.status} · Exit result ${result.receipt.exit_code}`),
          element("pre", JSON.stringify(result.output, null, 2)), evidence);
        stage.replaceChildren(finish);
      }));
    });
  });
}

function caption(value) {
  const text = String(value).replaceAll("-", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function sizeLabel(bytes) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1048576) return (bytes / 1024).toFixed(1) + " KiB";
  return (bytes / 1048576).toFixed(1) + " MiB";
}

function providerCaption(scope) {
  if (transportOffline) return "Offline";
  return scope.analyst === "local-provider-permitted" ? "Local permitted" : "Disabled";
}

function showContext(data) {
  displayedScope = data.compartment;
  const scope = data.compartment;
  const values = [data.vault.name, scope?.name ?? "No selection",
    scope ? classifications[scope.classification] : "—", scope ? providerCaption(scope) : "—",
    scope?.workflows_due ?? "—", scope?.pending_count ?? "—",
    scope ? sizeLabel(scope.original_bytes) : "—"];
  for (const [index, id] of scopedFields.entries()) {
    byId(id).textContent = values[index];
    byId(id).title = values[index];
  }
  if (scope) byId("scope").dataset.level = scope.classification;
  else delete byId("scope").dataset.level;
}

function section(title, icon) {
  const pane = element("section", undefined, "panel section-panel");
  const heading = element("h2", title);
  decorateWithIcon(heading, icon);
  pane.append(heading);
  return pane;
}

function facts(entries) {
  const list = element("dl", undefined, "detail-grid");
  for (const [title, value] of entries) list.append(element("dt", title), element("dd", value));
  return list;
}

function action(text, callback) {
  const button = element("button", text, "quiet");
  decorateWithIcon(button, actionIcons.get(text));
  button.type = "button";
  button.addEventListener("click", callback);
  return button;
}

function populateRows(target, items, empty) {
  target.append(...(items.length ? items : [element("p", empty, "muted")]));
}

function modelPerformanceFacts(run) {
  const rows = [["Model", run.model], ["Elapsed", `${run.elapsed_ms} ms`]];
  if (!run.provider_contacted) rows.push(["Provider", "No request needed"]);
  const usage = run.usage ?? {};
  for (const [key, title] of [["input_tokens", "Input tokens"], ["cached_input_tokens", "Cached input tokens"],
    ["output_tokens", "Output tokens"], ["provider_total_ns", "Provider time"], ["model_load_ns", "Model load"],
    ["prompt_eval_ns", "Prompt evaluation"], ["token_eval_ns", "Token generation"]]) {
    if (usage[key] !== undefined) {
      rows.push([title, key.endsWith("_ns") ? `${(usage[key] / 1e6).toFixed(2)} ms` : String(usage[key])]);
    }
  }
  return facts(rows);
}

function showModelPerformance(target, scope, marker) {
  const pane = section("Recent model performance");
  const output = element("div");
  pane.append(action("Show model runs", () => run(async () => {
    const report = await api("analyst-performance", {compartment: scope.id});
    if (marker !== generation || !pane.isConnected) return;
    output.replaceChildren();
    populateRows(output, report.runs.map(item => {
      const run = element("details");
      run.append(element("summary", new Date(item.timestamp_ms).toLocaleString() + " · " + caption(item.status)),
        modelPerformanceFacts(item));
      return run;
    }), "No completed model runs in this compartment.");
  })), output);
  target.append(pane);
}

async function showScopedActivity(target, compartment, marker) {
  const initial = await api("activity-feed", { compartment, tail: true, limit: 30 });
  if (marker !== generation) return;
  const panel = section("Compartment activity");
  const status = element("p", undefined, "muted");
  status.setAttribute("aria-live", "polite");
  const rows = element("div");
  let history = initial.events;
  let cursor = initial.next_cursor;
  const refresh = action("Check for new activity", () => run(async () => {
    const page = await api("activity-feed", { compartment, after: cursor, limit: 30 });
    if (marker !== generation) return;
    history = [...history, ...page.events].slice(-64);
    cursor = page.next_cursor;
    renderHistory();
    status.textContent = page.has_more ? "More activity is available." :
      (page.events.length ? "Activity updated." : "No new activity.");
  }));
  function renderHistory() {
    const list = [...history].reverse().map(entry => row({title: entry.action, kind: "#" + entry.cursor},
      new Date(entry.timestamp_ms).toLocaleString(), false, false));
    rows.replaceChildren();
    populateRows(rows, list, "No activity in this compartment.");
  }
  renderHistory();
  panel.append(refresh, status, rows);
  target.append(panel);
}

function navigate(next) {
  return run(async () => {
    view = next;
    await render();
  }).then(() => {
    if (session && view === next) {
      expandNavigation(false);
      byId("view-title").focus();
    }
  });
}

function showCompartments(target, selected) {
  const pane = section("Vault compartments");
  if (!compartmentOptions.length) {
    pane.append(element("p", "Create a compartment to start organizing records.", "muted"),
      action("Open compartment form", () => {
        byId("compartment-setup").open = true;
        byId("compartment-name").focus();
      }));
  }
  for (const item of compartmentOptions) {
    const line = element("div", undefined, "row");
    const actions = element("div", undefined, "row-actions");
    const label = element("span", classifications[item.classification], "tag");
    label.dataset.level = item.classification;
    actions.append(label);
    if (item.id !== selected && !item.locked) {
      actions.append(action("Select", () => run(async () => {
        byId("compartment").value = item.id;
        await render();
      })));
    }
    const toggle = item.locked ? "Unlock compartment" : "Lock compartment";
    actions.append(action(toggle, () => run(async () => {
      await api(item.locked ? "compartment-unlock" : "compartment-lock", { compartment: item.id });
      await compartments(item.locked ? item.id : selected);
    })));
    line.append(element("strong", item.name + (item.locked ? " · Locked" : "")), actions);
    pane.append(line);
  }
  target.append(pane);
}

function showSettings(target) {
  const pane = section("Display preferences");
  const form = element("form");
  for (const [key, options] of Object.entries(preferences)) {
    const label = element("label", key === "motion" ? "Motion" : "Interface density");
    const select = element("select");
    select.id = "preference-" + key;
    label.htmlFor = select.id;
    for (const value of options) {
      const option = element("option", caption(value));
      option.value = value;
      select.append(option);
    }
    select.value = document.body.dataset[key];
    select.addEventListener("change", () => setPreference(key, select.value, true));
    form.append(label, select);
  }
  pane.append(form);
  target.append(pane);
}

function showAnalystReview(target, scope, profile, marker, conversation = null) {
  const pane = section(conversation ? "Review a conversation turn" : "Review a local model request");
  const caution = element("p", "Experimental model selection can miss evidence or cite an unrelated source. Check each excerpt against the original before using it.");
  caution.id = conversation ? "conversation-model-caution" : "analyst-model-caution";
  pane.append(caution);
  const form = element("form", undefined, "analyst-review");
  const fields = element("fieldset");
  const query = element("textarea");
  query.id = conversation ? "conversation-review-query" : "analyst-review-query";
  query.required = true;
  query.maxLength = 500;
  const retrieval = element("input");
  retrieval.id = conversation ? "conversation-review-retrieval" : "analyst-review-retrieval";
  retrieval.required = true;
  retrieval.maxLength = 300;
  const model = element("select");
  model.id = conversation ? "conversation-review-model" : "analyst-review-model";
  model.setAttribute("aria-describedby", caution.id);
  const draft = element("input");
  draft.id = conversation ? "conversation-review-draft" : "analyst-review-draft";
  draft.maxLength = 160;
  for (const id of profile.models) model.append(new Option(id, id));
  for (const [control, title] of [[query, "Public question"], [retrieval, "Source search phrase"],
    [model, "Local model"], [draft, "Draft note title (optional)"]]) {
    const label = element("label", title);
    label.htmlFor = control.id;
    fields.append(label, control);
  }
  const prepare = element("button", "Prepare approval review");
  prepare.type = "submit";
  fields.append(prepare);
  form.append(fields);
  const output = element("div");
  const status = element("p");
  status.setAttribute("role", "status");
  status.tabIndex = -1;
  pane.append(form, output, status);
  target.append(pane);

  form.addEventListener("submit", event => {
    event.preventDefault();
    run(async () => {
      const proposed = await api("analyst-review", {compartment: scope.id, query: query.value.trim(),
        retrieval_query: retrieval.value.trim(), model: model.value, report_draft_title: draft.value.trim(),
        conversation: conversation?.id});
      if (marker !== generation || !pane.isConnected) return;
      fields.disabled = true;
      const count = proposed.sources.length;
      status.textContent = count ? `${count} Public source excerpts prepared for review.` : "No Public source excerpts matched.";
      const payload = element("details");
      payload.open = true;
      const payloadText = element("pre", proposed.payload, "document-text");
      payloadText.tabIndex = 0;
      payloadText.setAttribute("aria-label", "Exact provider payload text");
      payload.append(element("summary", "Exact provider payload"), payloadText);
      const command = `./citadel --json analyst run-reviewed ${session.vault} ${scope.id} ${proposed.id} --confirm`;
      const handoff = element("pre", command, "document-text");
      handoff.tabIndex = 0;
      handoff.setAttribute("aria-label", "Terminal approval command");
      const metadata = [["Destination", proposed.destination], ["Payload SHA-256", proposed.sha256],
        ["Expires", new Date(proposed.expires_ms).toLocaleTimeString()]];
      if (conversation) metadata.push(["Save turn to", conversation.title]);
      if (proposed.report_draft_title) metadata.push(["Draft note", proposed.report_draft_title]);
      output.replaceChildren(facts(metadata), payload);
      if (count) output.append(element("h3", "Public source originals"),
        ...proposed.sources.map(hit => row(hit, hit.excerpt)));
      function clearReview(message) {
        output.replaceChildren();
        fields.disabled = false;
        status.textContent = message;
      }
      output.append(element("h3", "Approve from the terminal"),
        element("p", "Review the payload and confirm that the question is Public before running this command. Citadel will prompt for the vault passphrase."),
        handoff, action("Close preview", () => clearReview("Preview closed.")), action("Discard review", () => run(async () => {
          await api("analyst-discard-review", {compartment: scope.id, id: proposed.id});
          if (marker !== generation || !pane.isConnected) return;
          clearReview("Review discarded.");
        })));
    }).then(() => { if (fields.disabled && status.isConnected) status.focus(); });
  });
}

async function showAnalyst(target, scope, marker) {
  const pane = section("Local source lookup");
  pane.append(element("p", "Provider policy · " + providerCaption(scope), "muted"));
  const form = element("form", undefined, "search");
  const input = element("input");
  input.type = "search";
  input.id = "source-query";
  input.required = true;
  input.maxLength = 300;
  input.placeholder = "Find source excerpts";
  const label = element("label", "Source query", "visually-hidden");
  label.htmlFor = input.id;
  const submit = element("button", "Find sources");
  submit.type = "submit";
  const output = element("div");
  form.append(label, input, submit);
  form.addEventListener("submit", event => {
    event.preventDefault();
    run(async () => {
      const lookup = await api("analyst-sources", { compartment: scope.id, query: input.value.trim(), limit: 12 });
      if (marker !== generation) return;
      output.replaceChildren();
      populateRows(output, lookup.sources.map(hit => row(hit, hit.excerpt)), "No matching source excerpts.");
      const count = lookup.sources.length;
      byId("search-summary").textContent = count === 1 ? "One source excerpt found." :
        (count ? `${count} source excerpts found.` : "No matching source excerpts.");
    });
  });
  pane.append(form, output);
  target.append(pane);
  await showConversationList(target, scope, marker);
  if (marker !== generation || !pane.isConnected) return;
  showModelPerformance(target, scope, marker);
  if (scope.analyst === "local-provider-permitted") {
    const profile = await api("analyst-profile", {}, null);
    if (marker === generation && pane.isConnected) showAnalystReview(target, scope, profile, marker);
  }
}

async function administration(target, data, marker) {
  const scope = data.compartment;
  const vault = data.vault;
  if (view === "settings") { showSettings(target); return true; }
  if (view === "compartments") { showCompartments(target, scope?.id); return true; }
  if (view === "vaults") {
    const list = await api("vault-list", {}, null);
    if (marker !== generation) return true;
    const pane = section("Available vaults");
    for (const id of list.vaults) {
      const line = element("div", undefined, "row");
      line.append(element("strong", id === vault.id ? vault.name : id));
      if (id === vault.id) line.append(element("span", "Current vault", "tag"));
      else line.append(action("Switch vault", () => {
        lock();
        run(async () => {
          await vaults();
          byId("vault").value = id;
        }).then(() => byId("passphrase").focus());
      }));
      pane.append(line);
    }
    target.append(pane);
    return true;
  }
  if (view === "courier") {
    const identity = await api("courier-identity");
    if (marker !== generation) return true;
    const pane = section("Public exchange identity");
    pane.append(facts([["Recipient", identity.destination], ["Signing key", identity.signing_key]]));
    target.append(pane);
    if (scope) await showCourier(target, scope, marker);
    return true;
  }
  if (view === "recovery" || view === "diagnostics") {
    const pane = section(view === "recovery" ? "Vault recovery status" : "Local runtime status");
    const rows = [["Storage format", "v" + vault.storage_format],
      ["Recovery credential", vault.recovery_enabled ? "Configured" : "Not configured"]];
    if (scope) rows.push(["Selected originals", sizeLabel(scope.original_bytes)]);
    if (view === "recovery") {
      pane.append(facts(rows));
      target.append(pane);
      await showRecovery(target, marker);
      return true;
    } else {
      rows.push(["API transport", "Loopback"], ["Connection policy", transportOffline ? "Offline" : "Local"]);
      pane.append(facts(rows));
      if (scope) {
        const details = element("div");
        const history = element("div");
        const support = element("div");
        async function refreshHistory() {
          let entries;
          try {
            ({history: entries} = await api("diagnostics-history", {compartment: scope.id}));
          } catch (error) {
            if (error.code !== "operation_unavailable") throw error;
            return;
          }
          if (marker !== generation) return;
          const heading = element("h3", "Diagnostic check history");
          if (!entries.length) {
            history.replaceChildren(heading, element("p", "No checks recorded for this compartment."));
            return;
          }
          const list = element("ol");
          for (const entry of entries.slice().reverse()) {
            const date = new Date(entry.timestamp_ms);
            const time = element("time", date.toLocaleString());
            time.dateTime = date.toISOString();
            const item = element("li");
            item.append(time, facts(Object.entries(entry.checks).map(([kind, check]) =>
              [caption(kind), caption(check.state)])));
            list.append(item);
          }
          history.replaceChildren(heading, list);
        }
        function show(info) {
          const process = info.resources;
          const latest = [
            ["Catalog", caption(info.catalog.state)],
            ["Backup", caption(info.backup.state)],
            ["Local provider", caption(info.provider.endpoint_status)],
            ["Due workflows", String(info.workflows.due)],
            ["Recorded checks", String(info.recorded_checks)],
          ];
          if (Number.isSafeInteger(info.backup.completed_ms)) {
            latest.push(["Last completed backup", new Date(info.backup.completed_ms).toLocaleString()]);
          }
          if (Number.isSafeInteger(info.backup.scope_ledger_events_since_completion)) {
            latest.push(["Compartment activity events since backup", String(info.backup.scope_ledger_events_since_completion)]);
          }
          const pool = info.worker_pool;
          if (pool?.available) latest.push(["Active network workers", String(pool.active)],
            ["Waiting network workers", String(pool.waiting)]);
          if (process.available) latest.push(["Runtime memory footprint", sizeLabel(process.runtime_footprint_bytes)]);
          for (const [kind, check] of Object.entries(info.checks)) latest.push([caption(kind), caption(check.state)]);
          details.replaceChildren(facts(latest));
          const recommendations = (info.recommendations ?? []).map(code => diagnosticRecommendations[code]).filter(Boolean);
          if (recommendations.length) {
            const list = element("ul");
            list.append(...recommendations.map(message => element("li", message)));
            details.append(element("h3", "Recovery recommendations"), list);
          }
        }
        pane.append(details);
        try {
          const info = await api("diagnostics-status", {compartment: scope.id});
          if (marker !== generation) return true;
          show(info);
          pane.append(action("Run scoped checks", () => run(async () => {
            const info = await api("diagnostics-check", {compartment: scope.id, confirmed: true});
            if (marker !== generation) return;
            show(info);
            support.replaceChildren();
            await refreshHistory();
          })));
          pane.append(action("Show support report", () => run(async () => {
            const report = await api("diagnostics-support", {compartment: scope.id});
            if (marker === generation) support.replaceChildren(element("h3", "Support report"),
              element("pre", JSON.stringify(report, null, 2), "diagnostic-support"));
          })), support, history);
          await refreshHistory();
        } catch (error) {
          if (error.code !== "operation_unavailable") throw error;
        }
        pane.append(action("Open Terminal", () => navigate("terminal")));
      }
    }
    if (marker === generation) target.append(pane);
    return true;
  }
  return false;
}

async function render(query, offset = 0, mode = byId("search-mode").value) {
  if (!session) return;
  releaseDocumentMedia();
  const marker = ++generation;
  const current = byId("compartment");
  const compartment = current.value;
  const heading = byId("view-title");
  heading.textContent = query ? "Search results" : viewTitles[view];
  decorateWithIcon(heading, document.querySelector(`nav button[data-view="${query ? "search" : view}"]`)?.dataset.icon);
  const quick = ["overview", "documents", "search"].includes(view);
  byId("write-controls").hidden = !compartment || !(quick || ["notebook", "intelligence", "missions", "dossiers"].includes(view));
  byId("search").hidden = !quick || !compartment;
  for (const button of document.querySelectorAll("[data-view]")) {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  const results = byId("results");
  const searchSummary = byId("search-summary");
  searchSummary.textContent = "";
  results.replaceChildren();
  const data = await api("workstation-overview", { compartment, include_dashboard: view === "overview" });
  if (marker !== generation) return;
  showContext(data);
  if (await administration(results, data, marker)) return;
  if (!compartment && view !== "activity") {
    const pane = section("No compartment selected");
    pane.append(element("p", "Select an unlocked compartment to see its records and approvals.", "muted"),
      action("Manage compartments", () => navigate("compartments")));
    results.append(pane);
    return;
  }
  const scope = data.compartment;
  if (view === "overview") { showDashboard(results, data, marker); return; }
  if (view === "analyst") { await showAnalyst(results, scope, marker); return; }
  if (view === "firewall") {
    const pane = section("Pending authorization reviews");
    populateRows(pane, scope.pending.map(item => row({ title: caption(item.operation), kind: item.id },
      "Expires " + new Date(item.expires_ms).toLocaleTimeString(), false, false)), "No pending authorizations.");
    results.append(pane);
    return;
  }
  if (view === "automation") {
    const pane = section("Configured workflows");
    populateRows(pane, scope.workflows.map(job => row({ title: job.name, kind: caption(job.state) },
      caption(job.workflow) + (job.last_status ? " · Last run " + caption(job.last_status) : ""), false, false)),
    "No workflows configured for this compartment.");
    results.append(pane);
    return;
  }
  if (view === "terminal") {
    await showTerminal(compartment, marker, results);
    return;
  }
  if (view === "graph" || view === "timeline") {
    await showVisualization(results, compartment, view === "graph" ? "relationships" : "timeline", marker);
    return;
  }
  if (view === "board") {
    await showBoard(results, compartment, marker);
    return;
  }
  if (view === "dossiers") {
    await showReports(results, compartment, marker);
    return;
  }
  if (view === "activity" && compartment) {
    await showScopedActivity(results, compartment, marker);
    return;
  }

  let result;
  const output = [];
  if (view === "activity") {
    result = await api("activity");
    for (const entry of result.entries) {
      const stamp = new Date(entry.timestamp_ms).toLocaleString();
      output.push(row({ title: entry.action, kind: "#" + entry.sequence }, stamp, false, false));
    }
  } else if (view === "search" && query) {
    result = await retrieveSearch(query, compartment, mode, offset);
    for (const item of result.hits) output.push(row(item, item.excerpt));
  } else if (view === "search") {
    results.append(element("p", "Enter a query to search the selected compartment.", "muted"));
    return;
  } else {
    const kinds = { documents: "document", evidence: "document", dossiers: "dossier",
      notebook: "note", missions: "mission", intelligence: intelligenceKind };
    const operation = view === "missions" ? "mission-list" : "records";
    result = await api(operation, { compartment, kind: kinds[view], limit: 100 });
    for (const item of result.records) output.push(row(item, view === "missions" ? caption(item.status) : ""));
  }
  if (marker !== generation) return;
  results.replaceChildren(...(output.length ? output : [element("p", "No matching records.")]));
  if (view === "intelligence") {
    const label = element("label", "Intelligence type");
    const select = element("select");
    select.id = "intelligence-kind";
    label.htmlFor = select.id;
    for (const kind of ["claim", "finding", "hypothesis", "gap", "entity"]) {
      const option = element("option", caption(kind));
      option.value = kind;
      select.append(option);
    }
    select.value = intelligenceKind;
    select.addEventListener("change", () => {
      intelligenceKind = select.value;
      run(() => render()).then(() => byId("intelligence-kind")?.focus());
    });
    const filter = element("div", undefined, "view-filter");
    filter.append(label, select);
    results.prepend(filter);
  }
  if (query) {
    if (result.total > result.limit) results.append(searchPaging(result, query, mode));
    if (!result.total) searchSummary.textContent = "No records matched your search.";
    else {
      const range = `${result.offset + 1} to ${Math.min(result.offset + result.limit, result.total)}`;
      searchSummary.textContent = `Showing records ${range} of ${result.total}.`;
    }
    if (result.semantic) {
      const { indexed, records } = result.semantic;
      const coverage = indexed
        ? `Semantic index covers ${indexed} of ${records} records.`
        : "The semantic index is empty. Build it with the Citadel CLI.";
      searchSummary.textContent += " " + coverage;
    }
  }
}

byId("compartment").addEventListener("change", () => run(() => render()));
for (const button of document.querySelectorAll("[data-view]")) {
  button.addEventListener("click", () => navigate(button.dataset.view));
}
byId("search").addEventListener("submit", event => {
  event.preventDefault();
  run(() => {
    view = "search";
    return render(byId("query").value.trim());
  });
});

function openEditor(mode, previous) {
  editorMode = mode;
  editorPrevious = previous?.id ?? "";
  byId("editor-form").reset();
  byId("editor-title").textContent = { record: "New record", text: "Import text", file: "Import file" }[mode];
  if (previous) {
    byId("editor-title").textContent = mode === "file" ? "Import new file version" : "Import new text version";
    byId("title").value = previous.title.slice(0, 80);
    byId("classification").value = previous.classification;
  }
  byId("record-kind").hidden = mode !== "record";
  byId("editor-text").hidden = mode === "file";
  byId("editor-file").hidden = mode !== "file";
  byId("document-ocr-option").hidden = true;
  byId("document-archive-option").hidden = true;
  byId("document-directory-option").hidden = Boolean(previous);
  byId("document-file").multiple = !previous;
  byId("document-file").required = mode === "file";
  byId("title").hidden = false;
  byId("title").required = true;
  byId("editor-title-label").hidden = false;
  byId("document-selection").textContent = previous ? "Select one file up to 256 KiB." :
    "Up to 16 files, 256 KiB per file and 320 KiB total.";
  byId("editor").querySelector("[data-dialog-notice]").textContent = "";
  byId("editor").showModal();
  byId("title").focus();
}

function selectedDocuments() {
  const folder = byId("document-directory").files;
  return Array.from(folder.length ? folder : byId("document-file").files);
}

function labelSelectedFiles() {
  const files = selectedDocuments();
  const folder = byId("document-directory").files.length > 0;
  const batch = folder || files.length > 1;
  const file = files[0];
  if (file && !batch && !byId("title").value) byId("title").value = file.name.slice(0, 80);
  byId("title").hidden = batch;
  byId("title").required = !batch;
  byId("editor-title-label").hidden = batch;
  byId("document-file").required = !folder;
  byId("document-ocr").checked = false;
  byId("document-ocr-option").hidden = batch || !file || !/\.(pdf|png|jpe?g)$/i.test(file.name);
  byId("document-archive").checked = false;
  byId("document-archive-option").hidden = !archiveIntakeAvailable || Boolean(editorPrevious) ||
    batch || !file || !/\.zip$/i.test(file.name);
  byId("document-selection").textContent = files.length ? `${files.length} file${files.length === 1 ? "" : "s"} selected.` :
    "Up to 16 files, 256 KiB per file and 320 KiB total.";
}
byId("document-file").addEventListener("change", () => {
  byId("document-directory").value = "";
  labelSelectedFiles();
});
byId("document-directory").addEventListener("change", () => {
  byId("document-file").value = "";
  labelSelectedFiles();
});
byId("editor-file").addEventListener("dragover", event => event.preventDefault());
byId("editor-file").addEventListener("drop", event => {
  event.preventDefault();
  const files = event.dataTransfer.files;
  if (files.length < 1 || files.length > (editorPrevious ? 1 : 16)) {
    notice(editorPrevious ? "Drop one file for this revision." : "Drop up to 16 files.");
    return;
  }
  byId("document-directory").value = "";
  byId("document-file").files = files;
  labelSelectedFiles();
});

byId("add-document").addEventListener("click", () => openEditor("text"));
byId("add-file").addEventListener("click", () => openEditor("file"));
byId("add-record").addEventListener("click", () => openEditor("record"));
byId("close-editor").addEventListener("click", () => byId("editor").close());
byId("editor").addEventListener("close", () => {
  editorPrevious = "";
  byId("editor").querySelector("[data-dialog-notice]").textContent = "";
});
byId("editor-form").addEventListener("submit", event => {
  event.preventDefault();
  run(async () => {
    const marker = generation;
    const fields = {
      compartment: byId("compartment").value,
      title: byId("title").value,
      classification: Number(byId("classification").value),
    };
    if (editorPrevious) fields.previous_revision = editorPrevious;
    const body = byId("body").value;
    let importedCount = 0;
    if (editorMode === "file") {
      const files = selectedDocuments();
      if (files.length > 16 || files.reduce((size, file) => size + file.size, 0) > 327680) {
        throw new Error("Select up to 16 files totaling 320 KiB.");
      }
      if (files.length > 1 || byId("document-directory").files.length) {
        if (editorPrevious) throw new Error("A document revision requires one file.");
        const entries = [];
        for (const file of files) {
          const source = await encodeSelectedFile(file);
          if (marker !== generation) return;
          entries.push({filename: file.name, relative_path: file.webkitRelativePath || file.name, source});
        }
        const result = await api("import-selected-files", {compartment: fields.compartment,
          classification: fields.classification, files: entries});
        importedCount = result.records.length;
      } else {
        const file = files[0];
        const source = await encodeSelectedFile(file);
        if (marker !== generation) return;
        if (byId("document-ocr").checked) fields.ocr = true;
        const payload = { ...fields, filename: file.name, source };
        if (byId("document-archive").checked && !byId("document-archive-option").hidden) {
          const result = await api("import-selected-archive", payload);
          importedCount = result.records.length;
        } else {
          await api("import-selected-file", payload);
        }
      }
    } else if (editorMode === "text") {
      await api("import-text", { ...fields, source: body });
    } else {
      await api("record-add", { ...fields, body, kind: byId("kind").value });
    }
    if (marker !== generation) return;
    event.target.reset();
    byId("editor").close();
    if (editorMode !== "record") view = "documents";
    await render();
    if (importedCount) notice(`Imported ${importedCount} document${importedCount === 1 ? "" : "s"}.`);
  }).then(() => {
    if (session && !byId("editor").open) focusUnlockedWorkspace();
  });
});

async function connectWorkstation(code) {
  if (token || authorizationRevoked) return;
  if (code.length !== 43 || /[^A-Za-z0-9_-]/.test(code)) throw new Error("Enter the listener access code from Citadel.");
  token = code;
  try {
    await refreshProtection();
    await vaults();
    const capabilities = await api("api-capabilities", {}, null);
    archiveIntakeAvailable = capabilities.operations.retrieval.includes("import-selected-archive");
    backupDiagnosticsAvailable = capabilities.operations.recovery?.includes("workstation-backup-diagnose") ?? false;
  } catch (error) {
    token = "";
    throw error;
  }
  byId("connect").hidden = true;
  byId("vault-access").hidden = false;
  byId("passphrase").focus();
}

byId("connect").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  const input = byId("access-code");
  const code = input.value.trim();
  form.reset();
  button.disabled = true;
  notice("");
  try {
    await connectWorkstation(code);
  } catch (error) {
    notice(error.status === 403 ? "Citadel rejected the listener access code." : error.message);
    input.focus();
  } finally {
    button.disabled = false;
  }
});
