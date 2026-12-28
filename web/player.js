import { api, ask } from "./app.js";

const $ = (id) => document.getElementById(id);
const video = $("video");
let tab = null;       // alphaTab-API
const resets = document.querySelectorAll(".handReset");   // in der Leiste über den Tabs
let chosen = 0;       // Zahl der von Hand gesetzten Griffe
let allHeld = false, group = null;     // Taste A gedrückt; Noten, die zuletzt gemeinsam verschoben wurden
let selected = null, noteBeats = [];   // im Griffmodus gewählte Note; alphaTab-Beat je Note
let proposal = [];   // Takte, für die „Überall so greifen“ angeboten wird
let notes = [], places = new Map();   // Noten vom Server; alphaTab-Note -> Nummer darin
let bars = [];        // [{time, beats}]
let songId = null;
let session = 0;      // zählt jedes Öffnen/Schließen, damit späte Antworten verfallen
let settings = {};    // pro Song gemerkt: tuning, shift, a, b
let audio = null;     // Web-Audio-Graph, entsteht beim ersten Start (braucht einen Klick)
let counting = null;
let frame = 0;
let mark = { a: null, b: null };   // Loop-Marker 1 und 2 als Taktnummern ab 0 (b einschließlich)
let pressed = null;   // Note, auf der die Maus gedrückt wurde

// ---------- Ton: Kanal 0 = Bass, danach der Rest (play.mp4) oder die einzelnen Instrumente (stems.mp4) ----------
const NAMES = { drums: "Schlagzeug", vocals: "Gesang", other: "Übrige", guitar: "Gitarre", piano: "Klavier" };
let by = 0;             // geladene Tonart in Halbtönen; settings.by ist die gewünschte
let instruments = [];   // [{name, channel}] des offenen Songs
function ensureAudio() {
  if (!audio) {
    const ctx = new AudioContext();
    const split = ctx.createChannelSplitter(8);
    const bass = ctx.createGain(), rest = ctx.createGain();
    ctx.createMediaElementSource(video).connect(split);
    const even = ctx.createDynamicsCompressor();   // leise Stellen anheben; gleicht den Pegel selbst wieder aus
    even.threshold.value = -40; even.knee.value = 10; even.ratio.value = 4;
    even.attack.value = 0.01; even.release.value = 0.3;
    bass.connect(ctx.destination); rest.connect(ctx.destination);
    audio = { ctx, split, bass, rest, even, parts: [] };
    evenOut();
    wire();
  }
  return audio.ctx.resume();
}
/** Bass direkt oder über den Ausgleich leiten. */
function evenOut() {
  if (!audio) return;
  const { split, even, bass } = audio;
  if (audio.path) { split.disconnect(audio.path, 0); if (audio.path === even) even.disconnect(); }
  audio.path = view.evenBass ? even : bass;
  split.connect(audio.path, 0);
  if (view.evenBass) even.connect(bass);
}
/** Kanäle passend zur geladenen Datei auf den Rest-Regler legen. */
function wire() {
  if (!audio) return;
  audio.parts.forEach(({ gain, channel }) => { audio.split.disconnect(gain, channel); gain.disconnect(); });
  audio.parts = ($("single").checked ? instruments : [{ name: null, channel: 1 }]).map(({ name, channel }) => {
    const gain = audio.ctx.createGain();
    audio.split.connect(gain, channel);
    gain.connect(audio.rest);
    return { name, channel, gain };
  });
  applyVolume();
}
const level = (name) => settings.levels?.[name] ?? 1;
function applyVolume() {
  if (!audio) return;
  audio.parts.forEach(({ name, gain }) => { gain.gain.value = name ? level(name) : 1; });
  audio.bass.gain.value = +$("bass").value;
  audio.rest.gain.value = +$("rest").value;
}

function showInstruments() {
  const off = !$("single").checked;
  const shown = instruments.length ? instruments : ["drums", "vocals", "other"].map((name) => ({ name }));
  $("instruments").classList.toggle("off", off);
  $("instruments").replaceChildren(...shown.map(({ name }) => {
    const label = document.createElement("label"), input = document.createElement("input");
    Object.assign(input, { type: "range", min: 0, max: 1.5, step: 0.05, value: level(name), disabled: off });
    input.addEventListener("input", () => { save({ levels: { ...settings.levels, [name]: +input.value } }); applyVolume(); });
    label.append(`${NAMES[name] ?? name[0].toUpperCase() + name.slice(1)} `, input);
    return label;
  }));
}
/** Zwischen Gesamt-Rest und Einzelinstrumenten wechseln, ohne die Stelle zu verlieren. */
function loadMedia(time = 0, playing = false) {
  video.src = `/media/${songId}/${$("single").checked ? "stems" : "play"}.mp4?by=${by}`;
  if (time) video.currentTime = time;
  wire();
  showInstruments();
  if (playing) video.play().catch((e) => { if (e.name !== "AbortError") $("playerMessage").textContent = e.message; });
}

// ---------- Takte ----------
function barAt(time) {
  let i = 0;
  while (i + 1 < bars.length && bars[i + 1].time <= time + 0.01) i++;
  return i;
}
const barStart = (i) => bars[i].time;
const barEnd = (i) => bars[i + 1]?.time ?? video.duration;

function loopRange() {
  if (!$("loop").checked || mark.a == null || mark.b == null || !bars.length) return null;
  return { start: barStart(mark.a), end: barEnd(mark.b) };
}

