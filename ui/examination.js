"use strict";

let activeDocumentMedia;

document.addEventListener("visibilitychange", () => {
  if (document.hidden) activeGifPlayback?.();
});

function releaseDocumentMedia() {
  activeGifPlayback?.(true);
  if (!activeDocumentMedia) return;
  const {player, url} = activeDocumentMedia;
  player.pause();
  player.removeAttribute("src");
  player.load();
  URL.revokeObjectURL(url);
  activeDocumentMedia = undefined;
}

function showDocumentMedia(output, blob, label) {
  const url = URL.createObjectURL(blob);
  const player = element(blob.type.startsWith("video/") ? "video" : "audio", undefined, "document-media");
  player.controls = true;
  player.preload = "metadata";
  player.setAttribute("aria-label", label);
  player.controlsList?.add("nodownload", "noremoteplayback");
  player.disableRemotePlayback = true;
  activeDocumentMedia = {player, url};
  player.src = url;
  output.replaceChildren(player);
}

const documentFields = item => {
  const metadata = item.examination.metadata;
  const fields = [["Title", item.title], ["Record ID", item.id], ["Classification", classifications[item.classification]],
    ["Format", metadata.format], ["Origin", caption(item.model.provenance?.origin ?? "Unknown")],
    ["Acquisition", caption(metadata.acquisition)], ["Source label", metadata.source_label],
    ["Imported", new Date(item.created_ms).toISOString()], ["Original size", sizeLabel(item.object.bytes)],
    ["Original SHA-256", item.object.sha256], ["Derived SHA-256", item.details?.processing?.text_sha256 ?? "Unknown"],
    ["Processor", item.details?.processing?.processor ?? "Unknown"],
    ["Tags", metadata.tags.join(", ") || "None"],
    ["Version", String(item.model.revision?.ordinal ?? "Unknown")],
    ["Previous record", item.model.revision?.previous_version_id ?? "None"]];
  const intake = item.model.provenance?.intake;
  if (intake) fields.push(["Batch ID", intake.batch_id], ["Relative source path", intake.relative_path]);
  if (intake?.archive_id) fields.push(["Source archive", intake.archive_id], ["Archive SHA-256", intake.archive_sha256]);
  return fields;
};

function documentTabs(tabs, initial = 0) {
  const workspace = element("div", undefined, "examination");
  const menu = element("div", undefined, "examination-tabs");
  const content = element("div", undefined, "examination-panel");
  const buttons = tabs.map(([title], index) => action(title, () => select(index)));
  function select(index) {
    releaseDocumentMedia();
    buttons.forEach((button, position) => button.setAttribute("aria-pressed", String(index === position)));
    content.replaceChildren(tabs[index][1]());
  }
  menu.append(...buttons);
  workspace.append(menu, content);
  select(initial);
  return workspace;
}

async function documentRasterCanvas(encoded, label) {
  const data = Uint8Array.from(atob(encoded), character => character.charCodeAt(0));
  const header = new DataView(data.buffer);
  const width = header.getUint32(16);
  const height = header.getUint32(20);
  if (!width || !height || width > 2048 || height > 2048) throw new Error("Unsupported image dimensions.");
  const bitmap = await createImageBitmap(new Blob([data], {type: "image/png"}));
  try {
    const canvas = element("canvas", undefined, "document-raster");
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", label);
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Image rendering unavailable.");
    context.drawImage(bitmap, 0, 0);
    return canvas;
  } finally { bitmap.close(); }
}

async function fetchDocumentRaster(compartment, id, page, format, signal) {
  const unit = format === "GIF" ? "frame" : "page";
  const selector = {GIF: "image_frame", TIFF: "image_page", PDF: "page"}[format];
  const selection = page === undefined ? {rendered: true} : {[selector]: page};
  const response = await api("document-preview", {compartment, id, ...selection}, undefined, signal);
  const count = response[unit + "s"];
  if (page !== undefined && (response[unit] !== page || !Number.isInteger(count) || count < page))
    throw new Error("Invalid image preview position.");
  const canvas = await documentRasterCanvas(response.encoded, page === undefined ? "Verified image preview" : `${format} ${unit} ${page}`);
  return {canvas, count, duration: response.duration_ms};
}

async function drawDocumentRaster(output, compartment, id, marker, page, format = "PDF") {
  output.replaceChildren(element("p", "Loading verified image."));
  const unit = format === "GIF" ? "frame" : "page";
  try {
    const {canvas, count} = await fetchDocumentRaster(compartment, id, page, format);
    if (marker !== generation || !output.isConnected) return;
    output.replaceChildren(canvas);
    return count;
  } catch (failure) {
    if (failure.status === 403 || failure.name === "AbortError") throw failure;
    if (marker === generation && output.isConnected) output.replaceChildren(
      element("p", page === undefined ? "The verified image preview is unavailable." : `This ${format} ${unit} could not be rendered.`, "muted"));
  }
}

