import { openPlayer, closePlayer } from "./player.js";

const $ = (id) => document.getElementById(id);
let timer = null;

export async function api(path, options) {
  const r = await fetch(path, options);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : `Fehler ${r.status}`);
  return body;
}

function el(tag, props = {}, ...children) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children);
  return e;
}

const post = (path, body) => api(path, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}),
});

const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

function statusText(song, stages) {
  if (song.status === "queued") return "Wartet, bis der vorige Song fertig ist …";
  if (song.status === "running") {
    const i = stages.findIndex((s) => song.steps?.[s.name]?.status === "running");
    return i < 0 ? "Läuft …" : `Schritt ${i + 1} von ${stages.length}`;
  }
  if (song.status === "error") return `Fehler: ${song.error}`;
  if (song.status === "interrupted") return "Unterbrochen";
  return song.channel ?? "";
}

const WHAT = {
  download: "Bild und Ton holen",
  beats: "Schläge und Taktanfänge",
  transcribe: "Bassspur in Noten umwandeln",
  mux: "Video mit allen Tonspuren",
};

// „?“ neben dem Namen eines Schritts: Erklärung der Auswahl, auf Klick ein- und ausblendbar
function hint(label, before, options, after) {
  const text = el("div", { className: "hint", hidden: true },
    ...before.map((t) => el("p", { textContent: t })),
    el("ul", {}, ...options.map((o) => el("li", { textContent: o.hint }))),
    el("p", { textContent: after }));
  const button = el("button", { type: "button", className: "help", textContent: "?", onclick: () => {
    text.hidden = !text.hidden;
    button.setAttribute("aria-expanded", !text.hidden);
  } });
  button.setAttribute("aria-label", label);
  button.setAttribute("aria-expanded", "false");
  return [button, text];
}

function picker(options, chosen, label) {
  const select = el("select", { className: "model" }, ...options.map((o) => el("option", {
    value: o.name, selected: o.name === chosen, textContent: o.label })));
  select.setAttribute("aria-label", label);
  return select;
}

// Eine Karte pro Verarbeitungsschritt: Nummer, Name, Balken, Prozent/Zeit, was gerade passiert
function stepCard(stage, number, stages, restart, { models, methods, methodTip, hardware, separator, method }) {
  const bar = el("progress", { max: 1 });
  bar.setAttribute("aria-label", stage.label);
  const badge = el("span", { className: "badge", textContent: number });
  badge.setAttribute("aria-hidden", "true");
  const detail = el("small", { className: "detail" });
  const card = el("li", { className: "step" }, badge,
    el("div", { className: "head" }, el("span", { className: "name", textContent: stage.label }), el("span", { className: "value" })),
    bar, detail);
  const [help, text] = {
    separate: () => hint("Hinweis zu Dauer und Modellen", [hardware[0], "Erwartete Dauer für einen Song von 4 Minuten:"], models, hardware[1]),
    transcribe: () => hint("Hinweis zu den Arten der Notenerkennung", [], methods, methodTip),
  }[stage.name]?.() ?? [];
  if (help) {
    card.querySelector(".name").after(help);
    card.append(text);
  }
  const splits = (name) => models.find((m) => m.name === name)?.splits ?? "";
  let what = stage.name === "separate" ? splits(separator) : WHAT[stage.name] ?? "", after = "", choice = null;
  if (restart) {
    const names = stage.affects.map((n) => stages.find((s) => s.name === n).label);
    after = names.length ? ` · danach neu: ${names.join(", ")}` : " · sonst ändert sich nichts";
    const button = el("button", { textContent: "Ab hier neu", onclick: () => restart(stage.name, choice && { [stage.name === "separate" ? "model" : "method"]: choice.value }) });
    button.setAttribute("aria-label", `Ab „${stage.label}“ neu berechnen`);
    // zeigen, welche Karten mitlaufen
    const show = (on) => [...card.parentElement.children].forEach((c, i) =>
      c.classList.toggle("hit", on && (c === card || stage.affects.includes(stages[i].name))));
    for (const [type, on] of [["mouseenter", true], ["mouseleave", false], ["focus", true], ["blur", false]])
      button.addEventListener(type, () => show(on));
    if (stage.name === "separate") {
      choice = picker(models, separator, "Modell zum Trennen");
      choice.addEventListener("change", () => { what = splits(choice.value); detail.textContent = what + after; });
    }
    if (stage.name === "transcribe") choice = picker(methods, method, "Art der Notenerkennung");
    if (choice) card.append(choice);
    card.append(button);
  }
  card.update = (step = { status: "waiting" }) => {
    card.dataset.status = step.status;
    const finished = ["done", "cached"].includes(step.status);
    badge.textContent = finished ? "✓" : step.status === "error" ? "!" : number;
    bar.hidden = !["running", "error"].includes(step.status);
    if (step.status === "running" && step.fraction == null) bar.removeAttribute("value");
    else bar.value = finished ? 1 : step.fraction ?? 0;
    const time = step.seconds == null ? "" : clock(step.seconds);
    card.querySelector(".value").textContent = {
      waiting: "offen", outdated: "veraltet", cached: "fertig", done: `fertig · ${time}`, error: "Fehler",
      running: step.fraction == null ? time : `${Math.round(step.fraction * 100)} % · ${time}`,
    }[step.status];
    detail.textContent = (step.status === "running" && step.detail) || what + after;
  };
  return card;
}

