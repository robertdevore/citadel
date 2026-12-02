"use strict";

const visualizationDatasets = {
  relationships: ["Relationship graph", "Relationships and their endpoints come from entity and relationship records in this compartment."],
  lineage: ["Evidence lineage", "Originals and previous revisions cited by compartment records."],
  "information-flow": ["Information flow", "Arrows follow stored references from each source to the records that cite it."],
  versions: ["Version comparison", "Arrows connect immutable record and document versions to their recorded predecessors."],
  timeline: ["Event timeline", "Dates and references supplied on compartment event records."],
  sources: ["Source distribution", "Imported documents grouped by recorded acquisition method."],
  corroboration: ["Claim corroboration", "Operator-labeled evidence grouped by original digest and recorded redactions and unredacted copies from pinned Courier senders and authenticated Relay members. Source independence is unverified."],
  contradictions: ["Contradictions", "Claims and hypotheses with at least one cited contradiction. Counts use distinct original digests."],
  confidence: ["Confidence distribution", "Low, medium, or high labels recorded on claims, hypotheses, and findings."],
  documents: ["Document activity", "Originals by import day in UTC."],
  storage: ["Storage utilization", "Original bytes in this compartment and the configured vault-wide quota."],
  classification: ["Classification distribution", "Effective classification recorded on each compartment record."],
  missions: ["Mission evidence and briefings", "Source references and deterministic briefings recorded for each mission."],
  workflows: ["Workflow executions", "Elapsed time from each retained automation run receipt in this compartment."],
  authorizations: ["Authorization history", "Scoped proposal and approval actions in the authenticated vault activity ledger."],
};

const networkDatasets = new Set(["relationships", "lineage", "information-flow", "versions"]);
const networkPageSize = 24;

function networkPicture(nodes, edges, scale) {
  const width = 850;
  const height = Math.max(330, 140 + nodes.length * 3);
  const canvas = element("canvas", undefined, "network-picture");
  canvas.width = width * 2;
  canvas.height = height * 2;
  canvas.style.width = (width * scale) + "px";
  canvas.style.height = (height * scale) + "px";
  canvas.setAttribute("aria-hidden", "true");
  const context = canvas.getContext("2d");
  if (!context) return canvas;
  context.scale(2, 2);
  const positions = new Map();
  const rings = Math.ceil(nodes.length / 24);
  nodes.forEach(({id}, index) => {
    const ring = Math.floor(index / 24);
    const ringCount = Math.min(24, nodes.length - ring * 24);
    const angle = 2 * Math.PI * (index % 24) / ringCount - Math.PI / 2;
    const radius = rings === 1 ? 1 : 1 - .72 * ring / (rings - 1);
    positions.set(id, { x: width / 2 + (width / 2 - 110) * radius * Math.cos(angle),
      y: height / 2 + (height / 2 - 36) * radius * Math.sin(angle) });
  });
  function draw(highlight) {
    context.clearRect(0, 0, width, height);
    for (const {from, to} of edges) {
      const start = positions.get(from);
      const end = positions.get(to);
      const active = highlight === from || highlight === to;
      context.strokeStyle = active ? "#e4b576" : "#526772";
      context.lineWidth = active ? 1.8 : 1;
      const angle = Math.atan2(end.y - start.y, end.x - start.x);
      const x = end.x - 8 * Math.cos(angle);
      const y = end.y - 8 * Math.sin(angle);
      context.beginPath();
      context.moveTo(start.x, start.y);
      context.lineTo(x, y);
      context.moveTo(x - 6 * Math.cos(angle - .55), y - 6 * Math.sin(angle - .55));
      context.lineTo(x, y);
      context.lineTo(x - 6 * Math.cos(angle + .55), y - 6 * Math.sin(angle + .55));
      context.stroke();
    }
    context.font = "12px system-ui";
    for (const {id, title} of nodes) {
      const {x, y} = positions.get(id);
      context.fillStyle = id === highlight ? "#e4b576" : "#9bdac2";
      context.beginPath();
      context.arc(x, y, 5, 0, Math.PI * 2);
      context.fill();
      if (nodes.length < 27 || id === highlight) {
        context.fillStyle = "#edf1f4";
        context.fillText(title, x + 9, y - 7, 101);
      }
    }
  }
  draw();
  let highlighted;
  function highlight(match) {
    if (highlighted === match?.id) return;
    highlighted = match?.id;
    canvas.title = match?.title ?? "";
    draw(highlighted);
  }
  canvas.addEventListener("pointermove", event => {
    const match = nodes.find(({id}) => {
      const {x, y} = positions.get(id);
      return Math.hypot(x - event.offsetX / scale, y - event.offsetY / scale) < 10;
    });
    highlight(match);
  });
  canvas.addEventListener("pointerleave", () => highlight());
  return canvas;
}

