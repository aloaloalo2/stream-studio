"use strict";
const $ = (s) => document.querySelector(s);
const icons = {
  layers:
    '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  film: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M7 3v18M17 3v18M3 8h4m10 0h4M3 16h4m10 0h4"/>',
  radio:
    '<circle cx="12" cy="12" r="2"/><path d="M7.8 7.8a6 6 0 0 0 0 8.4m8.4-8.4a6 6 0 0 1 0 8.4M4.3 4.3a11 11 0 0 0 0 15.4M19.7 4.3a11 11 0 0 1 0 15.4"/>',
  list: '<path d="M9 6h12M9 12h12M9 18h12M3 6h1M3 12h1M3 18h1"/>',
  settings:
    '<path d="m9 3-1 3-3 1 1 4-2 2 2 4 3-1 2 3h3l1-3 3-1 2-3-2-3 1-3-4-1-2-2Z"/><circle cx="12" cy="11" r="3"/>',
  logout:
    '<path d="M10 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h5M9 12h12m-4-4 4 4-4 4"/>',
  cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 3v3m6-3v3M9 18v3m6-3v3M3 9h3m-3 6h3m12-6h3m-3 6h3"/>',
  memory:
    '<rect x="3" y="5" width="18" height="13" rx="2"/><path d="M7 9v4m5-4v4m5-4v4M7 18v3m5-3v3m5-3v3"/>',
  disk: '<path d="m5 3-3 9v7a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-7l-3-9Z"/><path d="M2 12h20M6 16h1m3 0h1"/>',
  network: '<path d="M7 3v18m-4-4 4 4 4-4M17 21V3m-4 4 4-4 4 4"/>',
  activity: '<path d="M2 12h5l3-8 4 16 3-8h5"/>',
  refresh: '<path d="M20 7a9 9 0 1 0 1 8M20 3v5h-5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  arrow: '<path d="M4 12h16m-6-6 6 6-6 6"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  upload:
    '<path d="M12 16V3m-5 5 5-5 5 5M3 16v4a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1v-4"/>',
  shield:
    '<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z"/><path d="m8 12 3 3 5-6"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10h.01"/>',
  play: '<path d="m8 4 12 8-12 8V4Z"/>',
  stop: '<rect x="5" y="5" width="14" height="14" rx="2"/>',
  download:
    '<path d="M12 3v13m-5-5 5 5 5-5M3 16v4a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1v-4"/>',
  trash: '<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',
  edit: '<path d="m16 3 5 5-12 12-6 1 1-6L16 3ZM13 6l5 5"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
  spark:
    '<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3Z"/>',
};
const icon = (n) =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[n] || icons.info}</svg>`;
const hydrate = () =>
  document.querySelectorAll("[data-icon]").forEach((e) => {
    e.innerHTML = icon(e.dataset.icon);
    delete e.dataset.icon;
  });
hydrate();
const esc = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const bytes = (n, si = true) => {
  if (!Number.isFinite(n)) return "…";
  const k = si ? 1000 : 1024,
    u = si ? ["Б", "КБ", "МБ", "ГБ", "ТБ"] : ["Б", "КіБ", "МіБ", "ГіБ", "ТіБ"];
  let i = 0;
  while (n >= k && i < 4) {
    n /= k;
    i++;
  }
  return `${n.toLocaleString("uk-UA", { maximumFractionDigits: i > 2 ? 2 : 1 })} ${u[i]}`;
};
const time = (n) => {
  if (!n) return "0:00";
  n = Math.floor(n);
  return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`;
};
const age = (n) =>
  n >= 86400
    ? `${Math.floor(n / 86400)} д ${Math.floor((n % 86400) / 3600)} год`
    : `${Math.floor(n / 3600)} год ${Math.floor((n % 3600) / 60)} хв`;