const rows = new Map();   // Video-ID -> Listeneintrag; bleibt stehen, damit Balken nicht flackern

function songRow(s, { stages, models, methods, method_tip: methodTip, hardware }) {
  const key = [s.separator, s.method, s.status, s.title, s.outdated, s.error].join("|");
  let li = rows.get(s.id);
  if (li?.key !== key) {
    const active = ["queued", "running"].includes(s.status);
    const title = s.playable ? el("a", { href: `#${s.id}`, textContent: s.title }) : el("span", { textContent: s.title });
    const info = el("div", { className: "info" }, title, el("small", { className: "status" }),
      ...(s.url ? [el("small", {}, el("a", { href: s.url, target: "_blank", rel: "noopener", textContent: "YouTube ↗" }))] : []));
    const actions = el("div", { className: "actions" });
    const image = el("img", { src: s.url ? `https://i.ytimg.com/vi/${s.id}/mqdefault.jpg` : `/media/${s.id}/cover.jpg?${s.status}`, alt: "", loading: "lazy" });
    // Bild öffnet den Song wie der Titel; für Tastatur und Vorleser reicht der Titel
    const cover = s.playable ? el("a", { href: `#${s.id}`, className: "cover", tabIndex: -1, ariaHidden: "true" }, image) : image;
    li = el("li", { className: "song" }, dragHandle(s), cover, info, actions);
    li.id = `song-${s.id}`;
    li.key = key;
    const again = (start, choice) => run(() => post(`/api/songs/${s.id}/refresh?${new URLSearchParams({ ...(start && { start }), ...choice })}`));
    li.steps = stages.map((stage, i) => [stage.name, stepCard(stage, i + 1, stages, active ? null : again, { models, methods, methodTip, hardware, separator: s.separator, method: s.method })]);
    const panel = el("ol", { className: "steps", hidden: !active && s.status !== "error" }, ...li.steps.map(([, card]) => card));
    if (["error", "interrupted"].includes(s.status) || s.outdated) {
      const label = s.status === "error" ? "Nochmal" : s.outdated ? "Neu analysieren" : "Fortsetzen";
      actions.append(el("button", { textContent: label, onclick: () => again() }));
    }
    if (!active) {
      const toggle = el("button", { textContent: "Schritte", onclick: () => {
        panel.hidden = !panel.hidden;
        toggle.setAttribute("aria-expanded", !panel.hidden);
      } });
      toggle.setAttribute("aria-expanded", !panel.hidden);
      actions.append(toggle);
    }
    if (s.status !== "running") {
      const button = el("button", { textContent: "Löschen", className: "delete", onclick: () => remove(s) });
      button.setAttribute("aria-label", `${s.title} löschen`);
      actions.append(button);
    }
    li.append(panel);
    rows.set(s.id, li);
  }
  li.querySelector(".status").textContent = statusText(s, stages);
  li.steps.forEach(([name, card]) => card.update(s.steps?.[name]));
  return li;
}

/** Rückfrage im Stil der App; true nur bei Klick auf den Aktionsknopf (Esc und Klick daneben brechen ab). */
export function ask({ title, name, text, action }) {
  const dialog = $("ask");
  $("askTitle").textContent = title;
  $("askName").textContent = name;
  $("askText").textContent = text;
  $("askYes").textContent = action;
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((done) => dialog.addEventListener("close", () => done(dialog.returnValue === "yes"), { once: true }));
}
$("ask").addEventListener("click", (e) => { if (e.target === $("ask")) $("ask").close(); });