function indexedRasterPreview(compartment, id, marker, format) {
  const panel = element("div");
  const image = element("div");
  const position = element("span");
  position.setAttribute("role", "status");
  position.tabIndex = -1;
  let current = 1;
  let total = 0;
  const unit = format === "GIF" ? "frame" : "page";
  const label = format === "GIF" ? "Frame" : "Page";
  const show = action(`Show ${format} preview`, () => load(current));
  const previous = action(`Previous ${unit}`, () => load(current - 1));
  const next = action(`Next ${unit}`, () => load(current + 1));
  const play = format === "GIF" ? action("Play GIF once", togglePlayback) : null;
  let stopPlayback;
  const controls = element("div", undefined, "raster-preview-controls");
  controls.hidden = true;
  controls.append(previous, position, next);
  if (play) controls.append(play);
  panel.append(show, controls, image);
  function updateControls() {
    previous.disabled = Boolean(stopPlayback) || current <= 1;
    next.disabled = Boolean(stopPlayback) || current >= total;
    if (play) {
      play.hidden = total < 2;
      play.textContent = stopPlayback ? "Stop GIF playback" : "Play GIF once";
    }
  }

  async function togglePlayback() {
    if (stopPlayback) {
      stopPlayback();
      return;
    }
    releaseDocumentMedia();
    const controller = new AbortController();
    let timer;
    let wake;
    function stop(abort = false) {
      if (stopPlayback !== stop) return;
      if (abort) controller.abort();
      clearTimeout(timer);
      wake?.();
      stopPlayback = undefined;
      if (activeGifPlayback === stop) activeGifPlayback = undefined;
      position.setAttribute("aria-live", "polite");
      updateControls();
    }
    stopPlayback = activeGifPlayback = stop;
    position.setAttribute("aria-live", "off");
    updateControls();
    function stillCurrent() {
      return stopPlayback === stop && marker === generation && panel.isConnected;
    }
    function frame(number) {
      const request = fetchDocumentRaster(compartment, id, number, "GIF", controller.signal);
      gifPreviewRequest = request;
      function settled() {
        if (gifPreviewRequest === request) gifPreviewRequest = undefined;
      }
      request.then(settled, settled);
      return request;
    }
    try {
      await waitForGifPreview();
      if (!stillCurrent()) return;
      let nextFrame = await frame(1);
      for (let number = 1; stillCurrent(); number++) {
        const {canvas, count, duration} = nextFrame;
        if (count !== total || !Number.isInteger(duration) || duration < 150 || duration > 10000)
          throw new Error("Invalid GIF playback receipt.");
        image.replaceChildren(canvas);
        current = number;
        position.textContent = `Frame ${current} of ${total}`;
        if (number === total) break;
        const advance = new Promise(resolve => {
          wake = resolve;
          timer = setTimeout(resolve, duration);
        });
        [nextFrame] = await Promise.all([frame(number + 1), advance]);
      }
    } catch (error) {
      if (stillCurrent()) {
        if (error.status === 403 && (!error.code || error.code === "authorization_required")) revokeWorkstation();
        else notice("GIF playback is unavailable.");
      }
    } finally {
      stop();
    }
  }

  async function load(page) {
    const trigger = document.activeElement;
    let focus;
    await run(async () => {
      const pages = await drawDocumentRaster(image, compartment, id, marker, page, format);
      if (marker !== generation || !panel.isConnected) return;
      current = page;
      total = pages ?? total;
      show.hidden = pages !== undefined;
      if (!show.hidden) show.textContent = `Retry ${format} preview`;
      controls.hidden = total === 0;
      position.textContent = pages === undefined ? `${label} ${page} unavailable` : `${label} ${current} of ${total}`;
      updateControls();
      if ((trigger === show && show.hidden) || (trigger === previous && previous.disabled) ||
          (trigger === next && next.disabled)) focus = position;
    });
    if (focus?.isConnected && document.activeElement === document.body) focus.focus();
  }
  return panel;
}

