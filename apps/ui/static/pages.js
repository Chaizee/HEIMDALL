import {escapeHtml as esc, icon, marker, roundIcon, studyRoute} from "./elements.js";
import {
  amountLabel, decisionLabel, defaultExecutor, demoNotice, formatMM, issueAssessment, issueName,
  kinds, pendingCount, profileName, progress, radiographUrl, reportReady, statusOf, statuses, verdict,
} from "./model.js";
import {viewer} from "./viewer.js";

const registry = "#/studies";
const qualityStatus = {
  passed: "Качество подтверждено",
  pending: "Качество требует проверки",
  retake: "Запрошен повторный снимок",
};
const filters = {all: "Все исследования", review: "Нужна проверка", saved: "Подтверждённые"};
const pageSize = 6;

function heading({title, subtitle, ip, back, backLabel, success = false, action = ""}) {
  return `<header class="page-header ${ip || ""}">
    ${back ? `<a class="pill pill-light back-link" href="${back}">${icon("back")}${backLabel}</a><span class="heading-divider" aria-hidden="true"></span>` : ""}
    <div class="heading-copy">
      <h1 tabindex="-1">${success ? marker("check") : ""}${esc(title)}</h1>
      ${subtitle ? `<p>${esc(subtitle)}</p>` : ""}
    </div>
    ${action}
  </header>`;
}

function shotContext(study) {
  return "Снимок " + study.number + " · Стык " + study.joint;
}

function profileDescription(study) {
  return "ГОСТ 23055-78 · Класс " + study.qualityClass;
}

function analysisNotice(study) {
  return study.demoFixture === false ? "Модель РК не подключена" : demoNotice;
}

function link(label, url, type = "dark", glyph = "arrow", extra = "") {
  return `<a class="pill pill-${type} ${extra}" href="${url}"><span>${esc(label)}</span>${glyph ? roundIcon(glyph) : ""}</a>`;
}

function action(label, key, options = {}) {
  const {type = "dark", disabled = false, glyph = "arrow", extra = "", attrs = ""} = options;
  return `<button type="button" class="pill pill-${type} ${extra}" data-action="${key}" ${disabled ? "disabled" : ""} ${attrs}><span>${esc(label)}</span>${glyph ? roundIcon(glyph) : ""}</button>`;
}

function submit(label, disabled = false, attrs = "") {
  return `<button type="submit" class="pill pill-dark" ${disabled ? "disabled" : ""} ${attrs}><span>${esc(label)}</span>${roundIcon()}</button>`;
}

export function navigation(page, current, preferred) {
  const active = page === "import" || page === "quality" ? "image"
    : page === "review" ? "inspect"
      : ["preview", "saved"].includes(page) ? "history" : "layers";
  const contextual = current?.study ?? preferred;
  const issue = contextual?.issues.find(item => item.decision === "pending") ?? contextual?.issues[0];
  const nav = [
    ["layers", "Исследования", registry],
    ["image", current ? "Качество снимка" : "Добавить снимки", current ? studyRoute(contextual, "quality") : "#/import"],
    ["inspect", "Проверка участка", issue ? studyRoute(contextual, "review/" + issue.id) : registry + "?tab=review"],
    ["history", "Сохранённые заключения", registry + "?tab=saved"],
  ];
  return `<a class="brand" href="${registry}" aria-label="HEIMDALL — исследования">
      <img src="./assets/heimdall-eye.png" alt="" width="320" height="146" draggable="false">
    </a>
    <div class="rail-items">${nav.map(([glyph, label, route]) =>
      `<a class="rail-item ${active === glyph ? "is-active" : ""}" href="${route}" title="${label}" aria-label="${label}" ${active === glyph ? 'aria-current="page"' : ""}>${icon(glyph)}</a>`,
    ).join("")}</div>
    <button class="rail-item rail-settings" type="button" data-action="settings" title="Настройки" aria-label="Настройки">${icon("settings")}</button>`;
}

