import {escapeHtml as esc, icon, studyRoute} from "./elements.js";
import {
  importedStudy, initialState, jobStatus, makeReport, persist, profileName, progress, readState,
  reportReady, startSeedJob, statusOf,
} from "./model.js";
import * as pages from "./pages.js";
import {exportReport} from "./pdf.js";
import {mountViewer} from "./viewer.js";

const workspace = document.querySelector("#workspace");
const rail = document.querySelector(".rail");
const toast = document.querySelector("#toast");
const dialog = document.querySelector("#dialog");
const registry = "#/studies";
const initialQuery = () => ({tab: "all", status: "all", text: "", page: 1});
const initialImport = () => ({
  files: [],
  fields: {object: "Трубопровод № 3", joint: "12-А", material: "Сталь",
    thickness: 12, profile: profileName, qualityClass: 3},
});

let state = readState();
let query = initialQuery();
let importDraft = null;
let current = null;
let activeView = "";
let lifecycle = new AbortController();
let toastTimer = 0;
let storageWarning = false;
let navigationNotice = "";
let demoEnabled = false;
const selectedIssues = new Map();
fetch("/api/config").then(response => response.json()).then(config => {
  demoEnabled = config.demoEnabled;
  if (activeView === "import" && !importDraft.submitting) {
    document.querySelector("#import-mode").textContent = pages.importMode(demoEnabled);
  }
}).catch(() => {});

function notify(message) {
  clearTimeout(toastTimer);
  toast.textContent = message;
  toast.hidden = false;
  toastTimer = setTimeout(() => { toast.hidden = true; }, 3400);
}

function saveState() {
  if (!persist(state) && !storageWarning) {
    storageWarning = true;
    notify("Изменения доступны до закрытия окна.");
  }
}

function go(route, message = "") {
  navigationNotice = message;
  window.location.hash = route;
}

function replaceRoute(route) {
  history.replaceState(null, "", route);
  render({animate: true, focus: true});
}

function parseRoute() {
  const [path, parameters] = window.location.hash.slice(1).split("?");
  const [, section, rawId, stage, rawIssue] = path?.split("/") ?? [];
  if (section === "import") return {page: "import"};
  if (!rawId && (!section || section === "studies")) {
    return {page: "library", tab: new URLSearchParams(parameters).get("tab")};
  }
  if (section !== "studies") return {page: "not-found"};

  let id;
  let issueId;
  try {
    id = decodeURIComponent(rawId);
    issueId = rawIssue ? decodeURIComponent(rawIssue) : null;
  } catch {
    return {page: "not-found"};
  }
  const study = state.studies.find(item => item.id === id);
  if (!study) return {page: "not-found"};
  const page = {quality: "quality", review: "review", preview: "preview", report: "saved"}[stage]
    ?? (stage ? "not-found" : "analysis");
  const issue = study.issues.find(item => item.id === issueId);
  return {page, study, issue};
}

function applyMotionSettings() {
  document.documentElement.dataset.reduceMotion = String(state.reduceMotion);
}

function updateRegistry() {
  const results = document.querySelector("#registry-results");
  if (!results) return;
  const active = document.activeElement?.closest("[data-action=paginate]");
  const {page, html} = pages.registryResults(state.studies, query);
  query.page = page;
  results.innerHTML = html;
  document.querySelectorAll("[data-action=filter-tab]").forEach(tab => {
    tab.setAttribute("aria-pressed", String(tab.dataset.value === query.tab));
  });
  if (active) results.querySelector(`[data-value="${page}"]`)?.focus({preventScroll: true});
}

function groupOf(study) {
  return state.studies.filter(item => item.group === study.group);
}

function setHeadingFocus() {
  workspace.querySelector("h1")?.focus({preventScroll: true});
}

