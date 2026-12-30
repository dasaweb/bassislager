"""Schritt 2: Bass vom Rest trennen und den Rest in Instrumente zerlegen (Demucs)."""
import os
import re
from pathlib import Path
from typing import NamedTuple

import numpy as np
import soundfile as sf
import torch

from .. import hardware

MAX_INSTRUMENTS = 6   # mehr Spuren passen neben dem Bass nicht in eine AAC-Tonspur
ALWAYS = {"drums", "vocals"}   # haben Vorrang vor lauteren Instrumenten
SILENT = 10 ** (-45 / 10)   # so viel leiser als der Rest: Instrument kommt nicht vor
FOUR = "Bass, Schlagzeug, Gesang, Übrige"


class Model(NamedTuple):
    label: str
    note: str
    gpu: int   # Minuten für einen 4-Minuten-Song, alle Schritte: GTX 1650
    cpu: int   # dasselbe auf dem i7-10710U
    splits: str = FOUR

    def minutes(self, gpu: bool) -> int:
        return self.gpu if gpu else self.cpu


MODELS = {
    "htdemucs_ft": Model("Demucs, gründlich", "beste Bassspur", 2, 15),
    "htdemucs": Model("Demucs, schnell", "etwas ungenauer", 1, 4),
}


def default() -> str:
    """Vorgabe für neue Songs: gründlich nur mit Grafikkarte, sonst dauert es zu lange."""
    return os.environ.get("BASSISLAGER_SEPARATOR") or ("htdemucs_ft" if hardware.card().usable else "htdemucs")


def device() -> str:
    return "cuda" if hardware.card().usable else "cpu"


def model_for(song) -> str:
    """Gewähltes Modell; ohne Wahl das, womit der Song schon getrennt wurde, sonst die Vorgabe."""
    meta = song.meta
    used = re.match(r"separate:\d+:(\w+)", meta["stages"].get("separate", ""))
    return meta.get("separator") or (used and used[1]) or default()


def _demucs(mix: Path, name: str, report):
    from demucs.api import Separator
    report(None, "Demucs laden")
    data, sr = sf.read(mix, dtype="float32", always_2d=True)
    on = device()
    sep = Separator(model=name, device=on, segment=7, progress=False)
    seconds = len(data) / sr

    def step(d):
        if d.get("state") == "end":
            at = min(seconds, d["segment_offset"] / d["audio_length"] * seconds + 7)
            rounds, i = d["models"], d["model_idx_in_bag"]   # htdemucs_ft: ein Durchgang je Instrument
            report(0.95 * (i + at / seconds) / rounds, f"Demucs ({'GPU' if on == 'cuda' else 'CPU'}): "
                   + (f"Durchgang {i + 1} von {rounds}, " if rounds > 1 else "") + f"{at:.0f} von {seconds:.0f} s Musik")
    sep.update_parameter(callback=step)
    _, stems = sep.separate_tensor(torch.from_numpy(data.T.copy()), sr)
    stems = {name: x.cpu().numpy().T for name, x in stems.items()}
    del sep
    torch.cuda.empty_cache()
    return stems, sr


def instruments(rest, stems: dict, limit: int = MAX_INSTRUMENTS) -> dict:
    """Rest in Instrumente zerlegen, die zusammen wieder genau den Rest ergeben.

    Was kein Modell-Stem abdeckt, landet in „other“; bei zu vielen Stems auch die leisesten."""
    named = {k: v[:len(rest)] for k, v in stems.items() if k not in {"bass", "other"}}
    power = {k: float(np.mean(v ** 2)) for k, v in named.items()}
    heard = [k for k in named if power[k] > SILENT * float(np.mean(rest ** 2))]
    loud = sorted(heard, key=lambda k: (k not in ALWAYS, -power[k]))[:limit - 1]
    out = {k: named[k] for k in named if k in loud}
    out["other"] = rest - sum(out.values(), np.zeros_like(rest))
    return out


def run(song, report=lambda fraction, detail="": None) -> None:
    mix, sr = sf.read(song.path("mix.wav"), dtype="float32", always_2d=True)
    name = model_for(song)
    stems, bass_sr = _demucs(song.path("mix.wav"), name, report)
    report(0.96, "Spuren speichern")
    if bass_sr != sr:
        raise RuntimeError(f"Unerwartete Samplerate {bass_sr}")
    bass = stems["bass"]
    n = min(len(mix), *(len(s) for s in stems.values()))
    sf.write(song.path("bass.wav"), bass[:n], sr)
    rest = mix[:n] - bass[:n]
    sf.write(song.path("rest.wav"), rest, sr)
    parts = instruments(rest, stems)
    for old in song.dir.glob("stem_*.flac"):
        old.unlink()
    for name, data in parts.items():
        sf.write(song.path(f"stem_{name}.flac"), data, sr)
    song.update(stems=list(parts))
