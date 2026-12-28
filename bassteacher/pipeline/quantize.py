"""Schritt 5a: rohe Noten bereinigen und auf Takte/Raster legen.

Zeit wird in Ticks gezählt: 12 Ticks = 1 Beat (Sechzehntel = 3, Achteltriole = 4).
"""
from dataclasses import dataclass

import numpy as np

TPB = 12
CLUSTER = 0.05  # s: Einsätze in diesem Abstand gelten als gleichzeitig


@dataclass
class Note:
    start: int  # Ticks
    end: int
    pitch: int
    time: float = 0.0  # Einsatz in Sekunden, wie erkannt


@dataclass
class Bar:
    start: int  # Ticks
    beats: int
    time: float  # Sekunden im Video


@dataclass
class Score:
    bars: list[Bar]
    notes: list[Note]
    triplets: set[int]  # Beat-Nummern mit Triolenraster
    bpm: float


def merge_retriggers(notes: list[dict], sixteenth: float) -> list[dict]:
    """Doppelte Anschläge von Basic Pitch zusammenfassen.

    Zwei Muster, beide schneller als echte Sechzehntel: ein Ton wird zerteilt (erster Einsatz
    zählt), oder ein schwacher, kurzer Vorbote geht dem Ton voraus (zweiter Einsatz zählt).
    """
    window = min(0.12, 0.85 * sixteenth)
    out: list[dict] = []
    last: dict[int, dict] = {}
    for n in sorted(notes, key=lambda n: n["start"]):
        p = last.get(n["pitch"])
        gap = n["start"] - p["start"] if p else np.inf
        herald = p and p["vel"] < 0.75 * n["vel"] and p["end"] - p["start"] < 0.13
        if herald and gap < 0.95 * sixteenth:
            p.update(n)
            continue
        if gap < window:
            p["end"] = max(p["end"], n["end"])
            p["vel"] = max(p["vel"], n["vel"])
            continue
        last[n["pitch"]] = n = dict(n)
        out.append(n)
    return sorted(out, key=lambda n: n["start"])


def make_monophonic(notes: list[dict]) -> list[dict]:
    """Aus gleichzeitigen Kandidaten je einen wählen: laut, aber ohne wilde Oktavsprünge."""
    groups: list[list[dict]] = []
    for n in sorted(notes, key=lambda n: n["start"]):
        if groups and n["start"] - groups[-1][0]["start"] < CLUSTER:
            groups[-1].append(n)
        else:
            groups.append([n])
    if not groups:
        return []

    def emission(n):
        return -n["vel"] - 0.3 * min(n["end"] - n["start"], 0.3)

    def jump(a, b):
        d = abs(a["pitch"] - b["pitch"])
        return 0.008 * d + (0.12 if d >= 12 else 0)

    cost = [emission(n) for n in groups[0]]
    back = []
    for prev, cur in zip(groups, groups[1:]):
        step = [min((c + jump(p, n), i) for i, (c, p) in enumerate(zip(cost, prev))) for n in cur]
        back.append([i for _, i in step])
        cost = [c + emission(n) for (c, _), n in zip(step, cur)]
    i = int(np.argmin(cost))
    path = [i]
    for b in reversed(back):
        i = b[i]
        path.append(i)
    chosen = [dict(g[i]) for g, i in zip(groups, reversed(path))]

    out: list[dict] = []
    for n in chosen:
        if out:
            p = out[-1]
            overtone = n["pitch"] - p["pitch"] in (12, 19, 24) and n["start"] < p["end"] - 0.03
            if overtone and n["vel"] < 0.75 * p["vel"]:
                continue
            p["end"] = min(p["end"], n["start"])
        out.append(n)
    return out


def extend_beats(beats: list[float], first: float, last: float) -> np.ndarray:
    """Beat-Raster so verlängern, dass alle Noten darin liegen."""
    b = list(beats)
    head, tail = float(np.median(np.diff(b[:9]))), float(np.median(np.diff(b[-9:])))
    while b[0] - 0.1 * head > first and b[0] - head >= 0:
        b.insert(0, b[0] - head)
    while b[-1] <= last + tail:
        b.append(b[-1] + tail)
    return np.array(b)