export function library(query) {
  return `${heading({title: "Исследования", ip: "library-header", action: link("Добавить снимки", "#/import", "dark", "plus")})}
    <div class="filters">
      <label class="search-field">
        ${icon("search")}<input id="search" type="search" value="${esc(query.text)}" placeholder="Поиск по объекту, стыку или номеру снимка" aria-label="Поиск по объекту, стыку или номеру снимка">
      </label>
      <label class="select-field filter-select">
        <span class="sr-only">Фильтр по статусу</span>
        <select id="status-filter">
          <option value="all">Все статусы</option>
          ${Object.entries(statuses).map(([key, label]) => `<option value="${key}" ${query.status === key ? "selected" : ""}>${label}</option>`).join("")}
        </select>${icon("down")}
      </label>
    </div>
    <section class="glass registry" aria-label="Список исследований">
      <div class="filter-tabs" role="group" aria-label="Группа исследований">
        ${Object.entries(filters).map(([key, label]) => `<button class="tab" type="button" data-action="filter-tab" data-value="${key}" aria-pressed="${query.tab === key}">${label}</button>`).join("")}
      </div>
      <div id="registry-results"></div>
    </section>`;
}

function registryRow(study) {
  const status = statusOf(study);
  const url = studyRoute(study, status === "saved" ? "report" : "");
  const busy = ["running", "queued"].includes(status);
  const rowAction = status === "running"
    ? `<a class="progress-link" href="${url}" aria-label="Открыть анализ снимка ${esc(study.number)}">
        <progress value="${progress(study)}" max="100" aria-label="Ход анализа"></progress><span>${progress(study)}%</span>
      </a>`
    : status === "queued"
      ? `<a class="queue-link" href="${url}" title="Открыть снимок в очереди">—<span class="sr-only">Открыть снимок в очереди</span></a>`
      : link(status === "saved" ? "Заключение" : "Открыть", url, "dark", "arrow", "row-action");
  return `<tr class="${study.id === "0427" ? "is-featured" : ""}">
    <td><a class="study-shot" href="${url}" title="${esc(study.fileName)}">
      <img class="thumbnail ${study.imageUrl ? "" : "variant-" + (study.number.charCodeAt(study.number.length - 1) % 3 || 0)}" src="${esc(radiographUrl(study))}" alt="">
      <strong>${esc(study.number)}</strong>
    </a></td>
    <td class="study-object">${esc(study.object)} · Стык ${esc(study.joint)}</td>
    <td>${study.date}</td>
    <td><span class="status-pill ${busy ? "status-muted" : ""}">${statuses[status]}</span></td>
    <td>${rowAction}</td>
  </tr>`;
}

export function registryResults(studies, query) {
  const search = query.text.trim().toLocaleLowerCase("ru").replace(/[-‑–—]/g, "-");
  const filtered = studies.filter(study => {
    const status = statusOf(study);
    if (query.tab !== "all" && status !== query.tab) return false;
    if (query.status !== "all" && status !== query.status) return false;
    const text = [study.number, study.fileName, study.object, study.joint].join(" ")
      .toLocaleLowerCase("ru").replace(/[-‑–—]/g, "-");
    return search.split(/\s+/).every(word => text.includes(word));
  });
  const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const page = Math.min(pages, query.page);
  const slice = filtered.slice((page - 1) * pageSize, page * pageSize);
  return {
    page,
    html: filtered.length ? `<div class="table-scroll">
      <table class="study-table">
        <colgroup><col style="width:19.55%"><col style="width:27.25%"><col style="width:13.3%"><col style="width:18.35%"><col style="width:21.55%"></colgroup>
        <thead><tr><th scope="col">Снимок</th><th scope="col">Объект и стык</th><th scope="col">Дата</th><th scope="col">Статус</th><th scope="col">Действие</th></tr></thead>
        <tbody>${slice.map(registryRow).join("")}</tbody>
      </table>
    </div>
    ${pages > 1 ? `<nav class="pagination" aria-label="Страницы исследований">
      ${Array.from({length: pages}, (_, index) => index + 1).map(number =>
        `<button type="button" data-action="paginate" data-value="${number}" aria-label="Страница ${number}" ${number === page ? 'aria-current="page"' : ""}>${number}</button>`,
      ).join("")}
    </nav>` : ""}` : `<div class="empty-state"><h2>Исследования не найдены</h2><p>Измените запрос или сбросьте фильтры.</p>${action("Сбросить фильтры", "clear-filters", {type: "light", glyph: ""})}</div>`,
  };
}

export function importFiles(items) {
  return items.map((item, index) => `<li class="file-row">
    ${icon("file")}<span title="${esc(item.name)}">${esc(item.name)}</span>
    <button class="bare-button" type="button" data-action="remove-file" data-index="${index}" aria-label="Убрать ${esc(item.name)}" title="Убрать файл">${icon("close")}</button>
  </li>`).join("");
}