function drawNetwork(output, data, matches, scale, comparison) {
  const byIdentifier = new Map(data.nodes.map(node => [node.id, node]));
  const nodes = new Set(data.nodes.filter(node => matches(node.title + " " + node.kind)).map(node => node.id));
  const edges = data.edges.filter(edge =>
    nodes.has(edge.from) || nodes.has(edge.to) || matches(edge.label + " " + edge.record.title));
  for (const {from, to} of edges) {
    nodes.add(from);
    nodes.add(to);
  }
  if (!nodes.size) return false;
  const records = [...nodes].map(id => byIdentifier.get(id));
  const scroll = element("div", undefined, "network-scroll");
  scroll.tabIndex = 0;
  scroll.setAttribute("aria-label", "Scrollable network drawing");
  scroll.append(networkPicture(records, edges, scale));
  output.append(scroll);
  const connections = element("details");
  connections.open = true;
  connections.append(element("summary", "Network records and connections"));
  for (const edge of edges) {
    const chain = byIdentifier.get(edge.from).title + " → " + edge.label + " → " + byIdentifier.get(edge.to).title;
    connections.append(row(edge.record, chain));
    if (comparison) connections.append(action("Compare " + byIdentifier.get(edge.from).title, () => comparison(edge)));
  }
  for (const record of records) connections.append(row(record));
  output.append(connections);
  return true;
}

async function compareRevision(output, edge, compartment, marker) {
  if (edge.record.kind === "document") {
    const comparison = element("div", undefined, "revision-comparison");
    output.querySelector(".revision-comparison")?.remove();
    output.prepend(comparison);
    await showDocumentPair(comparison, compartment, edge.to, edge.from, marker);
    return;
  }
  const from = await api("inspect", {compartment, id: edge.to, include_model: true});
  if (marker !== generation) return;
  const to = await api("inspect", {compartment, id: edge.from, include_model: true});
  if (marker !== generation) return;
  const comparison = section("Version comparison");
  const grid = element("div", undefined, "comparison-output");
  for (const [record, label] of [[from, "Previous"], [to, "Current"]]) {
    const pane = element("article");
    const text = Array.from(record.body ?? "");
    const excerpt = text.slice(0, 2400).join("");
    pane.append(element("h3", label + " · " + record.title),
      facts([["Record ID", record.id], ["Classification", classifications[record.classification]],
        ["Version", record.model.revision?.ordinal ?? "Unknown"]]),
      element("p", excerpt || "No extracted text available."));
    if (text.length > 2400) pane.append(element("p", "Preview limited to 2,400 characters.", "muted"));
    grid.append(pane);
  }
  const heading = comparison.querySelector("h2");
  heading.tabIndex = -1;
  comparison.append(grid);
  output.querySelector(".revision-comparison")?.remove();
  comparison.classList.add("revision-comparison");
  output.prepend(comparison);
  heading.focus();
}

function distributionLabel(dataset, label) {
  if (dataset === "classification") return classifications[Number(label)];
  if (dataset === "documents") return new Date(Number(label)).toISOString().slice(0, 10);
  return caption(label);
}

