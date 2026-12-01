"use strict";

function conversationInput(labelText, id, control, limit) {
  const label = element("label", labelText);
  label.htmlFor = id;
  const input = element(control);
  input.id = id;
  input.maxLength = limit;
  input.required = true;
  return [label, input];
}

async function saveConversation(compartment, fields) {
  const marker = generation;
  const created = await api("conversation-create", {compartment, ...fields});
  if (marker === generation) await inspect(created.id, true);
}

async function showConversationList(target, scope, marker) {
  const pane = section("Saved conversations");
  const create = element("form", undefined, "annotation-form");
  const [titleLabel, title] = conversationInput("New conversation title", "new-conversation-title", "input", 160);
  const start = element("button", "Create conversation");
  start.type = "submit";
  create.append(titleLabel, title, start);
  const search = element("form", undefined, "search");
  const [searchLabel, query] = conversationInput("Search conversations", "conversation-query", "input", 300);
  query.required = false;
  const submit = element("button", "Find conversations");
  submit.type = "submit";
  search.append(searchLabel, query, submit);
  const list = element("div");
  const pageControls = element("div", undefined, "actions");
  const previous = action("Previous conversations", () => run(() => load(offset - 40)));
  const next = action("Next conversations", () => run(() => load(offset + 40)));
  previous.hidden = next.hidden = true;
  pageControls.append(previous, next);
  pane.append(create, search, list, pageControls);
  target.append(pane);
  let offset = 0;
  let activeQuery = "";

  async function load(position) {
    const result = await api("conversation-list", {compartment: scope.id, query: activeQuery, offset: position, limit: 40});
    if (marker !== generation || !pane.isConnected) return;
    offset = position;
    list.replaceChildren();
    populateRows(list, result.conversations.map(item => row(item)), "No matching conversations.");
    previous.hidden = offset === 0;
    next.hidden = offset + result.conversations.length >= result.total;
  }

  create.addEventListener("submit", event => {
    event.preventDefault();
    run(async () => {
      await saveConversation(scope.id, {title: title.value.trim()});
      if (marker === generation) {
        title.value = "";
        await load(0);
      }
    });
  });
  search.addEventListener("submit", event => {
    event.preventDefault();
    activeQuery = query.value.trim();
    run(() => load(0));
  });
  await load(0);
}

function renderConversation(data, compartment, marker) {
  const item = data.conversation;
  const pane = element("div", undefined, "conversation-inspector");
  const context = element("div", undefined, "actions");
  if (data.subject) context.append(action("Open " + data.subject.kind + " · " + data.subject.title,
    () => run(() => inspect(data.subject.id, true))));
  if (data.branch_from) context.append(action("Open branch source", () => run(() => inspect(data.branch_from, true))));
  pane.append(context, element("h3", "Conversation history"));
  if (data.context_after) pane.append(element("p", "Active context starts after the latest reset.", "muted"));
  const history = element("ol", undefined, "conversation-turns");
  for (const turn of data.turns) {
    const entry = element("li");
    if (turn.event === "reset") {
      entry.append(element("strong", "Context reset"));
    } else {
      const label = turn.event === "model" ? "Model evidence selection" : "Operator turn";
      const citations = turn.model_receipt.citations ?? [];
      entry.append(element("strong", label));
      if (turn.event === "model" && citations.length > 0) {
        entry.append(element("p", "Compare the cited originals with the question before relying on this selection.", "muted"));
      }
      entry.append(documentTextRegion(turn.body));
      if (turn.model_receipt.performance) {
        const timing = element("details");
        timing.append(element("summary", "Model performance"), modelPerformanceFacts(turn.model_receipt.performance));
        entry.append(timing);
      }
      for (const cite of citations) {
        entry.append(action("Open cited source " + cite.id, () => run(() => inspect(cite.id, true, cite.source))));
      }
      for (const id of turn.evidence ?? []) {
        entry.append(action("Open source " + id, () => run(() => inspect(id, true))));
      }
    }
    history.append(entry);
  }
  if (data.turns.length) pane.append(history);
  else pane.append(element("p", "No saved turns.", "muted"));

  async function openChangedConversation(changed) {
    if (marker !== generation || !pane.isConnected) return;
    if (view === "analyst") await render();
    if (session && byId("compartment").value === compartment) await inspect(changed.id, true);
  }

  function turnForm(title, id, control, limit, submitLabel, operation, fields) {
    const form = element("form", undefined, "annotation-form");
    const [label, input] = conversationInput(title, id, control, limit);
    const submit = element("button", submitLabel);
    submit.type = "submit";
    form.append(label, input, submit);
    form.addEventListener("submit", event => {
      event.preventDefault();
      run(async () => {
        const changed = await api(operation, {compartment, id: item.id, ...fields(input.value.trim())});
        await openChangedConversation(changed);
      });
    });
    return form;
  }

  if (data.managed && data.latest) {
    pane.append(turnForm("Operator turn", "conversation-turn", "textarea", 5000, "Save turn",
      "conversation-append", body => ({body})));
    pane.append(action("Reset active context", () => run(async () => {
      const changed = await api("conversation-reset", {compartment, id: item.id});
      await openChangedConversation(changed);
    })));
    if (item.classification === 0 && displayedScope?.analyst === "local-provider-permitted") {
      pane.append(action("Review model turn", () => run(async () => {
        const profile = await api("analyst-profile", {}, null);
        if (marker === generation && pane.isConnected && !pane.querySelector(".analyst-review")) {
          showAnalystReview(pane, {id: compartment}, profile, marker, item);
        }
      })));
    }
  }

  const branch = element("details");
  branch.append(element("summary", "Branch conversation"),
    turnForm("Branch title", "conversation-branch-title", "input", 160, "Create branch",
      "conversation-branch", title => ({title})));
  pane.append(branch);

  if (data.latest) {
    const review = element("div");
    pane.append(action("Review conversation deletion", () => run(async () => {
      const plan = await api("conversation-delete-plan", {compartment, id: item.id});
      if (marker !== generation || !pane.isConnected) return;
      const confirm = action("Delete reviewed conversation", () => run(async () => {
        await api("conversation-delete", {compartment, id: item.id, mode: plan.mode,
          ids: plan.ids, expires_ms: plan.expires_ms, approval: plan.approval, confirmed: true});
        if (marker === generation) await render();
      }));
      const count = plan.ids.length;
      review.replaceChildren(element("p", `Review includes ${count} saved ${count === 1 ? "version" : "versions"} of “${item.title}”.`),
        confirm, action("Cancel deletion review", () => review.replaceChildren()));
    })), review);
  }
  return pane;
}
