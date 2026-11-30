"use strict";

const byId = id => document.getElementById(id);
const classifications = ["PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED", "CITADEL"];
const viewTitles = { records: "Records", graph: "Relationships", timeline: "Timeline", activity: "Activity",
  terminal: "Terminal" };
let token = location.hash.slice(1);
history.replaceState(null, "", "/");

let session = null;
let view = "records";
let generation = 0;
let editorMode = "record";
let pending = false;
let idle;
let idleDeadline = 0;
let idleMillis = 300000;
let lockOnHidden = false;
let authorizationRevoked = false;
let verifyingProtection = false;
let sessionRequests = new AbortController();
let activeSearch;

function notice(message) {
  byId("notice").textContent = message;
  byId("notice").hidden = !message;
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function resetIdle() {
  if (!session) return;
  clearTimeout(idle);
  idleDeadline = Date.now() + idleMillis;
  idle = setTimeout(lock, idleMillis);
}

async function api(operation, fields = {}, access = session, signal) {
  if (!token) throw new Error("Open the workstation URL printed by Citadel.");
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
    throw Object.assign(new Error(envelope.error ?? "Operation failed."), { status: response.status });
  }
  return envelope.result;
}

async function run(work) {
  if (pending) return;
  pending = true;
  const accessPanel = byId("access");
  const workstation = byId("workstation");
  accessPanel.inert = true;
  workstation.inert = true;
  notice("");
  try {
    await work();
  } catch (error) {
    if (error.status === 403) revokeWorkstation();
    else if (error.name !== "AbortError") notice(error.message);
  } finally {
    accessPanel.inert = false;
    workstation.inert = false;
    pending = false;
  }
}

function lock() {
  generation++;
  sessionRequests.abort();
  sessionRequests = new AbortController();
  activeSearch?.abort();
  session = null;
  clearTimeout(idle);
  idleDeadline = 0;
  byId("editor").close();
  for (const form of document.querySelectorAll("form")) form.reset();
  byId("results").replaceChildren();
  byId("compartment").replaceChildren();
  byId("vault-title").textContent = "";
  byId("scope").textContent = "";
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
window.addEventListener("pagehide", lock);

function revokeWorkstation() {
  authorizationRevoked = true;
  token = "";
  lock();
  byId("unlock").querySelector("button").disabled = true;
  byId("create-vault").querySelector("button").disabled = true;
  notice("Workstation authorization ended. Open the URL from a new Citadel listener.");
}

async function refreshProtection() {
  const status = await api("protection-status", {}, null);
  idleMillis = status.idle_seconds * 1000;
  lockOnHidden = status.lock_on_hidden;
  byId("network").textContent = status.offline ? "OFFLINE" : "LOCAL";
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
  view = "records";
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
  run(() => openVault(byId("vault").value, passphrase));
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
  });
});