function drawBars(output, data, dataset, matches, count) {
  const rows = data.rows.map(row => ({ ...row, label: distributionLabel(dataset, row.label) }))
    .filter(row => matches(row.label)).slice(-count);
  if (!rows.length) return false;
  const maximum = Math.max(1, ...rows.map(row => row.value));
  const list = element("ul", undefined, "visualization-bars");
  for (const item of rows) {
    const line = element("li");
    const value = dataset === "storage" ? sizeLabel(item.value) : item.value.toLocaleString();
    const label = element("span", item.label);
    const meter = element("meter");
    meter.min = 0;
    meter.max = maximum;
    meter.value = item.value;
    meter.title = value;
    meter.setAttribute("aria-label", item.label + " " + value);
    line.append(label, meter, element("strong", value));
    if (item.sources.length) {
      const sources = element("details", undefined, "chart-sources");
      sources.append(element("summary", "Sample records for " + item.label));
      for (const source of item.sources) sources.append(row(source));
      line.append(sources);
    }
    list.append(line);
  }
  output.append(list);
  return true;
}

function drawChronology(output, data, matches, count) {
  const rows = data.rows.filter(item => matches([item.title ?? item.label, item.detail, item.date,
    item.at_ms && new Date(item.at_ms).toLocaleDateString()].filter(Boolean).join(" ")));
  const ordered = data.kind === "timeline"
    ? rows.sort((a, b) => b.date.localeCompare(a.date))
    : rows.sort((a, b) => b.at_ms - a.at_ms);
  if (!ordered.length) return false;
  const list = element("ol", undefined, "visualization-timeline");
  const durationLimit = Math.max(1, ...ordered.slice(0, count).map(item => item.value ?? 0));
  for (const item of ordered.slice(0, count)) {
    const entry = element("li");
    const date = element("time", item.date ?? new Date(item.at_ms).toLocaleString());
    date.dateTime = item.date ?? new Date(item.at_ms).toISOString();
    if (item.id) entry.append(date, row(item, item.source_count + " source references"));
    else entry.append(date, element("strong", item.label), element("span", caption(item.detail)));
    if (data.kind === "workflows") {
      const duration = element("meter");
      duration.max = durationLimit;
      duration.value = item.value;
      duration.title = item.value + " ms";
      duration.setAttribute("aria-label", "Elapsed time " + duration.title);
      entry.append(duration, element("span", duration.title), element("span", "Receipt " + item.receipt, "mono"));
    }
    list.append(entry);
  }
  output.append(list);
  return true;
}

function drawAssessment(output, data, matches, count) {
  const rows = data.rows.filter(item => matches(item.title + " " + item.kind)).slice(0, count);
  if (!rows.length) return false;
  const maximum = Math.max(1, ...rows.flatMap(item => [item.supporting, item.contradicting, item.sources, item.briefings]
    .filter(Number.isFinite)));
  for (const item of rows) {
    output.append(row(item));
    const values = data.kind === "missions"
      ? [["Source references", item.sources], ["Generated briefings", item.briefings]]
      : [["Supporting source groups", item.supporting], ["Contradicting source groups", item.contradicting], ["Shared source groups", item.shared]];
    const list = element("ul", undefined, "visualization-bars");
    for (const [label, value] of values) {
      const line = element("li");
      const meter = element("meter");
      meter.max = maximum;
      meter.value = value;
      meter.title = label + " " + value;
      meter.setAttribute("aria-label", meter.title);
      line.append(element("span", label), meter, element("strong", value));
      list.append(line);
    }
    output.append(list);
  }
  return true;
}

