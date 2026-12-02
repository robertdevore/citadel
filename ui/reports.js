"use strict";

const reportTransitions = {
  draft: ["in-review"],
  "in-review": ["approved", "changes-requested"],
  "changes-requested": ["in-review"],
  approved: ["in-review"],
};

function reportOption(title, value) {
  const option = element("option", title);
  option.value = value;
  return option;
}

async function showReports(target, compartment, marker) {
  const index = await api("reports", {compartment});
  if (marker !== generation) return;
  const groups = await api("records", {compartment, kind: "dossier", limit: 100});
  if (marker !== generation) return;
  const pane = section("Intelligence reports");
  const editor = element("form", undefined, "report-form");
  const type = element("select");
  const title = element("input");
  title.maxLength = 180;
  const days = element("input");
  days.type = "number";
  days.min = "1";
  days.max = "90";
  days.required = true;
  const schedule = element("select");
  const draft = element("select");
  draft.append(reportOption("No AI-selected evidence", ""));
  for (const record of index.drafts) draft.append(reportOption(record.title, record.id));
  schedule.append(reportOption("No schedule", ""), reportOption("Daily", "86400000"),
    reportOption("Weekly", "604800000"));
  for (const template of index.templates) type.append(reportOption(template.title, template.type));
  function setDefaults() {
    const template = index.templates.find(item => item.type === type.value);
    title.placeholder = template.title;
    days.value = template.days;
  }
  type.value = "daily";
  type.addEventListener("change", setDefaults);
  setDefaults();
  const submit = element("button", "Create report");
  submit.type = "submit";
  const reviewDraft = action("Review selected excerpts", () => openRecord(draft.value));
  reviewDraft.disabled = true;
  draft.addEventListener("change", () => { reviewDraft.disabled = !draft.value; });
  schedule.addEventListener("change", () => {
    submit.textContent = schedule.value ? "Authorize schedule" : "Create report";
    draft.disabled = Boolean(schedule.value);
    reviewDraft.disabled = draft.disabled || !draft.value;
  });
  editor.append(labeledField("Report template", type, "report-type"),
    labeledField("Report title", title, "report-title"), labeledField("Reporting period in days", days, "report-days"),
    labeledField("Repeat interval", schedule, "report-schedule"));
  if (index.drafts.length) editor.append(labeledField("AI-selected evidence", draft, "report-draft"), reviewDraft);
  editor.append(submit);
  editor.addEventListener("submit", event => {
    event.preventDefault();
    run(async () => {
      const input = {type: type.value, days: Number(days.value)};
      if (title.value.trim()) input.title = title.value.trim();
      if (schedule.value) {
        await api("report-schedule", {
          compartment, name: input.title ?? title.placeholder,
          interval_ms: Number(schedule.value), enabled: true, confirmed: true, input,
        });
        if (marker === generation) notice("Report schedule authorized.");
        return;
      }
      const record = await api("report-create", {compartment, ...input, draft: draft.value});
      if (marker !== generation) return;
      await render();
      await inspect(record.id, "Report");
    });
  });
  const list = element("div", undefined, "report-list");
  for (const item of index.reports) list.append(row(item, caption(item.review.state)));
  if (!index.reports.length) list.append(element("p", "No intelligence reports in this compartment.", "muted"));
  pane.append(editor, list);
  const known = new Set(index.reports.map(item => item.id));
  const dossiers = section("Other dossiers");
  populateRows(dossiers, groups.records.filter(item => !known.has(item.id)).map(item => row(item)), "No other dossiers.");
  target.append(pane, dossiers);
}

function reportReview(authoring, item, compartment, marker) {
  const review = item.report_review;
  const form = element("form", undefined, "report-form");
  const next = element("select");
  for (const key of reportTransitions[review.state]) next.append(reportOption(caption(key), key));
  const note = element("input");
  note.maxLength = 200;
  const submit = element("button", "Record review decision");
  submit.type = "submit";
  form.append(labeledField("Review decision", next, "report-review-state"),
    labeledField("Review note", note, "report-review-note"), submit);
  form.addEventListener("submit", event => {
    event.preventDefault();
    run(async () => {
      await api("report-review", {compartment, id: item.id, expected_revision: review.revision,
        state: next.value, confirmed: true, note: note.value});
      if (marker !== generation) return;
      await render();
      await inspect(item.id, "Report");
    });
  });
  const status = element("p", "Review status · " + caption(review.state), "report-status");
  authoring.append(status);
  if (review.note) authoring.append(element("p", review.note));
  authoring.append(form);
}

function renderAnalystDraft(item) {
  const draft = element("div", undefined, "analyst-report-draft");
  const details = item.details ?? {};
  const rows = [];
  if (details.question) rows.push(["Public question", details.question]);
  if (details.model) rows.push(["Model", details.model]);
  if (details.approved_payload_sha256) rows.push(["Approved payload SHA-256", details.approved_payload_sha256]);
  const count = details.evidence_assessment?.candidate_count;
  if (Number.isInteger(count)) rows.push(["Reviewed candidates", String(count)]);
  draft.append(element("p", "Compare the model-selected excerpts with the question before attaching them as evidence.", "muted"));
  if (rows.length) draft.append(facts(rows));
  const excerpts = documentTextRegion(item.body);
  excerpts.setAttribute("aria-label", "Model-selected excerpts");
  draft.append(element("h3", "Selected excerpts"), excerpts);
  const citations = details.citations ?? [];
  for (const id of item.refs ?? []) {
    const citation = citations.find(item => item.id === id && item.source?.record === id);
    if (citation?.source.part) draft.append(element("p", citation.source.part, "muted"));
    draft.append(action("Open cited source " + id, () => openRecord(id, citation?.source)));
  }
  return draft;
}

function renderReport(item, compartment, marker) {
  const data = item.details.report;
  const report = element("div", undefined, "report-detail");
  const period = data.period;
  report.append(facts([["Compartment", data.compartment], ["Classification", classifications[item.classification]],
    ["From", new Date(period.from_ms).toISOString()], ["Through", new Date(period.to_ms).toISOString()],
    ["Generated", new Date(data.generated_ms).toISOString()]]));
  const overview = section("Executive summary");
  overview.append(element("p", data.summary));
  const source = section("Relevant sources");
  populateRows(source, data.sources.map(item => row(item)), "No sources in this period.");
  if (data.draft) source.append(action("Open AI-selected drafting evidence", () => openRecord(data.draft.id)));
  const body = element("details");
  body.append(element("summary", "Full report text"), element("pre", item.body, "document-text"));
  const authoring = section("Review and versions");
  reportReview(authoring, item, compartment, marker);
  const previous = item.model.revision?.previous_version_id;
  if (previous) authoring.append(action("Open previous version", () => run(() => inspect(previous, "Report"))));
  const revision = element("form", undefined, "report-form");
  const title = element("input");
  title.value = item.title;
  title.maxLength = 180;
  title.required = true;
  const button = element("button", "Create draft revision");
  button.type = "submit";
  revision.append(labeledField("Revision title", title, "report-revision-title"), button);
  revision.addEventListener("submit", event => {
    event.preventDefault();
    run(async () => {
      const record = await api("report-create", {compartment, type: data.type, days: data.period.days,
        previous: item.id, title: title.value, classification: item.classification, to_ms: data.period.to_ms,
        draft: data.draft?.id ?? ""});
      if (marker !== generation) return;
      await render();
      await inspect(record.id, "Report");
    });
  });
  authoring.append(revision);
  report.append(overview, source, body, authoring);
  return report;
}