// ---------- Loop-Marker ----------
function setMarks(a, b, loop) {
  mark = { a, b };
  $("from").value = a == null ? "" : a + 1;
  $("to").value = b == null ? "" : b + 1;
  $("loop").checked = loop && a != null && b != null;
  save({ a, b });
  drawMarks();
}
/** Taste 1 / 2: Marker auf den aktuellen Takt setzen; ist er schon gesetzt, löschen.
 *  Knapp daneben gedrückt zählt zum gemeinten Takt. */
function markHere(which) {
  if (!bars.length) return;
  let { a, b } = mark;
  const t = video.currentTime, slack = video.paused ? 0 : 0.25;
  if (which === 1) a = a == null ? barAt(t + slack) : null;
  else b = b == null ? barAt(Math.max(0, t - slack)) : null;
  if (a != null && b != null && b < a) [a, b] = [b, a];
  setMarks(a, b, true);
}
function typedMarks() {
  const read = (id) => ($(id).value === "" ? null : Math.min(bars.length, Math.max(1, Math.round(+$(id).value) || 1)) - 1);
  let a = read("from"), b = read("to");
  if (a != null && b != null && b < a) [a, b] = [b, a];
  setMarks(a, b, true);
}
function drawMarks() {
  for (const [id, bar, name] of [["mark1", mark.a, "Anfang"], ["mark2", mark.b, "Ende"]]) {
    $(id).setAttribute("aria-pressed", bar != null);
    $(id).title = bar == null ? `${name} auf den aktuellen Takt setzen (Taste ${id.at(-1)})`
      : `${name}: Takt ${bar + 1}. Nochmal drücken löscht (Taste ${id.at(-1)})`;
  }
  // Zeitleiste
  const at = (t) => `calc(8px + (100% - 16px) * ${t / (video.duration || 1)})`;
  const ready = bars.length && video.duration;
  const flag = (id, bar, time) => { $(id).hidden = !ready || bar == null; if (!$(id).hidden) $(id).style.left = at(time(bar)); };
  flag("flag1", mark.a, barStart);
  flag("flag2", mark.b, barEnd);
  const both = ready && mark.a != null && mark.b != null;
  $("region").hidden = !both;
  $("region").classList.toggle("off", !$("loop").checked);
  if (both) {
    const from = barStart(mark.a) / video.duration, to = barEnd(mark.b) / video.duration;
    $("region").style.left = at(barStart(mark.a));
    $("region").style.width = `calc((100% - 16px) * ${to - from})`;
  }
  // Tabs: Takte einfärben und Fähnchen setzen
  let layer = document.getElementById("marks");
  if (!layer) { layer = document.createElement("div"); layer.id = "marks"; $("tab").append(layer); }
  layer.replaceChildren();
  layer.classList.toggle("off", !$("loop").checked);
  const lookup = tab?.boundsLookup ?? tab?.renderer?.boundsLookup;
  if (!lookup) return;
  const box = (bar, className, text = "") => {
    const r = lookup.findMasterBarByIndex(bar)?.visualBounds;
    if (!r) return;
    const e = document.createElement("div");
    e.className = className; e.textContent = text;
    const right = className.includes("end");
    Object.assign(e.style, { left: `${right ? r.x + r.w : r.x}px`, top: `${r.y}px`, height: `${r.h}px`, ...(text ? {} : { width: `${r.w}px` }) });
    layer.append(e);
  };
  for (const i of proposal) box(i, "same");
  // Rahmen um die im Griffmodus gewählte Note, bei „Beides“ in beiden Systemen
  const beat = editing && noteBeats[selectedIndex()];
  $("player").classList.toggle("chosen", !!beat);
  const frame = (target, className) => {
    for (const { noteHeadBounds: r } of (lookup.findBeats(target) ?? []).flatMap((x) => x.notes ?? [])) {
      const e = document.createElement("div");
      e.className = className;
      Object.assign(e.style, { left: `${r.x - 5}px`, top: `${r.y - 4}px`, width: `${r.w + 10}px`, height: `${r.h + 8}px` });
      layer.append(e);
    }
  };
  if (beat && allHeld) for (const i of alike(selectedIndex())) frame(noteBeats[i], "alike");
  if (beat) frame(beat, "chosen");
  if (mark.a != null && mark.b != null) for (let i = mark.a; i <= mark.b; i++) box(i, "shade");
  if (mark.a != null) box(mark.a, "edge start", "1");
  if (mark.b != null) box(mark.b, "edge end", "2");
}

// ---------- Springen ----------
/** Außerhalb des Loops zu springen schaltet ihn ab, die Marker bleiben. */
function jump(time) {
  const loop = loopRange();
  if (loop && (time < loop.start - 0.05 || time >= loop.end)) { $("loop").checked = false; drawMarks(); }
  video.currentTime = Math.max(0, time);
  showTime(time);
}
function beatTime(beat) {
  const i = beat.voice.bar.index, length = beat.voice.bar.masterBar.calculateDuration();
  return barStart(i) + (barEnd(i) - barStart(i)) * Math.min(1, beat.playbackStart / length);
}
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
function showTime(time = video.currentTime) {
  $("seek").value = time;
  $("now").textContent = clock(time);
  $("seek").setAttribute("aria-valuetext", bars.length ? `${clock(time)}, Takt ${barAt(time) + 1}` : clock(time));
}

