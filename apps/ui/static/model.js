export const filmUrl = "./assets/demo-radiograph.png";
export const radiographUrl = study => study.imageUrl ?? filmUrl;
export const demoNotice = "Демонстрационные результаты · не для производственного контроля";
export const profileName = "Профиль предприятия";
export const defaultExecutor = "Инженер контроля";

export const kinds = {
  crack: "Трещина",
  fusion: "Непровар",
  pore: "Пора",
  inclusion: "Включение",
};

export const statuses = {
  review: "Нужна проверка",
  ready: "Готов к заключению",
  saved: "Подтверждён",
  running: "Анализируется",
  queued: "В очереди",
  retake: "Повторный снимок",
};

const storeKey = "heimdall.demo.v2";
const demoDate = "24.10.2026";
const issueExamples = [
  {id: "crack", kind: "crack", length: 12.4, width: 0.4, box: [.160, .435, .212, .112]},
  {id: "fusion", kind: "fusion", length: 8.2, width: 0.7, box: [.468, .509, .240, .064]},
  {id: "pore", kind: "pore", length: 1.1, width: 1.1, box: [.785, .460, .057, .080]},
];

export function issues(pending = true) {
  return issueExamples.map(example => ({
    ...structuredClone(example),
    decision: example.id === "fusion" && pending ? "pending" : "confirmed",
    comment: "",
  }));
}

function sample(number, options = {}) {
  return {
    id: number,
    number,
    fileName: number + ".tif",
    object: "Трубопровод № 3",
    joint: "12-А",
    material: "Сталь",
    thickness: 12,
    qualityClass: 3,
    profile: profileName,
    date: demoDate,
    quality: "passed",
    activity: null,
    job: null,
    group: "demo-12a",
    issues: issues(),
    report: null,
    ...options,
  };
}

export function initialState() {
  const studies = [
    sample("0427"),
    sample("0437", {
      fileName: "mock-crack-plate.png",
      object: "Трубопровод № 3",
      joint: "15-А",
      date: "25.10.2026",
      group: "mock-15a",
      imageUrl: "./assets/mock-crack-plate.png",
      imageSize: [640, 640],
      issues: [
        {id: "crack", kind: "crack", length: 48.2, width: 0.9, box: [.020, .700, .940, .072], decision: "pending", comment: ""},
      ],
    }),
    sample("0438", {
      fileName: "mock-spatter-bead.png",
      object: "Резервуар № 2",
      joint: "09-Б",
      date: "25.10.2026",
      group: "mock-09b",
      imageUrl: "./assets/mock-spatter-bead.png",
      imageSize: [640, 640],
      issues: [
        {id: "pore", kind: "pore", length: 2.4, width: 2.1, box: [.306, .300, .180, .159], decision: "confirmed", comment: ""},
        {id: "inclusion", kind: "inclusion", length: 3.8, width: 2.2, box: [.542, .658, .145, .142], decision: "pending", comment: ""},
      ],
    }),
    sample("0439", {
      fileName: "mock-slag-macro.png",
      object: "Коллектор № 1",
      joint: "04-В",
      date: "24.10.2026",
      group: "mock-04v",
      imageUrl: "./assets/mock-slag-macro.png",
      imageSize: [640, 640],
      issues: [
        {id: "crack", kind: "crack", length: 6.4, width: 0.5, box: [.220, .420, .115, .055], decision: "confirmed", comment: ""},
        {id: "inclusion", kind: "inclusion", length: 2.8, width: 1.9, box: [.400, .410, .072, .050], decision: "confirmed", comment: ""},
        {id: "fusion", kind: "fusion", length: 9.1, width: 3.2, box: [.595, .365, .115, .080], decision: "pending", comment: ""},
      ],
    }),
    sample("0440", {
      fileName: "mock-burn-through.png",
      object: "Трубопровод № 4",
      joint: "18-А",
      date: "24.10.2026",
      group: "mock-18a",
      imageUrl: "./assets/mock-burn-through.png",
      imageSize: [640, 640],
      issues: [
        {id: "pore", kind: "pore", length: 4.5, width: 3.9, box: [.392, .097, .150, .163], decision: "confirmed", comment: ""},
        {id: "fusion", kind: "fusion", length: 5.2, width: 4.4, box: [.417, .364, .163, .198], decision: "pending", comment: ""},
      ],
    }),
    sample("0441", {
      fileName: "mock-slag-plate.png",
      object: "Блок № 1",
      joint: "21-Г",
      date: "23.10.2026",
      group: "mock-21g",
      imageUrl: "./assets/mock-slag-plate.png",
      imageSize: [640, 640],
      issues: [
        {id: "inclusion", kind: "inclusion", length: 36.5, width: 7.4, box: [.068, .523, .741, .197], decision: "confirmed", comment: ""},
      ],
    }),
    sample("0426", {issues: issues(false)}),
    sample("0428", {activity: "running", quality: "pending"}),
    sample("0429", {joint: "13-А", group: "demo-13a", activity: "queued", quality: "pending"}),
    sample("0425", {
      object: "Резервуар № 2", joint: "07-Б", date: "23.10.2026", group: "demo-07b",
      issues: issues(false),
    }),
    sample("0424", {
      object: "Резервуар № 2", joint: "07-А", date: "23.10.2026", group: "demo-07a",
      quality: "retake",
    }),
    ...Array.from({length: 7}, (_, index) => sample(String(430 + index).padStart(4, "0"), {
      joint: "14-" + (index + 1),
      group: "demo-14-" + (index + 1),
      quality: index % 2 ? "pending" : "passed",
    })),
  ];
  studies[5].report = makeReport(studies[5], defaultExecutor, "23.10.2026 · 15:20");
  studies[6].report = makeReport(studies[6], defaultExecutor, demoDate + " · 14:10");
  studies[9].report = makeReport(studies[9], defaultExecutor, "23.10.2026 · 16:45");
  return {version: 2, reduceMotion: false, activeId: "0427", studies};
}