function render({animate = false, focus = false} = {}) {
  lifecycle.abort();
  lifecycle = new AbortController();
  const route = parseRoute();
  current = route.study ? route : null;
  activeView = route.page;
  const {page, study, issue} = route;
  if (study && study.id !== state.activeId) {
    state.activeId = study.id;
    saveState();
  }

  if (study && !study.report && page === "saved") {
    replaceRoute(studyRoute(study, reportReady(study) ? "preview" : ""));
    return;
  }
  if (study && ((page === "preview" && !study.report && !reportReady(study))
    || (page === "review" && !issue) || (jobStatus(study) && page !== "analysis"))) {
    replaceRoute(studyRoute(study));
    return;
  }

  if (page === "analysis" && startSeedJob(study)) saveState();
  const preferred = state.studies.find(item => item.id === state.activeId);
  rail.innerHTML = pages.navigation(page, current, preferred);
  switch (page) {
    case "library":
      if (route.tab === "saved" || route.tab === "review") query.tab = route.tab;
      workspace.innerHTML = pages.library(query);
      updateRegistry();
      break;
    case "import":
      importDraft ??= initialImport();
      workspace.innerHTML = pages.importer(importDraft, demoEnabled);
      break;
    case "analysis":
      workspace.innerHTML = jobStatus(study) ? pages.loading(study)
        : pages.analysis(study, groupOf(study), selectedIssues.get(study.id));
      break;
    case "review":
      workspace.innerHTML = pages.review(study, issue);
      break;
    case "quality":
      workspace.innerHTML = pages.quality(study);
      break;
    case "preview":
      workspace.innerHTML = pages.preview(study);
      break;
    case "saved":
      workspace.innerHTML = pages.saved(study, state.studies.filter(item => statusOf(item) === "review"));
      break;
    default:
      workspace.innerHTML = pages.notFound();
  }
  workspace.dataset.view = activeView;
  if (animate) {
    workspace.removeAttribute("data-enter");
    void workspace.offsetWidth;
    workspace.setAttribute("data-enter", "");
  } else {
    workspace.removeAttribute("data-enter");
  }
  mountViewer(workspace.querySelector("[data-viewer]"), lifecycle.signal);
  if (focus) {
    window.scrollTo(0, 0);
    setHeadingFocus();
  }
}

function showDialog(title, body) {
  dialog.innerHTML = `<div class="dialog-heading"><h2 id="dialog-title">${title}</h2>
    <button class="bare-button" type="button" data-action="close-dialog" aria-label="Закрыть">${icon("close")}</button></div>${body}`;
  dialog.setAttribute("aria-labelledby", "dialog-title");
  if (!dialog.open) dialog.showModal();
}

function showSettings() {
  showDialog("Настройки", `<p class="field-hint">Встроенные исследования демонстрационные. ${pages.importMode(demoEnabled)}</p>
    <label class="settings-row"><span>Уменьшить анимации</span><input type="checkbox" id="reduce-motion" ${state.reduceMotion ? "checked" : ""}></label>
    <div class="dialog-actions"><button type="button" class="pill pill-light" data-action="reset-demo">Сбросить демо-данные</button>
    <button type="button" class="pill pill-dark" data-action="close-dialog">Готово</button></div>`);
}

function confirmDialog(title, detail, label, action) {
  showDialog(title, `<p class="field-hint">${detail}</p><div class="dialog-actions">
    <button type="button" class="pill pill-light" data-action="close-dialog" autofocus>Отмена</button>
    <button type="button" class="pill pill-dark" data-action="${action}">${label}</button>
  </div>`);
}

function selectIssue(id) {
  const issue = current?.study.issues.find(item => item.id === id);
  if (!issue || activeView !== "analysis") return;
  selectedIssues.set(current.study.id, id);
  workspace.querySelectorAll('[data-action="select-issue"]').forEach(node => {
    const selected = node.dataset.issue === id;
    node.classList.toggle("is-selected", selected);
    node.setAttribute("aria-pressed", String(selected));
  });
  workspace.querySelector("#inspection-card").innerHTML = pages.issuePreview(issue);
  const primary = workspace.querySelector("[data-review-primary]");
  if (primary) primary.dataset.issue = id;
}

function renderFiles(message = "") {
  document.querySelector("#file-count").textContent = pages.countFiles(importDraft.files.length);
  document.querySelector("#file-list").innerHTML = pages.importFiles(importDraft.files);
  document.querySelector("#start-analysis").disabled = importDraft.files.length === 0;
  const note = document.querySelector("#file-message");
  note.textContent = message;
  note.hidden = !message;
}

function addFiles(fileList) {
  if (!importDraft || importDraft.submitting || !fileList.length) return;
  const accepted = Array.from(fileList).filter(file => /\.(tiff?|dcm|diconde|png|jpe?g)$/i.test(file.name));
  const known = new Set(importDraft.files.map(file => file.key));
  for (const file of accepted) {
    const key = [file.name, file.size, file.lastModified].join(":");
    if (known.has(key)) continue;
    importDraft.files.push({name: file.name, key, file});
    known.add(key);
  }
  renderFiles(accepted.length < fileList.length ? "Поддерживаются TIFF, DICOM, PNG и JPEG." : "");
}

function readImport(form) {
  const data = Object.fromEntries(new FormData(form));
  for (const key of ["object", "joint", "material"]) data[key] = data[key].trim();
  data.thickness = Number(data.thickness);
  data.qualityClass = Number(data.qualityClass);
  return data;
}