// ---------- Start / Pause / Einzähler ----------
function stopCounting() {
  if (!counting) return;
  clearTimeout(counting.timer);
  counting.clicks.forEach((o) => o.stop());
  counting = null;
}
async function start() {
  await ensureAudio();
  const loop = loopRange();
  if (loop && (video.currentTime < loop.start - 0.05 || video.currentTime >= loop.end)) video.currentTime = loop.start;
  if (!$("countin").checked || !bars.length) return video.play();

  const i = barAt(video.currentTime), n = bars[i].beats;
  const next = bars[i + 1]?.time ?? bars[i].time + n * 0.5;
  const beat = (next - bars[i].time) / n / video.playbackRate;
  const t0 = audio.ctx.currentTime + 0.05;
  const clicks = Array.from({ length: n }, (_, k) => {
    const osc = audio.ctx.createOscillator(), gain = audio.ctx.createGain(), t = t0 + k * beat;
    osc.frequency.value = k ? 1000 : 1500;
    gain.gain.setValueAtTime(0.4, t);
    gain.gain.exponentialRampToValueAtTime(0.001, t + 0.06);
    osc.connect(gain).connect(audio.ctx.destination);
    osc.start(t); osc.stop(t + 0.07);
    return osc;
  });
  counting = { clicks, timer: setTimeout(() => { counting = null; video.play(); }, (0.05 + n * beat) * 1000) };
  label();
}
function toggle() {
  if (counting) { stopCounting(); label(); }
  else if (video.paused) start().catch((e) => { $("playerMessage").textContent = e.message; });
  else video.pause();
}
function label() { $("play").textContent = counting || !video.paused ? "Pause" : "Start"; }

// ---------- alphaTab folgt dem Video ----------
const output = () => tab?.player?.output;
const pushPosition = () => output()?.updatePosition?.(video.currentTime * 1000);

function tick() {
  const loop = loopRange();
  if (loop && !video.seeking && (video.currentTime >= loop.end || video.currentTime < loop.start - 0.3)) video.currentTime = loop.start;
  pushPosition();
  showTime();
  frame = video.paused ? 0 : requestAnimationFrame(tick);
}
video.addEventListener("play", () => { tab?.play(); cancelAnimationFrame(frame); tick(); label(); });
video.addEventListener("pause", () => { tab?.pause(); label(); });
video.addEventListener("seeked", () => { pushPosition(); if (!video.paused) tab?.play(); });
video.addEventListener("loadedmetadata", () => {
  $("seek").max = video.duration;
  $("total").textContent = clock(video.duration);
  showTime(); drawMarks();
});
// Klick: Start/Pause, Doppelklick: Vollbild. Kurz warten, damit der Doppelklick die Wiedergabe nicht unterbricht.
let clicked = null;
video.addEventListener("click", () => {
  if (!clicked) { clicked = setTimeout(() => { clicked = null; if (songId) toggle(); }, 280); return; }
  clearTimeout(clicked);
  clicked = null;
  if (document.fullscreenElement) document.exitFullscreen();
  else if (video.requestFullscreen) video.requestFullscreen().catch((e) => { $("playerMessage").textContent = `Vollbild geht nicht: ${e.message}`; });
  else video.webkitEnterFullscreen?.();   // iPhone
});

// Das Video führt, alphaTab folgt nur: eigene Sprünge, Starts und Stopps von alphaTab ignorieren
const handler = {
  get backingTrackDuration() { return (video.duration || 0) * 1000; },
  get playbackRate() { return video.playbackRate; },
  set playbackRate(_) {},
  get masterVolume() { return 1; },
  set masterVolume(_) {},
  seekTo() {}, play() {}, pause() {},
};

// ---------- Stimmung: MIDI-Töne der Leersaiten, tiefste zuerst ----------
const STANDARD = { 4: [28, 33, 38, 43], 5: [23, 28, 33, 38, 43] };
const PRESETS = {
  4: [["Standard", 0, 0, 0, 0], ["Drop D", -2, 0, 0, 0], ["½ Ton tiefer", -1, -1, -1, -1], ["1 Ton tiefer", -2, -2, -2, -2],
    ["Drop C", -4, -2, -2, -2], ["BEAD", -5, -5, -5, -5]],
  5: [["Standard", 0, 0, 0, 0, 0], ["Drop A", -2, 0, 0, 0, 0], ["½ Ton tiefer", -1, -1, -1, -1, -1], ["1 Ton tiefer", -2, -2, -2, -2, -2]],
};
const NOTES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];
function showTuning() {
  const now = settings.tuning, standard = STANDARD[now.length];
  $("strings").value = now.length;
  const presets = PRESETS[now.length].map(([name, ...d]) => new Option(name, String(standard.map((p, i) => p + d[i]))));
  if (!presets.some((o) => o.value === String(now))) presets.push(new Option("Eigene", String(now)));
  $("preset").replaceChildren(...presets);
  $("preset").value = String(now);
  if ($("tuning").children.length !== now.length) {
    $("tuning").replaceChildren(...standard.map((p, i) => {
      const select = document.createElement("select");   // 7 Halbtöne tiefer bis 4 höher: jeder Ton genau einmal
      select.append(...Array.from({ length: 12 }, (_, k) => new Option(NOTES[(p + 4 - k) % 12], p + 4 - k)));
      select.setAttribute("aria-label", `Saite ${now.length - i}, normal ${NOTES[p % 12]}`);
      return select;
    }));
  }
  [...$("tuning").children].forEach((select, i) => {
    select.value = now[i];
    select.classList.toggle("changed", now[i] !== standard[i]);
  });
}