async function remove(song) {
  if (!await ask({ title: "Song löschen?", name: song.title, action: "Löschen",
    text: song.url ? "Video, Tonspuren, Tabs und Marker werden entfernt. Zum Üben müsste das Video neu geladen und analysiert werden."
      : "Tonspuren, Tabs und Marker werden entfernt. Deine eigene Datei auf dem Gerät bleibt, wo sie ist." })) return;
  run(async () => {
    await api(`/api/songs/${song.id}`, { method: "DELETE" });
    localStorage.removeItem(`song:${song.id}`);
    rows.delete(song.id);
  });
}

// ---------- Verknüpfung auf dem Windows-Desktop; der Server sagt, ob das hier geht ----------
api("/api/shortcut").then(({ possible }) => { $("shortcut").hidden = !possible; }).catch(() => {});
$("shortcut").querySelector("button").addEventListener("click", async (e) => {
  const button = e.currentTarget, note = $("shortcut").querySelector("span");
  button.disabled = true;
  note.textContent = "";
  try {
    await post("/api/shortcut");
    note.textContent = "Liegt auf dem Desktop. Du kannst sie in jeden Windows-Ordner verschieben.";
  } catch (err) {
    note.textContent = err.message;
  }
  button.disabled = false;
});

// ---------- Reihenfolge ändern: am Griff ziehen (Maus und Finger) oder Pfeiltasten ----------
let dragging = null, moves = 0;   // moves zählt Änderungen, damit eine ältere Serverantwort sie nicht zurückdreht
function saveOrder() {
  moves++;
  const ids = [...$("songs").children].map((li) => li.id.slice(5));
  run(() => api("/api/order", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(ids) }));
}
function dragHandle(song) {
  const handle = el("button", { className: "handle", textContent: "⠿", title: "Ziehen, um die Reihenfolge zu ändern" });
  handle.setAttribute("aria-label", `${song.title} verschieben: ziehen oder Pfeiltasten hoch und runter`);
  handle.addEventListener("keydown", (e) => {
    const li = handle.closest("li"), up = e.key === "ArrowUp";
    const other = up ? li.previousElementSibling : e.key === "ArrowDown" ? li.nextElementSibling : null;
    if (!other) return;
    e.preventDefault();
    if (up) li.after(other); else li.before(other);
    saveOrder();
  });
  handle.addEventListener("pointerdown", (e) => {
    if (e.button || dragging) return;
    e.preventDefault();
    const li = dragging = handle.closest("li"), before = [...$("songs").children];
    const grip = e.pageY - li.offsetTop;
    let y = e.clientY, frame = 0;
    handle.setPointerCapture(e.pointerId);
    li.classList.add("dragging");
    // Die Nachbarn wandern um den gezogenen Eintrag herum; er selbst bleibt im Dokument, sonst reißt der Zug ab
    const follow = () => {
      if (y < 60) scrollBy(0, -8); else if (y > innerHeight - 60) scrollBy(0, 8);   // am Rand mitscrollen
      const top = y + scrollY - grip, middle = top + li.offsetHeight / 2;
      const center = (x) => x.offsetTop + x.offsetHeight / 2;
      while (li.previousElementSibling && middle < center(li.previousElementSibling)) li.after(li.previousElementSibling);
      while (li.nextElementSibling && middle > center(li.nextElementSibling)) li.before(li.nextElementSibling);
      li.style.transform = `translateY(${top - li.offsetTop}px)`;
      frame = requestAnimationFrame(follow);
    };
    const move = (ev) => { y = ev.clientY; };
    const end = (ev) => {
      if (ev.type === "pointerup") { y = ev.clientY; cancelAnimationFrame(frame); follow(); }
      cancelAnimationFrame(frame);
      ["pointermove", "pointerup", "pointercancel"].forEach((t, i) => handle.removeEventListener(t, i ? end : move));
      li.classList.remove("dragging");
      li.style.transform = "";
      dragging = null;
      if (before.some((x, i) => x !== $("songs").children[i])) saveOrder();
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", end);
    handle.addEventListener("pointercancel", end);
    follow();
  });
  return handle;
}

async function refresh() {
  clearTimeout(timer);
  const asked = moves;
  let busy = false;
  try {
    const { songs, ...setup } = await api("/api/songs");
    busy = songs.some((s) => ["queued", "running"].includes(s.status));
    const list = dragging || asked !== moves ? null : songs.map((s) => songRow(s, setup));
    const now = [...$("songs").children];
    if (list && (list.length !== now.length || list.some((li, i) => li !== now[i]))) $("songs").replaceChildren(...list);
  } catch (e) {
    $("message").textContent = e.message;
  }
  clearTimeout(timer);
  if (!$("home").hidden) timer = setTimeout(refresh, busy ? 500 : 15000);
}

async function run(action) {
  $("message").textContent = "";
  try {
    const result = await action();
    await refresh();
    return result;
  } catch (e) {
    $("message").textContent = e.message;
  }
}

$("add").addEventListener("submit", async (event) => {
  event.preventDefault();
  const song = await run(() => post("/api/songs", { url: $("url").value }));
  if (!song) return;
  $("url").value = "";
  if (song.status === "ready") location.hash = song.id;
});

// ---------- Eigene Dateien: auswählen oder auf die Seite ziehen ----------
let sending = false;
async function addFiles(files) {
  if (!files.length || sending) return;
  sending = $("pick").disabled = true;
  const failed = [];
  let last = null;
  for (const file of files) {
    $("message").textContent = `„${file.name}“ wird übertragen …`;
    try {
      last = await api(`/api/files?name=${encodeURIComponent(file.name)}`, { method: "POST", body: file });
    } catch (e) {
      failed.push(`${file.name}: ${e.message}`);
    }
    await refresh();
  }
  $("message").textContent = failed.join(" · ");
  sending = $("pick").disabled = false;
  if (files.length === 1 && last?.status === "ready") location.hash = last.id;
}
$("pick").addEventListener("click", () => $("files").click());
$("files").addEventListener("change", () => { const files = [...$("files").files]; $("files").value = ""; addFiles(files); });
const hasFiles = (e) => e.dataTransfer?.types.includes("Files");
addEventListener("dragover", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();   // sonst öffnet der Browser die Datei selbst
  document.body.classList.toggle("drop", !$("home").hidden);
});
addEventListener("dragleave", (e) => { if (!e.relatedTarget) document.body.classList.remove("drop"); });
addEventListener("drop", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();
  document.body.classList.remove("drop");
  if (!$("home").hidden) addFiles([...e.dataTransfer.files]);
});

