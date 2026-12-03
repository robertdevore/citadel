"use strict";

function dashboardMetrics(scope) {
  const metrics = element("dl", undefined, "metrics");
  const intelligence = ["claim", "finding", "hypothesis", "gap"]
    .reduce((sum, kind) => sum + (scope.counts[kind] ?? 0), 0);
  const values = [["Records", scope.total], ["Documents", scope.counts.document ?? 0],
    ["Intelligence records", intelligence], ["Pending approvals", scope.pending_count]];
  for (const [label, value] of values) {
    const pair = element("div", undefined, "metric");
    const reading = element("dd", value.toLocaleString());
    if (label === "Pending approvals" && value > 0) reading.dataset.emphasis = "true";
    pair.append(element("dt", label), reading);
    metrics.append(pair);
  }
  return metrics;
}

function chooseDocuments(pane, scope, marker) {
  const documents = scope.dashboard.records.document ?? [];
  if (documents.length < 2) {
    pane.append(element("p", "Import two documents in this compartment to compare their extracted text.", "muted"));
    return;
  }
  const form = element("form", undefined, "compare-form");
  const fields = element("div", undefined, "compare-fields");
  const output = element("div");
  output.setAttribute("aria-live", "polite");
  const listed = new Set(documents.map(document => document.id));
  const total = scope.counts.document ?? documents.length;
  let offset = 0;
  function option(document) {
    const node = element("option", document.title);
    node.value = document.id;
    return node;
  }
  const inputs = ["First document", "Second document"].map((label, index) => {
    const field = element("div");
    const select = element("select");
    select.id = "compare-document-" + index;
    const title = element("label", label);
    title.htmlFor = select.id;
    select.append(...documents.map(option));
    select.selectedIndex = index;
    select.addEventListener("change", () => output.replaceChildren());
    field.append(title, select);
    fields.append(field);
    return select;
  });
  function addChoices(records) {
    for (const record of records) {
      if (listed.has(record.id)) continue;
      listed.add(record.id);
      for (const input of inputs) input.append(option(record));
    }
  }
  const submit = element("button", "Compare documents");
  submit.type = "submit";
  form.append(fields, submit);
  form.addEventListener("submit", event => {
    event.preventDefault();
    run(() => showDocumentPair(output, scope.id, inputs[0].value, inputs[1].value, marker));
  });
  pane.append(form);
  if (listed.size < total) {
    const status = element("p", undefined, "muted");
    status.setAttribute("role", "status");
    status.tabIndex = -1;
    function showCount(count) {
      status.textContent = `${listed.size} of ${count} documents available`;
    }
    showCount(total);
    const more = action("Load more documents", async () => {
      const retainFocus = document.activeElement === more;
      await run(async () => {
        const page = await api("records", {compartment: scope.id, kind: "document", offset, limit: 20});
        if (marker !== generation || !form.isConnected) return;
        offset += page.records.length;
        addChoices(page.records);
        showCount(page.total);
        more.hidden = page.records.length === 0 || offset >= page.total || listed.size >= page.total;
      });
      if (retainFocus && more.hidden && status.isConnected && document.activeElement === document.body) status.focus();
    });
    form.append(more, status);
    const lookup = element("form", undefined, "compare-form");
    const term = element("input");
    term.type = "search";
    term.required = true;
    term.maxLength = 180;
    const find = element("button", "Find by title");
    find.type = "submit";
    const matches = element("p", undefined, "muted");
    matches.setAttribute("role", "status");
    lookup.append(labeledField("Document title contains", term, "compare-title"), find, matches);
    lookup.addEventListener("submit", event => {
      event.preventDefault();
      const title = term.value.trim();
      if (!title) return;
      run(async () => {
        const found = await api("records", {compartment: scope.id, kind: "document", title_contains: title, limit: 20});
        if (marker !== generation || !lookup.isConnected) return;
        if (found.title_contains !== title) throw new Error("Restart Citadel to use document title lookup.");
        addChoices(found.records);
        showCount(total);
        more.hidden = listed.size >= total;
        matches.textContent = found.total === 0 ? "No matching document titles." :
          found.total > found.records.length ? `Added up to 20 of ${found.total} matching choices. Narrow the title to find others.` :
          `${found.total} matching document ${found.total === 1 ? "choice is" : "choices are"} available.`;
      });
    });
    pane.append(lookup);
  }
  pane.append(output);
}