// ---------- Transponieren: der Server rechnet die Tonart, bis dahin läuft die bisherige weiter ----------
let waiting = null;
function showBy(text = "Transponieren", fraction) {   // fraction: undefined = fertig, null = noch unbekannt
  $("byBar").hidden = fraction === undefined;
  if (fraction == null) $("byBar").removeAttribute("value"); else $("byBar").value = fraction;
  const n = settings.by;
  $("by").hidden = !n;
  $("by").textContent = `${n > 0 ? "+" : "−"}${Math.abs(n)}`;
  $("by").title = `${Math.abs(n)} ${Math.abs(n) === 1 ? "Halbton" : "Halbtöne"} ${n > 0 ? "höher" : "tiefer"}. Klick: Originaltonart`;
  $("by").setAttribute("aria-label", $("by").title);
  $("byDown").disabled = n <= -12;
  $("byUp").disabled = n >= 12;
  $("byLabel").textContent = text;
  $("midi").href = `/api/songs/${songId}/bass.mid?by=${n}&detail=${settings.detail}`;
}
function setBy(n) {
  save({ by: n });
  if (n === by) showBy(); else showBy("Startet …", null);
  $("playerMessage").textContent = "";
  clearTimeout(waiting);
  if (n !== by) waiting = setTimeout(transpose, n ? 700 : 0);   // mehrere Klicks zusammenfassen
}
async function transpose() {
  const mine = session, want = settings.by, url = `/api/songs/${songId}/transpose?by=${want}`;
  const current = () => mine === session && want === settings.by;
  try {
    let job = await api(url, { method: "POST" });
    while (current() && job.status === "running") {
      showBy(job.left == null ? "Startet …" : job.left < 60 ? `Noch ${job.left} s` : `Noch ${clock(job.left)} min`, job.fraction ?? null);
      await new Promise((done) => setTimeout(done, 500));
      job = await api(url);
    }
    if (!current()) return;
    if (job.status !== "ready") throw new Error(job.error ?? "Transponieren hat nicht geklappt.");
    by = want;
    showBy();
    loadMedia(video.currentTime, !video.paused);
    await loadTab();
  } catch (e) {
    if (!current()) return;
    save({ by });
    showBy();
    $("playerMessage").textContent = e.message;
  }
}

// ---------- Griffe von Hand: Klick auf eine Note setzt sie auf die nächste Saite ----------
let editing = false, edits = 0, saving = Promise.resolve();
function setEditing(on) {
  editing = on;
  if (on && view.staff === "score") document.querySelector("input[name=staff][value=both]").click();   // ohne Tabs sähe man nichts
  $("handBar").hidden = !on;
  $("hand").setAttribute("aria-pressed", on);
  source = before = selected = group = null;
  if (on && document.activeElement?.matches("input, select")) document.activeElement.blur();   // sonst bekäme der Regler die Pfeiltasten
  showHand();
  $("player").classList.toggle("editing", on);
}
/** Noten nummerieren wie der Server und die eigenen einfärben. */
function indexNotes(score) {
  places = new Map();
  const { NoteStyle, NoteSubElement, Color } = window.alphaTab.model;
  let i = 0;
  noteBeats = [];
  for (const bar of score.tracks[0].staves[0].bars) for (const beat of bar.voices[0].beats) for (const note of beat.notes) {
    if (!note.isTieDestination) { i++; noteBeats.push(beat); }
    places.set(note.id, i - 1);
    if (!notes[i - 1]?.own) continue;
    note.style = new NoteStyle();
    note.style.colors.set(NoteSubElement.GuitarTabFretNumber, new Color(0xa8, 0x5a, 0x10));
  }
}
const HINT = matchMedia("(hover:none)").matches ? "Note antippen: Sie wechselt auf die nächste Saite."
  : "Note anklicken oder mit ← → wählen, mit ↑ ↓ (oder Klick) die Saite wechseln. Dabei A halten: alle gleichen Noten.";
let source = null, before = null;   // zuletzt geänderter Takt; Griffe vor „Überall so greifen“
/** Takte mit fast derselben Phrase: mindestens 60 % gleiche Töne an gleicher Stelle, denn die Erkennung schwankt.
    Liefert nur Noten, die dort noch anders gegriffen sind. */