function audioPreview(compartment, id, marker) {
  const panel = element("div");
  const output = element("div");
  const status = element("p");
  status.setAttribute("role", "status");
  const show = action("Load audio preview", () => load(0));
  const previous = action("Previous excerpt", () => load(Math.max(0, excerpt.start_frame - excerpt.window_frames)));
  const next = action("Next excerpt", () => load(excerpt.end_frame));
  const controls = element("div", undefined, "actions");
  controls.hidden = true;
  controls.append(previous, next);
  panel.append(show, status, controls, output);
  let excerpt;

  function load(start) {
    return run(async () => {
      releaseDocumentMedia();
      output.replaceChildren();
      status.textContent = "Loading verified audio.";
      try {
        const response = await api("document-preview", {compartment, id, start_frame: start});
        if (marker !== generation || !panel.isConnected) return;
        excerpt = response;
        const bytes = Uint8Array.from(atob(excerpt.encoded), character => character.charCodeAt(0));
        delete excerpt.encoded;
        showDocumentMedia(output, new Blob([bytes], {type: "audio/wav"}), "Verified audio excerpt");
        show.hidden = true;
        controls.hidden = false;
        previous.disabled = excerpt.start_frame === 0;
        next.disabled = excerpt.end_frame === excerpt.total_frames;
        const seconds = frames => (frames / excerpt.sample_rate).toFixed(2);
        status.textContent = `${seconds(excerpt.start_frame)}–${seconds(excerpt.end_frame)} s of ${seconds(excerpt.total_frames)} s`;
      } catch (failure) {
        if (failure.status === 403 || failure.name === "AbortError") throw failure;
        if (marker === generation && panel.isConnected) status.textContent = "The audio excerpt is unavailable.";
      }
    });
  }
  return panel;
}

function moviePreview(compartment, item, marker) {
  const panel = element("div");
  const output = element("div");
  const status = element("p");
  status.setAttribute("role", "status");
  const show = action("Load media preview", () => run(async () => {
    releaseDocumentMedia();
    output.replaceChildren();
    status.textContent = "Loading verified media.";
    try {
      const original = item.object;
      const parts = [];
      let type, digest;
      for (let offset = 0, block = 0; offset < original.bytes; block++) {
        const chunk = await api("document-preview", {compartment, id: item.id, movie_block: block});
        if (marker !== generation || !panel.isConnected) return;
        type ??= chunk.type;
        digest ??= chunk.preview_sha256;
        const bytes = Uint8Array.from(atob(chunk.encoded), character => character.charCodeAt(0));
        if (!["video/mp4", "audio/mp4"].includes(type) || chunk.type !== type ||
            chunk.preview_sha256 !== digest || chunk.original_sha256 !== original.sha256 ||
            chunk.block !== block || chunk.offset !== offset || chunk.total_bytes !== original.bytes ||
            bytes.length !== Math.min(262144, original.bytes - offset) || chunk.bytes !== bytes.length) {
          throw new Error("Invalid movie preview block.");
        }
        parts.push(bytes);
        offset += bytes.length;
      }
      const blob = new Blob(parts, {type});
      const hash = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
      if (marker !== generation || !panel.isConnected) return;
      const observed = Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, "0")).join("");
      if (observed !== digest) throw new Error("Movie preview digest mismatch.");
      showDocumentMedia(output, blob, "Verified media preview");
      status.textContent = "";
      show.hidden = true;
    } catch (failure) {
      if (failure.status === 403 || failure.name === "AbortError") throw failure;
      if (marker === generation && panel.isConnected) status.textContent = "The media preview is unavailable.";
    }
  }));
  panel.append(show, status, output);
  return panel;
}

function documentTextRegion(text) {
  const pre = element("pre", text || "No extracted text available.", "document-text");
  pre.tabIndex = 0;
  pre.setAttribute("role", "region");
  pre.setAttribute("aria-label", "Extracted document text");
  return pre;
}

function documentPreview(item, compartment, marker, source) {
  const panel = element("div");
  const processing = item.details?.processing;
  const parts = processing?.segments ?? [];
  const sections = element("details");
  const list = element("ul");
  const pre = documentTextRegion(item.body);
  const heading = element("h3", "Extracted text");
  function showPart(part, ranges = []) {
    heading.textContent = part.part;
    const text = Array.from(item.body).slice(part.start, part.end).join("");
    pre.replaceChildren();
    renderMarks(pre, text, ranges);
    pre.scrollTop = 0;
  }
  sections.append(element("summary", "Source parts"), list);
  const all = element("li");
  all.append(action("All extracted text", () => {
    heading.textContent = "Extracted text";
    pre.textContent = item.body;
    pre.scrollTop = 0;
  }));
  list.append(all);
  for (const part of parts) {
    const option = element("li");
    option.append(action(part.part, () => showPart(part)));
    list.append(option);
  }
  if (source?.part && source.original_sha256 === item.object?.sha256) {
    const part = parts.find(candidate => candidate.part === source.part && candidate.sha256 === source.part_sha256);
    if (part) {
      showPart(part, [{start: source.part_start, end: source.part_end}]);
      requestAnimationFrame(() => {
        if (marker === generation && pre.isConnected) pre.querySelector("mark")?.scrollIntoView({block: "nearest"});
      });
    }
  }
  panel.append(heading, pre);
  if (parts.some(part => part.part !== "original")) panel.append(sections);
  if (item.examination.image_preview && ["tiff", "tif"].includes(item.details.document_type)) {
    panel.append(indexedRasterPreview(compartment, item.id, marker, "TIFF"));
  } else if (item.examination.image_preview && item.details.document_type === "gif") {
    panel.append(indexedRasterPreview(compartment, item.id, marker, "GIF"));
  } else if (item.examination.image_preview) {
    const image = element("div");
    panel.append(action("Show image preview", () => run(() => drawDocumentRaster(image, compartment, item.id, marker))), image);
  }
  if (item.examination.pdf_preview) panel.append(indexedRasterPreview(compartment, item.id, marker, "PDF"));
  if (item.examination.audio_preview) panel.append(audioPreview(compartment, item.id, marker));
  if (item.examination.movie_preview) panel.append(moviePreview(compartment, item, marker));
  return panel;
}

