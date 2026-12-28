"""Tonart schätzen: Grundton (Tonika) und Modus."""
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly, stft

from ..cache import write_json

VERSION = 1
# Krumhansl-Profile: wie stark jede Tonstufe eine Dur- bzw. Molltonart prägt
MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
MINOR = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
# Modus -> (Halbtöne vom Grundton zur Durtonart mit denselben Vorzeichen, klingt wie Moll)
MODES = {"major": (0, False), "minor": (3, True), "dorian": (10, True), "mixolydian": (5, False),
         "phrygian": (8, True), "lydian": (7, False)}


def chroma(audio: np.ndarray, sr: int) -> np.ndarray:
    """Energie je Tonklasse (C = 0) zwischen 110 und 2000 Hz."""
    freqs, _, spec = stft(audio, sr, nperseg=8192, noverlap=4096)
    use = (freqs > 110) & (freqs < 2000)
    pitch = np.round(69 + 12 * np.log2(freqs[use] / 440)).astype(int) % 12
    mag = np.abs(spec[use])
    mag /= mag.sum(0, keepdims=True) + 1e-3 * mag.sum(0).max() + 1e-12   # laute Stellen nicht überbewerten
    return np.bincount(pitch, weights=mag.sum(1), minlength=12)


def estimate(harmony: np.ndarray, bass: np.ndarray) -> dict:
    """harmony: Tonklassen der Begleitung, bass: der Bassnoten (betont auf der Eins)."""
    def fit(weight, profile, tonic):
        return 0.0 if np.ptp(weight) == 0 else float(np.corrcoef(weight, np.roll(profile, tonic))[0, 1])
    ranked = sorted(((fit(harmony, p, t) + fit(bass, p, t), t, name) for p, name in ((MAJOR, "major"), (MINOR, "minor"))
                     for t in range(12)), reverse=True)
    _, tonic, mode = ranked[0]
    both = harmony / (harmony.sum() or 1) + bass / (bass.sum() or 1)
    has = lambda step: both[(tonic + step) % 12]
    if mode == "major" and has(10) > 1.5 * has(11):
        mode = "mixolydian"
    if mode == "minor" and has(9) > 1.5 * has(8):
        mode = "dorian"
    return {"tonic": tonic, "mode": mode}


def bass_weights(notes, downbeats: set[int]) -> np.ndarray:
    weight = np.zeros(12)
    for n in notes:
        weight[n.pitch % 12] += (n.end - n.start) * (2 if n.start in downbeats else 1)
    return weight


def harmony_of(song) -> np.ndarray:
    parts = [song.path(f"stem_{name}.flac") for name in song.meta.get("stems", []) if name != "drums"]
    total = None
    for path in parts or [song.path("rest.wav")]:
        audio, sr = sf.read(path, dtype="float32", always_2d=True)
        mono = resample_poly(audio.mean(1), 1, 4)
        total = mono if total is None else total + mono[:len(total)]
    return chroma(total, sr // 4)


def of_song(song, notes, downbeats: set[int]) -> dict:
    """Geschätzte Tonart; der langsame Teil (Klang der Begleitung) wird gemerkt, bis neu getrennt wurde."""
    stamp = f"{VERSION}:{song.path('bass.wav').stat().st_mtime_ns}"
    cached = song.read("key.json") if song.path("key.json").exists() else {}
    if cached.get("stamp") != stamp:
        cached = {"stamp": stamp, "chroma": harmony_of(song).tolist()}
        write_json(song.path("key.json"), cached)
    found = estimate(np.array(cached["chroma"]), bass_weights(notes, downbeats))
    return {"tonic": found["tonic"], "mode": found["mode"]}


DEGREES = "1 b2 2 b3 3 4 b5 5 b6 6 b7 7".split()


def degree(pitch: int, tonic: int) -> str:
    return DEGREES[(pitch - tonic) % 12]


def signature(tonic: int, mode: str) -> int:
    """Tonklasse der Durtonart mit denselben Vorzeichen."""
    return (tonic + MODES[mode][0]) % 12
