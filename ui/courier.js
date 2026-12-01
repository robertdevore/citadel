"use strict";

function courierField(parent, name, type = "text") {
  const label = element("label", name);
  const input = element(type === "textarea" ? "textarea" : "input");
  if (type !== "textarea") input.type = type;
  input.autocomplete = "off";
  label.append(input);
  parent.append(label);
  return input;
}

function courierReview(review, imported) {
  const pane = element("div", undefined, "courier-review");
  const summary = [
    ["Package ID", review.package_id],
    ["Manifest SHA-256", review.sha256],
    ["Destination", review.destination],
    ["Source vault", review.source_vault],
    ["Source compartment", review.source_compartment],
    ["Classification", classifications[review.classification]],
  ];
  if (review.sender_signing_key) summary.push(["Verified sender signing key", review.sender_signing_key]);
  if (imported) summary.push(["Destination floor", classifications[review.target_classification_floor]]);
  pane.append(facts(summary));
  for (const [index, record] of review.records.entries()) {
    const details = element("details");
    details.open = true;
    details.append(element("summary", record.title + " · " + caption(record.kind)),
      element("pre", record.body || "No accompanying text."));
    const attributes = [
      ["Source record", record.origin],
      ["Record SHA-256", record.sha256],
      ["Classification", classifications[record.classification]],
    ];
    if (imported) attributes.push(["Imported as", classifications[review.target_classifications[index]]]);
    if (record.redacted) attributes.push(["Projection", "Reviewed redacted text"]);
    if (record.refs.length) attributes.push(["References", record.refs.join(", ")]);
    if (record.source_sha256) attributes.push(["Original SHA-256", record.source_sha256]);
    if (record.original) attributes.push(["Original attachment", record.original.format + " · " + sizeLabel(record.original.bytes)]);
    details.append(facts(attributes));
    if (Object.keys(record.details).length) {
      details.append(element("h3", "Structured fields"), element("pre", JSON.stringify(record.details, null, 2)));
    }
    pane.append(details);
  }
  return pane;
}