function processingHistory(item) {
  const panel = element("div");
  const processing = item.details?.processing;
  if (!processing) {
    panel.append(element("p", "No processing receipt was recorded for this import.", "muted"));
    return panel;
  }
  panel.append(facts([["Status", caption(processing.status)], ["Processor", processing.processor],
    ["Receipt format", processing.schema], ["Source SHA-256", processing.source_sha256],
    ["Text SHA-256", processing.text_sha256]]));
  if (processing.ocr) panel.append(facts([["OCR", caption(processing.ocr)]]));
  for (const part of processing.segments) {
    const details = element("details");
    details.append(element("summary", part.method === "ocr" ? `${part.part} · OCR` : part.part),
      facts([["Character range", part.start + "–" + part.end], ["Part SHA-256", part.sha256]]));
    panel.append(details);
  }
  return panel;
}

function extractedTerms(parent, heading, group) {
  parent.append(element("h3", heading));
  if (!group.length) {
    parent.append(element("p", "No labeled terms or candidates in the inspected text window.", "muted"));
    return;
  }
  const list = element("ul");
  for (const item of group) {
    const suffix = item.rule === "explicit" ? "" : " · Candidate";
    list.append(element("li", item.text + " · Line " + item.line + suffix));
  }
  parent.append(list);
}

function examinationRelations(item) {
  const panel = element("div");
  const {groups, extracted} = item.examination;
  for (const [type, heading] of [["documents", "Related documents"], ["evidence", "Cited evidence"],
    ["entities", "Linked entity records"], ["claims", "Linked claim records"], ["findings", "Related findings"]]) {
    const details = element("details");
    details.append(element("summary", heading));
    populateRows(details, (groups[type] ?? []).map(rowItem => row(rowItem)), "No related records.");
    panel.append(details);
  }
  panel.append(element("p", "Candidates show names or statements verbatim from the document for review.", "muted"));
  extractedTerms(panel, "Extracted entities", extracted.entities);
  extractedTerms(panel, "Extracted claims", extracted.claims);
  if (extracted.bounded) panel.append(element("p", "Extraction shows a bounded portion of the source text.", "muted"));
  return panel;
}

function annotateDocument(item, compartment, marker) {
  const panel = element("div");
  const {annotations = []} = item.examination.groups;
  populateRows(panel, annotations.map(item => row(item, item.location.quote ?? "Whole document")), "No annotations.");
  const pre = documentTextRegion(item.body);
  const form = element("form", undefined, "annotation-form");
  const title = element("input");
  title.maxLength = 80;
  title.required = true;
  const body = element("textarea");
  body.rows = 3;
  body.maxLength = 2048;
  body.required = true;
  const quote = element("p", "Whole-document annotation", "muted");
  let selection = {};
  const selectText = action("Use selected text", () => {
    const selected = window.getSelection();
    if (selected.rangeCount !== 1) return;
    const range = selected.getRangeAt(0);
    if (range.startContainer !== pre.firstChild || range.endContainer !== pre.firstChild || range.collapsed || !item.body) return;
    const start = Array.from(item.body.slice(0, range.startOffset)).length;
    const length = Array.from(range.toString()).length;
    if (length > 1024) {
      quote.textContent = "Select up to 1,024 characters.";
      return;
    }
    selection = {start, end: start + length};
    quote.textContent = range.toString();
  });
  selectText.addEventListener("pointerdown", event => event.preventDefault());
  const clear = action("Use whole document", () => {
    selection = {};
    quote.textContent = "Whole-document annotation";
  });
  const submit = element("button", "Save annotation");
  submit.type = "submit";
  form.append(labeledField("Annotation title", title, "annotation-title"),
    labeledField("Annotation text", body, "annotation-body"), submit);
  form.addEventListener("submit", event => {
    event.preventDefault();
    run(async () => {
      await api("document-annotate", {compartment, id: item.id, title: title.value, body: body.value, ...selection});
      if (marker !== generation) return;
      await inspect(item.id, "Annotations");
      if (marker === generation) notice("Annotation saved.");
    });
  });
  panel.append(element("h3", "Add annotation"), pre, selectText, clear, quote, form);
  return panel;
}

