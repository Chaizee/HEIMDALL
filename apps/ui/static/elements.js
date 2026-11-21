const glyphs = {
  layers: '<path d="m12 2 10 5-10 5L2 7l10-5Z"/><path d="m2 12 10 5 10-5M2 17l10 5 10-5"/>',
  image: '<rect x="2" y="3" width="20" height="18" rx="2.5"/><circle cx="8" cy="8" r="1.25"/><path d="m2 17 6-5 3 2 5-5 6 6"/>',
  inspect: '<rect x="2.5" y="3" width="19" height="18" rx="3" stroke-dasharray="4 3"/>',
  history: '<path d="M3.4 11a9 9 0 1 1 2.4 7.4M2 10l1.5 4L7 12m5-5v5l4 3"/>',
  settings: '<path d="m9 3-.6 2.1-2 .9L4.5 5 2.7 8l1.6 1.5v2.8L2.7 14l1.8 3 2.1-.6 2 .9.6 2.3h3.6l.5-2.2 2.1-1 2.1.6 1.8-3-1.6-1.5V9.6l1.6-1.6-1.8-3-2.1.8-2-.9-.6-2H9Z" transform="translate(1 1)"/><circle cx="12" cy="12" r="3.1"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  back: '<path d="M20 12H5m6-6-6 6 6 6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  search: '<circle cx="10.4" cy="10.4" r="6.4"/><path d="m15 15 5 5"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  check: '<path d="m5 12 4.5 4.5L19 7"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  upload: '<path d="M12 16V3m-5 5 5-5 5 5M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4"/>',
  file: '<path d="M6 2h8l5 5v14H6a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1Z"/><path d="M13 2v6h6"/>',
  fit: '<path d="M8 3H4a1 1 0 0 0-1 1v4m13-5h4a1 1 0 0 1 1 1v4m0 8v4a1 1 0 0 1-1 1h-4m-8 0H4a1 1 0 0 1-1-1v-4"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 1v3m0 16v3M1 12h3m16 0h3M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2"/>',
  edit: '<path d="m4 16 10-10 4 4-10 10H4v-4Zm8-8 4 4m-1-7 2-2 4 4-2 2"/>',
};

export function icon(name, classes = "") {
  return '<svg class="icon ' + classes + '" viewBox="0 0 24 24" fill="none" '
    + 'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" '
    + 'aria-hidden="true">' + glyphs[name] + "</svg>";
}

export function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

export function studyRoute(study, page = "") {
  return "#/studies/" + encodeURIComponent(study.id) + (page ? "/" + page : "");
}

export function roundIcon(name = "arrow") {
  return '<span class="round-icon">' + icon(name) + "</span>";
}

export function marker(kind = "check", size = "") {
  return '<span class="marker marker-' + kind + ' ' + size + '" aria-hidden="true">'
    + icon(kind === "check" ? "check" : kind === "reject" ? "close" : "minus") + "</span>";
}