export function countFiles(total) {
  return total ? amountLabel(total, "снимок", "снимка", "снимков") : "Добавьте снимки";
}

function importField(label, key, value, type = "text", attrs = "") {
  return `<label class="import-field"><span>${label}</span>
    <input name="${key}" type="${type}" value="${esc(value)}" ${attrs}>
  </label>`;
}

export function importMode(demoEnabled) {
  return demoEnabled
    ? "Деморежим. Разметка доступна для подготовленного снимка. Не для производственного контроля."
    : "Модель РК не подключена. Доступны загрузка и проверка качества снимка.";
}

export function importer({files: items, fields, submitting, message}, demoEnabled) {
  return `${heading({title: "Добавить снимки", back: registry, backLabel: "Исследования"})}
    <form id="import-form">
      <div class="import-grid">
        <section class="glass import-files" aria-label="Файлы исследования">
          <h2 id="file-count">${countFiles(items.length)}</h2>
          <div class="dropzone" id="dropzone" ${submitting ? "inert" : ""}>
            ${icon("upload")}
            <p>Перетащите снимки сюда</p>
            ${action("Выбрать файлы", "choose-files", {type: "light", glyph: ""})}
            <input id="file-input" type="file" hidden multiple accept=".tif,.tiff,.dcm,.diconde,.png,.jpg,.jpeg">
          </div>
          <ul class="file-list" id="file-list" ${submitting ? "inert" : ""}>${importFiles(items)}</ul>
          <p class="form-message" id="file-message" role="status" ${message ? "" : "hidden"}>${esc(message)}</p>
          <p class="field-hint" id="import-mode">${importMode(demoEnabled)}</p>
        </section>
        <section class="glass import-fields" aria-label="Параметры контроля" ${submitting ? "inert" : ""}>
          ${importField("Объект", "object", fields.object, "text", 'required maxlength="80"')}
          ${importField("Номер стыка", "joint", fields.joint, "text", 'required maxlength="30"')}
          ${importField("Материал", "material", fields.material, "text", 'required maxlength="40"')}
          ${importField("Толщина, мм", "thickness", fields.thickness, "number", 'required min="0.01" step="0.01"')}
          <label class="import-field"><span>Критерии оценки</span>
            <span class="select-field"><select name="profile"><option>${profileName}</option></select>${icon("down")}</span>
          </label>
          <label class="import-field"><span>Класс качества</span>
            <span class="select-field"><select name="qualityClass">${[1, 2, 3, 4, 5, 6, 7].map(number => `<option ${number === Number(fields.qualityClass) ? "selected" : ""}>${number}</option>`).join("")}</select>${icon("down")}</span>
          </label>
        </section>
      </div>
      <div class="import-actions">
        ${action("Отмена", "cancel-import", {type: "light", glyph: "", disabled: submitting})}${submit(submitting ? "Обработка…" : "Начать анализ", submitting || !items.length, 'id="start-analysis"')}
      </div>
    </form>`;
}

function filmstrip(group, study) {
  return `<div class="glass filmstrip">
    <span class="strip-title">${amountLabel(group.length, "снимок", "снимка", "снимков")}</span>
    <div class="strip-shots">
      ${group.map((shot, index) => `<a class="strip-shot ${shot.id === study.id ? "is-current" : ""}" href="${studyRoute(shot)}" ${shot.id === study.id ? 'aria-current="page"' : ""} title="Снимок ${esc(shot.number)}">
        <img class="${shot.imageUrl ? "" : "variant-" + index % 3}" src="${esc(radiographUrl(shot))}" alt=""><span>${esc(shot.number)}</span>
      </a>`).join("")}
    </div>
  </div>`;
}

export function issuePreview(issue) {
  if (!issue) return '<p class="field-hint">На снимке нет показаний.</p>';
  let note = "Тип: " + kinds[issue.kind];
  if (issue.decision === "pending") note = "Уточните тип показания";
  else if (issue.decision === "rejected") note = "Инженер отклонил показание";
  else if (issue.comment) note = issue.comment;
  return `<div class="inspection-metric"><span>Длина</span><strong>${formatMM(issue.length)}</strong></div>
    <div class="inspection-detail"><span>${esc(note)}</span>
      <button type="button" class="bare-button" data-action="review-issue" data-issue="${esc(issue.id)}" aria-label="Открыть проверку участка" title="Открыть проверку участка">${icon("edit")}</button>
    </div>`;
}