// ---------- Neue Version ----------
let loaded = null;     // Stand der Oberfläche, mit dem diese Seite geladen wurde
let needsRestart = false, updating = false;
async function checkUpdate() {
  if (updating || document.hidden) return;
  try {
    const now = await api("/api/update");
    loaded ??= now.web;
    needsRestart = now.restart;
    if (updating) return;
    $("update").hidden = !now.restart && now.web === loaded;
    $("update").firstElementChild.textContent = "Neue Version vorhanden.";
  } catch { /* Server gerade nicht da: beim nächsten Mal */ }
}
$("update").querySelector("button").addEventListener("click", async () => {
  if (!needsRestart) return location.reload();
  const [text, button] = $("update").children;
  updating = button.disabled = true;
  text.textContent = "Server startet neu …";
  try {
    const { boot } = await api("/api/restart", { method: "PUT" });
    for (let i = 0; i < 120; i++) {
      await new Promise((done) => setTimeout(done, 500));
      const now = await api("/api/update").catch(() => null);
      if (now && now.boot !== boot) return location.reload();
    }
    text.textContent = "Der Server meldet sich nicht. Bitte im Terminal nachsehen.";
  } catch (e) {
    text.textContent = e.message;
  }
  updating = button.disabled = false;
});
setInterval(checkUpdate, 10000);
document.addEventListener("visibilitychange", checkUpdate);
checkUpdate();

// ---------- Hell / Dunkel ----------
function showTheme() {
  applyTheme();
  const dark = document.documentElement.dataset.theme === "dark";
  $("theme").title = dark ? "Helle Ansicht" : "Dunkle Ansicht";
  $("theme").setAttribute("aria-label", $("theme").title);
}
$("theme").addEventListener("click", () => {
  localStorage.setItem("theme", document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  showTheme();
});
system.addEventListener("change", showTheme);
showTheme();

function route() {
  const id = location.hash.slice(1);
  $("home").hidden = !!id;
  $("player").hidden = !id;
  closePlayer();
  if (id) { clearTimeout(timer); openPlayer(id); } else { document.title = "Bassislager"; refresh(); }
}
addEventListener("hashchange", route);
route();