const actions = {
  settings: showSettings,
  "close-dialog": () => dialog.close(),
  "reset-demo": () => confirmDialog("Сбросить демо-данные?",
    "Список исследований, внесённые решения и заключения будут сброшены.",
    "Сбросить", "confirm-reset"),
  "confirm-reset": () => {
    state = initialState();
    selectedIssues.clear();
    query = initialQuery();
    importDraft = null;
    applyMotionSettings();
    saveState();
    dialog.close();
    replaceRoute(registry);
    notify("Демо-данные восстановлены");
  },
  "select-issue": button => selectIssue(button.dataset.issue),
  "review-issue": button => {
    if (current && button.dataset.issue) go(studyRoute(current.study, "review/" + button.dataset.issue));
  },
  "filter-tab": button => {
    query.tab = button.dataset.value;
    query.page = 1;
    if (window.location.hash.includes("?tab=")) history.replaceState(null, "", registry);
    updateRegistry();
  },
  paginate: button => {
    query.page = Number(button.dataset.value);
    updateRegistry();
  },
  "clear-filters": () => {
    query = initialQuery();
    replaceRoute(registry);
  },
  "choose-files": () => document.querySelector("#file-input").click(),
  "remove-file": button => {
    const index = Number(button.dataset.index);
    importDraft.files.splice(index, 1);
    renderFiles();
    const buttons = document.querySelectorAll("[data-action=remove-file]");
    (buttons[Math.min(index, buttons.length - 1)]
      ?? document.querySelector("[data-action=choose-files]")).focus({preventScroll: true});
  },
  "cancel-import": () => {
    importDraft = null;
    go(registry);
  },
  "request-retake": () => confirmDialog("Запросить повторный снимок?",
    "Исследование получит статус «Повторный снимок». Заключение будет недоступно до подтверждения качества.",
    "Запросить", "confirm-retake"),
  "confirm-retake": () => {
    if (!current || current.study.report) return;
    current.study.quality = "retake";
    saveState();
    dialog.close();
    render({focus: true});
    notify("Повторный снимок запрошен");
  },
  "confirm-quality": () => {
    if (!current || current.study.report || current.study.demoFixture === false && current.study.qa.status === "FAIL") return;
    current.study.quality = "passed";
    saveState();
    go(studyRoute(current.study), "Качество снимка подтверждено");
  },
  "export-report": async button => {
    if (!current?.study.report) return;
    const exporting = current.study;
    button.disabled = true;
    try {
      const result = await exportReport(exporting);
      if (result === "saved") notify("Заключение экспортировано");
    } catch {
      notify("Не удалось экспортировать заключение. Повторите попытку.");
    } finally {
      button.disabled = false;
    }
  },
};

document.addEventListener("click", event => {
  const button = event.target.closest("[data-action]");
  if (button) actions[button.dataset.action]?.(button);
  const link = event.target.closest('a[href="#/studies"]');
  if (link && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
    query = initialQuery();
    if (window.location.hash === registry) {
      event.preventDefault();
      render();
    }
  }
});

document.addEventListener("input", event => {
  if (event.target.id === "search") {
    query.text = event.target.value;
    query.page = 1;
    updateRegistry();
  }
  const form = event.target.form;
  if (form?.id === "import-form" && event.target.name) {
    event.target.setCustomValidity("");
    importDraft.fields[event.target.name] = event.target.value;
  }
  if (form?.id === "review-form") {
    document.querySelector("#review-error").hidden = true;
  }
  if (form?.id === "report-form") event.target.setCustomValidity("");
});

document.addEventListener("change", event => {
  switch (event.target.id) {
    case "status-filter":
      query.status = event.target.value;
      query.page = 1;
      updateRegistry();
      break;
    case "file-input":
      addFiles(event.target.files);
      event.target.value = "";
      break;
    case "reduce-motion":
      state.reduceMotion = event.target.checked;
      applyMotionSettings();
      saveState();
      break;
  }
  if (event.target.name === "decision" && event.target.form?.id === "review-form") {
    const form = event.target.form;
    for (const key of ["length", "width"]) {
      form.elements.namedItem(key).required = event.target.value === "confirmed";
    }
    form.querySelector('button[type="submit"]').disabled = false;
  }
});

let dragDepth = 0;
workspace.addEventListener("dragover", event => {
  if (activeView === "import" && Array.from(event.dataTransfer.types).includes("Files")) {
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  }
});
workspace.addEventListener("dragenter", event => {
  if (activeView !== "import" || !Array.from(event.dataTransfer.types).includes("Files")) return;
  event.preventDefault();
  dragDepth += 1;
  workspace.querySelector("#dropzone").classList.add("drag-over");
});
workspace.addEventListener("dragleave", () => {
  if (activeView !== "import") return;
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) workspace.querySelector("#dropzone").classList.remove("drag-over");
});
workspace.addEventListener("drop", event => {
  if (activeView !== "import") return;
  event.preventDefault();
  dragDepth = 0;
  workspace.querySelector("#dropzone").classList.remove("drag-over");
  addFiles(event.dataTransfer.files);
});