def bar_phases(n_beats: int, downs: set[int], meter: int) -> list[int]:
    """Zählzeit je Beat. Einzelne Fehlerkennungen dürfen den Takt nicht verschieben."""
    jump = 3.0
    score = np.zeros(meter)
    back = np.zeros((n_beats, meter), int)
    for k in range(n_beats):
        if k:
            regular = np.roll(score, 1)
            best = int(np.argmax(score))
            take_jump = score[best] - jump > regular
            back[k] = np.where(take_jump, best, (np.arange(meter) - 1) % meter)
            score = np.where(take_jump, score[best] - jump, regular)
        if k in downs:
            score[0] += 1
            score[1:] -= 0.5
    phase = int(np.argmax(score))
    out = [phase]
    for k in range(n_beats - 1, 0, -1):
        phase = int(back[k][phase])
        out.append(phase)
    return out[::-1]


def quantize(raw: list[dict], beats: list[float], downbeats: list[float], shift: int = 0) -> Score:
    if len(beats) < 2:
        raise RuntimeError("Kein Takt erkannt: Hat das Video Musik mit klarem Beat?")
    sixteenth = float(np.median(np.diff(beats))) / 4
    mono = make_monophonic(merge_retriggers(raw, sixteenth))
    if not mono:
        raise RuntimeError("Keine Bassnoten gefunden.")
    grid = extend_beats(beats, mono[0]["start"], mono[-1]["end"])
    index = np.arange(len(grid))
    n_beats = len(grid) - 1

    # Takte
    downs = {int(np.argmin(abs(grid - d))) for d in downbeats}
    gaps = np.diff(sorted(downs))
    gaps = gaps[(gaps >= 2) & (gaps <= 7)]
    meter = int(np.bincount(gaps).argmax()) if len(gaps) else 4
    phases = [(p - shift) % meter for p in bar_phases(n_beats, downs, meter)]
    starts = [k for k in range(n_beats) if k == 0 or phases[k] == 0 or phases[k] != phases[k - 1] + 1]
    bars = [Bar(a * TPB, b - a, float(grid[a])) for a, b in zip(starts, starts[1:] + [n_beats])]

    # Einsätze in Beats, systematischen Versatz der Erkennung herausrechnen
    on = np.interp([n["start"] for n in mono], grid, index)
    off = np.interp([n["end"] for n in mono], grid, index)
    offset = float(np.angle(np.mean(np.exp(2j * np.pi * 4 * on))) / (2 * np.pi * 4))
    on, off = on - offset, off - offset

    # Raster je Beat
    by_beat: dict[int, list[float]] = {}
    for x in on:
        k = int(np.floor(x + 0.1))
        by_beat.setdefault(k, []).append(x - k)
    triplets = set()
    for k, xs in by_beat.items():
        x = np.array(xs)
        inner = x[(x > 0.2) & (x < 0.9)]
        if len(inner) == 0 or len(x) < 2:
            continue
        e4, e3 = np.abs(x * 4 - np.round(x * 4)).sum() / 4, np.abs(x * 3 - np.round(x * 3)).sum() / 3
        if e3 < 0.5 * e4 and e3 / len(x) < 0.05:
            triplets.add(k)

    def snap(x: float) -> int:
        k = int(np.floor(x + 0.1))
        div = 3 if k in triplets else 4
        return k * TPB + round((x - k) * div) * (TPB // div)

    notes: list[Note] = []
    kept: list[tuple[float, float]] = []  # (Einsatz in Beats, Lautstärke)
    end_tick = n_beats * TPB
    for n, a, b in zip(mono, on, off):
        s = max(0, snap(a))
        if s >= end_tick:
            continue
        note = Note(s, min(end_tick, max(snap(b), s + 1)), n["pitch"], n["start"])
        if notes:
            if notes[-1].start >= s:  # zwei Noten auf einem Rasterplatz: die lautere bleibt
                if n["vel"] > kept[-1][1]:
                    notes[-1], kept[-1] = Note(notes[-1].start, note.end, note.pitch, note.time), (a, n["vel"])
                continue
        notes.append(note)
        kept.append((a, n["vel"]))

    # Enden: nicht überlappen, kleine Lücken schließen, auf dem Raster des Beats landen
    for n, nxt in zip(notes, [x.start for x in notes[1:]] + [end_tick]):
        n.end = min(n.end, nxt)
        if nxt - n.end <= 4:
            n.end = nxt
        unit = 4 if n.end // TPB in triplets else 3
        n.end = min(nxt, -(-(n.end % TPB) // unit) * unit + n.end // TPB * TPB)
        if n.end <= n.start:
            n.end = min(nxt, n.start + (4 if n.start // TPB in triplets else 3))
    return Score(bars, notes, triplets, round(60 / float(np.median(np.diff(grid))), 1))
