"use strict";

const byId = id => document.getElementById(id);
const classifications = ["PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED", "CITADEL"];
const viewTitles = { records: "Records", graph: "Relationships", timeline: "Timeline", activity: "Activity" };
const token = location.hash.slice(1);
history.replaceState(null, "", "/");

let session = null;
let view = "records";
let generation = 0;
let editingDocument = false;
let pending = false;
let idle;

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
  idle = setTimeout(lock, 5 * 60 * 1000);
}

async function api(operation, fields = {}, access = session) {
  if (!token) throw new Error("Open the workstation URL printed by Citadel.");
  const response = await fetch("/api/v1/operations", {
    method: "POST",
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
    body: JSON.stringify({ operation, ...access, ...fields }),
  });
  const envelope = await response.json();
  if (!response.ok || !envelope.ok) throw new Error(envelope.error ?? "Operation failed.");
  return envelope.result;
}

async function run(work) {
  if (pending) return;
  pending = true;
  const compartmentControl = byId("compartment");
  compartmentControl.disabled = true;
  notice("");
  try {
    await work();
    resetIdle();
  } catch (error) {
    notice(error.message);
  } finally {
    compartmentControl.disabled = false;
    pending = false;
  }
}

function lock() {
  generation++;
  session = null;
  clearTimeout(idle);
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
  byId("passphrase").focus();
  notice("");
}
byId("lock").addEventListener("click", lock);
window.addEventListener("pagehide", lock);
for (const event of ["pointerdown", "keydown"]) document.addEventListener(event, resetIdle);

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
  const info = await api("vault-info", {}, access);
  if (marker !== generation) return;
  session = access;
  view = "records";
  byId("passphrase").value = "";
  byId("vault-title").textContent = info.name;
  byId("workstation").hidden = false;
  byId("access").hidden = true;
  byId("lock-state").textContent = "UNLOCKED";
  byId("lock").disabled = false;
  await compartments();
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

function row(item, description = "", clickable = true, classification = true) {
  const line = element("div", undefined, "row");
  const title = element(clickable ? "button" : "strong", item.title);
  if (clickable) {
    title.type = "button";
    title.addEventListener("click", () => run(() => inspect(item.id)));
  }
  const tag = classification ? classifications[item.classification] + " · " + item.kind : item.kind;
  line.append(title, element("span", tag, "tag"));
  if (description) line.append(element("p", description));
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

async function render(query) {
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

  let result;
  const output = [];
  if (view === "activity") {
    result = await api("activity");
    for (const entry of result.entries) {
      const stamp = new Date(entry.timestamp_ms).toLocaleString();
      output.push(row({ title: entry.action, kind: "#" + entry.sequence }, stamp, false, false));
    }
  } else if (query) {
    result = await api("search", { compartment, query });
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

function openEditor(isDocument) {
  editingDocument = isDocument;
  byId("editor-form").reset();
  byId("editor-title").textContent = isDocument ? "Import text" : "New record";
  byId("record-kind").hidden = isDocument;
  byId("editor").showModal();
}
byId("add-document").addEventListener("click", () => openEditor(true));
byId("add-record").addEventListener("click", () => openEditor(false));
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
    if (editingDocument) await api("import-text", { ...fields, source: body });
    else await api("record-add", { ...fields, body, kind: byId("kind").value });
    if (marker !== generation) return;
    event.target.reset();
    byId("editor").close();
    await render();
  });
});

run(vaults);