function issueRows(study, issue) {
  return study.issues.map(item => `<button type="button" class="issue-row" data-action="select-issue"
    data-issue="${esc(item.id)}" aria-pressed="${item.id === issue?.id}">
    <span class="issue-symbol symbol-${esc(item.kind)}" aria-hidden="true"></span>
    <span class="issue-name">${esc(issueName(item))}</span>
    <span class="issue-status">${esc(item.decision === "confirmed" && issueAssessment(item) === "Допустима" ? "Допустима" : decisionLabel(item))}</span>
  </button>`).join("");
}

export function analysis(study, group, selected) {
  const issue = study.issues.find(item => item.id === selected)
    ?? study.issues.find(item => item.decision === "pending") ?? study.issues[0];
  const grade = verdict(study);
  const pending = pendingCount(study);
  const ready = reportReady(study);
  const qaFailed = study.demoFixture === false && study.qa?.status === "FAIL";
  const checkAction = study.quality === "passed"
    ? action(study.report ? "Открыть участок" : "Проверить участок", "review-issue", {
      disabled: !issue, attrs: `data-review-primary data-issue="${esc(issue?.id)}"`,
    }) : link("Проверить качество", studyRoute(study, "quality"));
  let waitReason = "";
  if (study.demoFixture === false) waitReason = "Для заключения нужны результаты модели.";
  else if (study.quality === "retake") waitReason = "Запрошен повторный снимок";
  else if (study.quality !== "passed") waitReason = "Сначала подтвердите качество снимка";
  else if (pending) waitReason = "Осталось проверить " + amountLabel(pending, "участок", "участка", "участков");
  return `${heading({title: "Стык " + study.joint, subtitle: "Снимок " + study.number + " · РК", back: registry, backLabel: "Исследования"})}
    <div class="detail-grid analysis-grid">
      <div class="analysis-media">
        ${viewer(study, {mode: "analysis", selected: issue?.id})}
        ${filmstrip(group, study)}
      </div>
      <section class="glass analysis-panel" aria-label="Оценка снимка">
        <div class="verdict-block">
          <p>${study.report ? "Итоговая оценка" : "Предварительная оценка"}</p>
          <h2 class="grade ${grade === "Не годен" ? "grade-fail" : ""}">${grade}</h2>
          <p title="${esc(study.profile)}">${profileDescription(study)}</p>
          <p class="field-hint">${analysisNotice(study)}</p>
        </div>
        <div class="issue-header"><h3>Показания</h3><span>${study.issues.length}</span></div>
        <div class="issue-list" aria-label="Показания на снимке">${issueRows(study, issue)}</div>
        <div class="inspection-card" id="inspection-card">${study.demoFixture === false ? "Автоматическая детекция не выполнялась." : issuePreview(issue)}</div>
        <div class="quality-summary">
          ${marker(study.quality === "passed" ? "check" : study.quality === "retake" || qaFailed ? "reject" : "neutral")}
          <div><strong>${qaFailed && study.quality !== "retake" ? "Снимок не прошёл входной аудит" : qualityStatus[study.quality]}</strong><a href="${studyRoute(study, "quality")}">Подробнее</a></div>
        </div>
        <div class="panel-actions">
          ${checkAction}
          ${ready ? link("К заключению", studyRoute(study, study.report ? "report" : "preview"), "light", "")
            : action("К заключению", "report-preview", {type: "light", disabled: true, glyph: "", attrs: 'aria-describedby="report-blocker"'})}
          ${waitReason ? `<p class="action-hint" id="report-blocker">${waitReason}</p>` : ""}
        </div>
      </section>
    </div>`;
}

export function loading(study) {
  const job = statusOf(study);
  return `${heading({title: "Стык " + study.joint, subtitle: "Снимок " + study.number + " · РК", back: registry, backLabel: "Исследования"})}
    <div class="glass job-panel">
      <img src="${esc(radiographUrl(study))}" alt="">
      <div>
        <h2 id="job-status">${job === "queued" ? "Снимок в очереди" : "Анализ снимка"}</h2>
        <p>${esc(study.fileName)}</p>
        <progress id="job-progress" value="${progress(study)}" max="100" aria-label="Ход демонстрационного анализа"></progress>
        <span id="job-value">${progress(study)}%</span>
        <a class="text-link" href="${registry}">К исследованиям</a>
      </div>
    </div>`;
}

