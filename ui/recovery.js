"use strict";

const backupDayMs = 24 * 60 * 60 * 1000;
const backupDays = days => `${days} ${days === 1 ? "day" : "days"}`;
const backupMiB = 1024 * 1024;

async function showRecovery(target, marker) {
  const pane = section("Managed encrypted backups");
  const slots = element("div");
  const review = element("div");
  const outcome = element("div");
  target.append(pane);

  async function runRecovery(work) {
    let heading;
    await run(async () => { heading = await work(); });
    if (marker === generation && heading?.isConnected) {
      heading.tabIndex = -1;
      heading.focus();
    }
  }

  function reviewAction(label, actionName, sourceSlot = "", limit, base) {
    return action(label, event => {
      if (limit && !limit.reportValidity()) return;
      const opener = event.currentTarget;
      const fields = {...(limit?.value ? {max_bytes: limit.valueAsNumber * backupMiB} : {}),
        ...(base?.value ? {base_slot: base.value} : {})};
      return runRecovery(() => prepare(actionName, sourceSlot, opener, fields));
    });
  }

  function backupPassphrase(parent, text = "Backup passphrase (optional)") {
    const label = element("label", text);
    const input = element("input");
    input.type = "password";
    input.autocomplete = "off";
    label.append(input);
    parent.append(label);
    return input;
  }

  function credentials(field, key = "backup_passphrase") {
    const passphrase = field.value;
    field.value = "";
    return passphrase ? {[key]: passphrase} : {};
  }

  async function refresh() {
    const listing = await api("workstation-backup-list");
    if (marker !== generation) return;
    slots.replaceChildren();
    if (!listing.configured) {
      slots.append(element("p", "Configure a private backup location when starting the workstation. Existing backups and recovery-token operations are available through the CLI."));
      return;
    }

    const locations = [["Backup location", listing.backup_home]];
    if (listing.rehearsal_home) locations.push(["Rehearsal location", listing.rehearsal_home]);
    if (listing.last_completed) {
      locations.push(["Last recorded backup", new Date(listing.last_completed.completed_ms).toLocaleString()]);
    }
    const transferControls = element("div", undefined, "annotation-form");
    const budgetLabel = element("label", backupDiagnosticsAvailable ?
      "Backup, verification, and rehearsal ciphertext limit in MiB (optional)" : "Backup and rehearsal ciphertext limit in MiB (optional)");
    const limit = element("input");
    limit.type = "number";
    limit.min = "1";
    limit.max = "65536";
    limit.step = "1";
    limit.placeholder = "8192";
    budgetLabel.append(limit);
    transferControls.append(budgetLabel);
    const completed = listing.slots.filter(slot => slot.state === "complete");
    let base;
    if (listing.incremental_supported && completed.length) {
      const baseLabel = element("label", "Incremental base (optional)");
      base = element("select", undefined, "recovery-base");
      const full = element("option", "Full backup");
      full.value = "";
      base.append(full);
      for (const slot of completed) {
        const option = element("option", slot.id);
        option.value = slot.id;
        base.append(option);
      }
      baseLabel.append(base);
      transferControls.append(baseLabel);
    }
    transferControls.append(reviewAction("Review new vault backup", "create", "", limit, base));
    slots.append(facts(locations), transferControls);
    slots.append(element("h3", "Backup slots"));
    if (!listing.slots.length) slots.append(element("p", "No backups at this location."));
    for (const slot of listing.slots) {
      const line = element("details");
      line.append(element("summary", slot.id + " · " + caption(slot.state)));
      if (slot.state === "complete") {
        const controls = element("div", undefined, "annotation-form");
        const password = backupPassphrase(controls);
        const ageLabel = element("label", "Maximum backup age in days (optional)");
        const ageLimit = element("input");
        ageLimit.type = "number";
        ageLimit.min = "1";
        ageLimit.max = "3650";
        ageLimit.step = "1";
        ageLabel.append(ageLimit);
        const manifestLabel = element("label", "Require a versioned manifest", "recovery-checkbox");
        const manifest = element("input");
        manifest.type = "checkbox";
        manifestLabel.prepend(manifest);
        controls.append(ageLabel, manifestLabel, action("Verify backup", () => {
          if (!ageLimit.reportValidity() || (backupDiagnosticsAvailable && !limit.reportValidity())) return;
          const max_age_ms = ageLimit.value ? ageLimit.valueAsNumber * backupDayMs : 0;
          return runRecovery(async () => {
            review.replaceChildren();
            outcome.replaceChildren();
            const operation = backupDiagnosticsAvailable ? "workstation-backup-diagnose" : "workstation-backup-health";
            const budget = backupDiagnosticsAvailable && limit.value ? {max_bytes: limit.valueAsNumber * backupMiB} : {};
            const result = await api(operation, {slot: slot.id, max_age_ms, require_manifest: manifest.checked,
              ...budget, ...credentials(password)});
            if (marker !== generation) return;
            const heading = element("h3", "Backup verification");
            if (result.verified === false) {
              outcome.append(heading, facts([["Slot", slot.id], ["Health", "Verification failed"]]), element("p", result.message));
              return heading;
            }
            const receipt = [
              ["Slot", slot.id], ["Health", caption(result.health)], ["Backup format", result.backup_format],
              ["Verified originals", String(result.objects_verified)],
              ["Created", result.created_ms ? new Date(result.created_ms).toLocaleString() : "Unavailable"],
            ];
            if (Number.isSafeInteger(result.vault_format)) receipt.push(["Vault format version", String(result.vault_format)]);
            if (Number.isSafeInteger(result.age_ms)) {
              const days = Math.floor(result.age_ms / backupDayMs);
              receipt.push(["Backup age", days === 0 ? "Less than one day" : backupDays(days)]);
            }
            if (result.max_age_ms > 0) {
              receipt.push(["Maximum backup age", backupDays(result.max_age_ms / backupDayMs)]);
            }
            outcome.append(heading, facts(receipt));
            return heading;
          });
        }));
        line.append(controls);
        if (listing.rehearsal_home) line.append(reviewAction("Review rehearsal", "rehearse", slot.id, limit));
      }
      if (slot.state === "staged") line.append(reviewAction("Review resume", "resume", slot.id));
      slots.append(line);
    }
    if (listing.rehearsals.length) {
      const list = element("ul");
      for (const slot of listing.rehearsals) list.append(element("li", slot.id + " · " + caption(slot.state)));
      slots.append(element("h3", "Rehearsal copies"), list);
    }
  }

  async function prepare(actionName, sourceSlot, opener, fields) {
    review.replaceChildren();
    outcome.replaceChildren();
    const plan = await api("workstation-backup-review", {action: actionName, source_slot: sourceSlot, ...fields});
    if (marker !== generation) return;
    const isRehearsal = actionName === "rehearse";
    const title = isRehearsal ? "Reviewed recovery rehearsal" : "Reviewed encrypted vault backup";
    const reviewedBudget = Number.isSafeInteger(plan.max_bytes) ? {max_bytes: plan.max_bytes} : {};
    const details = [
      ["Scope", "Entire vault, including locked compartments"],
      ["Operation", caption(plan.action)],
      ["Destination", plan.destination],
      ["Expires", new Date(plan.expires_ms).toLocaleTimeString()],
    ];
    if (reviewedBudget.max_bytes) details.push(["Ciphertext limit", `${plan.max_bytes.toLocaleString()} bytes`]);
    if (plan.source_location) details.push(["Backup source", plan.source_location]);
    if (plan.base_slot) details.push(["Incremental base", plan.base_slot]);
    const controls = element("div", undefined, "annotation-form");
    const password = isRehearsal && backupPassphrase(controls);
    const basePassword = plan.base_slot && backupPassphrase(controls, "Base backup passphrase (optional)");
    controls.append(action(isRehearsal ? "Restore and verify separate copy" : "Create encrypted backup", () => runRecovery(async () => {
      const result = await api("workstation-backup-run", {
        action: plan.action, source_slot: plan.source_slot, slot: plan.slot, approval: plan.approval,
        expires_ms: plan.expires_ms, ...reviewedBudget, confirmed: true, ...(password ? credentials(password) : {}),
        ...(basePassword ? {base_slot: plan.base_slot, ...credentials(basePassword, "base_passphrase")} : {}),
      });
      if (marker !== generation) return;
      review.replaceChildren();
      await refresh();
      if (marker !== generation) return;
      const receipt = [["Destination", result.path], ["Ciphertext bytes", sizeLabel(result.ciphertext_bytes)]];
      if (plan.base_slot) receipt.push(["Cloned originals", String(result.cloned_objects)]);
      if (isRehearsal) receipt.push(["Verified restored originals", String(result.restored_verification.objects_verified)]);
      const heading = element("h3", isRehearsal ? "Rehearsal copy verified" : "Encrypted backup completed");
      outcome.append(heading, facts(receipt));
      return heading;
    })), action("Discard recovery review", () => {
      review.replaceChildren();
      opener.focus();
    }));
    const heading = element("h3", title);
    review.append(heading, facts(details),
      element("p", isRehearsal ? "Restore and verify a copy in the separate rehearsal location." :
        "Save the encrypted catalog and original ciphertext to the reviewed location."),
      controls);
    return heading;
  }

  pane.append(slots, review, outcome);
  await refresh();
}
