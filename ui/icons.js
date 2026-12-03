"use strict";

// Tabler Icons 3.46.0, MIT. See tabler-icons.LICENSE.
const tablerShapes = {
  "activity": [["path", {"d": "M3 12h4l3 8l4 -16l3 8h4"}]],
  "archive": [["path", {"d": "M3 6a2 2 0 0 1 2 -2h14a2 2 0 0 1 2 2a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2"}], ["path", {"d": "M5 8v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2v-10"}], ["path", {"d": "M10 12l4 0"}]],
  "arrows-left-right": [["path", {"d": "M21 17l-18 0"}], ["path", {"d": "M6 10l-3 -3l3 -3"}], ["path", {"d": "M3 7l18 0"}], ["path", {"d": "M18 20l3 -3l-3 -3"}]],
  "bulb": [["path", {"d": "M3 12h1m8 -9v1m8 8h1m-15.4 -6.4l.7 .7m12.1 -.7l-.7 .7"}], ["path", {"d": "M9 16a5 5 0 1 1 6 0a3.5 3.5 0 0 0 -1 3a2 2 0 0 1 -4 0a3.5 3.5 0 0 0 -1 -3"}], ["path", {"d": "M9.7 17l4.6 0"}]],
  "calendar-clock": [["path", {"d": "M10.5 21h-4.5a2 2 0 0 1 -2 -2v-12a2 2 0 0 1 2 -2h12a2 2 0 0 1 2 2v3"}], ["path", {"d": "M16 3v4"}], ["path", {"d": "M8 3v4"}], ["path", {"d": "M4 11h10"}], ["path", {"d": "M14 18a4 4 0 1 0 8 0a4 4 0 1 0 -8 0"}], ["path", {"d": "M18 16.5v1.5l.5 .5"}]],
  "chevron-left": [["path", {"d": "M15 6l-6 6l6 6"}]],
  "chevron-right": [["path", {"d": "M9 6l6 6l-6 6"}]],
  "cpu": [["path", {"d": "M5 6a1 1 0 0 1 1 -1h12a1 1 0 0 1 1 1v12a1 1 0 0 1 -1 1h-12a1 1 0 0 1 -1 -1l0 -12"}], ["path", {"d": "M9 9h6v6h-6l0 -6"}], ["path", {"d": "M3 10h2"}], ["path", {"d": "M3 14h2"}], ["path", {"d": "M10 3v2"}], ["path", {"d": "M14 3v2"}], ["path", {"d": "M21 10h-2"}], ["path", {"d": "M21 14h-2"}], ["path", {"d": "M14 21v-2"}], ["path", {"d": "M10 21v-2"}]],
  "database": [["path", {"d": "M4 6a8 3 0 1 0 16 0a8 3 0 1 0 -16 0"}], ["path", {"d": "M4 6v6a8 3 0 0 0 16 0v-6"}], ["path", {"d": "M4 12v6a8 3 0 0 0 16 0v-6"}]],
  "download": [["path", {"d": "M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2 -2v-2"}], ["path", {"d": "M7 11l5 5l5 -5"}], ["path", {"d": "M12 4l0 12"}]],
  "external-link": [["path", {"d": "M12 6h-6a2 2 0 0 0 -2 2v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2v-6"}], ["path", {"d": "M11 13l9 -9"}], ["path", {"d": "M15 4h5v5"}]],
  "file-description": [["path", {"d": "M14 3v4a1 1 0 0 0 1 1h4"}], ["path", {"d": "M17 21h-10a2 2 0 0 1 -2 -2v-14a2 2 0 0 1 2 -2h7l5 5v11a2 2 0 0 1 -2 2"}], ["path", {"d": "M9 17h6"}], ["path", {"d": "M9 13h6"}]],
  "file-text": [["path", {"d": "M14 3v4a1 1 0 0 0 1 1h4"}], ["path", {"d": "M17 21h-10a2 2 0 0 1 -2 -2v-14a2 2 0 0 1 2 -2h7l5 5v11a2 2 0 0 1 -2 2"}], ["path", {"d": "M9 9l1 0"}], ["path", {"d": "M9 13l6 0"}], ["path", {"d": "M9 17l6 0"}]],
  "files": [["path", {"d": "M15 3v4a1 1 0 0 0 1 1h4"}], ["path", {"d": "M18 17h-7a2 2 0 0 1 -2 -2v-10a2 2 0 0 1 2 -2h4l5 5v7a2 2 0 0 1 -2 2"}], ["path", {"d": "M16 17v2a2 2 0 0 1 -2 2h-7a2 2 0 0 1 -2 -2v-10a2 2 0 0 1 2 -2h2"}]],
  "fingerprint": [["path", {"d": "M18.9 7a8 8 0 0 1 1.1 5v1a6 6 0 0 0 .8 3"}], ["path", {"d": "M8 11a4 4 0 0 1 8 0v1a10 10 0 0 0 2 6"}], ["path", {"d": "M12 11v2a14 14 0 0 0 2.5 8"}], ["path", {"d": "M8 15a18 18 0 0 0 1.8 6"}], ["path", {"d": "M4.9 19a22 22 0 0 1 -.9 -7v-1a8 8 0 0 1 12 -6.95"}]],
  "folders": [["path", {"d": "M9 3h3l2 2h5a2 2 0 0 1 2 2v7a2 2 0 0 1 -2 2h-10a2 2 0 0 1 -2 -2v-9a2 2 0 0 1 2 -2"}], ["path", {"d": "M17 16v2a2 2 0 0 1 -2 2h-10a2 2 0 0 1 -2 -2v-9a2 2 0 0 1 2 -2h2"}]],
  "history": [["path", {"d": "M12 8l0 4l2 2"}], ["path", {"d": "M3.05 11a9 9 0 1 1 .5 4m-.5 5v-5h5"}]],
  "layout-board": [["path", {"d": "M4 6a2 2 0 0 1 2 -2h12a2 2 0 0 1 2 2v12a2 2 0 0 1 -2 2h-12a2 2 0 0 1 -2 -2l0 -12"}], ["path", {"d": "M4 9h8"}], ["path", {"d": "M12 15h8"}], ["path", {"d": "M12 4v16"}]],
  "layout-dashboard": [["path", {"d": "M5 4h4a1 1 0 0 1 1 1v6a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1v-6a1 1 0 0 1 1 -1"}], ["path", {"d": "M5 16h4a1 1 0 0 1 1 1v2a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1v-2a1 1 0 0 1 1 -1"}], ["path", {"d": "M15 12h4a1 1 0 0 1 1 1v6a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1v-6a1 1 0 0 1 1 -1"}], ["path", {"d": "M15 4h4a1 1 0 0 1 1 1v2a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1v-2a1 1 0 0 1 1 -1"}]],
  "lock": [["path", {"d": "M5 13a2 2 0 0 1 2 -2h10a2 2 0 0 1 2 2v6a2 2 0 0 1 -2 2h-10a2 2 0 0 1 -2 -2v-6"}], ["path", {"d": "M11 16a1 1 0 1 0 2 0a1 1 0 0 0 -2 0"}], ["path", {"d": "M8 11v-4a4 4 0 1 1 8 0v4"}]],
  "lock-open": [["path", {"d": "M5 13a2 2 0 0 1 2 -2h10a2 2 0 0 1 2 2v6a2 2 0 0 1 -2 2h-10a2 2 0 0 1 -2 -2l0 -6"}], ["path", {"d": "M11 16a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"}], ["path", {"d": "M8 11v-5a4 4 0 0 1 8 0"}]],
  "lock-square-rounded": [["path", {"d": "M12 3c7.2 0 9 1.8 9 9c0 7.2 -1.8 9 -9 9c-7.2 0 -9 -1.8 -9 -9c0 -7.2 1.8 -9 9 -9"}], ["path", {"d": "M8 12a1 1 0 0 1 1 -1h6a1 1 0 0 1 1 1v3a1 1 0 0 1 -1 1h-6a1 1 0 0 1 -1 -1l0 -3"}], ["path", {"d": "M10 11v-2a2 2 0 1 1 4 0v2"}]],
  "menu-2": [["path", {"d": "M4 6l16 0"}], ["path", {"d": "M4 12l16 0"}], ["path", {"d": "M4 18l16 0"}]],
  "message-circle": [["path", {"d": "M3 20l1.3 -3.9c-2.324 -3.437 -1.426 -7.872 2.1 -10.374c3.526 -2.501 8.59 -2.296 11.845 .48c3.255 2.777 3.695 7.266 1.029 10.501c-2.666 3.235 -7.615 4.215 -11.574 2.293l-4.7 1"}]],
  "notebook": [["path", {"d": "M6 4h11a2 2 0 0 1 2 2v12a2 2 0 0 1 -2 2h-11a1 1 0 0 1 -1 -1v-14a1 1 0 0 1 1 -1m3 0v18"}], ["path", {"d": "M13 8l2 0"}], ["path", {"d": "M13 12l2 0"}]],
  "package": [["path", {"d": "M12 3l8 4.5l0 9l-8 4.5l-8 -4.5l0 -9l8 -4.5"}], ["path", {"d": "M12 12l8 -4.5"}], ["path", {"d": "M12 12l0 9"}], ["path", {"d": "M12 12l-8 -4.5"}], ["path", {"d": "M16 5.25l-8 4.5"}]],
  "photo": [["path", {"d": "M15 8h.01"}], ["path", {"d": "M3 6a3 3 0 0 1 3 -3h12a3 3 0 0 1 3 3v12a3 3 0 0 1 -3 3h-12a3 3 0 0 1 -3 -3v-12"}], ["path", {"d": "M3 16l5 -5c.928 -.893 2.072 -.893 3 0l5 5"}], ["path", {"d": "M14 14l1 -1c.928 -.893 2.072 -.893 3 0l3 3"}]],
  "player-play": [["path", {"d": "M7 4v16l13 -8l-13 -8"}]],
  "plug": [["path", {"d": "M9.785 6l8.215 8.215l-2.054 2.054a5.81 5.81 0 1 1 -8.215 -8.215l2.054 -2.054"}], ["path", {"d": "M4 20l3.5 -3.5"}], ["path", {"d": "M15 4l-3.5 3.5"}], ["path", {"d": "M20 9l-3.5 3.5"}]],
  "plus": [["path", {"d": "M12 5l0 14"}], ["path", {"d": "M5 12l14 0"}]],
  "refresh": [["path", {"d": "M20 11a8.1 8.1 0 0 0 -15.5 -2m-.5 -4v4h4"}], ["path", {"d": "M4 13a8.1 8.1 0 0 0 15.5 2m.5 4v-4h-4"}]],
  "search": [["path", {"d": "M3 10a7 7 0 1 0 14 0a7 7 0 1 0 -14 0"}], ["path", {"d": "M21 21l-6 -6"}]],
  "settings": [["path", {"d": "M10.325 4.317c.426 -1.756 2.924 -1.756 3.35 0a1.724 1.724 0 0 0 2.573 1.066c1.543 -.94 3.31 .826 2.37 2.37a1.724 1.724 0 0 0 1.065 2.572c1.756 .426 1.756 2.924 0 3.35a1.724 1.724 0 0 0 -1.066 2.573c.94 1.543 -.826 3.31 -2.37 2.37a1.724 1.724 0 0 0 -2.572 1.065c-.426 1.756 -2.924 1.756 -3.35 0a1.724 1.724 0 0 0 -2.573 -1.066c-1.543 .94 -3.31 -.826 -2.37 -2.37a1.724 1.724 0 0 0 -1.065 -2.572c-1.756 -.426 -1.756 -2.924 0 -3.35a1.724 1.724 0 0 0 1.066 -2.573c-.94 -1.543 .826 -3.31 2.37 -2.37c1 .608 2.296 .07 2.572 -1.065"}], ["path", {"d": "M9 12a3 3 0 1 0 6 0a3 3 0 0 0 -6 0"}]],
  "shield-check": [["path", {"d": "M11.46 20.846a12 12 0 0 1 -7.96 -14.846a12 12 0 0 0 8.5 -3a12 12 0 0 0 8.5 3a12 12 0 0 1 -.09 7.06"}], ["path", {"d": "M15 19l2 2l4 -4"}]],
  "shield-exclamation": [["path", {"d": "M15.04 19.745c-.942 .551 -1.964 .976 -3.04 1.255a12 12 0 0 1 -8.5 -15a12 12 0 0 0 8.5 -3a12 12 0 0 0 8.5 3a12 12 0 0 1 .195 6.015"}], ["path", {"d": "M19 16v3"}], ["path", {"d": "M19 22v.01"}]],
  "shield-lock": [["path", {"d": "M12 3a12 12 0 0 0 8.5 3a12 12 0 0 1 -8.5 15a12 12 0 0 1 -8.5 -15a12 12 0 0 0 8.5 -3"}], ["path", {"d": "M11 11a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"}], ["path", {"d": "M12 12l0 2.5"}]],
  "sparkles": [["path", {"d": "M16 18a2 2 0 0 1 2 2a2 2 0 0 1 2 -2a2 2 0 0 1 -2 -2a2 2 0 0 1 -2 2m0 -12a2 2 0 0 1 2 2a2 2 0 0 1 2 -2a2 2 0 0 1 -2 -2a2 2 0 0 1 -2 2m-7 12a6 6 0 0 1 6 -6a6 6 0 0 1 -6 -6a6 6 0 0 1 -6 6a6 6 0 0 1 6 6"}]],
  "stethoscope": [["path", {"d": "M6 4h-1a2 2 0 0 0 -2 2v3.5a5.5 5.5 0 0 0 11 0v-3.5a2 2 0 0 0 -2 -2h-1"}], ["path", {"d": "M8 15a6 6 0 1 0 12 0v-3"}], ["path", {"d": "M11 3v2"}], ["path", {"d": "M6 3v2"}], ["path", {"d": "M18 10a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"}]],
  "target": [["path", {"d": "M11 12a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"}], ["path", {"d": "M7 12a5 5 0 1 0 10 0a5 5 0 1 0 -10 0"}], ["path", {"d": "M3 12a9 9 0 1 0 18 0a9 9 0 1 0 -18 0"}]],
  "terminal": [["path", {"d": "M5 7l5 5l-5 5"}], ["path", {"d": "M12 19l7 0"}]],
  "timeline": [["path", {"d": "M4 16l6 -7l5 5l5 -6"}], ["path", {"d": "M14 14a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"}], ["path", {"d": "M9 9a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"}], ["path", {"d": "M3 16a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"}], ["path", {"d": "M19 8a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"}]],
  "topology-star": [["path", {"d": "M8 18a2 2 0 1 0 -4 0a2 2 0 0 0 4 0"}], ["path", {"d": "M20 6a2 2 0 1 0 -4 0a2 2 0 0 0 4 0"}], ["path", {"d": "M8 6a2 2 0 1 0 -4 0a2 2 0 0 0 4 0"}], ["path", {"d": "M20 18a2 2 0 1 0 -4 0a2 2 0 0 0 4 0"}], ["path", {"d": "M14 12a2 2 0 1 0 -4 0a2 2 0 0 0 4 0"}], ["path", {"d": "M7.5 7.5l3 3"}], ["path", {"d": "M7.5 16.5l3 -3"}], ["path", {"d": "M13.5 13.5l3 3"}], ["path", {"d": "M16.5 7.5l-3 3"}]],
  "upload": [["path", {"d": "M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2 -2v-2"}], ["path", {"d": "M7 9l5 -5l5 5"}], ["path", {"d": "M12 4l0 12"}]],
  "volume": [["path", {"d": "M15 8a5 5 0 0 1 0 8"}], ["path", {"d": "M17.7 5a9 9 0 0 1 0 14"}], ["path", {"d": "M6 15h-2a1 1 0 0 1 -1 -1v-4a1 1 0 0 1 1 -1h2l3.5 -4.5a.8 .8 0 0 1 1.5 .5v14a.8 .8 0 0 1 -1.5 .5l-3.5 -4.5"}]],
  "x": [["path", {"d": "M18 6l-12 12"}], ["path", {"d": "M6 6l12 12"}]],
};