const stamp = (n) =>
  new Date(n * 1000).toLocaleString("uk-UA", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
let data = null,
  csrf = "",
  busy = false,
  page = "overview",
  timer,
  uploading = false,
  toastTimer;
let mediaSignature = null, streamSignature = null;
const labels = {
  overview: [
    "Огляд",
    "Усе під контролем",
    "",
  ],
  library: [
    "Відеотека",
    "Твої відео",
    "",
  ],
  streams: [
    "Трансляції",
    "Трансляції",
    "Керуй передачею на YouTube прямо зі свого VPS.",
  ],
};
function toast(message) {
  $("#toast").textContent = message;
  $("#toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("#toast").hidden = true), 6000);
}
async function api(path, options = {}) {
  const headers = { "X-CSRF-Token": csrf, ...options.headers };
  if (options.body && !(options.body instanceof Blob)) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.body);
  }
  const response = await fetch("api/" + path, {
    credentials: "same-origin",
    ...options,
    headers,
  });
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401) showLogin();
    throw new Error(result.error || "Не вдалося виконати запит.");
  }
  return result;
}
function showLogin() {
  data = null;
  csrf = "";
  mediaSignature = null;
  streamSignature = null;
  $("#shell").hidden = true;
  $("#login").hidden = false;
}
async function refresh() {
  if (busy || document.hidden) return;
  busy = true;
  try {
    const next = await api("state");
    csrf = next.csrf;
    data = next;
    $("#login").hidden = true;
    $("#shell").hidden = false;
    $("#connection").classList.remove("bad");
    $("#connection").innerHTML = next.preview_mode
      ? "<i></i> Локальний тест, показники не з VPS"
      : `<i></i> Онлайн: ${next.streams.filter(s => s.desired && s.status === "sending").length}`;
    $("#connection").title = "Кількість трансляцій, які сервер зараз передає на YouTube";
    render();
  } catch (error) {
    if (data) {
      $("#connection").classList.add("bad");
      $("#connection").innerHTML = "<i></i> Немає зв’язку";
      $("#connection").title = "Дані не оновлено. Перевір з’єднання.";
    }
  } finally {
    busy = false;
  }
}
function meter(id, n) {
  const e = $(id);
  e.style.width = Math.max(0, Math.min(100, n || 0)) + "%";
  e.className = n > 90 ? "high" : n > 75 ? "warn" : "";
}
function networkUsage(rate, capacity) {
  const mbps = typeof rate === "number" && Number.isFinite(rate) && rate >= 0
    ? rate * 8 / 1e6 : null;
  const limit = typeof capacity === "number" && Number.isFinite(capacity) && capacity > 0
    ? capacity : null;
  return {mbps,limit,percent:mbps !== null && limit !== null ? mbps / limit * 100 : null,
    remaining:mbps !== null && limit !== null ? Math.max(0,limit-mbps) : null};
}
function renderNetwork(m, probe, now) {
  const fresh = Number.isFinite(m.network_sampled_at) && now >= m.network_sampled_at - 1
    && now - m.network_sampled_at <= 30;
  const estimate = probe?.result;
  const estimateFresh = estimate && Number.isFinite(estimate.measured_at)
    && now >= estimate.measured_at - 1 && now - estimate.measured_at <= (probe.max_age || 172800);
  const format = (n) => n.toLocaleString("uk-UA",{maximumFractionDigits:2});
  for (const direction of ["tx","rx"]) {
    const value = networkUsage(fresh ? m[direction + "_per_second"] : null,
      estimateFresh ? estimate[direction+"_mbps"] : null);
    $("#network-"+direction+"-value").textContent = value.mbps === null
      ? "Чекаємо вимір…" : format(value.mbps)+" Мбіт/с";
    $("#network-"+direction+"-wrap").hidden = false;
    const progress = $("#network-"+direction+"-wrap");
    if (value.percent !== null) {
      meter("#network-"+direction+"-meter",value.percent);
      progress.setAttribute("aria-valuenow",Math.min(100,value.percent).toFixed(2));
      progress.setAttribute("aria-valuetext","Приблизно "+format(value.percent)+"% від виміряної оцінки");
    } else {
      meter("#network-"+direction+"-meter",0);
      progress.removeAttribute("aria-valuenow");
      progress.removeAttribute("aria-valuetext");
    }
    $("#network-"+direction+"-caption").textContent = value.mbps === null
      ? "Новий вимір з’являється приблизно кожні 10 секунд."
      : value.percent === null ? "Чекаємо автоматичного заміру доступної швидкості."
      : `≈ ${format(value.percent)}% від оцінки ${format(value.limit)} Мбіт/с · `+
        (value.percent > 100 ? "поточна швидкість вища за попередню оцінку"
          : value.percent >= 85 ? "наближаємось до виміряної оцінки"
          : `орієнтовний запас ${format(value.remaining)} Мбіт/с`);
  }
  const notes=[];
  if(probe?.status === "running")notes.push("Триває короткий замір. Поточна швидкість включає тестовий трафік.");
  else if(probe?.status === "error")notes.push("Останній замір не завершився. "+(estimate
    ? "Попередня успішна оцінка збережена." : "Оцінки ще немає. Можна повторити замір."));
  else if(probe?.status === "disabled")notes.push("У локальному перегляді зовнішні заміри вимкнені.");
  else if(probe?.status === "waiting" || probe?.status === "queued")notes.push("Новий замір очікує паузи в трансляціях і низького навантаження.");
  if(estimate)notes.push(`Замір ${stamp(estimate.measured_at)} через ${estimate.source}.`);
  if(estimate && !estimateFresh)notes.push("Оцінка застаріла, відсоток тимчасово приховано.");
  notes.push("Відсоток приблизний: швидкість спільного каналу й маршруту до YouTube може відрізнятися. Автозамір раз на добу, до 73 МБ тестових даних плюс службовий трафік; поточні значення оновлюються приблизно кожні 10 с.");
  $("#network-limit-note").textContent=notes.join(" ");
  $("#network-limit-open").disabled=["running","queued","disabled"].includes(probe?.status);
  $("#network-limit-open").textContent=probe?.status === "running" ? "Замір триває…" : "Повторити замір";
}
function navigate() {
  page = location.hash.slice(1);
  if (!labels[page]) page = "overview";
  document
    .querySelectorAll("[data-page]")
    .forEach((e) => (e.hidden = e.dataset.page !== page));
  document
    .querySelectorAll("[data-nav]")
    .forEach((e) => e.classList.toggle("active", e.dataset.nav === page));
  $("#page-title").textContent = labels[page][1];
  $("#page-description").textContent = labels[page][2];
  $("#page-description").hidden = !labels[page][2];
  $("#metrics").hidden = page !== "overview";
  $("#upload-open").hidden = page !== "library";
  if (data) renderCollections();
}
function render() {
  const m = data.metrics,
    t = data.traffic;
  $("#cpu-value").innerHTML = Number.isFinite(m.cpu)
    ? `${Math.round(m.cpu)}<small>%</small>`
    : "…";
  meter("#cpu-meter", m.cpu);
  $("#cpu-caption").textContent =
    `${m.cores || "…"} vCPU · поточне завантаження`;
  $("#ram-value").innerHTML =
    `${bytes(m.ram_used)} <small>/ ${bytes(m.ram_total)}</small>`;
  meter("#ram-meter", (100 * m.ram_used) / m.ram_total);
  $("#ram-caption").textContent =
    `Доступно ${bytes(m.ram_available)} · swap ${bytes(m.swap_used)}`;
  $("#disk-value").innerHTML = `${bytes(m.disk_free)}<small>вільно</small>`;
  meter("#disk-meter", (100 * m.disk_used) / m.disk_total);
  $("#disk-caption").textContent =
    `Зайнято ${bytes(m.disk_used)} із ${bytes(m.disk_total)}`;
  const total = t.rx + t.tx;
  $("#traffic-value").innerHTML = `${bytes(total, true)}${t.quota_tb ? ` <small>з ${t.quota_tb.toLocaleString("uk-UA")} ТБ</small>` : ""}`;
  $("#traffic-total").textContent = bytes(total, true);
  $("#traffic-tx").textContent = "↑ " + bytes(t.tx, true);
  $("#traffic-rx").textContent = "↓ " + bytes(t.rx, true);
  $("#traffic-meter-wrap").hidden = !t.quota_tb;
  $("#traffic-limit-open").hidden = !!t.quota_tb;
  if(t.quota_tb) {
    const allowance=t.quota_tb*1e12,used=total/allowance*100;
    meter('#traffic-meter',used);
    $('#traffic-limit-open').hidden=false;
    $('#traffic-limit-open').textContent=total<=allowance?`Залишилося ${bytes(allowance-total,true)}`:`Перевищено на ${bytes(total-allowance,true)}`;
  } else $('#traffic-limit-open').textContent='Встановити ліміт';
  $("#traffic-period").textContent =
    `Облік із ${stamp(t.since)} · ${t.interface}`;
  $("#traffic-projection").textContent = t.quota_tb
    ? `з ${t.quota_tb.toLocaleString('uk-UA')} ТБ`
    : "Локальний облік RX + TX";
  const since = Math.max(t.since, data.now - 30 * 86400);
  $("#traffic-note").textContent =
    `${data.now - t.since < 30 * 86400 ? "Накопичення історії: до встановлення кабінету дані невідомі. " : ""}Статистика VPS; білінг InterServer може відрізнятися.${t.gaps ? " Є проміжки після перезапуску: значення може бути неповним." : ""}`;
  renderNetwork(m,data.network_probe,data.now);
  const today = Math.floor(data.now / 86400) * 86400,
    rows = new Map(t.daily.map((r) => [r.day, r]));
  let max = 1;
  for (const r of t.daily) max = Math.max(max, r.rx + r.tx);
  $("#traffic-chart").innerHTML = Array.from({ length: 30 }, (_, i) => {
    const day = today - (29 - i) * 86400,
      r = rows.get(day) || { rx: 0, tx: 0 },
      tip = `${new Date(day * 1000).toLocaleDateString("uk-UA")} · ${rows.has(day)?`↑ ${bytes(r.tx, true)} · ↓ ${bytes(r.rx, true)}`:'Дані не збиралися'}`;
    return `<div class="traffic-bar" title="${esc(tip)}"><i class="rx" style="height:${Math.max(0, (r.rx / max) * 100)}%"></i><i style="height:${r.tx?Math.max(0.6, (r.tx / max) * 100):0}%"></i></div>`;
  }).join("");
  $("#active-streams").textContent = data.streams.filter(
    (s) => s.status === "sending",
  ).length;
  $("#ready-videos").textContent = data.media.filter(
    (v) => v.status === "ready",
  ).length;
  $("#optimization-state").textContent = data.media.some((v) =>
    ["optimizing", "verifying"].includes(v.status),
  )
    ? "Виконується"
    : data.media.some((v) => v.status === "queued")
      ? "У черзі"
      : "Не виконується";
  $("#uptime").textContent = age(m.uptime || 0);
  $("#library-count").textContent = data.media.length;
  $("#streams-count").textContent = data.streams.length;
  const warnings = [];
  if (m.disk_free < 3 * 1024 ** 3)
    warnings.push(
      "На диску мало місця. Завантаження й оптимізація потребують запасу 2 ГБ.",
    );
  if (m.ram_available < 400 * 1024 ** 2)
    warnings.push("Мало вільної оперативної пам’яті.");
  if (t.quota_tb && total > t.quota_tb * 1e12)
    warnings.push(
      "Орієнтир трафіку за 30 днів перевищено. Трансляції автоматично не зупиняються.",
    );
  if (m.sensor_error)
    warnings.push("Один із датчиків сервера тимчасово недоступний.");
  $("#warning").textContent = warnings.join(" ");
  $("#warning").hidden = !warnings.length;
  renderCollections();
}
const statuses = {
  uploading: ["Завантаження", "neutral"],
  analyzing: ["Перевірка файла", "wait"],
  uploaded: ["Потрібна оптимізація", "neutral"],
  queued: ["У черзі", "wait"],
  optimizing: ["Оптимізація", "wait"],
  verifying: ["Перевірка результату", "wait"],
  cancelling: ["Скасування", "wait"],
  ready: ["Оптимізовано", "good"],
  error: ["Потрібна увага", "bad"],
};
function videoCard(v) {
  const m = v.meta,
    o = v.optimized_meta,
    ready = v.status === "ready",
    active = ["queued", "optimizing", "verifying", "cancelling"].includes(
      v.status,
    ),
    [label, cls] = statuses[v.status] || [v.status, "neutral"];
  const saving = v.optimized_size
    ? Math.round((1 - v.optimized_size / v.size) * 100)
    : 0;
  let actions = "";
  if (ready)
    actions = `<button class="button start" data-action="new-stream" data-id="${v.id}">${icon("radio")}Створити ефір</button><a class="icon-button" href="media/${v.id}/download" title="Завантажити оптимізоване відео" aria-label="Завантажити оптимізоване відео">${icon("download")}</a>`;
  else if (active)
    actions = `<button class="button secondary" data-action="cancel" data-id="${v.id}" ${v.status === "cancelling" ? "disabled" : ""}>Скасувати</button>`;
  else if (m.duration)
    actions = `<button class="button optimize" data-action="optimize" data-id="${v.id}">${icon("spark")}Оптимізувати</button>`;
  const canDelete = ![
    "queued",
    "optimizing",
    "verifying",
    "cancelling",
    "analyzing",
  ].includes(v.status);
  return `<article class="video-card">
    <div class="video-image">
      ${m.duration && m.thumbnail !== false ? `<img src="media/${v.id}/thumb" alt="" loading="lazy">` : `<span class="placeholder">${icon("film")}</span>`}
      ${m.duration?`<button type="button" class="video-preview" data-action="preview" data-id="${v.id}" title="Переглянути відео" aria-label="Переглянути відео ${esc(v.name)}"><span>${icon('play')}</span></button>`:''}
      <span class="pill ${cls}">${esc(label)}</span><span class="video-duration">${time(m.duration)}</span>
    </div>
    <div class="video-body">
      <h3 class="video-name" title="${esc(v.name)}">${esc(v.name)}</h3>
      <div class="video-meta">${m.width ? `<span>${m.width} × ${m.height}</span><span>·</span><span>${m.fps.toFixed(2).replace(/\.00$/, "")} fps</span><span>·</span><span>${esc(ready ? "H.265" : m.video_codec?.toUpperCase())}</span>` : "<span>Чекаємо на повний файл</span>"}</div>
      <div class="video-stats"><span>${ready ? `${bytes(v.optimized_size)} <span class="muted">із ${bytes(v.size)}</span>` : bytes(v.size)}</span><span class="saving">${ready ? (saving > 0 ? `−${saving}%` : "Перевірено") : ""}</span></div>
      ${active ? `<div class="video-stage">${esc(v.stage)} ${["optimizing", "verifying"].includes(v.status) ? Math.round(v.progress) + "%" : ""}</div><progress max="100" value="${v.progress}"></progress>` : ""}
      ${v.status === "uploading" ? `<div class="video-stage">Отримано ${bytes(v.received)}. Для перерваного завантаження видали чернетку та обери файл знову.</div>` : ""}
      ${v.error ? `<p class="video-error">${esc(v.error)}</p>` : ""}
      <div class="video-actions">${actions}${canDelete ? `<button class="icon-button" data-action="delete-media" data-id="${v.id}" title="Видалити відео" aria-label="Видалити відео">${icon("trash")}</button>` : ""}</div>
      ${ready ? `<p class="video-stage" title="Оцінка для однієї безперервної трансляції. Службовий трафік додається окремо.">${(o.bitrate / 1e6).toFixed(2)} Мбіт/с · ≈ ${bytes((o.bitrate / 8) * 86400, true)}/добу<br>≈ ${bytes((o.bitrate / 8) * 86400 * 30, true)}/місяць (30 днів)</p>` : ""}
    </div>
  </article>`;
}
function empty(kind, overview = false) {
  return kind === "media"
    ? `<div class="empty">${icon("film")}<h3>Місце для твоїх відео</h3><p>Додай перше відео. Після оптимізації його можна буде зациклити й передавати на YouTube.</p>${overview ? '<a class="button secondary" href="#library">До відеотеки</a>' : `<button class="button secondary" data-action="upload">${icon("plus")}Завантажити відео</button>`}</div>`
    : `<div class="empty">${icon("radio")}<h3>Поки жодного ефіру</h3><p>Обери оптимізоване відео й додай ключ із YouTube Studio.</p><button class="button secondary" data-action="new-stream">${icon("plus")}Додати трансляцію</button></div>`;
}
function streamCard(s, media, now) {
  const v = media.find(v => v.id === s.media_id);
  const states = {
    stopped: ["Зупинено", "neutral"], starting: ["Запуск", "wait"],
    connecting: ["Підключення", "wait"], sending: ["Онлайн", "good online"],
    reconnecting: ["Перепідключення", "wait"], error: ["Помилка", "bad"],
  };
  const [label, c] = states[s.status] || [s.status, "neutral"];
  const actionIcon = s.desired ? '<span class="stream-spinner" aria-hidden="true"></span>' : icon("play");
  const preview = v?.meta?.duration ? `<button type="button" class="stream-preview" data-action="preview" data-id="${v.id}" aria-label="Переглянути відео ${esc(v.name)}">${v.meta.thumbnail !== false ? `<img src="media/${v.id}/thumb" alt="" loading="lazy">` : icon("film")}<span>${icon("play")}</span><small>${time(v.meta.duration)}</small></button>` : `<div class="stream-preview unavailable" aria-label="Відео недоступне">${icon("film")}</div>`;
  return `<article class="stream-card">${preview}<div class="stream-info"><div class="stream-title"><h3>${esc(s.name)}</h3><span class="pill ${c}">${esc(label)}</span></div><p class="stream-meta">${esc(v?.name || "Відео недоступне")}</p>${s.desired || s.seconds ? `<p class="stream-meta">${[s.desired ? "YouTube · Працює " + age(now - s.started) : "", s.seconds ? "Передано " + age(s.seconds) : ""].filter(Boolean).join(" · ")}</p>` : ""}</div><div class="stream-actions"><button class="button ${s.desired ? "danger" : "start"}" data-action="${s.desired ? "stop" : "start"}" data-id="${s.id}">${actionIcon}${s.desired ? "Зупинити" : "Запустити"}</button><button class="icon-button" data-action="edit-stream" data-id="${s.id}" aria-label="Редагувати трансляцію" >${icon("edit")}</button><button class="icon-button" data-action="delete-stream" data-id="${s.id}" aria-label="Видалити трансляцію" ${s.desired ? "disabled" : ""}>${icon("trash")}</button></div>${s.error ? `<p class="stream-error">${esc(s.error)}${s.desired ? "\nАвтоматичне перепідключення ввімкнено." : ""}</p>` : ""}</article>`;
}
function renderCollections() {
  const nextSignature = JSON.stringify(data.media);
  if (nextSignature !== mediaSignature) {
    $("#overview-library").innerHTML = data.media.length
      ? data.media.slice(0, 3).map(videoCard).join("")
      : empty("media", true);
    $("#library-grid").innerHTML = data.media.length
      ? data.media.map(videoCard).join("")
      : empty("media");
    mediaSignature = nextSignature;
  }
  const streamMarkup = data.streams.length
    ? data.streams.map(s => streamCard(s, data.media, data.now)).join("")
    : empty("streams");
  if (streamMarkup !== streamSignature) {
    $("#streams-list").innerHTML = streamMarkup;
    streamSignature = streamMarkup;
  }
}
function openUpload() {
  if (uploading) {
    $("#upload-dialog").showModal();
    return;
  }
  $("#upload-form").reset();
  $("#upload-progress-wrap").hidden = true;
  $("#upload-filename").textContent = "Файл не вибрано";
  $("#upload-error").textContent = "";
  $("#upload-submit").disabled = false;
  $("#upload-submit").textContent = "Завантажити";
  $("#upload-dialog").showModal();
}
// every optimized video as a card with its frame, name and length, the chosen one lit (user, 2 December 2026:
// «там це все має бути видно… я там маю вибирати»); the hidden select keeps the value the form sends
function showChosenMedia() {
  const box = $("#stream-media-picker"), select = $("#stream-form").elements.media_id;
  if (!box) return;
  const ready = data.media.filter((v) => v.status === "ready");
  box.innerHTML = ready.map((v) => {
    const m = v.meta || {}, on = v.id === select.value;
    return `<button type="button" role="radio" aria-checked="${on}" class="stream-media-option${on ? " chosen" : ""}" data-media="${v.id}" ${select.disabled ? "disabled" : ""}>${m.duration && m.thumbnail !== false ? `<img src="media/${v.id}/thumb" alt="" loading="lazy">` : `<span class="placeholder">${icon("film")}</span>`}<span class="stream-media-text"><strong>${esc(v.name)}</strong><small>${[m.duration ? time(m.duration) : "", m.width && m.height ? `${m.width}×${m.height}` : "", v.optimized_size ? bytes(v.optimized_size) : ""].filter(Boolean).join(" · ")}</small></span></button>`;
  }).join("");
  box.querySelectorAll("[data-media]").forEach((card) => card.addEventListener("click", () => {
    select.value = card.dataset.media;
    select.dispatchEvent(new Event("change"));
  }));
}
function openStream(id = "", mediaId = "") {
  const ready = data.media.filter((v) => v.status === "ready");
  if (!ready.length) {
    toast("Спочатку завантаж та оптимізуй відео.");
    location.hash = "library";
    return;
  }
  const s = data.streams.find((s) => s.id === id),
    f = $("#stream-form");
  f.reset();
  f.elements.name.disabled = !!s?.desired;
  f.elements.server.disabled = !!s?.desired;
  $("#stream-switch-note").hidden = !s?.desired;
  f.elements.id.value = id;
  f.elements.media_id.innerHTML = ready
    .map((v) => `<option value="${v.id}">${esc(v.name)}</option>`)
    .join("");
  if (s) {
    f.elements.name.value = s.name;
    f.elements.media_id.value = s.media_id;
    f.elements.server.value = s.server;
  } else if (mediaId) f.elements.media_id.value = mediaId;
  showChosenMedia();
  f.elements.key.required = !s;
  $("#stream-dialog-title").textContent = s
    ? (s.desired ? "Змінити відео трансляції" : "Налаштування трансляції")
    : "Нова трансляція";
  const copy = $("#stream-key-copy"), input = f.elements.key;
  copy.disabled = !input.value;
  input.disabled = !!s;
  $("#stream-error").textContent = "";
  $("#stream-dialog").showModal();
  if (s) {
    input.placeholder = "Завантажуємо ключ…";
    api("streams/" + encodeURIComponent(id) + "/key", {method:"POST", body:{}}).then(result => {
      if (!$("#stream-dialog").open || f.elements.id.value !== id) return;
      input.value = result.key || ""; copy.disabled = !input.value;
    }).catch(error => {
      if ($("#stream-dialog").open && f.elements.id.value === id) $("#stream-error").textContent = error.message;
    }).finally(() => {
      if ($("#stream-dialog").open && f.elements.id.value === id) {input.disabled = !!s?.desired; input.placeholder = "Скопіюй з YouTube Studio";}
    });
  } else input.placeholder = "Скопіюй з YouTube Studio";
}
$("#stream-form").elements.media_id.addEventListener("change", showChosenMedia);
$("#stream-form").elements.key.addEventListener("input", (e) => {$("#stream-key-copy").disabled = !e.target.value;});
$("#stream-key-copy").addEventListener("click", async () => {
  const key = $("#stream-form").elements.key.value;
  if (!key) return;
  try { await navigator.clipboard.writeText(key); toast("Ключ скопійовано."); }
  catch { $("#stream-error").textContent = "Не вдалося скопіювати ключ."; }
});
$("#stream-dialog").addEventListener("close", () => {$("#stream-form").elements.key.value = "";});
$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.currentTarget,
    b = f.querySelector("button");
  b.disabled = true;
  $("#login-error").textContent = "";
  try {
    await api("login", {
      method: "POST",
      body: { username: f.username.value, password: f.password.value },
    });
    f.password.value = "";
    await refresh();
  } catch (error) {
    $("#login-error").textContent = error.message;
  } finally {
    b.disabled = false;
  }
});
$("#upload-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const file = $("#file-input").files[0];
  if (!file) return;
  const button = $("#upload-submit");
  button.disabled = true;
  uploading = true;
  $("#upload-error").textContent = "";
  $("#upload-progress-wrap").hidden = false;
  try {
    const start = await api("uploads", {
      method: "POST",
      body: { name: file.name, size: file.size },
    });
    let offset = 0;
    while (offset < file.size) {
      const chunk = file.slice(
        offset,
        Math.min(offset + start.chunk_size, file.size),
      );
      let result,
        attempt = 0;
      while (true) {
        try {
          result = await api(`media/${start.id}/chunk`, {
            method: "PUT",
            body: chunk,
            headers: {
              "X-Upload-Offset": String(offset),
              "Content-Type": "application/octet-stream",
            },
          });
          break;
        } catch (error) {
          if (++attempt >= 3) throw error;
          await new Promise((r) => setTimeout(r, 1500));
          const state = await api("state");
          const uploaded = state.media.find((v) => v.id === start.id);
          if (uploaded?.received === offset + chunk.size) {
            result = { offset: uploaded.received };
            break;
          }
        }
      }
      offset = result.offset;
      const percent = Math.round((offset / file.size) * 100);
      $("#upload-progress").value = percent;
      $("#upload-percent").textContent = percent + "%";
      $("#upload-status").textContent =
        `${bytes(offset)} із ${bytes(file.size)}`;
    }
    await api(`media/${start.id}/complete`, { method: "POST" });
    $("#upload-dialog").close();
    toast("Відео завантажено. Зараз перевіряємо файл.");
    location.hash = "library";
    await refresh();
  } catch (error) {
    $("#upload-error").textContent =
      error.message + " Незавершений файл можна видалити у відеотеці.";
    button.disabled = false;
  } finally {
    uploading = false;
  }
});
$("#file-input").addEventListener("change", () => {
  $("#upload-filename").textContent = $("#file-input").files[0]
    ? `${$("#file-input").files[0].name} · ${bytes($("#file-input").files[0].size)}`
    : "Файл не вибрано";
});
$("#drop-zone").addEventListener("dragover", (e) => {
  e.preventDefault();
  e.currentTarget.classList.add("drag");
});
$("#drop-zone").addEventListener("dragleave", (e) =>
  e.currentTarget.classList.remove("drag"),
);
$("#drop-zone").addEventListener("drop", (e) => {
  e.preventDefault();
  e.currentTarget.classList.remove("drag");
  if (e.dataTransfer.files.length) {
    $("#file-input").files = e.dataTransfer.files;
    $("#file-input").dispatchEvent(new Event("change"));
  }
});
$("#stream-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.currentTarget,
    b = f.querySelector("button[type=submit]");
  b.disabled = true;
  $("#stream-error").textContent = "";
  try {
    const id = f.elements.id.value;
    const result = await api("streams" + (id ? "/" + id : ""), {
      method: id ? "PUT" : "POST",
      body: {
        name: f.elements.name.value,
        media_id: f.elements.media_id.value,
        server: f.elements.server.value,
        key: f.elements.key.value,
      },
    });
    f.elements.key.value = "";
    $("#stream-dialog").close();
    location.hash = "streams";
    toast(result.switching ? "Відео змінено. Трансляція перепідключається." : "Налаштування збережено.");
    await refresh();
  } catch (error) {
    $("#stream-error").textContent = error.message;
  } finally {
    b.disabled = false;
  }
});
let currentUploadKey = "";
function displayUploadKey(key) {
  currentUploadKey = key || "";
  $("#upload-key-value").value = key ? `${key.slice(0, 4)}••••••••${key.slice(-4)}` : "";
  $("#upload-key-copy").disabled = !key;
}
$("#settings-open").onclick = async () => {
  $("#settings-form").elements.quota_tb.value = data.settings.quota_tb ?? "";
  $("#settings-error").textContent = "";
  displayUploadKey("");
  $("#settings-dialog").showModal();
  try {
    const result = await api("settings/upload-key");
    if ($("#settings-dialog").open) displayUploadKey(result.key);
    if (result.configured && !result.key) $("#settings-error").textContent = "Ключ збережено, але його відображення ще не налаштовано.";
  } catch (error) {
    $("#settings-error").textContent = error.message;
  }
};
$("#upload-key-copy").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(currentUploadKey); toast("Ключ скопійовано."); }
  catch { $("#settings-error").textContent = "Не вдалося скопіювати ключ."; }
});
$("#upload-key-create").addEventListener("click", async (event) => {
  if (!confirm("Створити новий ключ? Попередній ключ відеотеки перестане працювати. Онови його в VideoKey Studio.")) return;
  event.currentTarget.disabled = true;
  try {
    const result = await api("settings/upload-key", {method:"POST", body:{}});
    displayUploadKey(result.key);
  } catch (error) {
    $("#settings-error").textContent = error.message;
  } finally {
    event.currentTarget.disabled = false;
  }
});
$("#settings-dialog").addEventListener("close", () => displayUploadKey(""));
$("#settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const value = e.currentTarget.elements.quota_tb.value;
    await api("settings", {
      method: "PUT",
      body: { quota_tb: value ? Number(value) : null },
    });
    $("#settings-dialog").close();
    await refresh();
    toast("Налаштування збережено.");
  } catch (error) {
    $("#settings-error").textContent = error.message;
  }
});
$("#upload-open").onclick = openUpload;
$("#new-stream").onclick = () => openStream();
// the refresh button is gone; the page refreshes itself every 5 seconds and when the tab comes back
$("#logout").onclick = async () => {
  try {
    await api("logout", { method: "POST" });
    showLogin();
  } catch (error) {
    toast(error.message);
  }
};
document.addEventListener("click", async (e) => {
  const close = e.target.closest("[data-close]");
  if (close) {
    $("#" + close.dataset.close).close();
    return;
  }
  const b = e.target.closest("[data-action]");
  if (!b || b.disabled) return;
  const { action, id } = b.dataset;
  try {
    if (action === "preview") return openPreview(id);
    if (action === "upload") return openUpload();
    if (action === "new-stream") return openStream("", id);
    if (action === "edit-stream") return openStream(id);
    if (action === "delete-media") {
      if (
        !confirm("Видалити це відео разом з оригіналом і оптимізованою копією?")
      )
        return;
      await api("media/" + id, { method: "DELETE" });
    } else if (action === "optimize") {
      await api(`media/${id}/optimize`, { method: "POST", body: {} });
      toast("Відео додано в чергу оптимізації.");
    } else if (action === "cancel") {
      await api(`media/${id}/cancel`, { method: "POST" });
    } else if (action === "start") {
      if (
        !confirm(
          "Почати передачу на YouTube? Якщо у Studio ввімкнено автозапуск, ефір може стати публічним.",
        )
      )
        return;
      await api(`streams/${id}/start`, { method: "POST" });
    } else if (action === "stop") {
      if (!confirm("Зупинити передачу цієї трансляції?")) return;
      await api(`streams/${id}/stop`, { method: "POST" });
    } else if (action === "delete-stream") {
      if (!confirm("Видалити налаштування цієї трансляції? Відео залишиться."))
        return;
      await api("streams/" + id, { method: "DELETE" });
    }
    await refresh();
  } catch (error) {
    toast(error.message);
  }
});
window.addEventListener("hashchange", navigate);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refresh();
});
window.addEventListener("beforeunload", (e) => {
  if (uploading) {
    e.preventDefault();
    e.returnValue = "";
  }
});
navigate();
refresh();
timer = setInterval(refresh, 5000);

