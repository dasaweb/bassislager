"""Auf Wunsch: Player-Dateien in eine andere Tonart rechnen. Das Schlagzeug bleibt, wie es ist."""
import math
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr

from .mux import mux

LIMIT = 12   # Halbtöne
CHUNK = 10   # Sekunden Musik je Rechenschritt
SHIFT = 0.65 # Anteil der Tonhöhe an der Gesamtzeit, der Rest ist das Schreiben der Dateien
KEEP = 3     # so viele Tonarten je Song aufheben, jede enthält das ganze Video


def file(song, by: int, name: str) -> Path:
    return song.path(f"{name}.mp4" if by == 0 else f"t{by:+d}_{name}.mp4")


def is_done(song, by: int) -> bool:
    """Fertig und nicht älter als die Player-Datei, aus deren Stand sie stammt."""
    if by == 0:
        return True
    base = file(song, 0, "play")
    outs = [file(song, by, n) for n in (("play", "stems") if song.meta.get("instruments") else ("play",))]
    return base.exists() and all(p.exists() and p.stat().st_mtime_ns > base.stat().st_mtime_ns for p in outs)


def shift(data, sr: int, by: int, bass: bool = False, step=lambda: None):
    """Mono-Spur in neuer Tonhöhe, gleich lang. Gemessen: sauberer und mit schärferen Anschlägen als ffmpeg."""
    from pedalboard import time_stretch
    # Bass bei 33 kHz rechnen: das Analysefenster wird dadurch länger, sonst wabern Töne um das tiefe E
    rate, ratio = sr * 3 // 4 if bass else sr, 2 ** (by / 12)
    # Am Stück läuft das Ergebnis bis zu 90 ms davon. Darum Stücke von 10 s mit Vor- und Nachlauf, überblendet.
    size, fade, pad = CHUNK * sr, sr // 20, sr // 2
    ramp = np.sin(np.linspace(0, np.pi / 2, fade, dtype=np.float32)) ** 2
    out = np.zeros(len(data), np.float32)
    for start in range(0, len(data), size):
        first, end = max(0, start - pad), min(len(data), start + size + fade)
        part = data[first:end + pad]
        if rate != sr:
            part = soxr.resample(part, sr, rate)
        # strecken und schneller abspielen: die eingebaute Tonhöhenänderung verfälscht Pegel und Klang deutlich
        part = time_stretch(part[None], sr, 1 / ratio, 0, high_quality=True)[0]
        part = soxr.resample(part, rate * ratio, sr)
        part = part[start - first:end - first].copy()
        part.resize(end - start, refcheck=False)   # Rundung beim Umrechnen: höchstens ein paar Samples am Schluss
        if start:
            n = min(fade, len(part))
            part[:n] *= ramp[:n]
        if end - start == size + fade and end < len(data):
            part[size:] *= ramp[::-1][:len(part) - size]
        out[start:start + len(part)] += part
        step()
    return out


def load(path: Path, name: str, by: int, step):
    data, sr = sf.read(path, dtype="float32", always_2d=True)
    return data.mean(1) if name == "drums" else shift(data.mean(1), sr, by, name == "bass", step)


def run(song, by: int, report=lambda fraction: None) -> None:
    meta, base = song.meta, file(song, 0, "play")
    before, duration = base.stat().st_mtime_ns, meta.get("duration") or 0
    names = [i["name"] for i in meta.get("instruments", [])]
    sources = {"bass": song.path("bass.wav")}
    sources |= {n: song.path(f"stem_{n}.flac") for n in names} if names else {"rest": song.path("rest.wav")}
    total = sum(math.ceil(sf.info(p).duration / CHUNK) for n, p in sources.items() if n != "drums")
    done, lock = [0], threading.Lock()

    def step():
        with lock:
            done[0] += 1
            report(SHIFT * done[0] / total)
    with ThreadPoolExecutor(4) as pool:   # rechnet außerhalb von Python, also wirklich gleichzeitig
        tracks = dict(zip(sources, pool.map(lambda item: load(item[1], item[0], by, step), sources.items())))
    length = min(map(len, tracks.values()))
    tracks = {n: t[:length] for n, t in tracks.items()}
    if names:
        tracks["rest"] = sum(tracks[n] for n in names)
    with tempfile.TemporaryDirectory() as tmp:
        wav = {n: Path(tmp) / f"{n}.wav" for n in tracks}
        for n, data in tracks.items():
            sf.write(wav[n], data, 44100, subtype="FLOAT")
        def write(name, parts, tell=lambda *_: None):
            mux(base, ["-c:v", "copy"], [wav[n] for n in parts], file(song, by, name), duration, "", tell, mono=True)

        def tell(fraction, _):
            report(SHIFT + (1 - SHIFT) * fraction)
        # beide Dateien gleichzeitig, der Fortschritt kommt von der größeren
        with ThreadPoolExecutor(1) as pool:
            stems = pool.submit(write, "stems", ["bass", *names], tell) if names else None
            write("play", ["bass", "rest"], *([] if names else [tell]))
            if stems:
                stems.result()
    if base.stat().st_mtime_ns != before:
        raise RuntimeError("Der Song wurde inzwischen neu analysiert. Bitte nochmal transponieren.")
    old = sorted(song.dir.glob("t[+-]*_play.mp4"), key=lambda p: p.stat().st_mtime_ns, reverse=True)[KEEP:]
    for path in old:
        path.unlink()
        path.with_name(path.name.replace("_play", "_stems")).unlink(missing_ok=True)