export function quality(study) {
  const passed = study.quality === "passed";
  const retake = study.quality === "retake";
  const blocked = study.demoFixture === false && study.qa?.status === "FAIL";
  const labels = {BIT_DEPTH: "Разрядность", SNR_NORMALIZED: "Отношение сигнал/шум", IQI_SENSITIVITY: "Чувствительность по эталону"};
  const rows = study.qa ? study.qa.checks.map(check => [
    labels[check.code] ?? check.code,
    [check.value, check.detail].filter(value => value != null && value !== "").join(" · "),
    check.status === "PASS",
  ]) : [
    ["Чувствительность по эталону", passed ? "Подтверждена инженером" : "Требует подтверждения", passed],
    ["Маркировка снимка", study.joint, true],
    ["Область контроля", "Доступна полностью", true],
    ["Профиль качества", "Проверен", true],
  ];
  return `${heading({title: "Качество снимка", subtitle: shotContext(study), back: studyRoute(study), backLabel: "К анализу"})}
    <div class="detail-grid quality-grid">
      ${viewer(study, {mode: "quality"})}
      <section class="glass quality-panel">
        <div class="quality-verdict">${marker(passed ? "check" : retake ? "reject" : "neutral", "marker-large")}
          <h2>${retake ? "Запрошен повторный снимок" : blocked ? "Снимок не прошёл входной аудит" : passed ? "Снимок пригоден для оценки" : "Проверьте качество снимка"}</h2>
        </div>
        <p class="field-hint">${study.demoFixture === true ? "В деморежиме подтверждение качества имитируется. Ниже фактические показатели входного аудита." : analysisNotice(study)}</p>
        <dl class="quality-checks">${rows.map(([label, value, valid]) => `<div><dt>${label}</dt><dd>${esc(value)}</dd>${marker(valid ? "check" : "neutral")}</div>`).join("")}</dl>
        <div class="panel-actions">
          ${!study.report && !retake ? action("Запросить повторный снимок", "request-retake", {type: "light", glyph: ""}) : ""}
          ${passed || study.report || blocked ? link("Готово", studyRoute(study)) : action("Подтвердить качество", "confirm-quality")}
        </div>
      </section>
    </div>`;
}

export function review(study, issue) {
  const readonly = Boolean(study.report);
  const decision = issue.decision;
  return `${heading({title: "Проверка участка", subtitle: shotContext(study), back: studyRoute(study), backLabel: "К анализу"})}
    <div class="detail-grid review-grid">
      ${viewer(study, {mode: "review", issue})}
      <form id="review-form" class="glass review-panel">
        <div class="review-heading">
          <h2>${esc(issue.decision === "pending" && issue.kind === "fusion" ? "Возможный непровар" : kinds[issue.kind])}</h2>
          <p>${readonly ? "Заключение сохранено" : issue.decision === "pending" ? "Нужно решение инженера" : decisionLabel(issue)}</p>
          <p class="field-hint">${demoNotice}</p>
        </div>
        <fieldset class="review-fields" ${readonly ? "disabled" : ""}>
          <label class="field-label"><span>Тип показания</span>
            <span class="select-field"><select name="kind">${Object.entries(kinds).map(([kind, name]) => `<option value="${kind}" ${issue.kind === kind ? "selected" : ""}>${name}</option>`).join("")}</select>${icon("down")}</span>
          </label>
          <div class="measurements">
            ${[["Длина", "length"], ["Ширина", "width"]].map(([label, key]) =>
              `<label class="measurement"><span>${label}</span><span><input name="${key}" inputmode="decimal" maxlength="9" ${decision === "confirmed" ? "required" : ""} value="${esc(formatMM(issue[key]).slice(0, -3))}"> мм</span></label>`,
            ).join("")}
          </div>
          <fieldset class="review-decisions">
            <legend>Решение</legend>
            ${[["confirmed", "Дефект подтверждён", "check"], ["rejected", "Это не дефект", "reject"]].map(([value, label, mark]) =>
              `<label class="decision"><input type="radio" name="decision" value="${value}" required ${value === decision ? "checked" : ""}>${marker(mark)}<span>${label}</span></label>`,
            ).join("")}
          </fieldset>
          <label class="field-label comment-field"><span>Комментарий</span>
            <textarea name="comment" rows="2" maxlength="400" placeholder="Участок проверен вручную">${esc(issue.comment)}</textarea>
          </label>
        </fieldset>
        <p class="form-message" id="review-error" role="alert" hidden></p>
        <div class="panel-actions">
          ${readonly ? link("К анализу", studyRoute(study)) : submit("Сохранить решение", decision === "pending")}
        </div>
      </form>
    </div>`;
}

