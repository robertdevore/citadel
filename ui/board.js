"use strict";

const boardTypes = {
  document: ["document"], note: ["note"], evidence: ["document"], claim: ["claim", "hypothesis"],
  finding: ["finding"], entity: ["entity"], "graph-fragment": ["entity", "relationship", ""],
  timeline: ["event", ""], "research-question": ["note", "gap", ""], image: ["document"], "dossier-section": ["dossier"],
};

function boardOption(label, value) {
  const option = element("option", label);
  option.value = value;
  return option;
}

function boardCardId() {
  return [...crypto.getRandomValues(new Uint8Array(12))].map(byte => byte.toString(16).padStart(2, "0")).join("");
}

async function showBoard(target, compartment, marker) {
  const pane = section("Compartment boards");
  const picker = element("select");
  const pickerArea = element("div", undefined, "visualization-controls");
  pickerArea.append(labeledField("Saved boards", picker, "saved-board"));
  const workspace = element("div", undefined, "board-workspace");
  pane.append(pickerArea, workspace);
  target.append(pane);
  const index = await api("boards", {compartment});
  if (marker !== generation) return;
  const {records} = await api("records", {compartment, limit: 100});
  if (marker !== generation) return;
  function options(boards, selected = "") {
    picker.replaceChildren(boardOption("New board", ""), ...boards.map(board => boardOption(board.name, board.id)));
    picker.value = selected;
  }
  function editor(initial) {
    const state = initial;
    const verified = new Set();
    const title = element("input");
    title.maxLength = 180;
    title.value = state.name;
    const status = element("p", undefined, "muted board-status");
    status.setAttribute("role", "status");
    const canvas = element("div", undefined, "board-canvas");
    canvas.setAttribute("aria-label", "Card positions, with keyboard movement available on each card");
    const scroll = element("div", undefined, "board-scroll");
    scroll.tabIndex = 0;
    scroll.setAttribute("aria-label", "Scrollable intelligence board");
    scroll.append(canvas);
    const drawing = element("canvas", undefined, "board-edges");
    drawing.width = 900;
    drawing.height = 500;
    drawing.setAttribute("aria-hidden", "true");
    const connectionList = element("div", undefined, "board-connections");
    const from = element("select");
    const to = element("select");
    const connectionLabel = element("input");
    connectionLabel.maxLength = 180;
    const linkForm = element("form", undefined, "board-controls");
    const addLink = element("button", "Connect cards", "quiet");
    addLink.type = "submit";
    connectionLabel.required = true;
    linkForm.append(labeledField("From card", from, "board-link-from"), labeledField("To card", to, "board-link-to"),
      labeledField("Connection label", connectionLabel, "board-link-label"), addLink);
    const kind = element("select");
    for (const key of Object.keys(boardTypes)) kind.append(boardOption(caption(key), key));
    const source = element("select");
    const sourceId = element("input");
    sourceId.pattern = "[A-Za-z0-9_\\-]{24}";
    sourceId.maxLength = 24;
    const label = element("input");
    label.required = true;
    label.maxLength = 180;
    const cardForm = element("form", undefined, "board-controls");
    const addCard = element("button", "Add card", "quiet");
    addCard.type = "submit";
    cardForm.append(labeledField("Card type", kind, "board-card-kind"), labeledField("Source record", source, "board-card-source"),
      labeledField("Source record ID", sourceId, "board-card-source-id"), labeledField("Card label", label, "board-card-label"), addCard);
    function refreshSources() {
      source.replaceChildren(boardOption("Choose a record", ""), ...records
        .filter(item => boardTypes[kind.value].includes(item.kind))
        .map(item => boardOption(item.title, item.id)));
      sourceId.value = "";
    }
    refreshSources();
    kind.addEventListener("change", refreshSources);
    const actions = element("div", undefined, "actions");
    const save = element("button", "Save board");
    save.type = "button";
    actions.append(save);
    if (state.id) {
      actions.prepend(action("Delete board", () => {
        if (!window.confirm("Delete this saved board?")) return;
        run(async () => {
          const updated = await api("board-save", {compartment, id: state.id, action: "delete", expected_revision: state.revision});
          if (marker !== generation) return;
          options(updated.boards);
          editor(newBoard(updated.revision));
        });
      }));
    }
    const heading = element("div", undefined, "board-heading");
    heading.append(labeledField("Board name", title, "board-name"), actions);
    workspace.replaceChildren(heading, status, cardForm, scroll,
      linkForm, element("h2", "Connections"), connectionList);

    function connections() {
      return [...state.links.map(edge => ({...edge, kind: "manual"})),
        ...state.evidence_links.map(edge => ({...edge, kind: "evidence"}))];
    }

    function lines() {
      const ctx = drawing.getContext("2d");
      if (!ctx) return;
      ctx.clearRect(0, 0, drawing.width, drawing.height);
      const cards = new Map(state.cards.map(card => [card.id, card]));
      for (const edge of connections()) {
        const start = cards.get(edge.from);
        const end = cards.get(edge.to);
        if (!start || !end) continue;
        const manual = edge.kind === "manual";
        const dx = (end.x - start.x) * 9;
        const dy = (end.y - start.y) * 5;
        const angle = Math.atan2(dy, dx);
        const horizontal = Math.cos(angle);
        const vertical = Math.sin(angle);
        const inset = Math.min(80 / Math.abs(horizontal), 48 / Math.abs(vertical));
        if (Math.hypot(dx, dy) <= inset * 2 + 8) continue;
        const offset = (manual ? -5 : 5) * (edge.from < edge.to ? 1 : -1);
        const startX = start.x * 9 + 80 + inset * horizontal - offset * vertical;
        const startY = start.y * 5 + 48 + inset * vertical + offset * horizontal;
        const endX = end.x * 9 + 80 - inset * horizontal - offset * vertical;
        const endY = end.y * 5 + 48 - inset * vertical + offset * horizontal;
        ctx.strokeStyle = manual ? "#e4b576" : "#9bdac2";
        ctx.lineWidth = 2;
        ctx.setLineDash(manual ? [6, 4] : []);
        ctx.beginPath();
        ctx.moveTo(startX, startY);
        ctx.lineTo(endX, endY);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.beginPath();
        ctx.moveTo(endX - 6 * Math.cos(angle - .55), endY - 6 * Math.sin(angle - .55));
        ctx.lineTo(endX, endY);
        ctx.lineTo(endX - 6 * Math.cos(angle + .55), endY - 6 * Math.sin(angle + .55));
        ctx.stroke();
      }
    }

    function refresh() {
      canvas.replaceChildren(drawing);
      const titles = new Map(state.cards.map(card => [card.id, card.label]));
      for (const card of state.cards) {
        const tile = element("article", undefined, "board-card");
        const move = action(card.label, () => {});
        move.classList.add("board-handle");
        move.setAttribute("aria-label", "Move " + card.label);
        function position(x, y) {
          card.x = Math.max(0, Math.min(80, Math.round(x)));
          card.y = Math.max(0, Math.min(80, Math.round(y)));
          tile.style.left = card.x + "%";
          tile.style.top = card.y + "%";
          move.title = "Position " + card.x + ", " + card.y;
          lines();
        }
        move.addEventListener("keydown", event => {
          const direction = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[event.key];
          if (!direction) return;
          event.preventDefault();
          const step = event.shiftKey ? 5 : 1;
          position(card.x + direction[0] * step, card.y + direction[1] * step);
          status.textContent = card.label + " moved to " + card.x + ", " + card.y + ".";
        });
        let drag;
        move.addEventListener("pointerdown", event => {
          if (event.button !== 0) return;
          drag = {x: event.clientX, y: event.clientY, left: card.x, top: card.y};
          move.setPointerCapture(event.pointerId);
        });
        move.addEventListener("pointermove", event => {
          if (!drag) return;
          position(drag.left + (event.clientX - drag.x) / 9, drag.top + (event.clientY - drag.y) / 5);
        });
        function finishDrag() { drag = null; }
        move.addEventListener("pointerup", finishDrag);
        move.addEventListener("pointercancel", finishDrag);
        tile.append(move, element("span", caption(card.kind), "muted"));
        if (card.record && (card.source || records.some(item => item.id === card.record))) {
          tile.append(action("Open source", () => run(() => inspect(card.record))));
        } else if (card.record && state.id) tile.append(element("span", "Source unavailable", "muted"));
        if (card.source?.image_preview) {
          const preview = element("div", undefined, "board-preview");
          tile.append(action("Preview image", () => run(() => drawDocumentRaster(preview, compartment, card.record, marker))), preview);
        }
        const remove = action("Remove", () => {
          state.cards = state.cards.filter(item => item.id !== card.id);
          state.links = state.links.filter(edge => edge.from !== card.id && edge.to !== card.id);
          state.evidence_links = state.evidence_links.filter(edge => edge.from !== card.id && edge.to !== card.id);
          refresh();
          label.focus();
        });
        remove.setAttribute("aria-label", "Remove " + card.label);
        tile.append(remove);
        canvas.append(tile);
        tile.style.left = card.x + "%";
        tile.style.top = card.y + "%";
        move.title = "Position " + card.x + ", " + card.y;
      }
      if (!state.cards.length) canvas.append(element("p", "Add a card to start this board.", "board-empty"));
      for (const select of [from, to]) {
        const active = select.value;
        select.replaceChildren(boardOption("Choose a card", ""), ...state.cards.map(card => boardOption(card.label, card.id)));
        if (titles.has(active)) select.value = active;
      }
      addLink.disabled = state.cards.length < 2;
      connectionList.replaceChildren();
      for (const edge of connections()) {
        const key = edge.from + edge.to;
        const manual = edge.kind === "manual";
        const type = manual ? "Manual" : verified.has(key) ? "Original verified" : "Evidence citation";
        const item = element("div", undefined, "row");
        const line = titles.get(edge.from) + " → " + edge.label + " → " + titles.get(edge.to);
        item.append(element("span", line), element("span", type, "tag"));
        if (manual) {
          item.append(action("Remove connection", () => {
            state.links = state.links.filter(link => link.from !== edge.from || link.to !== edge.to);
            refresh();
            connectionLabel.focus();
          }));
        } else if (!verified.has(key)) {
          item.append(action("Verify cited original", () => run(async () => {
            await api("board-verify-link", {compartment, id: state.id, from: edge.from, to: edge.to});
            if (marker !== generation) return;
            verified.add(key);
            refresh();
            status.textContent = "Original verified for " + titles.get(edge.to) + ".";
            status.tabIndex = -1;
            status.focus();
          })));
        }
        connectionList.append(item);
      }
      if (!connectionList.childElementCount) connectionList.append(element("p", "No connections on this board.", "muted"));
      lines();
    }

    cardForm.addEventListener("submit", event => {
      event.preventDefault();
      const record = sourceId.value.trim() || source.value;
      if (!record && !boardTypes[kind.value].includes("")) {
        status.textContent = "Choose a source record for this card type.";
        return;
      }
      if (!label.value.trim() || state.cards.length >= 24) {
        status.textContent = "Enter a card label. A board can hold up to 24 cards.";
        return;
      }
      const position = state.cards.length;
      state.cards.push({id: boardCardId(), kind: kind.value, record, label: label.value.trim(),
        x: 2 + position % 4 * 22, y: 4 + Math.floor(position / 4) * 14});
      label.value = "";
      refresh();
    });

    linkForm.addEventListener("submit", event => {
      event.preventDefault();
      if (!from.value || !to.value || from.value === to.value || state.links.length >= 36 ||
          !connectionLabel.value.trim() || state.links.some(edge => edge.from === from.value && edge.to === to.value)) {
        status.textContent = "Choose two distinct cards and a label. Each ordered pair can have one manual connection.";
        return;
      }
      state.links.push({from: from.value, to: to.value, label: connectionLabel.value.trim()});
      connectionLabel.value = "";
      refresh();
    });

    save.addEventListener("click", () => run(async () => {
      if (!title.value.trim()) {
        status.textContent = "Enter a board name.";
        title.focus();
        return;
      }
      const cards = state.cards.map(({id, kind, record, label, x, y}) => ({id, kind, record, label, x, y}));
      const saved = await api("board-save", {compartment, action: "save", id: state.id,
        name: title.value, cards, links: state.links, expected_revision: state.revision});
      if (marker !== generation) return;
      const latest = await api("boards", {compartment});
      if (marker !== generation) return;
      options(latest.boards, saved.id);
      editor(saved);
      byId("board-name")?.focus();
    }));
    refresh();
  }

  function newBoard(revision) {
    return {id: "", name: "", revision, cards: [], links: [], evidence_links: []};
  }
  picker.addEventListener("change", () => run(async () => {
    const selected = picker.value;
    const board = selected ? await api("board-read", {compartment, id: selected})
      : newBoard((await api("boards", {compartment})).revision);
    if (marker === generation) editor(board);
  }));
  options(index.boards);
  editor(newBoard(index.revision));
}