const actionIcons = new Map(Object.entries({
  "Open source": "external-link",
  "Open previous version": "history",
  "Open Analyst": "sparkles",
  "Open Terminal": "terminal",
  "Open graph": "topology-star",
  "Open board": "layout-board",
  "Verify backup": "shield-check",
  "Verify cited original": "fingerprint",
  "Verify redacted copy": "shield-check",
  "Run scoped checks": "stethoscope",
  "Show support report": "file-description",
  "Create encrypted package": "package",
  "Download encrypted package": "download",
  "Import reviewed package": "upload",
  "Open compartment form": "folders",
  "Manage compartments": "folders",
  "Switch vault": "lock-square-rounded",
  "Close preview": "x",
  "Cancel": "x",
  "Discard review": "x",
  "Review export": "shield-check",
  "Review import": "shield-check",
  "Edit layout": "layout-dashboard",
  "Restore default layout": "refresh",
  "Reload graph": "refresh",
  "Next graph page": "chevron-right",
  "Previous graph page": "chevron-left",
  "Next records": "chevron-right",
  "Previous records": "chevron-left",
  "Start conversation": "message-circle",
  "Show image preview": "photo",
  "Load audio preview": "volume",
  "Load media preview": "player-play",
  "Play GIF once": "player-play",
  "Show redaction history": "history",
  "Compare versions": "arrows-left-right",
}));

