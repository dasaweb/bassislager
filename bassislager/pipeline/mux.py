"""Schritt 6: Dateien für den Player.

play.mp4: links = Bass, rechts = Rest. stems.mp4: Kanal 0 = Bass, danach die einzelnen Instrumente."""
import subprocess


def layout(tracks: int) -> tuple[str, list[int]]:
    """AAC-Kanalanordnung und Kanal je Spur. Kanal 3 von 7.1 ist der Tieftöner (nur ~120 Hz) und bleibt leer."""
    if tracks <= 2:
        return "stereo", list(range(tracks))
    if tracks <= 4:
        return "4.0", list(range(tracks))
    if tracks <= 7:
        return "7.1", [0, 1, 2, 4, 5, 6, 7][:tracks]
    raise ValueError("Zu viele Spuren")


def ffmpeg(cmd: list[str], duration: float, report, what: str) -> None:
    """ffmpeg mit „-progress pipe:1“ ausführen und den Fortschritt melden."""
    report(0.0, what)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as proc:
        for line in proc.stdout:
            key, _, value = line.strip().partition("=")
            if key == "out_time_us" and value.isdigit() and duration:
                at = min(duration, int(value) / 1e6)
                report(at / duration, f"{what}: {at:.0f} von {duration:.0f} s")
    if proc.returncode:
        raise RuntimeError("ffmpeg konnte die Player-Datei nicht bauen.")


def mux(source, video, tracks, target, duration, what, report, mono=False) -> list[int]:
    down = "c0" if mono else ".5*c0+.5*c1"
    name, channels = layout(len(tracks))
    order = {"stereo": "FL FR", "4.0": "FL FR FC BC", "7.1": "FL FR FC LFE BL BR SL SR"}[name].split()
    size = len(order)
    # ohne map würde join die erste Monospur auf den Center legen
    places = "|".join(f"{i}.0-{place}" for i, place in enumerate(order))
    inputs, parts, pads = [], [], ""
    for i in range(size):
        if i in channels:
            inputs += ["-i", str(tracks[channels.index(i)])]
            parts.append(f"[{i + 1}:a]pan=mono|c0={down}[c{i}]")
        else:
            inputs += ["-i", str(tracks[0])]   # stumm, aber gleich lang
            parts.append(f"[{i + 1}:a]pan=mono|c0=0*c0[c{i}]")
        pads += f"[c{i}]"
    tmp = target.with_name(target.stem + ".tmp.mp4")
    cmd = [
        "ffmpeg", "-v", "error", "-nostats", "-progress", "pipe:1", "-y", "-i", str(source), *inputs,
        "-filter_complex", ";".join(parts) + f";{pads}join=inputs={size}:channel_layout={name}:map={places}[a]",
        "-map", "0:v:0", "-map", "[a]", *video, "-c:a", "aac", "-b:a", f"{128 * size}k", "-aac_ms", "0",
        "-movflags", "+faststart", str(tmp)]
    ffmpeg(cmd, duration, report, what)
    tmp.replace(target)
    return channels


def run(song, report=lambda fraction, detail="": None) -> None:
    meta = song.meta
    h264 = (meta.get("vcodec") or "").startswith(("avc1", "h264"))
    copy = ["-c:v", "copy"]
    encode = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p"]
    duration, play, bass = meta.get("duration") or 0, song.path("play.mp4"), song.path("bass.wav")
    mux(song.path(meta["source"]), copy if h264 else encode, [bass, song.path("rest.wav")], play, duration,
         "Tonspuren einbauen" if h264 else "Video umwandeln", lambda f, d: report(f / 2, d))
    names = meta["stems"]
    channels = mux(play, copy, [bass, *(song.path(f"stem_{n}.flac") for n in names)], song.path("stems.mp4"),
                    duration, "Einzelinstrumente einbauen", lambda f, d: report(0.5 + f / 2, d))
    song.update(instruments=[{"name": n, "channel": c} for n, c in zip(names, channels[1:])])
    for old in song.dir.glob("t[+-]*.mp4"):   # Transponiertes aus dem vorigen Stand
        old.unlink()
