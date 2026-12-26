import {escapeHtml as esc, icon} from "./elements.js";
import {radiographUrl, issueName} from "./model.js";

const zoomStops = [0.5, 0.75, 1, 1.25, 1.5, 2, 2.5, 3, 4];
const zoomStopsDescending = [...zoomStops].reverse();
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

function annotation(issue, selected, mode) {
  const [x, y, width, height] = issue.box;
  const isSelected = issue.id === selected;
  const classes = [
    "annotation", "annotation-" + issue.id, "is-" + issue.decision,
    isSelected ? "is-selected" : "",
  ].join(" ");
  const tag = mode === "analysis" ? "button" : "span";
  const action = mode === "analysis"
    ? `type="button" data-action="select-issue" data-issue="${esc(issue.id)}" aria-label="${esc(issueName(issue))}" aria-pressed="${isSelected}"`
    : 'aria-hidden="true"';
  return `<${tag} ${action} class="${classes}" style="left:${x * 100}%;top:${y * 100}%;width:${width * 100}%;height:${height * 100}%">
    <span class="annotation-label">${esc(issueName(issue))}</span>
    <i></i><i></i><i></i><i></i>
  </${tag}>`;
}

function sensitivityMarker() {
  return `<div class="iqi" aria-hidden="true">
    <div class="iqi-wires">${[1, .9, .78, .62, .48, .34, .23].map(
      opacity => `<i style="opacity:${opacity}"></i>`,
    ).join("")}</div>
    <span>10 FE EN</span>
  </div>`;
}

function tool(key, label, graphic, classes = "") {
  return `<button type="button" class="film-tool ${classes}" data-film-tool="${key}" title="${label}" aria-label="${label}">${graphic}</button>`;
}

export function viewer(study, {mode, issue = null, selected = null}) {
  const interactive = mode !== "report";
  const annotations = mode === "quality" ? [] : issue ? [issue] : study.issues.filter(
    indication => mode === "analysis" || indication.decision !== "rejected",
  );
  const showIqI = !study.imageUrl && mode !== "review";
  const focus = issue ? issue.box : null;
  const [width, height] = study.imageSize ?? [];
  const imageShape = width && height ? `style="--image-ratio: ${width / height}"` : "";
  const nativeScale = study.imageUrl ? "Масштаб превью 1:1" : "Исходный масштаб 1:1";
  return `<div class="viewer viewer-${mode}" data-viewer ${interactive ? 'data-interactive="true"' : ""}
      ${focus ? `data-focus-x="${focus[0] + focus[2] / 2}" data-focus-y="${focus[1] + focus[3] / 2}"` : ""}>
    <div class="film-region" ${interactive ? 'tabindex="0" role="region" aria-label="Просмотр радиограммы"' : ""}>
      <div class="film-world ${imageShape ? "film-world-imported" : ""}" ${imageShape}>
        <img class="film-image" src="${esc(radiographUrl(study))}" alt="${study.imageUrl ? "Загруженная радиограмма" : "Демонстрационная радиограмма сварного шва"}" draggable="false">
        <div class="film-overlays">
          ${showIqI ? sensitivityMarker() : ""}
          ${annotations.map(item => annotation(item, selected ?? issue?.id, mode)).join("")}
        </div>
      </div>
    </div>
    ${interactive ? `<div class="film-toolbar" role="group" aria-label="Управление снимком">
      ${tool("out", "Уменьшить", icon("minus"))}
      <button type="button" class="zoom-value" data-film-tool="reset" title="По размеру окна" aria-label="Масштаб по размеру окна">${mode === "review" ? "200%" : "100%"}</button>
      ${tool("in", "Увеличить", icon("plus"))}
      <span class="toolbar-divider" aria-hidden="true"></span>
      ${tool("native", nativeScale, mode === "analysis" ? icon("fit") : "1:1")}
      ${mode !== "review" ? `<details class="film-light">
        <summary class="film-tool tool-plain" title="Яркость и контраст" aria-label="Яркость и контраст">${icon("sun")}</summary>
        <div class="film-popover glass">
          <label>Яркость <input type="range" min="60" max="160" value="100" data-film-adjust="brightness"></label>
          <label>Контраст <input type="range" min="60" max="160" value="100" data-film-adjust="contrast"></label>
          <button type="button" class="text-button" data-film-tool="reset-light">Сбросить</button>
        </div>
      </details>
      <span class="toolbar-divider" aria-hidden="true"></span>
      <button type="button" class="film-tool" data-film-tool="overlays" title="Показать или скрыть разметку" aria-label="Разметка" aria-pressed="true">${icon("inspect")}</button>` : ""}
    </div>` : ""}
  </div>`;
}