function reportTable(issues) {
  return `<table class="report-table">
    <thead><tr><th scope="col">Показание</th><th scope="col">Решение</th><th scope="col">Оценка</th></tr></thead>
    <tbody>${issues.map(issue => `<tr><td>${esc(issueName(issue))}</td><td>${decisionLabel(issue)}</td><td>${issueAssessment(issue)}</td></tr>`).join("")}</tbody>
  </table>`;
}

export function preview(study) {
  const report = study.report;
  const shown = report ? {...study, issues: report.issues} : study;
  const grade = verdict(study);
  return `${heading({title: report ? "Заключение" : "Предпросмотр заключения", subtitle: shotContext(study), back: studyRoute(study), backLabel: "К анализу"})}
    <div class="detail-grid preview-grid">
      <section class="glass report-document">
        <div class="document-title"><h2>Заключение № ${esc(study.number)}</h2>
          <span class="status-pill">${report ? "Версия " + report.version : "Черновик"}</span>
        </div>
        <div class="document-meta">
          <span>${esc(study.object)}</span><span>Стык ${esc(study.joint)}</span><span>${study.date}</span>
        </div>
        <p class="field-hint">${demoNotice}</p>
        ${viewer(shown, {mode: "report"})}
        <div class="report-table-wrap">${reportTable(shown.issues)}</div>
      </section>
      <form id="report-form" class="glass preview-panel">
        <div class="verdict-block"><p>Итоговая оценка</p><h2 class="grade ${grade === "Не годен" ? "grade-fail" : ""}">${grade}</h2><p>${profileDescription(study)}</p></div>
        <div class="report-checks">
          ${["Качество снимка подтверждено", "Спорные участки проверены", "Данные исследования заполнены"].map(label => `<div>${marker("check")}<span>${label}</span></div>`).join("")}
        </div>
        <label class="executor"><span>Исполнитель</span><input name="executor" value="${esc(report?.executor ?? defaultExecutor)}" required maxlength="80" ${report ? "readonly" : ""}></label>
        <div class="panel-actions">
          ${report ? link("К сохранённому", studyRoute(study, "report")) : submit("Подтвердить и сохранить")}
        </div>
      </form>
    </div>`;
}

export function saved(study, queue) {
  const report = study.report;
  const fields = [
    ["Статус", "Подтверждено инженером"],
    ["Версия", report.version],
    ["Сохранено", report.savedAt],
    ["Электронная подпись", "Не подписано"],
  ];
  return `${heading({title: "Заключение сохранено", subtitle: shotContext(study), back: registry, backLabel: "Исследования", success: true})}
    <div class="detail-grid saved-grid">
      <section class="glass saved-summary">
        ${viewer({...study, issues: report.issues}, {mode: "report"})}
        <div class="verdict-block"><p>Итоговая оценка</p>
          <h2 class="grade ${report.verdict === "Не годен" ? "grade-fail" : ""}">${report.verdict}</h2>
          <p>${esc(study.object)} · Стык ${esc(study.joint)}</p>
          <p class="field-hint">${demoNotice}</p>
        </div>
      </section>
      <section class="glass saved-panel">
        <dl class="saved-fields">
          ${fields.map(([label, value]) => `<div><dt>${label}</dt><dd>${esc(value)}</dd></div>`).join("")}
        </dl>
        <div class="saved-actions">
          ${link("Открыть заключение", studyRoute(study, "preview"), "light", "")}
          ${action("Экспорт PDF", "export-report", {type: "light", glyph: ""})}
        </div>
        <div class="panel-actions">
          ${queue.length ? link("Следующий снимок", studyRoute(queue[0])) : link("К исследованиям", registry)}
          ${queue.length ? `<p class="action-hint">В очереди на проверку: ${amountLabel(queue.length, "снимок", "снимка", "снимков")}</p>` : ""}
        </div>
      </section>
    </div>`;
}

export function notFound() {
  return `${heading({title: "Исследование не найдено", back: registry, backLabel: "Исследования"})}
    <div class="glass empty-state"><p>Выберите снимок в списке исследований.</p>${link("К исследованиям", registry)}</div>`;
}