async function compartments(preferred) {
  const marker = generation;
  const selected = byId("compartment");
  const { compartments: items } = await api("compartments");
  if (marker !== generation) return;
  selected.replaceChildren();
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

function row(item, description = "", clickable = true, classification = true) {
  const line = element("div", undefined, "row");
  const title = element(clickable ? "button" : "strong");
  if (item.field === "title") renderMarks(title, item.title, item.highlights, item.offset);
  else title.textContent = item.title;
  if (clickable) {
    title.type = "button";
    title.addEventListener("click", () => run(() => inspect(item.id)));
  }
  const tag = classification ? classifications[item.classification] + " · " + item.kind : item.kind;
  line.append(title, element("span", tag, "tag"));
  if (description && item.field !== "title") {
    const excerpt = element("p");
    renderMarks(excerpt, description, item.highlights);
    line.append(excerpt);
  }
  return line;
}

async function inspect(id) {
  const marker = generation;
  const item = await api("inspect", { compartment: byId("compartment").value, id });
  if (marker !== generation) return;
  const article = element("article", undefined, "record-view");
  article.append(element("h2", item.title), element("p", item.body || "No text available."));
  if (item.object) {
    article.append(element("p", "SHA-256 " + item.object.sha256, "mono"));
    const processing = item.details?.processing;
    if (processing) {
      const captions = {
        extracted: "Text extracted",
        "office-rejected": "Original preserved. Office text extraction was rejected.",
        "office-size-limit": "Original preserved. The document exceeds the Office processing limit.",
      };
      article.append(element("p", captions[processing.status] || "Original preserved without extracted text."));
      if (processing.segments.some(segment => segment.part !== "original")) {
        const details = element("details");
        details.append(element("summary", "Source parts"));
        const list = element("ul");
        for (const segment of processing.segments) {
          list.append(element("li", segment.part, "mono"));
        }
        details.append(list);
        article.append(details);
      }
    }
    const verify = element("button", "Verify original", "quiet");
    verify.type = "button";
    verify.addEventListener("click", () => run(async () => {
      await api("evidence-verify", { compartment: byId("compartment").value, id });
      if (marker === generation) notice("Original verified.");
    }));
    article.append(verify);
  }
  byId("results").querySelector(".record-view")?.remove();
  byId("results").prepend(article);
}

async function retrieveSearch(query, compartment, mode, offset) {
  const controller = new AbortController();
  activeSearch = controller;
  byId("cancel-search").hidden = false;
  try {
    return await api("search", { compartment, query, mode, offset }, session, controller.signal);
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

async function render(query, offset = 0, mode = byId("search-mode").value) {
  if (!session) return;
  const marker = ++generation;
  const current = byId("compartment");
  const selected = current.selectedOptions[0];
  const compartment = current.value;
  const scope = byId("scope");
  scope.textContent = selected ? classifications[selected.dataset.level] : "";
  byId("view-title").textContent = query ? "Search results" : viewTitles[view];
  byId("write-controls").hidden = view !== "records" || !compartment;
  byId("search").hidden = view !== "records" || !compartment;
  for (const button of document.querySelectorAll("[data-view]")) {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  const results = byId("results");
  results.replaceChildren();
  if (!compartment && view !== "activity") {
    results.append(element("p", "Create or unlock a compartment to begin."));
    return;
  }
  if (view === "terminal") {
    await showTerminal(compartment, marker, results);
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
  } else if (query) {
    result = await retrieveSearch(query, compartment, mode, offset);
    for (const item of result.hits) output.push(row(item, item.excerpt));
  } else if (view === "graph") {
    result = await api("graph", { compartment });
    const labels = new Map(result.nodes.map(node => [node.id, node.title]));
    for (const edge of result.edges) {
      const relation = edge.details;
      output.push(row(edge, labels.get(relation.from) + " → " + relation.relation + " → " + labels.get(relation.to)));
    }
    for (const node of result.nodes) output.push(row(node));
  } else if (view === "timeline") {
    result = await api("timeline", { compartment });
    for (const event of result.events) output.push(row(event, event.date));
  } else {
    result = await api("records", { compartment, limit: 100 });
    for (const item of result.records) output.push(row(item));
  }
  if (marker !== generation) return;
  results.replaceChildren(...(output.length ? output : [element("p", "No matching records.")]));
  if (query && result.total > result.limit) results.append(searchPaging(result, query, mode));
}

byId("compartment").addEventListener("change", () => run(() => render()));
for (const button of document.querySelectorAll("[data-view]")) {
  button.addEventListener("click", () => run(() => {
    view = button.dataset.view;
    return render();
  }));
}
byId("search").addEventListener("submit", event => {
  event.preventDefault();
  run(() => render(byId("query").value.trim()));
});

function openEditor(mode) {
  editorMode = mode;
  byId("editor-form").reset();
  byId("editor-title").textContent = { record: "New record", text: "Import text", file: "Import file" }[mode];
  byId("record-kind").hidden = mode !== "record";
  byId("editor-text").hidden = mode === "file";
  byId("editor-file").hidden = mode !== "file";
  byId("document-file").required = mode === "file";
  byId("editor").showModal();
}

function labelSelectedFile() {
  const file = byId("document-file").files[0];
  if (file && !byId("title").value) byId("title").value = file.name.slice(0, 80);
}
byId("document-file").addEventListener("change", labelSelectedFile);
byId("editor-file").addEventListener("dragover", event => event.preventDefault());
byId("editor-file").addEventListener("drop", event => {
  event.preventDefault();
  if (event.dataTransfer.files.length !== 1) {
    notice("Drop one file at a time.");
    return;
  }
  byId("document-file").files = event.dataTransfer.files;
  labelSelectedFile();
});

byId("add-document").addEventListener("click", () => openEditor("text"));
byId("add-file").addEventListener("click", () => openEditor("file"));
byId("add-record").addEventListener("click", () => openEditor("record"));
byId("close-editor").addEventListener("click", () => byId("editor").close());
byId("editor-form").addEventListener("submit", event => {
  event.preventDefault();
  run(async () => {
    const marker = generation;
    const fields = {
      compartment: byId("compartment").value,
      title: byId("title").value,
      classification: Number(byId("classification").value),
    };
    const body = byId("body").value;
    if (editorMode === "file") {
      const file = byId("document-file").files[0];
      const source = await encodeSelectedFile(file);
      if (marker !== generation) return;
      await api("import-selected-file", { ...fields, filename: file.name, source });
    } else if (editorMode === "text") {
      await api("import-text", { ...fields, source: body });
    } else {
      await api("record-add", { ...fields, body, kind: byId("kind").value });
    }
    if (marker !== generation) return;
    event.target.reset();
    byId("editor").close();
    await render();
  });
});

run(async () => { await refreshProtection(); await vaults(); });