function documentVersions(item, compartment, marker) {
  const panel = element("div");
  const list = item.examination.versions.records;
  const output = element("div");
  for (const version of list) {
    const line = row(version, version.id === item.id ? "Current examination" : "");
    if (version.id !== item.id) line.append(action("Compare with " + version.title,
      () => run(() => showDocumentPair(output, compartment, version.id, item.id, marker))));
    panel.append(line);
  }
  if (item.examination.versions.bounded) panel.append(element("p", "Showing the first 120 versions in this family.", "muted"));
  panel.append(output);
  return panel;
}

function comparisonPicker(item, compartment, marker) {
  const form = element("form", undefined, "annotation-form");
  const id = element("input");
  id.required = true;
  id.pattern = "[A-Za-z0-9_\\-]{24}";
  const submit = element("button", "Compare records");
  submit.type = "submit";
  const output = element("div");
  form.append(labeledField("Other document record ID", id, "examination-comparison-id"), submit, output);
  form.addEventListener("submit", event => {
    event.preventDefault();
    run(() => showDocumentPair(output, compartment, id.value, item.id, marker));
  });
  return form;
}

function renderDocumentExamination(item, compartment, marker, initial, source) {
  const tabs = [
    ["Preview", () => documentPreview(item, compartment, marker, source)],
    ["Metadata", () => facts(documentFields(item))],
    ["Processing", () => processingHistory(item)],
    ["Related records", () => examinationRelations(item)],
    ["Annotations", () => annotateDocument(item, compartment, marker)],
    ["Redaction", () => redactDocument(item, compartment, marker)],
    ["Versions", () => documentVersions(item, compartment, marker)],
    ["Compare", () => comparisonPicker(item, compartment, marker)],
  ];
  if (item.examination.pdf_preview) tabs.splice(6, 0, ["PDF regions", () => redactPdfRegions(item, compartment, marker)]);
  const active = tabs.findIndex(([name]) => name === initial);
  return documentTabs(tabs, Math.max(0, active));
}

function redactPdfRegions(item, compartment, marker) {
  const panel = element("div");
  const access = {compartment, id: item.id, format: "pdf"};
  const source = element("div");
  const outcome = element("div");
  const list = element("ul");
  const title = element("input");
  title.value = "Redacted PDF";
  title.maxLength = 80;
  const page = element("input");
  page.type = "number";
  page.min = 1;
  page.max = 8;
  page.value = 1;
  let visiblePage = 0;
  let regions = [];
  const coordinates = ["X", "Y", "Width", "Height"].map((name, index) => {
    const input = element("input");
    input.type = "number";
    input.min = index < 2 ? 0 : 1;
    input.max = 10000;
    input.value = index < 2 ? 0 : 1000;
    return {input, name};
  });
  function renderRegions() {
    outcome.replaceChildren();
    list.replaceChildren(...regions.map((region, index) => {
      const row = element("li", `Page ${region.page}, x ${region.x}, y ${region.y}, ${region.width} × ${region.height} `);
      row.append(action(`Remove region ${index + 1}`, () => {
        regions = regions.filter((_, position) => position !== index);
        renderRegions();
      }));
      return row;
    }));
  }
  function point(canvas, event) {
    const frame = canvas.getBoundingClientRect();
    const limit = value => Math.max(0, Math.min(10000, Math.round(value * 10000)));
    return {x: limit((event.clientX - frame.left - canvas.clientLeft) / canvas.clientWidth),
      y: limit((event.clientY - frame.top - canvas.clientTop) / canvas.clientHeight)};
  }
  const show = action("Show source page", () => run(async () => {
    const selected = Number(page.value);
    if (!page.checkValidity() || !selected) throw new Error("Enter a page number from 1 to 8.");
    visiblePage = 0;
    const pages = await drawDocumentRaster(source, compartment, item.id, marker, selected);
    if (!pages || marker !== generation || !source.isConnected) return;
    if (pages > 8) { notice("PDF region redaction supports documents with up to eight pages."); return; }
    visiblePage = selected;
    page.max = pages;
    const canvas = source.querySelector("canvas");
    canvas.classList.add("pdf-region-source");
    let start;
    canvas.addEventListener("pointerdown", event => {
      if (event.button !== 0) return;
      start = point(canvas, event);
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointerup", event => {
      if (!start) return;
      const end = point(canvas, event);
      [Math.min(start.x, end.x), Math.min(start.y, end.y), Math.abs(start.x - end.x), Math.abs(start.y - end.y)]
        .forEach((value, index) => { coordinates[index].input.value = value; });
      start = undefined;
    });
    canvas.addEventListener("pointercancel", () => { start = undefined; });
  }));
  const add = action("Add region", () => {
    const [x, y, width, height] = coordinates.map(({input}) => Number(input.value));
    if (!visiblePage || visiblePage !== Number(page.value)) { notice("Show the source page first."); return; }
    if ([x, y, width, height].some(value => !Number.isInteger(value)) || x < 0 || y < 0 ||
        width < 1 || height < 1 || x + width > 10000 || y + height > 10000 || regions.length >= 24) {
      notice("Enter a region within the page and select at most 24 regions.");
      return;
    }
    regions.push({page: visiblePage, x, y, width, height});
    renderRegions();
  });
  const review = action("Preview redacted PDF", () => run(async () => {
    if (!regions.length) throw new Error("Add at least one page region.");
    outcome.replaceChildren();
    const request = {...access, page: Number(page.value), regions: regions.slice(), title: title.value};
    const preview = await api("document-redaction-preview", request);
    const canvas = await documentRasterCanvas(preview.encoded, `Redacted PDF page ${preview.page}`);
    if (marker !== generation || !outcome.isConnected) return;
    const save = action("Confirm and save redacted PDF", () => run(async () => {
      const saved = await api("document-redaction-save", {...request, confirmed: true, review_sha256: preview.receipt.review_sha256});
      if (marker === generation && outcome.isConnected) await inspect(saved.id, "Redaction");
    }));
    outcome.append(element("h3", `Redacted PDF preview · Page ${preview.page} of ${preview.pages}`), canvas,
      facts([["SHA-256", preview.receipt.output_sha256]]), save);
  }));
  for (const input of [title, page]) input.addEventListener("input", () => outcome.replaceChildren());
  const geometry = element("div", undefined, "pdf-region-fields");
  geometry.append(...coordinates.map(({input, name}) => labeledField(name, input, `pdf-region-${name.toLowerCase()}`)));
  panel.append(labeledField("Redacted PDF title", title, "redacted-pdf-title"),
    labeledField("Page number", page, "redacted-pdf-page"), show, source,
    element("p", "Drag on the source page or enter coordinates from 0 to 10,000, measured from the top left."),
    geometry, add, list, review, outcome);
  return panel;
}