async function showVisualization(target, compartment, defaultDataset, marker) {
  const pane = section("Visualizations");
  const controls = element("div", undefined, "visualization-controls");
  const dataset = element("select");
  dataset.id = "visualization-dataset";
  const filter = element("input");
  filter.id = "visualization-filter";
  filter.type = "search";
  const zoom = element("select");
  zoom.id = "visualization-zoom";
  const source = element("p", undefined, "muted");
  const state = element("p", undefined, "muted");
  state.setAttribute("role", "status");
  const output = element("div", undefined, "visualization-output");
  const pages = element("div", undefined, "search-pages");
  pages.hidden = true;
  const previous = action("Previous graph page", () => run(() => load(data.page.offset - networkPageSize)));
  const next = action("Next graph page", () => run(() => load(data.page.next_offset)));
  const position = element("span");
  position.tabIndex = -1;
  position.setAttribute("aria-live", "polite");
  pages.append(previous, position, next);
  let data;
  for (const [key, [title]] of Object.entries(visualizationDatasets)) {
    const option = element("option", title);
    option.value = key;
    dataset.append(option);
  }
  dataset.value = defaultDataset;
  for (const [title, input] of [["Dataset", dataset], ["Filter loaded data", filter], ["Zoom", zoom]]) {
    const label = element("label", title);
    label.htmlFor = input.id;
    const field = element("div");
    field.append(label, input);
    controls.append(field);
  }
  pane.append(controls, source, state, output, pages);
  target.append(pane);

  function draw() {
    if (!data || marker !== generation) return;
    const query = filter.value.trim().toLocaleLowerCase();
    const matches = text => text.toLocaleLowerCase().includes(query);
    const count = Number(zoom.value);
    output.replaceChildren();
    let visible;
    if (data.kind === "network") {
      const compare = dataset.value === "versions"
        ? edge => run(() => compareRevision(output, edge, compartment, marker)) : null;
      visible = drawNetwork(output, data, matches, count, compare);
    }
    else if (data.kind === "counts") visible = drawBars(output, data, dataset.value, matches, count);
    else if (data.kind === "evidence" || data.kind === "missions") visible = drawAssessment(output, data, matches, count);
    else visible = drawChronology(output, data, matches, count);
    state.textContent = visible ? (data.bounded && !data.page ? "This view shows a bounded portion of the compartment dataset." : "")
      : (query ? "No loaded data matches the filter." : "No records for this dataset.");
  }

  async function load(offset) {
    const paging = offset !== undefined;
    const current = data;
    const selected = dataset.value;
    const focused = document.activeElement;
    dataset.disabled = true;
    zoom.disabled = true;
    previous.disabled = true;
    next.disabled = true;
    if (!paging) {
      data = undefined;
      pages.hidden = true;
      output.replaceChildren();
    }
    source.textContent = visualizationDatasets[selected][1];
    state.textContent = "Loading dataset.";
    try {
      const fields = {compartment, dataset: selected};
      if (networkDatasets.has(selected)) {
        fields.limit = networkPageSize;
        if (paging && offset > 0) Object.assign(fields, {offset, revision: current.page.revision});
      }
      const result = await api("visualization", fields);
      if (marker !== generation) return;
      data = result;
      controls.querySelector('label[for="visualization-zoom"]').textContent =
        data.kind === "network" ? "Zoom" : "Entries shown";
      if (!paging) {
        const scales = data.kind === "network" ? [[.75, "75%"], [1, "100%"], [1.5, "150%"], [2, "200%"]]
          : [[15, "15 entries"], [30, "30 entries"], [60, "60 entries"], [120, "120 entries"]];
        zoom.replaceChildren();
        for (const [value, label] of scales) {
          const option = element("option", label);
          option.value = value;
          zoom.append(option);
        }
        zoom.selectedIndex = 1;
      }
      pages.hidden = !data.page || (data.page.offset === 0 && data.page.next_offset === null);
      if (data.page && data.page.items > 0) {
        position.textContent = "Graph entries " + (data.page.offset + 1) + "–" + (data.page.offset + data.page.items);
      }
      draw();
    } catch (error) {
      if (error.status === 403 || error.name === "AbortError") throw error;
      if (marker === generation) {
        state.textContent = paging ? "This graph page is unavailable."
          : "The visualization could not be loaded. Select a dataset to retry.";
        if (paging) state.append(" ", action("Reload graph", () => run(() => load())));
      }
    } finally {
      if (marker === generation) {
        dataset.disabled = false;
        zoom.disabled = !data;
        previous.disabled = !data?.page?.offset;
        next.disabled = data?.page?.next_offset == null;
        if (paging && focused?.disabled && !pages.hidden) {
          requestAnimationFrame(() => { if (marker === generation) position.focus(); });
        }
      }
    }
  }

  dataset.addEventListener("change", () => run(load));
  filter.addEventListener("input", draw);
  zoom.addEventListener("change", draw);
  await load();
}
