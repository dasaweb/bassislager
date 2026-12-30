"""Schritt 4: Bass-Stem -> Noten."""
import re

import numpy as np
import soundfile as sf

from ..cache import write_json
from . import mono

LOW_HZ, HIGH_HZ = 29.0, 400.0  # tiefes H (5-Saiter) bis g' (G-Saite, 24. Bund)
SILENCE_DB = -35  # leiser als die lauten Töne um mehr als das: kein Bass, nur Übersprechen

# Name -> (Anzeige, Erklärung)
METHODS = {
    "mono": ("Einstimmig, genauer (voreingestellt)",
             "Einstimmig (pYIN): sucht immer nur einen Ton und beginnt bei jedem Anschlag eine neue Note. "
             "Trifft Rhythmus und Oktave meist besser, auch bei verzerrtem Bass. Doppelgriffe erkennt es nicht."),
    "poly": ("Mehrstimmig, auch Doppelgriffe",
             "Mehrstimmig (Basic Pitch): ein neuronales Netz für mehrere Töne zugleich. "
             "Gut bei Doppelgriffen und Akkorden, hält aber leicht Obertöne für eigene, zu hohe Noten."),
}
METHOD_TIP = "Getrennt wird dabei nicht neu, es dauert also nicht lange. Zu viele oder zu wenige Noten? Im Player hilft der Regler „Notenmenge“."


def method_for(song) -> str:
    """Gewählte Methode; ohne Wahl die, mit der die Noten schon erkannt wurden, sonst einstimmig."""
    meta = song.meta
    used = re.match(r"transcribe:\d+(:mono)?", meta["stages"].get("transcribe", ""))
    return meta.get("method") or ("poly" if used and not used[1] else "mono")


def drop_bleed(notes: list[dict], audio: np.ndarray, sr: int) -> list[dict]:
    """Noten entfernen, an deren Einsatz der Stem praktisch still ist (z. B. Bläser im Intro)."""
    if not notes:
        return notes
    level = np.array([10 * np.log10(np.mean(audio[int(n["start"] * sr):int((n["start"] + 0.1) * sr)] ** 2)
                                    + 1e-12) if n["start"] * sr < len(audio) else -120 for n in notes])
    keep = level > np.percentile(level, 75) + SILENCE_DB
    return [n for n, k in zip(notes, keep) if k]


def notes_from_audio(path, report=lambda fraction, detail="": None) -> list[dict]:
    """Mehrstimmig mit Basic Pitch."""
    from basic_pitch import ICASSP_2022_MODEL_PATH
    from basic_pitch.inference import AUDIO_N_SAMPLES, FFT_HOP, Model, predict

    seconds = sf.info(str(path)).duration
    hop = (AUDIO_N_SAMPLES - 30 * FFT_HOP) / 22050   # Sekunden je Rechenfenster

    class Counting(Model):
        done = 0

        def predict(self, x):
            out = super().predict(x)
            self.done += 1
            at = min(seconds, self.done * hop)
            report(0.9 * at / seconds, f"{at:.0f} von {seconds:.0f} s abgehört")
            if at >= seconds:
                report(0.92, "Noten zusammensetzen")
            return out

    _, _, events = predict(str(path), Counting(ICASSP_2022_MODEL_PATH), minimum_note_length=60, onset_threshold=0.5, frame_threshold=0.3,
                           minimum_frequency=LOW_HZ, maximum_frequency=HIGH_HZ)
    notes = [{"start": round(float(s), 4), "end": round(float(e), 4), "pitch": int(p), "vel": round(float(v), 3)}
             for s, e, p, v, _ in sorted(events, key=lambda n: n[0])]
    audio, sr = sf.read(path, dtype="float32", always_2d=True)
    return drop_bleed(notes, audio.mean(1), sr)


def to_midi(notes: list[dict], by: int = 0):
    import pretty_midi
    midi = pretty_midi.PrettyMIDI()
    track = pretty_midi.Instrument(program=33, name="Bass")
    track.notes = [pretty_midi.Note(int(40 + 87 * min(1, n["vel"])), n["pitch"] + by, n["start"], n["end"]) for n in notes]
    midi.instruments.append(track)
    return midi


def run(song, report=lambda fraction, detail="": None) -> None:
    report(None, "Modell laden")
    if method_for(song) == "mono":
        notes = mono.notes_from_audio(song.path("bass.wav"), LOW_HZ, HIGH_HZ, report)
    else:
        notes = notes_from_audio(song.path("bass.wav"), report)
    write_json(song.path("notes.json"), notes)
    to_midi(notes).write(str(song.path("bass.mid")))