function samePhrase() {
  const wanted = new Map(notes.filter((n) => n.bar === source).map((n) => [`${n.at}:${n.pitch}`, n]));
  const others = Map.groupBy ? Map.groupBy(notes, (n) => n.bar) : notes.reduce((m, n) => m.set(n.bar, [...(m.get(n.bar) ?? []), n]), new Map());
  const changes = [], where = [];
  for (const [bar, list] of others) {
    if (bar === source || bars[bar].beats !== bars[source].beats) continue;
    const pairs = list.map((n) => [n, wanted.get(`${n.at}:${n.pitch}`)]).filter(([, like]) => like);
    if (pairs.length / (wanted.size + list.length - pairs.length) < 0.6) continue;
    const differ = pairs.filter(([n, like]) => n.string !== like.string);
    if (!differ.length) continue;
    where.push(bar);
    changes.push(...differ.map(([n, like]) => ({ time: n.time, pitch: n.pitch, string: like.string })));
  }
  return { changes, where };
}
function showHand(text) {
  const { where } = editing && source != null && bars[source] ? samePhrase() : { where: [] };
  proposal = where;
  $("handSame").hidden = !where.length;
  $("handUndo").hidden = !before;
  $("handText").textContent = text ?? (where.length ? `Takt ${source + 1} kommt ähnlich noch ${where.length}-mal vor (grün markiert).` : HINT);
  drawMarks();
}
/** Griffe speichern; schnelle Klicks zusammenfassen und erst nach dem letzten neu zeichnen. */
function sendFrets(list, replace, then) {
  const mine = session, mark = ++edits, url = `/api/songs/${songId}/frets${replace ? "?replace=true" : ""}`;
  saving = saving.then(() => api(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(list) }))
    .then(async (old) => {
      if (mine !== session) return;
      const text = then?.(old);
      if (mark === edits) { await loadTab(); showHand(text); }
    })
    .catch((e) => { if (mine === session) $("playerMessage").textContent = e.message; });
}
/** Gewählte Note merken und zeigen; pausiert wandert auch die Abspielposition mit, außer sie verließe den Loop. */
function selectNote(i) {
  const { time, pitch } = notes[i];
  selected = { time, pitch };
  drawMarks();
  const r = tab.renderer.boundsLookup?.findBeat(noteBeats[i])?.barBounds.masterBarBounds.visualBounds, view = $("scroll");
  const loop = loopRange(), at = beatTime(noteBeats[i]);
  if (video.paused && !(loop && (at < loop.start - 0.05 || at >= loop.end))) { stopCounting(); label(); jump(at); }
  if (r && (r.y < view.scrollTop || r.y + r.h > view.scrollTop + view.clientHeight)) view.scrollTop = Math.max(0, r.y - 40);
}
const selectedIndex = () => (selected ? notes.findIndex((n) => n.time === selected.time && n.pitch === selected.pitch) : -1);
function stepNote(by) {
  if (!notes.length) return;
  const here = selectedIndex();
  if (here >= 0) return selectNote(Math.max(0, Math.min(notes.length - 1, here + by)));
  const next = noteBeats.findIndex((beat) => beatTime(beat) >= video.currentTime - 0.05);   // erste Wahl: ab der Abspielposition
  selectNote(next < 0 ? notes.length - 1 : next);
}
/** Nummern aller Noten auf derselben Saite und demselben Bund. Beim Weiterschalten bleibt es bei der ersten Auswahl,
    sonst kämen unterwegs Noten dazu, die schon auf der nächsten Saite lagen. */
function alike(i) {
  const id = (n) => `${n.time}:${n.pitch}`;
  if (group?.key === id(notes[i])) return notes.flatMap((n, k) => (group.members.has(id(n)) ? [k] : []));
  return notes.flatMap((n, k) => (n.pitch === notes[i].pitch && n.string === notes[i].string ? [k] : []));
}
function turnAlike(i, string) {
  const list = alike(i).map((k) => notes[k]), id = (n) => `${n.time}:${n.pitch}`;
  if (group?.key !== id(notes[i])) group = { key: id(notes[i]), members: new Set(list.map(id)), before: null };
  const mine = group;
  list.forEach((n) => { n.string = string; });
  source = before = null;
  sendFrets(list.map(({ time, pitch }) => ({ time, pitch, string })), false, (old) => {
    before = mine.before ??= old;   // Rückgängig führt vor den ersten Schritt zurück
    return list.length === 1 ? "Diese Note gibt es so nur einmal, sie ist verschoben." : `${list.length} gleiche Noten verschoben.`;
  });
}
/** by = 1: nächsttiefere Saite, -1: nächsthöhere; am Ende geht es auf der anderen Seite weiter. */
function turnString(i, by) {
  const note = notes[i];
  if (note.strings.length < 2) { $("playerMessage").textContent = "Dieser Ton geht nur auf dieser Saite."; return; }
  $("playerMessage").textContent = "";
  const string = note.strings[(note.strings.indexOf(note.string) + by + note.strings.length) % note.strings.length];
  if (allHeld) return turnAlike(i, string);
  group = null;
  note.string = string;
  source = note.bar;
  before = null;
  sendFrets([{ time: note.time, pitch: note.pitch, string: note.string }]);
}
$("handSame").addEventListener("click", () => {
  group = null;
  const { changes, where } = samePhrase();
  // den Mustertakt selbst mit festhalten, sonst könnte er sich mit der Automatik später ändern
  const own = notes.filter((n) => n.bar === source).map(({ time, pitch, string }) => ({ time, pitch, string }));
  if (changes.length) sendFrets([...own, ...changes], false, (old) => {
    before = old;
    return `In ${where.length} ${where.length === 1 ? "Takt" : "Takten"} übernommen.`;
  });
});
$("handUndo").addEventListener("click", () => sendFrets(before, true, () => { before = group = null; return "Rückgängig gemacht."; }));
// Druckansicht im A4-Format; „Als PDF speichern“ übernimmt der Druckdialog des Browsers
$("pdf").addEventListener("click", () => {
  if (!tab?.score) return;
  const open = window.open;
  let page = null;
  window.open = () => (page = open.call(window, "", "_blank", innerWidth < 700 ? "" : "width=900,height=900"));
  try {
    tab.print("190mm", { display: { scale: 0.85, layoutMode: window.alphaTab.LayoutMode.Page } });
    const style = page.document.createElement("style");
    style.textContent = "@page { size: A4; margin: 12mm 10mm; } body { margin: 0; background: #fff; }"
      + `[fill="#a85a10" i], [style*="a85a10" i] { fill: #000 !important; }`;
    page.document.head.append(style);
    $("playerMessage").textContent = "";
  } catch {
    $("playerMessage").textContent = page ? "Die Druckansicht hat nicht geklappt." : "Der Browser hat das Druckfenster blockiert. Bitte Pop-ups für diese Seite erlauben.";
  } finally {
    window.open = open;
  }
});
$("hand").addEventListener("click", () => setEditing(!editing));
$("handDone").addEventListener("click", () => setEditing(false));
resets.forEach((button) => button.addEventListener("click", async () => {
  if (!await ask({ title: "Eigene Griffe verwerfen?", name: $("title").textContent, action: "Verwerfen",
    text: `${chosen === 1 ? "Ein von Hand gesetzter Griff wird" : `Alle ${chosen} von Hand gesetzten Griffe in diesem Song werden`} gelöscht und wieder automatisch bestimmt. Das lässt sich nicht rückgängig machen.` })) return;
  await api(`/api/songs/${songId}/frets`, { method: "DELETE" }).catch((e) => { $("playerMessage").textContent = e.message; });
  source = before = null;
  await change({});
  showHand();
}));

