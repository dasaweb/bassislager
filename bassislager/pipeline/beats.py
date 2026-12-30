"""Schritt 3: Beats und Taktanfänge erkennen."""
import math

import soundfile as sf
import torch
from beat_this.inference import Audio2Beats

from . import separate
from ..cache import write_json


def run(song, report=lambda fraction, detail="": None) -> None:
    report(None, "Modell laden")
    audio, sr = sf.read(song.path("mix.wav"), dtype="float32", always_2d=True)
    device = separate.device()
    tracker = Audio2Beats(checkpoint_path="final0", device=device)
    # Das Modell arbeitet in Abschnitten zu 1500 Frames (30 s), je 6 Frames Rand
    total = max(1, math.ceil(len(audio) / sr * 50 / (1500 - 12)))
    count = 0

    def step(*_):
        nonlocal count
        count += 1
        report(min(0.95, count / total), f"Abschnitt {min(count, total)} von {total}")
    tracker.model.register_forward_hook(step)
    report(0.0, "Spektrum berechnen")
    beats, downbeats = tracker(audio.mean(1), sr)
    torch.cuda.empty_cache()
    write_json(song.path("beats.json"), {"beats": [round(float(b), 4) for b in beats],
                                         "downbeats": [round(float(b), 4) for b in downbeats]})
