import {decisionLabel, issueAssessment, issueName, radiographUrl} from "./model.js";

function loadFilm(study) {
  const image = new Image();
  return new Promise((resolve, reject) => {
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("Не удалось загрузить радиограмму."));
    image.src = radiographUrl(study);
  });
}

function line(ctx, x, y, end) {
  ctx.strokeStyle = "#dadbe0";
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.lineTo(end, y);
  ctx.stroke();
}

function write(ctx, value, x, y, size, {bold = false, color = "#171719", maxWidth = 930} = {}) {
  ctx.font = (bold ? "700 " : "400 ") + size + "px Arial, sans-serif";
  ctx.fillStyle = color;
  ctx.fillText(String(value), x, y, maxWidth);
}

async function reportImage(study) {
  const film = await loadFilm(study);
  const canvas = document.createElement("canvas");
  canvas.width = 1080;
  canvas.height = 1528;
  const ctx = canvas.getContext("2d");
  const {report} = study;
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  write(ctx, "HEIMDALL", 72, 96, 27, {bold: true});
  write(ctx, "Демонстрационные данные · не для производственного контроля", 72, 139, 21, {color: "#64646d"});
  line(ctx, 72, 173, 1008);
  write(ctx, "Заключение № " + study.number, 72, 251, 54, {bold: true});
  write(ctx, study.object + " · Стык " + study.joint, 72, 309, 31);
  write(ctx, "ГОСТ 23055-78 · Класс " + study.qualityClass + " · " + study.profile, 72, 359, 23);
  write(ctx, report.verdict, 72, 426, 45, {bold: true, color: report.verdict === "Не годен" ? "#852e42" : "#18764b"});

  const picture = {x: 72, y: 474, width: 936, height: 450};
  const scale = Math.min(picture.width / film.naturalWidth, picture.height / film.naturalHeight);
  const filmWidth = film.naturalWidth * scale;
  const filmHeight = film.naturalHeight * scale;
  const left = picture.x + (picture.width - filmWidth) / 2;
  const top = picture.y + (picture.height - filmHeight) / 2;
  ctx.save();
  ctx.beginPath();
  ctx.rect(picture.x, picture.y, picture.width, picture.height);
  ctx.clip();
  ctx.drawImage(film, left, top, filmWidth, filmHeight);
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = 2;
  for (const issue of report.issues.filter(item => item.decision === "confirmed")) {
    const [x, y, width, height] = issue.box;
    ctx.strokeRect(left + x * filmWidth, top + y * filmHeight,
      width * filmWidth, height * filmHeight);
  }
  ctx.restore();

  const columns = [72, 388, 720];
  ["Показание", "Решение", "Оценка"].forEach((label, index) =>
    write(ctx, label, columns[index], 997, 25, {bold: true}));
  let y = 1050;
  for (const issue of report.issues) {
    line(ctx, 72, y - 35, 1008);
    [issueName(issue), decisionLabel(issue), issueAssessment(issue)].forEach((value, index) =>
      write(ctx, value, columns[index], y, 23, {maxWidth: 285}));
    y += 57;
  }
  line(ctx, 72, y - 32, 1008);
  write(ctx, "Исполнитель: " + report.executor, 72, y + 39, 23);
  write(ctx, "Версия " + report.version + " · " + report.savedAt, 72, y + 76, 22);
  write(ctx, "Электронная подпись: не подписано", 72, y + 114, 22, {color: "#64646d"});

  const jpeg = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", .92));
  if (!jpeg) throw new Error("Не удалось подготовить заключение.");
  return {jpeg: new Uint8Array(await jpeg.arrayBuffer()), width: canvas.width, height: canvas.height};
}

function asPdf({jpeg, width, height}) {
  const encoder = new TextEncoder();
  const chunks = [];
  const offsets = [0];
  let length = 0;

  function writePart(value) {
    const data = typeof value === "string" ? encoder.encode(value) : value;
    chunks.push(data);
    length += data.length;
  }

  function object(id, ...parts) {
    offsets[id] = length;
    writePart(id + " 0 obj\n");
    parts.forEach(writePart);
    writePart("\nendobj\n");
  }

  const content = "q\n595.28 0 0 841.89 0 0 cm\n/Film Do\nQ\n";
  writePart("%PDF-1.4\n");
  object(1, "<< /Type /Catalog /Pages 2 0 R >>");
  object(2, "<< /Type /Pages /Kids [3 0 R] /Count 1 >>");
  object(3, "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.28 841.89] /Resources << /XObject << /Film 4 0 R >> >> /Contents 5 0 R >>");
  object(4, `<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length} >>\nstream\n`,
    jpeg, "\nendstream");
  object(5, `<< /Length ${content.length} >>\nstream\n${content}endstream`);
  const xref = length;
  writePart("xref\n0 6\n0000000000 65535 f \n");
  offsets.slice(1).forEach(offset => writePart(String(offset).padStart(10, "0") + " 00000 n \n"));
  writePart(`trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
  return new Blob(chunks, {type: "application/pdf"});
}

function base64Contents(blob) {
  const reader = new FileReader();
  return new Promise((resolve, reject) => {
    reader.onload = () => resolve(reader.result.split(",", 2)[1]);
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}

export async function exportReport(study) {
  const pdf = asPdf(await reportImage(study));
  const reference = study.number.replace(/[^\p{L}\p{N}_-]/gu, "_").slice(0, 64);
  const filename = `HEIMDALL-${reference}-v${study.report.version}.pdf`;
  if (window.pywebview?.api?.save_report) {
    const result = await window.pywebview.api.save_report(filename, await base64Contents(pdf));
    if (result === "error") throw new Error("Не удалось сохранить PDF.");
    return result;
  }
  const url = URL.createObjectURL(pdf);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
  return "saved";
}