async function loadTab() {
  const mine = session;
  const data = await api(`/api/songs/${songId}/tab?tuning=${settings.tuning}&shift=${settings.shift}&by=${by}&staff=${view.staff}`
    + `&detail=${settings.detail}&${view.position === "scale" ? `scale=true&finger=${view.finger}&root=${view.root}` : `position=${view.position}`}&open=${view.open_}&reach=${view.reach}`
    + `${settings.tonic === "" ? "" : `&tonic=${settings.tonic}`}${settings.mode ? `&mode=${settings.mode}` : ""}&degrees=${view.degrees}`);
  if (mine !== session) return;
  // Marker am selben Ort lassen, auch wenn sich die Taktstriche verschoben haben
  const place = bars.length ? [mark.a, mark.b].map((i) => i == null ? null : (barStart(i) + barEnd(i)) / 2) : null;
  bars = data.bars;
  const [a, b] = place ? place.map((t) => (t == null ? null : barAt(t)))
    : [settings.a, settings.b].map((i) => (i != null && i < bars.length ? i : null));
  setMarks(a, b, $("loop").checked);
  $("from").max = $("to").max = bars.length;
  notes = data.notes;
  showKey(data.key);
  chosen = data.chosen;
  resets.forEach((button) => { button.hidden = !chosen; button.textContent = `Zurücksetzen (${chosen})`; });
  tab.tex(data.tex);
}
function save(values) {
  Object.assign(settings, values);
  localStorage.setItem(`song:${songId}`, JSON.stringify(settings));
}
function change(values) {
  save(values);
  $("playerMessage").textContent = "";
  return loadTab().catch((e) => { $("playerMessage").textContent = e.message; });
}

export async function openPlayer(id) {
  songId = id;
  const mine = ++session;
  by = 0;
  settings = { shift: 0, by: 0, detail: 2, tonic: "", mode: "", ...JSON.parse(localStorage.getItem(`song:${id}`) ?? "{}") };
  settings.tuning ??= STANDARD[settings.strings ?? 4];   // früher war nur die Saitenzahl gespeichert
  showTuning();
  showShift();
  showBy();
  showDetail();
  $("loop").checked = false;
  $("playerMessage").textContent = "";
  try {
    const song = await api(`/api/songs/${encodeURIComponent(id)}`);
    if (mine !== session) return;
    $("title").textContent = document.title = song.title;
    $("source").hidden = !song.url;
    if (song.url) $("source").href = song.url;
    instruments = song.instruments;
    $("single").checked = !!settings.single && instruments.length > 0;
    if (settings.by && (await api(`/api/songs/${id}/transpose?by=${settings.by}`)).status === "ready") by = settings.by;
    if (mine !== session) return;
    showBy();
    loadMedia();
    video.playbackRate = video.defaultPlaybackRate = $("speed").value / 100;
    const at = window.alphaTab;
    tab = new at.AlphaTabApi($("tab"), {
      core: { fontDirectory: "/vendor/alphatab/font/", includeNoteBounds: true },
      display: { scale: innerWidth < 600 ? 0.8 : 1, layoutMode: at.LayoutMode.Page },
      notation: { rhythmMode: at.TabRhythmMode.Automatic },
      player: { playerMode: at.PlayerMode.EnabledExternalMedia, scrollElement: $("scroll"), enableUserInteraction: true,
        enableSeekToClick: false, enablePlaybackRangeSelection: false },
    });
    tab.playerReady.on(() => { const o = output(); if (o) o.handler = handler; pushPosition(); });
    tab.postRenderFinished.on(() => {
      if (mine !== session) return;
      pushPosition();
      drawMarks();
      if (!video.paused) tab.play();
    });
    tab.error.on((e) => { $("playerMessage").textContent = `Tab-Fehler: ${e.message}`; });
    // Klick: ab dieser Note spielen. Ziehen über mehrere Takte: diesen Bereich loopen.
    tab.scoreLoaded.on(indexNotes);
    tab.beatMouseDown.on((beat) => { pressed = beat; });
    tab.beatMouseUp.on((beat) => {
      const from = pressed;
      pressed = null;
      if (!from || !bars.length) return;
      const [a, b] = [from, beat ?? from].map((x) => x.voice.bar.index).sort((x, y) => x - y);
      if (editing && from === (beat ?? from) && from.notes.length) {
        const i = places.get(from.notes[0].id);
        if (!notes[i]) return;
        selectNote(i);
        return turnString(i, 1);
      }
      stopCounting();
      if (a !== b) { setMarks(a, b, true); video.currentTime = barStart(a); } else jump(beatTime(from));
      if (video.paused) start().catch((e) => { $("playerMessage").textContent = e.message; });
    });
    window.bassteacherTab = tab;
    await loadTab();
    if (settings.by !== by) transpose();
  } catch (e) {
    if (mine === session) $("playerMessage").textContent = e.message;
  }
}

