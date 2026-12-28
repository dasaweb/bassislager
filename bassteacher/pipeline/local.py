"""Schritt 1 für eigene Dateien: Ton herausholen, zu reinen Tondateien ein Standbild bauen."""
import json
import subprocess
from pathlib import Path

import soundfile as sf

from .mux import ffmpeg

MAX_SECONDS = 20 * 60
ICON = Path(__file__).resolve().parents[2] / "web" / "icon.png"
SAFE = ["-protocol_whitelist", "file"]   # hochgeladene Playlisten dürfen nichts aus dem Netz nachladen


def probe(path: Path) -> dict:
    """Titel, Dauer und Spuren; ValueError, wenn sich die Datei nicht verarbeiten lässt."""
    done = subprocess.run(["ffprobe", "-v", "error", *SAFE, "-of", "json", "-show_format", "-show_streams", str(path)],
                          capture_output=True)
    info = json.loads(done.stdout.decode("utf-8", "replace") or "{}") if done.returncode == 0 else {}
    streams, form = info.get("streams", []), info.get("format", {})
    if not any(s.get("codec_type") == "audio" for s in streams):
        raise ValueError("In dieser Datei ist keine lesbare Tonspur.")
    duration = float(form.get("duration") or 0)
    if duration > MAX_SECONDS:
        raise ValueError(f"Die Datei ist länger als {MAX_SECONDS // 60} Minuten.")
    pictures = [s for s in streams if s.get("codec_type") == "video"]
    is_cover = lambda s: bool(s.get("disposition", {}).get("attached_pic"))
    tags = {k.lower(): v for s in [*streams, form] for k, v in s.get("tags", {}).items()}
    return {"duration": duration, "title": tags.get("title", "").strip(), "artist": tags.get("artist", "").strip(),
            "video": next((s for s in pictures if not is_cover(s)), None), "cover": next((s for s in pictures if is_cover(s)), None)}


def convert(*args) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def run(song, report=lambda fraction, detail="": None) -> None:
    source, mix, cover = song.path(song.meta["original"]), song.path("mix.wav"), song.path("cover.jpg")
    report(None, "Ton umwandeln")
    info = probe(source)
    # first_pts: beginnt der Ton später als das Bild, bleibt beides zusammen
    convert(*SAFE, "-i", source, "-map", "0:a:0", "-ac", 2, "-af", "aresample=44100:async=1:first_pts=0", mix)
    duration = sf.info(mix).duration
    if duration > MAX_SECONDS:
        raise RuntimeError(f"Die Datei ist länger als {MAX_SECONDS // 60} Minuten.")
    video, still = info["video"], song.path("source.mkv")
    encode = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-color_range", "tv", "-progress", "pipe:1", "-nostats"]
    if video:
        convert(*SAFE, "-ss", min(10, duration / 3), "-i", source, "-map", f"0:{video['index']}", "-frames:v", 1, "-vf", "scale=480:-2", cover)
        playable = video.get("codec_name") == "h264" and video.get("pix_fmt") == "yuv420p" and video.get("height", 0) <= 1080
        if not playable:
            ffmpeg(["ffmpeg", "-v", "error", "-y", *SAFE, "-i", str(source), "-map", f"0:{video['index']}", "-vf", "scale=-2:'2*trunc(min(720,ih)/2)'",
                    "-crf", "23", *encode, str(still)], duration, lambda f, d: report(0.1 + 0.9 * f, d), "Video umwandeln")
        name = source.name if playable else still.name
    else:
        if info["cover"]:
            convert(*SAFE, "-i", source, "-map", f"0:{info['cover']['index']}", "-frames:v", 1, "-vf", "scale=480:-2", cover)
        else:
            convert("-i", ICON, "-vf", "pad=640:360:(ow-iw)/2:(oh-ih)/2:0x14181a", "-frames:v", 1, cover)
        fit = "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2:0x14181a,scale=out_range=tv,format=yuv420p"   # Cover (JPEG) nutzen den vollen Farbumfang, Videos nicht
        ffmpeg(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", "5", "-i", str(cover), "-t", f"{duration:.3f}", "-vf", fit,
                "-g", "10", "-tune", "stillimage", *encode, str(still)], duration, lambda f, d: report(0.1 + 0.9 * f, d), "Standbild bauen")
        name = still.name
    song.update(duration=round(duration), vcodec="h264", source=name)
