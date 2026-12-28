"""Schritt 1: Video und Ton von YouTube laden (eigene Dateien: local.py)."""
import os
import shutil
import subprocess
from pathlib import Path

import yt_dlp

from . import local
from .local import MAX_SECONDS


def node_path() -> str | None:
    """Neuestes Node >= 22 (yt-dlp lehnt ältere Versionen ab)."""
    found = []
    for p in [*Path.home().glob(".nvm/versions/node/v*/bin/node"), shutil.which("node")]:
        if p:
            v = subprocess.run([str(p), "--version"], capture_output=True, text=True).stdout.strip()
            found.append((tuple(int(x) for x in v.lstrip("v").split(".")), str(p)))
    best = max(found, default=None)
    return best[1] if best and best[0][0] >= 22 else None


def _mb(n: float) -> str:
    return f"{n / 1e6:.1f}".replace(".", ",")


def run(song, report=lambda fraction, detail="": None) -> None:
    if song.local:
        return local.run(song, report)
    report(None, "Video-Infos abrufen")
    sizes: dict[str, float] = {}   # erwartete Bytes je Format (Bild und Ton kommen einzeln)
    done: dict[str, float] = {}

    def hook(d):
        if d["status"] not in {"downloading", "finished"}:
            return
        fmt = d["info_dict"].get("format_id", "")
        got = d.get("downloaded_bytes") or 0
        done[fmt] = got
        sizes[fmt] = d.get("total_bytes") or d.get("total_bytes_estimate") or max(got, sizes.get(fmt, 0))
        total = sum(sizes.values())
        kind = "Ton" if d["info_dict"].get("vcodec") == "none" else "Bild"
        speed = f" · {_mb(d['speed'])} MB/s" if d.get("speed") else ""
        report(0.9 * min(1, sum(done.values()) / total) if total else None,
               f"{kind}: {_mb(got)} von {_mb(sizes[fmt])} MB{speed}")

    node = os.environ.get("BASSTEACHER_NODE") or node_path()
    opts = {
        "format": "bv*[vcodec^=avc1][height<=720]+ba/b[height<=720]/bv*+ba/b",
        "outtmpl": str(song.path("source.%(ext)s")),
        "merge_output_format": "mkv",
        "overwrites": True, "noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True,
        "progress_hooks": [hook],
        "js_runtimes": {"node": {"path": node}} if node else {"deno": {}},
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={song.id}", download=False)
        if info.get("is_live"):
            raise RuntimeError("Livestreams gehen nicht.")
        if (info.get("duration") or 0) > MAX_SECONDS:
            raise RuntimeError(f"Video ist länger als {MAX_SECONDS // 60} Minuten.")
        for f in info.get("requested_formats") or []:
            sizes[f["format_id"]] = f.get("filesize") or f.get("filesize_approx") or 0
        info = ydl.process_ie_result(info, download=True)
    source = Path(info["requested_downloads"][0]["filepath"])
    report(0.93, "Ton umwandeln")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-vn", "-ac", "2", "-ar", "44100",
                    str(song.path("mix.wav"))], check=True)
    song.update(title=info["title"], channel=info.get("channel"), duration=info["duration"],
                vcodec=info.get("vcodec"), source=source.name)