export function closePlayer() {
  session++;
  clearTimeout(waiting);
  stopCounting();
  video.pause();
  if (document.fullscreenElement) document.exitFullscreen();
  setEditing(false);
  video.removeAttribute("src");
  video.load();
  tab?.destroy();
  tab = null; songId = null; bars = []; mark = { a: null, b: null }; pressed = null;
  $("tab").replaceChildren();
  $("total").textContent = "0:00";
  showTime(0);
  drawMarks();
  $("title").textContent = "";
}

// ---------- Ansicht: gilt für alle Songs ----------
const view = { open: true, side: true, staff: "tabs", position: 0, finger: 0, root: 0, degrees: false, open_: "prefer", reach: 4, evenBass: true, ...JSON.parse(localStorage.getItem("view") ?? "{}") };
function showView(values = {}) {
  Object.assign(view, values);
  if (Object.keys(values).length) localStorage.setItem("view", JSON.stringify(view));
  $("player").classList.toggle("closed", !view.open);
  $("player").classList.toggle("side", view.side);
  $("options").setAttribute("aria-expanded", view.open);
  $("options").title = `Optionen ${view.open ? "ausblenden" : "einblenden"} (Taste O)`;
  $("options").setAttribute("aria-label", $("options").title);
  $("place").title = view.side ? "Optionen unter das Video legen" : "Optionen neben das Video legen";
  $("place").setAttribute("aria-label", $("place").title);
}
document.querySelectorAll("#staff input").forEach((input) => {
  input.checked = input.value === view.staff;
  input.addEventListener("change", () => { showView({ staff: input.value }); change({}); });
});
const AMOUNTS = ["wenige", "weniger", "normal", "alles"];
function showDetail() {
  $("detail").value = settings.detail;
  $("detailOut").textContent = AMOUNTS[settings.detail];
  $("detail").setAttribute("aria-valuetext", AMOUNTS[settings.detail]);
}
$("detail").addEventListener("input", () => { change({ detail: +$("detail").value }); showDetail(); showBy(); });
// Tonart: erkannt oder von Hand; Patterns greifen relativ zum Grundton
const MODE_NAMES = { major: "Dur", minor: "Moll", dorian: "Dorisch", mixolydian: "Mixolydisch", phrygian: "Phrygisch", lydian: "Lydisch" };
const TONES = ["C", "C♯ / D♭", "D", "D♯ / E♭", "E", "F", "F♯ / G♭", "G", "G♯ / A♭", "A", "A♯ / B♭", "B (H)"];
function showKey(found) {
  const sounding = (tonic) => TONES[(tonic + by + 12) % 12];   // transponiert: der klingende Grundton
  $("tonic").replaceChildren(new Option(`Erkannt: ${sounding(found.tonic)}`, ""), ...TONES.map((_, i) => new Option(sounding(i), i)));
  $("mode").replaceChildren(new Option(`Erkannt: ${MODE_NAMES[found.mode]}`, ""), ...Object.entries(MODE_NAMES).map(([id, name]) => new Option(name, id)));
  $("tonic").value = settings.tonic;
  $("mode").value = settings.mode;
  const strings = String(settings.tuning).split(",").map(Number).reverse();
  $("root").replaceChildren(new Option("jede Saite", 0), ...strings.map((p, i) => new Option(`${NOTES[p % 12]}-Saite`, i + 1)));
  $("root").value = view.root <= strings.length ? view.root : 0;
  showPattern();
}
function showPattern() {
  document.querySelectorAll(".pattern").forEach((x) => { x.hidden = view.position !== "scale"; });
}
for (const id of ["tonic", "mode"]) $(id).addEventListener("change", () => change({ [id]: $(id).value }));
$("degrees").checked = view.degrees;
$("degrees").addEventListener("change", () => { showView({ degrees: $("degrees").checked }); change({}); });
for (const [id, name] of [["finger", "finger"], ["root", "root"], ["position", "position"], ["open", "open_"], ["reach", "reach"]]) {
  $(id).value = view[name];
  $(id).addEventListener("change", () => { showView({ [name]: $(id).value }); showPattern(); change({}); });
}
$("even").checked = view.evenBass;
$("even").addEventListener("change", () => { showView({ evenBass: $("even").checked }); evenOut(); });
$("options").addEventListener("click", () => showView({ open: !view.open }));
$("place").addEventListener("click", () => showView({ side: !view.side }));
showView();