function panelFor(configuration, data, marker) {
  const { id } = configuration;
  const scope = data.compartment;
  const vault = data.vault;
  const source = scope.dashboard;
  const name = source.layout.panel_names[id];
  const pane = id === "metrics" ? dashboardMetrics(scope) : section(name, dashboardIcons.get(id));
  pane.dataset.panel = id;
  pane.dataset.width = configuration.width;
  if (id === "metrics") {
    pane.setAttribute("aria-label", name);
    return pane;
  }
  const kinds = { documents: "document", missions: "mission", findings: "finding", gaps: "gap",
    evidence: "document", notes: "note", conversations: "conversation", timeline: "event", deliverables: "dossier" };
  if (kinds[id]) {
    const items = source.records[kinds[id]] ?? [];
    const description = item => {
      if (id === "evidence") return item.processing ? "Receipt · " + caption(item.processing) : "Original preserved";
      if (id === "timeline") return item.date;
      return new Date(item.created_ms).toLocaleString();
    };
    populateRows(pane, items.map(item => row(item, description(item))), "No records for this panel.");
  } else if (id === "recent") {
    populateRows(pane, scope.recent.map(item => row(item, new Date(item.created_ms).toLocaleString())),
      "This compartment has no records.");
  } else if (id === "activity") {
    populateRows(pane, scope.activity.map(item => row({ title: item.action, kind: "#" + item.sequence },
      new Date(item.timestamp_ms).toLocaleString(), false, false)), "No recorded activity in this compartment.");
  } else if (id === "authorizations") {
    populateRows(pane, scope.pending.map(item => row({ title: caption(item.operation), kind: item.id },
      "Expires " + new Date(item.expires_ms).toLocaleTimeString(), false, false)), "No pending authorizations.");
  } else if (id === "automation") {
    const scheduled = scope.workflows.filter(job => job.next_ms !== null).sort((a, b) => a.next_ms - b.next_ms);
    populateRows(pane, scheduled.map(job => row({ title: job.name, kind: caption(job.state) },
      "Next run " + new Date(job.next_ms).toLocaleString(), false, false)), "No automations are scheduled.");
  } else if (id === "claims") {
    const items = [...(source.records.claim ?? []), ...(source.records.hypothesis ?? [])];
    items.sort((a, b) => b.created_ms - a.created_ms);
    populateRows(pane, items.slice(0, 6).map(item => row(item)), "No claims or hypotheses are recorded.");
  } else if (id === "briefing") {
    populateRows(pane, source.briefings.map(item => row(item)), "No mission briefing has been generated.");
  } else if (id === "comparison") {
    chooseDocuments(pane, scope, marker);
  } else if (id === "vault") {
    pane.append(facts([["Vault", vault.name], ["Storage format", "v" + vault.storage_format],
      ["State", vault.archived ? "Archived" : "Open"]]));
  } else if (id === "compartment") {
    pane.append(facts([["Compartment", scope.name], ["Classification", classifications[scope.classification]],
      ["Policy revision", scope.policy_version]]));
  } else if (id === "model") {
    pane.append(facts([["Provider policy", providerCaption(scope)], ["Transport", transportOffline ? "Offline" : "Local only"]]));
    pane.append(action("Open Analyst", () => navigate("analyst")));
  } else if (id === "storage") {
    const limits = vault.storage_limits;
    pane.append(facts([["Selected original bytes", sizeLabel(scope.original_bytes)],
      ["Vault original quota", limits.original_bytes === null ? "Unset" : sizeLabel(limits.original_bytes)],
      ["Vault record quota", limits.records === null ? "Unset" : limits.records.toLocaleString()]]));
  } else if (id === "backup") {
    const backup = vault.last_backup;
    if (backup) pane.append(facts([["Last completed", new Date(backup.completed_ms).toLocaleString()],
      ["Snapshot", backup.snapshot_id], ["Ciphertext", sizeLabel(backup.ciphertext_bytes)]]));
    else pane.append(element("p", "No completed backup is recorded for this vault.", "muted"));
  } else if (id === "keys") {
    pane.append(facts([["Vault generation", vault.key_generation], ["Compartment generation", scope.key_generation],
      ["Recovery credential", vault.recovery_enabled ? "Configured" : "Not configured"]]));
  } else if (id === "graph") {
    pane.append(facts([["Entities", scope.counts.entity ?? 0], ["Relationships", scope.counts.relationship ?? 0]]),
      action("Open graph", () => navigate("graph")), action("Open board", () => navigate("board")));
  }
  return pane;
}