export function readState() {
  try {
    const state = JSON.parse(localStorage.getItem(storeKey));
    if (state?.version === 2 && Array.isArray(state.studies) && state.studies.length) {
      return state;
    }
  } catch {
    // An unavailable or invalid store should still leave a runnable demo.
  }
  return initialState();
}

export function persist(state) {
  try {
    localStorage.setItem(storeKey, JSON.stringify(state));
    return true;
  } catch {
    return false;
  }
}

export function dateText(date = new Date()) {
  return new Intl.DateTimeFormat("ru-RU").format(date);
}

export function timestamp(date = new Date()) {
  const time = new Intl.DateTimeFormat("ru-RU", {hour: "2-digit", minute: "2-digit"}).format(date);
  return dateText(date) + " · " + time;
}

export function importedStudy(filename, fields, group, analysis) {
  const number = filename.replace(/\.[^.]+$/, "");
  return sample(number, {
    ...fields,
    ...analysis,
    fileName: filename,
    date: dateText(),
    quality: "pending",
    group,
  });
}

export function startSeedJob(study, now = Date.now()) {
  if (study.job || !study.activity) return false;
  study.job = study.activity === "queued"
    ? {starts: now + 350, ends: now + 2100, from: 0}
    : {starts: now, ends: now + 1000, from: 64};
  return true;
}

export function jobStatus(study, now = Date.now()) {
  if (!study.job) return study.activity;
  if (now < study.job.starts) return "queued";
  return now < study.job.ends ? "running" : null;
}

export function progress(study, now = Date.now()) {
  if (!study.job) return study.activity === "running" ? 64 : 0;
  const {starts, ends, from} = study.job;
  const fraction = Math.max(0, Math.min(1, (now - starts) / (ends - starts)));
  return Math.floor(from + (100 - from) * fraction);
}

export function pendingCount(study) {
  return study.issues.filter(issue => issue.decision === "pending").length;
}

export function reportReady(study) {
  return study.demoFixture !== false && !jobStatus(study) && study.quality === "passed" && pendingCount(study) === 0;
}

export function statusOf(study) {
  if (study.report) return "saved";
  const active = jobStatus(study);
  if (active) return active;
  if (study.quality === "retake") return "retake";
  return reportReady(study) ? "ready" : "review";
}

export function amountLabel(amount, singular, few, many) {
  const tens = amount % 100;
  if (tens >= 11 && tens <= 14) return amount + " " + many;
  const last = amount % 10;
  return amount + " " + (last === 1 ? singular : last >= 2 && last <= 4 ? few : many);
}

export function issueName(issue) {
  return kinds[issue.kind] + (issue.decision === "pending" ? "?" : "");
}

// The fixture uses illustrative classifications. It never evaluates weld acceptance.
export function issueAssessment(issue) {
  if (issue.decision !== "confirmed") return "—";
  return issue.kind === "pore" ? "Допустима" : "Не допускается";
}

export function decisionLabel(issue) {
  if (issue.decision === "pending") return "Нужна проверка";
  if (issue.decision === "rejected") return "Это не дефект";
  return issue.kind === "fusion" || issue.kind === "inclusion" ? "Подтверждён" : "Подтверждена";
}

export function verdict(study) {
  if (study.report) return study.report.verdict;
  if (study.demoFixture === false) return "Оценка недоступна";
  return study.issues.some(issue => issueAssessment(issue) === "Не допускается")
    ? "Не годен" : pendingCount(study) || study.quality !== "passed" ? "Требует проверки" : "Годен";
}

export function makeReport(study, executor, savedAt = timestamp()) {
  return {
    version: 1,
    executor,
    savedAt,
    verdict: verdict(study),
    issues: structuredClone(study.issues),
  };
}

export function formatMM(value) {
  return new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 2}).format(value) + " мм";
}