let previewId='',previewTimer=null,previewGeneration=0;
const previewAudio = new SeamlessPreviewAudio($('#preview-player'));
function clearPlayer(){
  previewAudio.clear();
  const player=$('#preview-player');player.pause();player.removeAttribute('src');player.load();player.hidden=true;
}
async function preparePreview(generation){
  if(generation!==previewGeneration || !$('#preview-dialog').open)return;
  try {
    const result=await api(`media/${previewId}/preview`,{method:'POST'});
    if(generation!==previewGeneration)return;
    if(result.status==='ready') {
      $('#preview-loading').hidden=true;
      const player=$('#preview-player');player.hidden=false;player.src=`media/${previewId}/preview`;
      if(result.audio_url)previewAudio.load(result.audio_url);
      player.loop=true;player.load();player.play().catch(()=>{});
    } else if(result.status==='error') {
      $('#preview-loading').hidden=true;
      $('#preview-error').textContent=result.error||'Не вдалося підготувати сумісний перегляд. Спробуй вихідну роздільність.';
    } else {
      $('#preview-progress').value=result.progress||0;
      $('#preview-status').textContent=result.status==='queued'?'Перегляд у черзі. Дочекайся завершення поточної обробки.':`Готуємо сумісний перегляд… ${Math.round(result.progress||0)}%`;
      previewTimer=setTimeout(()=>preparePreview(generation),2000);
    }
  } catch(error){
    if(generation!==previewGeneration)return;
    $('#preview-error').textContent=error.message;
    $('#preview-loading').hidden=true;
  }
}
function selectPreviewQuality(){
  clearTimeout(previewTimer);const generation=++previewGeneration;clearPlayer();
  $('#preview-error').textContent='';
  if($('#preview-quality').value==='original') {
    $('#preview-loading').hidden=true;
    const player=$('#preview-player');player.hidden=false;player.src=`media/${previewId}/watch`;
    player.loop=true;player.load();player.play().catch(()=>{});
  } else {
    $('#preview-loading').hidden=false;
    $('#preview-progress').value=0;
    $('#preview-status').textContent='Готуємо сумісний перегляд…';
    preparePreview(generation);
  }
}
function openPreview(id){
  previewAudio.unlock();
  previewId=id;$('#preview-quality').value='compatible';
  $('#preview-title').textContent=data.media.find(v=>v.id===id)?.name||'Перегляд відео';
  $('#preview-dialog').showModal();selectPreviewQuality();
}
$('#preview-dialog').addEventListener('close',()=>{clearTimeout(previewTimer);previewGeneration++;clearPlayer();previewId='';});
$('#preview-quality').addEventListener('change',selectPreviewQuality);
$('#preview-player').addEventListener('error',()=>{
  if($('#preview-player').getAttribute('src'))$('#preview-error').textContent='Браузер не відтворює цей формат. Обери сумісний перегляд 720p.';
});
$('#traffic-limit-open').onclick=()=>$('#settings-open').click();
$('#network-limit-open').onclick=async()=>{
  try {
    await api('network/probe',{method:'POST'});
    toast('Замір заплановано. Він почнеться при низькому навантаженні.');
    await refresh();
  } catch(error){toast(error.message);}
};