const recordIcons = new Map(Object.entries({
  document: "file-text", note: "notebook", claim: "bulb", entity: "fingerprint",
  relationship: "topology-star", event: "timeline", finding: "search", hypothesis: "bulb",
  gap: "target", dossier: "file-description", mission: "target", conversation: "message-circle",
}));

const dashboardIcons = new Map(Object.entries({
  documents: "files", missions: "target", findings: "search", gaps: "bulb", evidence: "fingerprint",
  notes: "notebook", conversations: "message-circle", timeline: "timeline", deliverables: "file-description",
  recent: "history", activity: "activity", authorizations: "shield-check", automation: "calendar-clock",
  claims: "bulb", briefing: "file-description", comparison: "arrows-left-right", vault: "lock-square-rounded",
  compartment: "folders", model: "sparkles", backup: "archive", storage: "database",
}));

function tablerIcon(name) {
  if (!Object.hasOwn(tablerShapes, name)) return null;
  const namespace = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(namespace, "svg");
  const attributes = {class: "tabler-icon", viewBox: "0 0 24 24", fill: "none", stroke: "currentColor",
    "stroke-width": "2", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true",
    focusable: "false"};
  for (const [key, value] of Object.entries(attributes)) svg.setAttribute(key, value);
  for (const [tag, shape] of tablerShapes[name]) {
    const child = document.createElementNS(namespace, tag);
    for (const [key, value] of Object.entries(shape)) child.setAttribute(key, value);
    svg.append(child);
  }
  return svg;
}

function decorateWithIcon(element, name) {
  const icon = tablerIcon(name);
  if (icon) element.prepend(icon);
}

for (const element of document.querySelectorAll("[data-icon]")) {
  decorateWithIcon(element, element.dataset.icon);
}