function redactDocument(item, compartment, marker) {
  const panel = element("div");
  const access = {compartment, id: item.id};
  const outcome = element("div");
  const history = element("div");
  const selectionStatus = element("p", "Whole document selected.", "muted");
  selectionStatus.setAttribute("role", "status");
  const source = documentTextRegion(item.body);
  source.setAttribute("aria-label", "Source text for redaction");
  const form = element("form", undefined, "annotation-form");
  const title = element("input");
  title.value = "Redacted document";
  title.maxLength = 80;
  title.required = true;
  const literals = element("textarea");
  const patterns = element("textarea");
  const entities = element("textarea");
  const fields = element("textarea");
  for (const input of [literals, patterns, entities, fields]) {
    input.rows = 2;
    input.maxLength = 4096;
  }
  const options = element("details");
  fields.placeholder = '["customer", "email"]';
  options.append(element("summary", "Additional selectors"),
    labeledField("Regular expressions, one per line", patterns, "redaction-patterns"),
    labeledField("Entity record IDs, one per line", entities, "redaction-entities"),
    labeledField("JSON field paths, one array per line", fields, "redaction-fields"));
  let excerpt;
  let ranges = [];
  function clearPreview() { outcome.replaceChildren(); }
  function selectedRange() {
    const selection = window.getSelection();
    if (selection.rangeCount !== 1) return null;
    const range = selection.getRangeAt(0);
    if (range.collapsed || range.startContainer !== source.firstChild || range.endContainer !== source.firstChild) return null;
    const start = Array.from(item.body.slice(0, range.startOffset)).length;
    return {start, end: start + Array.from(range.toString()).length};
  }
  function selectionButton(label, apply) {
    const button = action(label, () => {
      const range = selectedRange();
      if (!range) { notice("Select a range in the source text first."); return; }
      apply(range);
      selectionStatus.textContent = `${excerpt ? "Excerpt selected" : "Whole document selected"}. ${ranges.length} manual selections.`;
      clearPreview();
    });
    button.addEventListener("pointerdown", event => event.preventDefault());
    return button;
  }
  const controls = element("div", undefined, "actions");
  controls.append(selectionButton("Use selected excerpt", range => { excerpt = range; ranges = []; }),
    selectionButton("Redact selected text", range => ranges.push(range)), action("Clear selection rules", () => {
      excerpt = undefined;
      ranges = [];
      selectionStatus.textContent = "Whole document selected.";
      clearPreview();
    }));
  const submit = element("button", "Preview redacted text");
  submit.type = "submit";
  form.append(labeledField("Redacted copy title", title, "redaction-title"),
    labeledField("Exact text to redact, one item per line", literals, "redaction-literals"), options, submit);
  form.addEventListener("input", clearPreview);
  const lines = value => value.split("\n").filter(line => line.trim());
  form.addEventListener("submit", event => {
    event.preventDefault();
    run(async () => {
      clearPreview();
      const offset = excerpt?.start ?? 0;
      const request = {...access, title: title.value, excerpt, literals: lines(literals.value),
        patterns: lines(patterns.value), entities: lines(entities.value).map(line => line.trim()),
        fields: lines(fields.value).map(line => JSON.parse(line)),
        ranges: ranges.map(({start, end}) => ({start: start - offset, end: end - offset}))};
      const preview = await api("document-redaction-preview", request);
      if (marker !== generation || !outcome.isConnected) return;
      const text = documentTextRegion(preview.text);
      text.setAttribute("aria-label", "Verified redaction preview");
      const save = action("Confirm and save redacted copy", () => run(async () => {
        const saved = await api("document-redaction-save", {...request, confirmed: true,
          review_sha256: preview.receipt.review_sha256});
        if (marker === generation && outcome.isConnected) await inspect(saved.id, "Redaction");
      }));
      outcome.append(element("h3", "Redacted text preview"), text,
        facts([["Redactions", String(preview.receipt.redactions)], ["SHA-256", preview.receipt.output_sha256]]), save);
    });
  });
  if (item.body) panel.append(source, controls, selectionStatus, form, outcome);
  const receipt = item.details?.redaction;
  if (receipt) {
    const proof = element("p");
    proof.setAttribute("role", "status");
    panel.append(facts([["Source record", receipt.source_record], ["Redacted copy SHA-256", receipt.output_sha256]]),
      action("Verify redacted copy", () => run(async () => {
        const result = await api("document-redaction-verify", access);
        if (marker === generation && proof.isConnected) {
          proof.textContent = result.source_verified ? "Redacted copy and source verified." : "Redacted copy verified.";
        }
      })), proof);
  }
  panel.append(action("Show redaction history", () => run(async () => {
    const result = await api("document-redaction-history", access);
    if (marker !== generation || !history.isConnected) return;
    history.replaceChildren();
    populateRows(history, result.records.map(record => row(record)), "No saved redacted copies.");
  })), history);
  return panel;
}

