"use strict";

async function showRecovery(target, marker) {
  const pane = section("Managed encrypted backups");
  const slots = element("div");
  const review = element("div");
  const outcome = element("div");
  target.append(pane);

  function backupPassphrase(parent) {
    const label = element("label", "Backup passphrase (optional)");
    const input = element("input");
    input.type = "password";
    input.autocomplete = "off";
    label.append(input);
    parent.append(label);
    return input;
  }

  function credentials(field) {
    const passphrase = field.value;
    field.value = "";
    return passphrase ? {backup_passphrase: passphrase} : {};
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
    slots.append(facts(locations), action("Review new vault backup", () => run(() => prepare("create"))));
    slots.append(element("h3", "Backup slots"));
    if (!listing.slots.length) slots.append(element("p", "No backups at this location."));
    for (const slot of listing.slots) {
      const line = element("details");
      line.append(element("summary", slot.id + " · " + caption(slot.state)));
      if (slot.state === "complete") {
        const password = backupPassphrase(line);
        line.append(action("Verify backup", () => run(async () => {
          review.replaceChildren();
          outcome.replaceChildren();
          const result = await api("workstation-backup-health", {slot: slot.id, ...credentials(password)});
          if (marker !== generation) return;
          outcome.append(element("h3", "Backup verification"),
            facts([
              ["Slot", slot.id], ["Health", caption(result.health)], ["Backup format", result.backup_format],
              ["Verified originals", String(result.objects_verified)],
              ["Created", result.created_ms ? new Date(result.created_ms).toLocaleString() : "Unavailable"],
            ]));
        })));
        if (listing.rehearsal_home) line.append(action("Review rehearsal", () => run(() => prepare("rehearse", slot.id))));
      }
      if (slot.state === "staged") line.append(action("Review resume", () => run(() => prepare("resume", slot.id))));
      slots.append(line);
    }
    if (listing.rehearsals.length) {
      const list = element("ul");
      for (const slot of listing.rehearsals) list.append(element("li", slot.id + " · " + caption(slot.state)));
      slots.append(element("h3", "Rehearsal copies"), list);
    }
  }

  async function prepare(actionName, sourceSlot = "") {
    review.replaceChildren();
    outcome.replaceChildren();
    const plan = await api("workstation-backup-review", {action: actionName, source_slot: sourceSlot});
    if (marker !== generation) return;
    const isRehearsal = actionName === "rehearse";
    const title = isRehearsal ? "Reviewed recovery rehearsal" : "Reviewed encrypted vault backup";
    const details = [
      ["Scope", "Entire vault, including locked compartments"],
      ["Operation", caption(plan.action)],
      ["Destination", plan.destination],
      ["Expires", new Date(plan.expires_ms).toLocaleTimeString()],
    ];
    if (plan.source_location) details.push(["Backup source", plan.source_location]);
    const controls = element("div", undefined, "annotation-form");
    const password = isRehearsal && backupPassphrase(controls);
    controls.append(action(isRehearsal ? "Restore and verify separate copy" : "Create encrypted backup", () => run(async () => {
      const result = await api("workstation-backup-run", {
        action: plan.action, source_slot: plan.source_slot, slot: plan.slot, approval: plan.approval,
        expires_ms: plan.expires_ms, confirmed: true, ...(password ? credentials(password) : {}),
      });
      if (marker !== generation) return;
      review.replaceChildren();
      await refresh();
      if (marker !== generation) return;
      const receipt = [["Destination", result.path], ["Ciphertext bytes", sizeLabel(result.ciphertext_bytes)]];
      if (isRehearsal) receipt.push(["Verified restored originals", String(result.restored_verification.objects_verified)]);
      outcome.append(element("h3", isRehearsal ? "Rehearsal copy verified" : "Encrypted backup completed"),
        facts(receipt));
    })), action("Discard recovery review", () => review.replaceChildren()));
    review.append(element("h3", title), facts(details),
      element("p", isRehearsal ? "Restore and verify a copy in the separate rehearsal location." :
        "Save the encrypted catalog and original ciphertext to the reviewed location."),
      controls);
  }

  pane.append(slots, review, outcome);
  await refresh();
}