function editDashboard(scope, layout, active, marker) {
  const dialog = byId("layout-editor");
  const form = element("form");
  const name = element("input");
  name.id = "layout-name";
  name.maxLength = 80;
  name.required = true;
  const saved = layout.custom.some(item => item.id === active.id);
  if (saved) name.value = active.name;
  const label = element("label", "Layout name");
  label.htmlFor = name.id;
  const choices = element("ul", undefined, "layout-choices");
  const ordered = [...active.panels];
  const selected = new Set(ordered.map(panel => panel.id));
  for (const id of Object.keys(layout.panel_names)) {
    if (!selected.has(id)) ordered.push({ id, width: "half" });
  }
  function refreshOrder() {
    const rows = [...choices.children];
    for (const [index, line] of rows.entries()) {
      line.querySelector('[data-move="up"]').disabled = index === 0;
      line.querySelector('[data-move="down"]').disabled = index === rows.length - 1;
    }
  }
  for (const panel of ordered) {
    const title = layout.panel_names[panel.id];
    const line = element("li", undefined, "layout-choice");
    line.dataset.panel = panel.id;
    const checkbox = element("input");
    checkbox.type = "checkbox";
    checkbox.checked = selected.has(panel.id);
    checkbox.id = "layout-show-" + panel.id;
    const show = element("label", title, "layout-show");
    show.htmlFor = checkbox.id;
    show.prepend(checkbox);
    const width = element("select");
    width.setAttribute("aria-label", title + " width");
    for (const [key, text] of [["half", "Half width"], ["full", "Full width"]]) {
      const option = element("option", text);
      option.value = key;
      width.append(option);
    }
    width.value = panel.width;
    const up = action("↑", () => {
      line.previousElementSibling?.before(line);
      refreshOrder();
      (up.disabled ? down : up).focus();
    });
    up.dataset.move = "up";
    up.setAttribute("aria-label", "Move " + title + " up");
    const down = action("↓", () => {
      line.nextElementSibling?.after(line);
      refreshOrder();
      (down.disabled ? up : down).focus();
    });
    down.dataset.move = "down";
    down.setAttribute("aria-label", "Move " + title + " down");
    line.append(show, width, up, down);
    choices.append(line);
  }
  refreshOrder();
  const error = element("p", undefined, "layout-error");
  error.setAttribute("role", "alert");
  const actions = element("div", undefined, "actions");
  actions.append(action("Cancel", () => dialog.close()));
  const submit = element("button", "Save layout");
  submit.type = "submit";
  actions.append(submit);
  if (saved) {
    actions.prepend(action("Delete saved layout", () => {
      if (!window.confirm("Delete the saved layout “" + active.name + "”?")) return;
      update({ action: "delete", id: active.id });
    }));
    actions.prepend(action("Save as new", () => {
      if (!form.reportValidity()) return;
      store("");
    }));
  }
  function store(id) {
    const panels = [...choices.children].filter(line => line.querySelector('input[type="checkbox"]').checked)
      .map(line => ({ id: line.dataset.panel, width: line.querySelector("select").value }));
    update({ action: "save", id, name: name.value, panels });
  }
  function update(fields) {
    run(async () => {
      error.textContent = "";
      try {
        await api("dashboard-save", { compartment: scope.id, expected_revision: layout.revision, ...fields });
      } catch (failure) {
        if (failure.status === 403 || failure.name === "AbortError") throw failure;
        error.textContent = failure.message;
        return;
      }
      if (marker !== generation) return;
      dialog.close();
      await render();
    }).then(() => byId("dashboard-layout")?.focus());
  }
  form.addEventListener("submit", event => {
    event.preventDefault();
    store(saved ? active.id : "");
  });
  form.append(element("h2", "Edit dashboard layout"), label, name, choices, error, actions);
  dialog.replaceChildren(form);
  dialog.addEventListener("close", () => dialog.replaceChildren(), { once: true });
  dialog.showModal();
  name.focus();
}

function showDashboard(target, data, marker) {
  const scope = data.compartment;
  const layout = scope.dashboard.layout;
  const active = [...layout.presets, ...layout.custom].find(item => item.id === layout.active);
  const toolbar = element("div", undefined, "dashboard-toolbar");
  const label = element("label", "Workspace layout");
  const select = element("select");
  select.id = "dashboard-layout";
  label.htmlFor = select.id;
  for (const [title, entries] of [["Built-in", layout.presets], ["Saved", layout.custom]]) {
    if (!entries.length) continue;
    const group = element("optgroup");
    group.label = title;
    for (const item of entries) {
      const option = element("option", item.name);
      option.value = item.id;
      group.append(option);
    }
    select.append(group);
  }
  select.value = active.id;
  function activate(id) {
    run(async () => {
      await api("dashboard-save", { compartment: scope.id, expected_revision: layout.revision, action: "activate", id });
      if (marker === generation) await render();
    }).then(() => {
      if (select.isConnected) select.value = active.id;
      byId("dashboard-layout")?.focus();
    });
  }
  select.addEventListener("change", () => activate(select.value));
  const buttons = element("div", undefined, "actions");
  buttons.append(action("Edit layout", () => editDashboard(scope, layout, active, marker)));
  if (active.id !== "operations") buttons.append(action("Restore default layout", () => activate("operations")));
  toolbar.append(label, select, buttons);
  const dashboard = element("div", undefined, "dashboard-grid");
  if (!active.panels.length) dashboard.append(element("p", "This layout has no visible panels.", "muted"));
  else for (const config of active.panels) dashboard.append(panelFor(config, data, marker));
  target.append(toolbar, dashboard);
}