async function submitImport(form) {
  if (importDraft.submitting || !importDraft.files.length) return;
  const fields = readImport(form);
  for (const key of ["object", "joint", "material"]) {
    if (fields[key]) continue;
    form.elements[key].setCustomValidity("Заполните поле.");
    form.reportValidity();
    return;
  }
  const draft = importDraft;
  draft.submitting = true;
  const group = crypto.randomUUID();
  const batch = [];
  const failures = [];
  const pending = draft.files.slice();
  render();
  for (const [index, item] of pending.entries()) {
    draft.message = `Обработка снимка ${index + 1} из ${pending.length} · ${item.name}`;
    if (activeView === "import" && importDraft === draft) {
      const note = document.querySelector("#file-message");
      note.textContent = draft.message;
      note.hidden = false;
    }
    try {
      const params = new URLSearchParams({...fields, name: item.name});
      const response = await fetch("/api/analyze?" + params, {
        method: "POST",
        headers: {"Content-Type": "application/octet-stream"},
        body: item.file,
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      batch.push(importedStudy(item.name, fields, group, result));
      draft.files = draft.files.filter(file => file !== item);
    } catch (error) {
      failures.push(item.name + " · " + (error instanceof SyntaxError || error instanceof TypeError
        ? "Не удалось связаться с локальным обработчиком." : error.message));
    }
  }
  draft.message = failures.join(" — ");
  draft.submitting = false;
  if (batch.length) {
    state.studies.unshift(...batch);
    saveState();
  }
  if (importDraft !== draft) return;
  if (!draft.files.length) importDraft = null;
  if (activeView === "import") {
    if (batch.length) go(studyRoute(batch[0]), draft.message);
    else render();
  } else if (activeView === "library" && batch.length) {
    updateRegistry();
  }
}

function readMeasurement(value) {
  const normalized = value.trim().replace(",", ".");
  return /^\d+(?:\.\d+)?$/.test(normalized) ? Number(normalized) : NaN;
}

function submitReview(form) {
  const {study, issue} = current;
  if (!issue || study.report) return;
  const data = new FormData(form);
  const decision = data.get("decision");
  if (decision !== "confirmed" && decision !== "rejected") return;
  const length = readMeasurement(data.get("length"));
  const width = readMeasurement(data.get("width"));
  const isMeasurement = number => Number.isFinite(number) && number > 0;
  if (decision === "confirmed" && !(isMeasurement(length) && isMeasurement(width))) {
    const message = document.querySelector("#review-error");
    message.textContent = "Введите длину и ширину больше нуля. Например, 8,2.";
    message.hidden = false;
    form.elements.namedItem(isMeasurement(length) ? "width" : "length").focus();
    return;
  }
  Object.assign(issue, {
    kind: data.get("kind"),
    decision,
    length: isMeasurement(length) ? length : issue.length,
    width: isMeasurement(width) ? width : issue.width,
    comment: data.get("comment").trim(),
  });
  selectedIssues.set(study.id, study.issues.find(item => item.decision === "pending")?.id ?? issue.id);
  saveState();
  go(studyRoute(study), "Решение сохранено");
}

function submitReport(form) {
  const study = current?.study;
  if (!study || study.report || !reportReady(study)) return;
  const input = form.elements.executor;
  const executor = input.value.trim();
  if (!executor) {
    input.setCustomValidity("Укажите исполнителя.");
    form.reportValidity();
    return;
  }
  study.report = makeReport(study, executor);
  saveState();
  go(studyRoute(study, "report"));
}

document.addEventListener("submit", event => {
  const handler = {"import-form": submitImport, "review-form": submitReview, "report-form": submitReport}[event.target.id];
  if (!handler) return;
  event.preventDefault();
  handler(event.target);
});

let registryJobSignature = "";
function refreshInProgress() {
  if (activeView === "library") {
    const signature = state.studies.filter(study => study.job).map(study =>
      study.id + ":" + (jobStatus(study) ? progress(study) : "done"),
    ).join("|");
    if (signature !== registryJobSignature) {
      registryJobSignature = signature;
      updateRegistry();
    }
  }
  const progressBar = workspace.querySelector("#job-progress");
  if (!progressBar || !current) return;
  const study = current.study;
  const status = jobStatus(study);
  if (!status) {
    render({animate: true, focus: true});
    return;
  }
  const value = progress(study);
  progressBar.value = value;
  workspace.querySelector("#job-value").textContent = value + "%";
  workspace.querySelector("#job-status").textContent = status === "queued" ? "Снимок в очереди" : "Анализ снимка";
}

window.addEventListener("hashchange", () => {
  if (dialog.open) dialog.close();
  dragDepth = 0;
  toast.hidden = true;
  render({animate: true, focus: true});
  if (navigationNotice) {
    notify(navigationNotice);
    navigationNotice = "";
  }
});
applyMotionSettings();
render();
setInterval(refreshInProgress, 250);
