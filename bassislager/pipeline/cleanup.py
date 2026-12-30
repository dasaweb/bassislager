"""Erkannte Noten nach Glaubwürdigkeit aussortieren. Läuft bei jedem Öffnen, darum sofort umstellbar."""
from functools import lru_cache

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from ..cache import read_json

# Stufe -> (Mindestanstieg in dB, Mindestsicherheit). Gemessen am Riff von Billie Jean:
# Stufe 2 verliert 1,5 Prozentpunkte Treffer und spart in anderen Songs 20 bis 40 % der Noten.
LEVELS = [(8, 0.4), (4, 0.3), (2, 0.0), (-np.inf, 0.0)]
# Dasselbe für einstimmig erkannte Noten: Mindeststärke des Anschlags
HITS = [0.5, 0.3, 0.2, 0.0]


def rises(notes: list[dict], audio: np.ndarray, sr: int) -> list[float]:
    """Wie stark setzt der Ton in der Bassspur neu an? dB-Anstieg von Grundton und Oktave am Einsatz.

    Nachklang und Obertöne einer liegenden Note steigen nicht an, ein neuer Anschlag schon."""
    size = int(0.12 * sr)
    window = np.hanning(size) / np.hanning(size).sum() * 2

    def level(time, freq):
        part = audio[max(0, int(time * sr)):][:size]
        if len(part) < size:
            return -120.0
        t = np.arange(size) / sr
        return max(20 * np.log10(abs((part * window * np.exp(-2j * np.pi * f * t)).sum()) + 1e-6) - down
                   for f, down in ((freq, 0), (2 * freq, 3)))
    out = []
    for n in notes:
        freq = 440 * 2 ** ((n["pitch"] - 69) / 12)
        before = level(n["start"] - 0.13, freq) if n["start"] > 0.13 else -120.0
        out.append(float(level(n["start"] + 0.02, freq) - before))
    return out


@lru_cache(8)
def _song_rises(folder, _notes_stamp, _bass_stamp) -> list[float]:
    audio, sr = sf.read(folder / "bass.wav", dtype="float32", always_2d=True)
    return rises(read_json(folder / "notes.json"), resample_poly(audio.mean(1), 1, 10), sr // 10)


def select(notes: list[dict], rise: list[float], level: int) -> list[dict]:
    least_rise, least_vel = LEVELS[level]
    out: list[dict] = []
    last: dict[int, dict] = {}
    for n, r in sorted(zip(notes, rise), key=lambda x: x[0]["start"]):
        if n["vel"] < least_vel:
            continue
        held = last.get(n["pitch"])
        if r < least_rise:
            if held and n["start"] - held["end"] < 0.1:   # kein neuer Anschlag: die Note klingt weiter
                held["end"] = max(held["end"], n["end"])
            continue
        last[n["pitch"]] = n = dict(n)
        out.append(n)
    return out


def select_hits(notes: list[dict], level: int) -> list[dict]:
    """Schwache Anschläge weglassen; derselbe Ton klingt dann einfach weiter."""
    out: list[dict] = []
    for n in notes:
        if n["hit"] >= HITS[level]:
            out.append(dict(n))
        elif out and out[-1]["pitch"] == n["pitch"] and n["start"] - out[-1]["end"] < 0.1:
            out[-1]["end"] = n["end"]
    return out


def notes_for(song, level: int) -> list[dict]:
    notes = song.read("notes.json")
    if level == len(LEVELS) - 1:
        return notes
    if notes and "hit" in notes[0]:
        return select_hits(notes, level)
    stamp = [song.path(f).stat().st_mtime_ns for f in ("notes.json", "bass.wav")]
    rise = _song_rises(song.dir, *stamp)
    return select(notes, rise, level) if len(rise) == len(notes) else notes