export function mountViewer(root, signal) {
  if (!root?.dataset.interactive) return;
  const region = root.querySelector(".film-region");
  const world = root.querySelector(".film-world");
  const image = root.querySelector(".film-image");
  const zoomLabel = root.querySelector(".zoom-value");
  const focusX = Number(root.dataset.focusX);
  const focusY = Number(root.dataset.focusY);
  let zoom = root.dataset.focusX ? 2 : 1;
  let x = 0;
  let y = 0;
  let drag = null;

  function update() {
    const horizontal = Math.max(0, (world.offsetWidth * zoom - region.clientWidth) / 2);
    const vertical = Math.max(0, (world.offsetHeight * zoom - region.clientHeight) / 2);
    x = clamp(x, -horizontal, horizontal);
    y = clamp(y, -vertical, vertical);
    world.style.setProperty("--zoom", zoom);
    world.style.setProperty("--inverse", 1 / zoom);
    world.style.setProperty("--pan-x", x + "px");
    world.style.setProperty("--pan-y", y + "px");
    zoomLabel.textContent = Math.round(zoom * 100) + "%";
    root.dataset.canPan = String(horizontal > 1 || vertical > 1);
    root.querySelector('[data-film-tool="out"]').disabled = zoom <= zoomStops[0];
    root.querySelector('[data-film-tool="in"]').disabled = zoom >= zoomStops.at(-1);
  }

  function changeZoom(next, pointX = 0, pointY = 0) {
    next = clamp(next, zoomStops[0], zoomStops.at(-1));
    const ratio = next / zoom;
    x = pointX + (x - pointX) * ratio;
    y = pointY + (y - pointY) * ratio;
    zoom = next;
    update();
  }

  function step(direction, pointX, pointY) {
    const next = direction > 0
      ? zoomStops.find(value => value > zoom + .001)
      : zoomStopsDescending.find(value => value < zoom - .001);
    if (next !== undefined) changeZoom(next, pointX, pointY);
  }

  if (root.dataset.focusX) {
    x = (.5 - focusX) * world.offsetWidth * zoom;
    y = (.5 - focusY) * world.offsetHeight * zoom - .04 * region.clientHeight;
  }
  update();
  const observer = new ResizeObserver(update);
  observer.observe(region);
  signal.addEventListener("abort", () => observer.disconnect(), {once: true});

  function setLight() {
    const brightness = root.querySelector('[data-film-adjust="brightness"]').value;
    const contrast = root.querySelector('[data-film-adjust="contrast"]').value;
    image.style.filter = `brightness(${brightness}%) contrast(${contrast}%)`;
  }

  root.addEventListener("input", event => {
    if (event.target.dataset.filmAdjust) setLight();
  }, {signal});
  root.addEventListener("click", event => {
    const control = event.target.closest("[data-film-tool]");
    if (!control) return;
    switch (control.dataset.filmTool) {
      case "out": step(-1); break;
      case "in": step(1); break;
      case "native":
        changeZoom((image.naturalWidth || 1484) / world.offsetWidth);
        break;
      case "reset":
        x = y = 0;
        changeZoom(1);
        break;
      case "overlays": {
        const visible = control.getAttribute("aria-pressed") === "true";
        root.classList.toggle("hide-overlays", visible);
        control.setAttribute("aria-pressed", String(!visible));
        break;
      }
      case "reset-light":
        root.querySelectorAll("[data-film-adjust]").forEach(input => { input.value = 100; });
        setLight();
        break;
    }
  }, {signal});
  region.addEventListener("wheel", event => {
    event.preventDefault();
    const rect = region.getBoundingClientRect();
    step(event.deltaY < 0 ? 1 : -1, event.clientX - rect.left - rect.width / 2,
      event.clientY - rect.top - rect.height / 2);
  }, {passive: false, signal});
  region.addEventListener("pointerdown", event => {
    if (event.button !== 0 || event.target.closest("button") || root.dataset.canPan !== "true") return;
    drag = {id: event.pointerId, x: event.clientX - x, y: event.clientY - y};
    region.setPointerCapture(event.pointerId);
    region.classList.add("dragging");
  }, {signal});
  region.addEventListener("pointermove", event => {
    if (drag?.id !== event.pointerId) return;
    x = event.clientX - drag.x;
    y = event.clientY - drag.y;
    update();
  }, {signal});
  region.addEventListener("lostpointercapture", () => {
    drag = null;
    region.classList.remove("dragging");
  }, {signal});
  region.addEventListener("keydown", event => {
    if (event.target !== region) return;
    const offsets = {ArrowUp: [0, 30], ArrowDown: [0, -30], ArrowLeft: [30, 0], ArrowRight: [-30, 0]};
    if (offsets[event.key]) {
      event.preventDefault();
      x += offsets[event.key][0];
      y += offsets[event.key][1];
      update();
    } else if (event.key === "+" || event.key === "-") {
      event.preventDefault();
      step(event.key === "+" ? 1 : -1);
    }
  }, {signal});
}