function lineChanges(left, right) {
  const lines = text => text.split(/\r\n|\n|\r/).slice(0, 140).map(line => Array.from(line).slice(0, 360).join(""));
  const a = lines(left);
  const b = lines(right);
  const scores = Array.from({length: a.length + 1}, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      scores[i][j] = a[i] === b[j] ? 1 + scores[i + 1][j + 1] : Math.max(scores[i + 1][j], scores[i][j + 1]);
    }
  }
  const rows = [];
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) rows.push([a[i++], b[j++], true]);
    else if (i < a.length && (j === b.length || scores[i + 1][j] >= scores[i][j + 1])) rows.push([a[i++], null, false]);
    else rows.push([null, b[j++], false]);
  }
  return rows;
}

function textChanges(left, right) {
  const grid = element("div", undefined, "comparison-output text-changes");
  grid.append(element("h3", left.title), element("h3", right.title));
  for (const [a, b, same] of lineChanges(left.body, right.body)) {
    grid.append(changeLine(a, same ? "" : "Removed"), changeLine(b, same ? "" : "Added"));
  }
  const panel = element("div");
  panel.append(grid, element("p", "Text comparison shows up to 140 lines and 360 characters per line on each side.", "muted"));
  return panel;
}

function changeLine(text, status) {
  const cell = element("div", undefined, "change-line");
  if (text === null) {
    cell.setAttribute("aria-hidden", "true");
    return cell;
  }
  if (status) {
    cell.dataset.change = status.toLowerCase();
    cell.append(element("span", status, "visually-hidden"));
  }
  cell.append(element("p", text));
  return cell;
}

function compareTable(left, right, previous, current, empty) {
  const panel = element("div", undefined, "document-table");
  const entries = [...new Set([...previous.keys(), ...current.keys()])];
  if (!entries.length) {
    panel.append(element("p", empty, "muted"));
    return panel;
  }
  panel.tabIndex = 0;
  panel.setAttribute("aria-label", "Scrollable comparison table");
  const table = element("table");
  const heading = element("tr");
  for (const item of ["Field", left.title, right.title, "Change"]) {
    const header = element("th", item);
    header.scope = "col";
    heading.append(header);
  }
  const head = element("thead");
  head.append(heading);
  const body = element("tbody");
  for (const key of entries) {
    const old = previous.get(key);
    const next = current.get(key);
    const row = element("tr");
    const field = element("th", key);
    field.scope = "row";
    const change = old === next ? "Same" : old === undefined ? "Added" : next === undefined ? "Removed" : "Changed";
    row.append(field, element("td", old ?? "—"), element("td", next ?? "—"), element("td", change));
    row.dataset.change = change.toLowerCase();
    body.append(row);
  }
  table.append(head, body);
  panel.append(table);
  return panel;
}