$("play").addEventListener("click", toggle);
$("bass").addEventListener("input", applyVolume);
$("rest").addEventListener("input", applyVolume);
$("single").addEventListener("change", () => {
  if (!instruments.length) {
    $("single").checked = false;
    $("playerMessage").textContent = "Dieser Song wurde noch ohne Einzelinstrumente analysiert. In der Songliste „Neu analysieren“ wählen.";
    return;
  }
  save({ single: $("single").checked });
  loadMedia(video.currentTime, !video.paused);
});
for (const id of ["boxTempo", "speedOut"]) $(id).addEventListener("click", () => {
  $("speed").value = 100;
  $("speed").dispatchEvent(new Event("input"));
});
$("speed").addEventListener("input", () => {
  video.playbackRate = video.defaultPlaybackRate = $("speed").value / 100;
  $("speedOut").textContent = `${$("speed").value} %`;
  $("speedOut").classList.toggle("amount", $("speed").value !== "100");
});
const retune = (tuning) => { change({ tuning }); showTuning(); };
$("strings").addEventListener("change", () => retune(STANDARD[$("strings").value]));
$("preset").addEventListener("change", () => retune($("preset").value.split(",").map(Number)));
$("tuning").addEventListener("change", () => retune([...$("tuning").children].map((s) => +s.value)));
$("byDown").addEventListener("click", () => setBy(settings.by - 1));
$("byUp").addEventListener("click", () => setBy(settings.by + 1));
$("by").addEventListener("click", () => setBy(0));
function showShift() {
  const n = settings.shift;
  $("shiftBy").hidden = !n;
  $("shiftBy").textContent = `${n > 0 ? "+" : "−"}${Math.abs(n)}`;
  $("shiftBy").title = `${Math.abs(n)} ${Math.abs(n) === 1 ? "Schlag" : "Schläge"} nach ${n > 0 ? "rechts" : "links"} verschoben. Klick: zurücksetzen`;
  $("shiftBy").setAttribute("aria-label", $("shiftBy").title);
}
const shift = (to) => { change({ shift: to }); showShift(); };
$("shiftL").addEventListener("click", () => shift(settings.shift - 1));
$("shiftR").addEventListener("click", () => shift(settings.shift + 1));
$("shiftBy").addEventListener("click", () => shift(0));
$("seek").addEventListener("input", () => { stopCounting(); label(); jump(+$("seek").value); });
$("mark1").addEventListener("click", () => markHere(1));
$("mark2").addEventListener("click", () => markHere(2));
$("clear").addEventListener("click", () => setMarks(null, null, false));
$("from").addEventListener("change", typedMarks);
$("to").addEventListener("change", typedMarks);
$("loop").addEventListener("change", () => {
  if (!$("loop").checked || !bars.length) return drawMarks();
  const here = barAt(video.currentTime);   // fehlende Marker mit dem aktuellen Takt füllen
  const [a, b] = [mark.a ?? Math.min(here, mark.b ?? here), mark.b ?? Math.max(here, mark.a ?? here)];
  setMarks(a, b, true);
});
/** Einen Takt vor oder zurück; zurück geht mitten im Takt erst an dessen Anfang. Ein laufender Loop wird nicht verlassen. */
function stepBar(by) {
  if (!bars.length) return;
  const t = video.currentTime, here = barAt(t), loop = loopRange();
  const inside = t - barStart(here) > (video.paused ? 0.05 : 0.5);   // beim Spielen Zeit für den nächsten Druck lassen
  let to = by > 0 ? (t < barStart(0) - 0.01 ? 0 : here + 1) : inside ? here : here - 1;
  if (loop) {
    const first = barAt(loop.start), last = barAt(loop.end - 0.05);
    to = to > last ? first : to < first ? last : to;
  }
  if (to < bars.length) { stopCounting(); label(); jump(barStart(Math.max(0, to))); }
}
addEventListener("keydown", (e) => {
  if (e.key === "Escape" && editing && !$("ask").open) return setEditing(false);
  if (editing && e.key.toLowerCase() === "a" && !(e.ctrlKey || e.metaKey || e.altKey) && !e.target.matches("input:not([type=checkbox]):not([type=range]), select")) {
    if (!allHeld) { allHeld = true; drawMarks(); }
    return;
  }
  if (editing && !(e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) && !e.target.closest("dialog")
      && (e.target.id === "seek" || !e.target.matches("input:not([type=checkbox]), select"))) {
    const side = { ArrowLeft: -1, ArrowRight: 1 }[e.key], up = { ArrowUp: -1, ArrowDown: 1 }[e.key];
    if (side) { e.preventDefault(); return stepNote(side); }
    if (up) {
      e.preventDefault();
      if (selectedIndex() < 0) stepNote(1); else turnString(selectedIndex(), up);
      return;
    }
  }
  const arrow = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
  if (arrow && songId && !(e.ctrlKey || e.metaKey || e.altKey || e.shiftKey)
      && (e.target.id === "seek" || !e.target.matches("input:not([type=checkbox]), select"))) {   // Regler behalten ihre Pfeiltasten
    e.preventDefault();
    return stepBar(arrow);   // gedrückt halten läuft weiter
  }
  if (!songId || e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
  const typing = e.target.matches("input[type=number], input[type=text], select");
  if (e.code === "Space") {
    if (typing || e.target.matches("button, input[type=checkbox]")) return;
    e.preventDefault(); toggle();
  } else if (!typing) {
    ({ 1: () => markHere(1), 2: () => markHere(2), 0: () => $("clear").click(), l: () => $("loop").click(), o: () => $("options").click(), s: () => setEditing(!editing) })[e.key.toLowerCase()]?.();
  }
});
for (const type of ["play", "pause"]) video.addEventListener(type, () => $("player").classList.toggle("playing", !video.paused));
const releaseAll = () => { if (allHeld) { allHeld = false; drawMarks(); } };
addEventListener("keyup", (e) => { if (e.key.toLowerCase() === "a") releaseAll(); });
addEventListener("blur", releaseAll);