function courierDownload(packageId, encrypted) {
  const anchor = element("a");
  const url = URL.createObjectURL(new Blob([encrypted], {type: "application/json"}));
  anchor.href = url;
  anchor.download = "citadel-" + packageId + ".courier.json";
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function courierExportPane(scope, marker) {
  const pane = section("Create a Courier package");
  const pick = element("div");
  const selection = element("div");
  const review = element("div");
  const configuration = element("fieldset", undefined, "courier-form");
  const destination = courierField(configuration, "Pinned recipient destination (optional)");
  destination.placeholder = "x25519:…";
  const prepare = action("Review export", () => run(makeReview));
  configuration.append(prepare);
  pane.append(
    element("p", "Select Public or Internal records. Referenced records are included with the selection."),
    pick, selection, configuration, review,
    element("p", "Recipients can keep copies once they decrypt a package.", "muted"),
  );

  const chosen = new Map();
  const pageSize = 30;
  let offset = 0;
  let page = {records: [], total: 0};
  let ticket = null;

  async function loadPage(start) {
    const result = await api("courier-bundle-candidates", {compartment: scope.id, offset: start, limit: pageSize});
    if (marker !== generation) return;
    offset = start;
    page = result;
    showPicker();
  }

  async function addCandidate(candidate) {
    const additions = new Map();
    const available = new Map(page.records.map(record => [record.id, record]));
    const pendingIds = [candidate.id];
    for (const id of pendingIds) {
      if (chosen.has(id) || additions.has(id)) continue;
      if (chosen.size + additions.size === 16) throw new Error("A package can contain up to 16 records, including references.");
      let record = available.get(id);
      if (!record) {
        try {
          const result = await api("courier-bundle-candidates", {compartment: scope.id, id});
          record = result.records[0];
        } catch (error) {
          if (error.code === "operation_failed") throw new Error("A referenced record is unavailable for Courier exchange.");
          throw error;
        }
      }
      if (marker !== generation) return;
      additions.set(id, record);
      pendingIds.push(...record.refs);
    }
    for (const [id, record] of additions) chosen.set(id, {record});
    showSelection();
    showPicker();
  }

  function showPicker() {
    pick.replaceChildren();
    if (!page.total) {
      pick.append(element("p", "No eligible records in this compartment.", "muted"));
      return;
    }
    const list = element("div");
    for (const record of page.records) {
      const button = action("Add " + record.title, () => run(() => addCandidate(record)));
      button.disabled = Boolean(ticket) || chosen.has(record.id);
      const line = element("div", undefined, "row");
      line.append(button, element("span", classifications[record.classification] + " · " + caption(record.kind), "tag"));
      list.append(line);
    }
    const paging = element("div", undefined, "actions");
    const previous = action("Previous records", () => run(() => loadPage(offset - pageSize)));
    previous.disabled = Boolean(ticket) || offset === 0;
    const next = action("Next records", () => run(() => loadPage(offset + pageSize)));
    next.disabled = Boolean(ticket) || offset + pageSize >= page.total;
    paging.append(previous, element("span", (offset + 1) + "–" + (offset + page.records.length) + " of " + page.total), next);
    pick.append(list, paging);
  }

  function showSelection() {
    selection.replaceChildren(element("h3", "Selected records (" + chosen.size + ")"));
    prepare.disabled = Boolean(ticket) || !chosen.size;
    configuration.disabled = Boolean(ticket);
    for (const [id, entry] of chosen) {
      const {record} = entry;
      const detail = element("details");
      const fields = element("fieldset", undefined, "courier-form");
      fields.disabled = Boolean(ticket);
      detail.append(element("summary", record.title), fields);
      if (!record.redaction_derivative) {
        const title = courierField(fields, "Replacement title");
        title.value = entry.title ?? "";
        const useBody = courierField(fields, "Use replacement text", "checkbox");
        useBody.checked = entry.useBody ?? false;
        const body = courierField(fields, "Replacement text", "textarea");
        body.value = entry.body ?? "";
        const original = record.original_available && courierField(fields, "Include verified original", "checkbox");
        if (original) original.checked = entry.original ?? false;
        const changed = () => {
          entry.title = title.value;
          entry.body = body.value;
          entry.useBody = useBody.checked;
          body.disabled = !entry.useBody;
          if (original) {
            original.disabled = Boolean(entry.title) || entry.useBody;
            if (original.disabled) original.checked = false;
            entry.original = original.checked;
          }
        };
        fields.addEventListener("input", changed);
        changed();
      } else fields.append(element("p", "Saved redaction derivative.", "muted"));
      fields.append(action("Remove " + record.title, () => {
        chosen.delete(id);
        showSelection();
        showPicker();
      }));
      selection.append(detail);
    }
  }

  async function makeReview() {
    const missing = [...chosen.values()].some(({record}) => record.refs.some(id => !chosen.has(id)));
    if (missing) throw new Error("Add the selected records’ references before reviewing.");
    const entries = [...chosen.entries()].map(([id, entry]) => ({
      id, ...(entry.title ? {title: entry.title} : {}), ...(entry.useBody ? {body: entry.body} : {}),
      ...(entry.original ? {include_original: true} : {}),
    }));
    const target = destination.value.trim() || "local-stdout";
    const fields = {compartment: scope.id, destination: target, selection: entries};
    const result = await api("courier-bundle-propose", fields);
    if (marker !== generation) return;
    ticket = result;
    showSelection();
    showPicker();
    review.replaceChildren(element("h3", "Reviewed export"),
      element("p", "Review expires at " + new Date(result.expires_ms).toLocaleTimeString() + ".", "muted"),
      courierReview(result.review, false));
    const controls = element("div", undefined, "courier-form");
    const password = target === "local-stdout" && courierField(controls, "New package passphrase", "password");
    controls.append(action("Create encrypted package", () => run(async () => {
      const passphrase = password ? password.value : "";
      if (password) password.value = "";
      const exported = await api("courier-bundle-export", {
        ...fields, id: result.id, sha256: result.sha256, package_passphrase: passphrase, confirmed: true,
      });
      if (marker !== generation) return;
      ticket = null;
      chosen.clear();
      showSelection();
      showPicker();
      const encrypted = JSON.stringify(exported.package);
      review.replaceChildren(element("h3", "Encrypted package ready"));
      const data = courierField(review, "Encrypted package JSON", "textarea");
      data.readOnly = true;
      data.value = encrypted;
      review.append(action("Select encrypted package JSON", () => {
        data.focus();
        data.select();
      }));
      if (!navigator.userAgent.includes("CitadelDesktop")) {
        review.append(action("Download encrypted package", () => courierDownload(exported.package_id, encrypted)));
      }
    })), action("Discard export review", () => run(async () => {
      await api("courier-bundle-discard", {compartment: scope.id, id: result.id});
      if (marker !== generation) return;
      ticket = null;
      review.replaceChildren();
      showSelection();
      showPicker();
      notice("Export review discarded.");
    })));
    review.append(controls);
  }

  showSelection();
  return {pane, load: () => loadPage(0)};
}

function courierImportPane(scope, marker) {
  const pane = section("Import a Courier package");
  const inputs = element("div", undefined, "courier-form");
  const file = courierField(inputs, "Encrypted package file", "file");
  file.accept = ".json,application/json";
  const pasted = courierField(inputs, "Paste encrypted package JSON", "textarea");
  const password = courierField(inputs, "Incoming package passphrase", "password");
  const sender = courierField(inputs, "Pinned sender signing key");
  const preview = element("div");
  const reset = () => preview.replaceChildren();
  for (const input of [file, pasted, sender]) input.addEventListener("input", reset);

  async function prepare() {
    reset();
    const chosen = file.files[0];
    if (chosen && pasted.value.trim()) throw new Error("Choose a file or paste the encrypted package.");
    if (chosen?.size > 184320 || pasted.value.length > 184320) throw new Error("The encrypted package exceeds the file size limit.");
    const text = chosen ? await chosen.text() : pasted.value;
    let packet;
    try {
      packet = JSON.parse(text);
    } catch {
      throw new Error("Choose a valid encrypted Courier package.");
    }
    const passphraseMode = packet?.format === "citadel-courier/bundle-passphrase/v2";
    if (!passphraseMode && packet?.format !== "citadel-courier/bundle-recipient/v2") {
      throw new Error("Choose a version 2 Courier bundle.");
    }
    const fixed = {compartment: scope.id, package: packet};
    if (!passphraseMode) fixed.trusted_sender = sender.value.trim();
    const credentials = passphraseMode ? {package_passphrase: password.value} : {};
    password.value = "";
    const checked = await api("courier-bundle-review", {...fixed, ...credentials});
    if (marker !== generation) return;
    preview.append(element("h3", "Reviewed import into " + scope.name), courierReview(checked, true));
    if (checked.already_imported) {
      preview.append(element("p", "This package was already imported into this compartment."));
      return;
    }
    const confirmPassword = passphraseMode && courierField(preview, "Confirm incoming package passphrase", "password");
    preview.append(action("Import reviewed package", () => run(async () => {
      const unlock = confirmPassword ? {package_passphrase: confirmPassword.value} : {};
      if (confirmPassword) confirmPassword.value = "";
      const imported = await api("courier-bundle-import", {
        ...fixed, ...unlock, sha256: checked.sha256, target_compartment: checked.target_compartment,
        target_policy_version: checked.target_policy_version, reviewed_ms: checked.reviewed_ms,
        review_token: checked.review_token, confirmed: true,
      });
      if (marker !== generation) return;
      file.value = "";
      pasted.value = "";
      sender.value = "";
      const count = imported.records.length;
      preview.replaceChildren(element("p", "Imported " + count + (count === 1 ? " record." : " records.")),
        ...imported.records.map(record => row(record)));
    })), action("Discard import review", reset));
  }
  inputs.append(action("Review import", () => run(prepare)));
  pane.append(inputs, preview);
  return pane;
}

async function showCourier(target, scope, marker) {
  const outgoing = courierExportPane(scope, marker);
  target.append(outgoing.pane, courierImportPane(scope, marker));
  await outgoing.load();
}