function claimEntries(item) {
  const entries = new Map();
  for (const claim of item.examination.extracted.claims) {
    const label = claim.rule === "explicit" ? "Line " : "Candidate · Line ";
    entries.set("Extracted · " + claim.text, label + claim.line);
  }
  for (const claim of item.examination.groups.claims ?? []) entries.set("Linked · " + claim.title, caption(claim.kind));
  return entries;
}

function delimitedEntries(text, delimiter) {
  const entries = new Map();
  let quoted = false;
  let value = "";
  let row = 1;
  let column = 1;
  const source = text.slice(0, 65536);
  function save() {
    if (column <= 40) entries.set("Row " + row + " · Column " + column, value);
    value = "";
  }
  for (let index = 0; index < source.length && row <= 140 && entries.size < 300; index++) {
    const character = source[index];
    if (character === '"') {
      if (quoted && source[index + 1] === '"') { value += '"'; index++; }
      else if (quoted || !value) quoted = !quoted;
      else value += character;
    } else if (!quoted && (character === delimiter || character === "\r" || character === "\n")) {
      save();
      column++;
      if (character !== delimiter) {
        if (character === "\r" && source[index + 1] === "\n") index++;
        row++;
        column = 1;
      }
    } else if (value.length < 360) value += character;
  }
  if (entries.size < 300 && row <= 140 && !quoted && source.length && !/[\r\n]$/.test(source)) save();
  return entries;
}

function structuredEntries(item) {
  const format = item.examination.metadata.format;
  if (format === "csv" || format === "tsv") return delimitedEntries(item.body, format === "csv" ? "," : "\t");
  const entries = new Map();
  if (format === "json" && item.body.length <= 65536) {
    let parsed;
    try { parsed = JSON.parse(item.body); } catch { return entries; }
    function walk(value, path, depth) {
      if (entries.size >= 300) return;
      if (value === null || typeof value !== "object" || depth >= 8 || !Object.keys(value).length) {
        entries.set(path, JSON.stringify(value).slice(0, 360));
        return;
      }
      for (const [key, child] of Object.entries(value)) {
        if (entries.size >= 300) break;
        const escaped = key.replaceAll("~", "~0").replaceAll("/", "~1");
        walk(child, path + "/" + escaped, depth + 1);
      }
    }
    walk(parsed, "$", 0);
  }
  if (format === "xlsx") {
    const text = Array.from(item.body);
    for (const part of item.details?.processing?.segments ?? []) {
      const cells = text.slice(part.start, part.end).join("").split("\n").slice(1).join("\t").split("\t");
      for (const cell of cells) {
        if (entries.size >= 300) return entries;
        const match = /^([A-Z]{1,3}[1-9][0-9]{0,6}) (.+)$/.exec(cell);
        if (match) entries.set(part.part + " · " + match[1], match[2].slice(0, 360));
      }
    }
  }
  return entries;
}

function comparisonView(left, right) {
  const pane = section("Document comparison");
  pane.append(documentTabs([
    ["Text changes", () => textChanges(left, right)],
    ["Metadata changes", () => compareTable(left, right, new Map(documentFields(left)), new Map(documentFields(right)))],
    ["Extracted claims", () => compareTable(left, right, claimEntries(left), claimEntries(right),
      "Neither document has extracted or linked claims.")],
    ["Structured data", () => {
      const panel = compareTable(left, right, structuredEntries(left), structuredEntries(right),
        "No supported structured data was extracted. Supported formats are CSV, TSV, JSON, and XLSX.");
      panel.append(element("p", "Comparison shows up to 300 structured values per document.", "muted"));
      return panel;
    }],
  ]));
  return pane;
}

async function showDocumentPair(output, compartment, left, right, marker) {
  if (left === right) throw new Error("Choose two different documents.");
  const first = await api("inspect", {compartment, id: left, include_examination: true});
  if (marker !== generation || !output.isConnected) return;
  const second = await api("inspect", {compartment, id: right, include_examination: true});
  if (marker !== generation || !output.isConnected) return;
  if (!first.examination || !second.examination) throw new Error("Both records must be documents.");
  const panel = comparisonView(first, second);
  output.replaceChildren(panel);
}
