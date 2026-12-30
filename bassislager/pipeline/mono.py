"""Einstimmige Notenerkennung: ein Ton zur Zeit (pYIN), Grenzen aus den Anschlägen im Bassbereich."""
import numpy as np
import soundfile as sf
from scipy.signal import butter, resample_poly, sosfiltfilt

HOP = 256          # Tonhöhe alle 23 ms bei 11025 Hz
FINE = 64          # Anschläge alle 6 ms
BLOCK, EXTRA = 60, 2   # Sekunden je Rechenblock und Überlappung; hält den Speicherbedarf klein
QUIET_DB = -25     # leiser als die lauten Stellen um mehr als das: Pause
WEAKEST = 0.15     # schwächster Anschlag; cleanup.HITS siebt je nach Notenmenge weiter aus
LEGATO = 0.35      # Stärke für Tonwechsel ohne eigenen Anschlag


def track(y: np.ndarray, sr: int, low: float, high: float, report=lambda fraction, detail="": None) -> np.ndarray:
    """Tonhöhe je HOP als MIDI-Zahl, NaN = kein Ton."""
    import librosa
    seconds, out = len(y) / sr, []
    size, extra = BLOCK * sr // HOP * HOP, EXTRA * sr // HOP * HOP
    for a in range(0, len(y), size):
        lead = min(a, extra)
        f0, _, _ = librosa.pyin(y[a - lead:a + size + extra], fmin=low, fmax=high, sr=sr, frame_length=2048,
                                hop_length=HOP, resolution=0.2)
        out.append(f0[lead // HOP:][:size // HOP])
        at = min(seconds, (a + size) / sr)
        report(0.9 * at / seconds, f"{at:.0f} von {seconds:.0f} s abgehört")
    return librosa.hz_to_midi(np.concatenate(out))


def attacks(y: np.ndarray, sr: int) -> list[tuple[float, float]]:
    """(Zeit, Stärke): wo der Pegel im Bassbereich sprunghaft steigt, auch bei wiederholtem gleichem Ton."""
    import librosa
    step, rise = int(0.035 * sr / FINE), 0
    for (low, high), weight in (((40, 200), 1), ((200, 800), 0.3)):
        band = sosfiltfilt(butter(4, (low, high), "band", fs=sr, output="sos"), y)
        level = librosa.feature.rms(y=band, frame_length=512, hop_length=FINE)[0]
        level = np.log(level + 0.05 * np.percentile(level, 75) + 1e-9)
        rise = rise + weight * np.concatenate([np.zeros(step), np.maximum(0, level[step:] - level[:-step])])
    near = int(0.05 * sr / FINE)
    peaks = librosa.util.peak_pick(rise, pre_max=near, post_max=near, pre_avg=4 * near, post_avg=4 * near,
                                   delta=WEAKEST, wait=int(0.09 * sr / FINE))
    around = [rise[max(0, p - 4 * near):p + 4 * near].mean() for p in peaks]
    return [(max(0.0, p * FINE / sr - 0.02), float(rise[p] - m)) for p, m in zip(peaks, around)]


def notes_from_audio(path, low: float, high: float, report=lambda fraction, detail="": None) -> list[dict]:
    import librosa
    audio, rate = sf.read(path, dtype="float32", always_2d=True)
    y, sr = resample_poly(audio.mean(1), 1, 4), rate // 4
    if len(y) < sr or not np.any(y):
        return []
    pitch = track(y, sr, low, high, report)
    report(0.92, "Anschläge suchen")
    loud = 20 * np.log10(librosa.feature.rms(y=y, frame_length=1024, hop_length=HOP)[0][:len(pitch)] + 1e-9)
    pitch[loud < np.percentile(loud, 75) + QUIET_DB] = np.nan
    marks = [(int(t * sr / HOP), hit) for t, hit in attacks(y, sr)]
    # Tonwechsel ohne Anschlag (Hammer-on, Slide): der neue Ton muss 6 Schritte = 140 ms halten
    near, tone = np.array([m for m, _ in marks] or [-99]), np.round(pitch)
    for i in range(4, len(tone) - 6):
        if tone[i] != tone[i - 1] and np.all(tone[i:i + 6] == tone[i]) and np.abs(near - i).min() > 7:
            marks.append((i, LEGATO))
    marks.sort()
    out = []
    for (a, hit), (b, _) in zip(marks, marks[1:] + [(len(pitch), 0)]):
        part = pitch[a + 2:b]                       # der Anschlag selbst hat noch keine klare Tonhöhe
        heard = np.flatnonzero(np.isfinite(part))
        if len(heard) >= 3:
            out.append({"start": round(a * HOP / sr, 4), "end": round((a + 3 + int(heard[-1])) * HOP / sr, 4),
                        "pitch": int(round(float(np.median(part[heard])))),
                        "vel": round(0.6 + 0.4 * min(1.0, hit), 3), "hit": round(hit, 3)})
    return out
