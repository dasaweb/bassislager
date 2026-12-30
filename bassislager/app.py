"""Web-App: API plus statische Dateien."""
import hashlib
import io
import re
import subprocess
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

import numpy as np
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import cache, hardware, shortcut, update
from .cache import Song, ordered, read_order, video_id, write_json, write_order
from .jobs import STAGES, Transposer, Worker, affected, is_ready, pending
from .pipeline import key, local, separate, transpose
from .pipeline.cleanup import LEVELS, notes_for
from .pipeline.alphatex import render
from .pipeline.fretting import MAX_FRET, Style, assign, by_hand, parse_tuning, pattern, strings_for
from .pipeline.quantize import quantize
from .pipeline.transcribe import METHOD_TIP, METHODS, method_for, to_midi

WEB = Path(__file__).resolve().parent.parent / "web"
app = FastAPI(title="Bassislager")
worker = Worker()
transposer = Transposer()
Detail = Annotated[int, Query(ge=0, lt=len(LEVELS))]   # 0 = wenige Noten, höchste Stufe = alles Erkannte
By = Annotated[int, Query(ge=-transpose.LIMIT, le=transpose.LIMIT)]   # Halbtöne


class Link(BaseModel):
    url: str


def known(vid: str) -> Song:
    try:
        song = Song(vid)
    except ValueError:
        raise HTTPException(404, "Unbekannter Song")
    if not song.path("meta.json").exists():
        raise HTTPException(404, "Unbekannter Song")
    return song


def describe(song: Song) -> dict:
    meta, job = song.meta, worker.state.get(song.id)
    ready = is_ready(song) and not (job and job["status"] in {"queued", "running"})
    out = {"id": song.id, "title": meta.get("title") or song.id, "channel": meta.get("channel"),
           "duration": meta.get("duration"), "url": None if song.local else f"https://www.youtube.com/watch?v={song.id}",
           "instruments": meta.get("instruments", []), "separator": separate.model_for(song), "method": method_for(song),
           "done": list(meta["stages"]),
           "status": "ready" if ready else "interrupted", "playable": ready, "outdated": ready and bool(pending(song))}
    todo = pending(song)
    out["steps"] = {name: {"status": "cached" if name not in todo else "outdated" if name in meta["stages"] else "waiting"}
                    for name, *_ in STAGES}
    if job:
        out |= {k: v for k, v in job.items() if k != "steps"}
        # laufende Schritte: verstrichene Zeit jetzt berechnen, nicht erst bei der nächsten Meldung
        out["steps"] |= {name: {**{k: v for k, v in s.items() if k != "began"},
                               **({"seconds": round(time.monotonic() - s["began"], 1)}
                                  if s["status"] == "running" else {})}
                        for name, s in list(job.get("steps", {}).items())}
    return out


@app.get("/api/songs")
def list_songs():
    gpu, default = hardware.card().usable, separate.default()
    models = [{"name": n, "label": f"{m.label} (ca. {m.minutes(gpu)} Min.{'' if gpu else ' ohne Grafikkarte'})", "splits": m.splits,
               "hint": f"{m.label}: ca. {m.minutes(gpu)} Min., {m.note}" + (" (voreingestellt)" if n == default else "")}
              for n, m in separate.MODELS.items()]
    return {"models": models, "methods": [{"name": n, "label": label, "hint": hint} for n, (label, hint) in METHODS.items()], "method_tip": METHOD_TIP,
            "hardware": [hardware.verdict(), hardware.measured()],
            "stages": [{"name": s[0], "label": s[1], "affects": affected(s[0])[1:]} for s in STAGES],
            "songs": [describe(s) for s in ordered()]}


@app.put("/api/order")
def set_order(ids: list[str]):
    write_order(ids)
    return read_order()


@app.post("/api/songs")
def add_song(link: Link):
    try:
        song = Song(video_id(link.url))
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not is_ready(song):
        worker.submit(song)
    return describe(song)


MAX_BYTES = 1 << 30


@app.post("/api/files")
async def add_file(request: Request, name: Annotated[str, Query(max_length=300)]):
    """Eigene Ton- oder Videodatei; der Inhalt kommt unverpackt im Rumpf. Dieselbe Datei ergibt denselben Song."""
    cache.DATA.mkdir(parents=True, exist_ok=True)
    digest, size = hashlib.sha256(), 0
    with tempfile.NamedTemporaryFile(dir=cache.DATA, prefix=".upload-", delete=False) as out:
        path = Path(out.name)
        try:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(413, "Die Datei ist größer als 1 GB.")
                digest.update(chunk)
                out.write(chunk)
        except BaseException:
            out.close()
            path.unlink(missing_ok=True)
            raise
    try:
        info = await run_in_threadpool(local.probe, path)
        song = Song(f"file-{digest.hexdigest()[:16]}")
        if not song.path("meta.json").exists():
            title, suffix = Path(name).stem, Path(name).suffix.lower()
            if info["title"]:
                title = " - ".join(x for x in (info["artist"], info["title"]) if x)
            original = "original" + (suffix if re.fullmatch(r"\.[a-z0-9]{1,5}", suffix) else "")
            song.dir.mkdir(exist_ok=True)
            path.replace(song.path(original))
            song.update(title=title or "Ohne Titel", channel="Eigene Datei", original=original)
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        path.unlink(missing_ok=True)
    if not is_ready(song):
        worker.submit(song)
    return describe(song)


@app.post("/api/songs/{vid}/refresh")
def refresh(vid: str, start: str | None = None, model: str | None = None, method: str | None = None):
    """Veraltete Schritte neu rechnen; mit start ab diesem Schritt samt allen abhängigen.
    model wählt das Trennmodell, method die Notenerkennung, wenn dieser Schritt dabei ist."""
    song = known(vid)
    if start and start not in {s[0] for s in STAGES}:
        raise HTTPException(400, "Unbekannter Schritt")
    if model and (start not in {"download", "separate"} or model not in separate.MODELS):
        raise HTTPException(400, "Dieses Trennmodell ist nicht verfügbar")
    if method and (start not in {"download", "separate", "transcribe"} or method not in METHODS):
        raise HTTPException(400, "Diese Notenerkennung ist nicht verfügbar")
    if start or pending(song):
        worker.submit(song, start, model, method)
    return describe(song)


@app.get("/api/songs/{vid}")
def get_song(vid: str):
    return describe(known(vid))


@app.delete("/api/songs/{vid}")
def delete_song(vid: str):
    song = known(vid)
    try:
        if not worker.delete(song):
            raise HTTPException(409, "Wird gerade analysiert. Bitte warten, bis das fertig ist.")
    except PermissionError:
        raise HTTPException(409, cache.IN_USE)
    write_order(read_order())   # kommt der Song wieder, steht er als neuer oben
    return {"deleted": vid}


class Fret(BaseModel):
    """Von Hand gewählte Saite (1 = höchste) für die Note mit diesem Einsatz und Originalton."""
    time: float
    pitch: int
    string: Annotated[int, Field(ge=1, le=5)]


fret_lock = threading.Lock()


def read_frets(song: Song) -> list[dict]:
    return song.read("frets.json") if song.path("frets.json").exists() else []


@app.put("/api/songs/{vid}/frets")
def choose_strings(vid: str, frets: list[Fret], replace: bool = False):
    """Saiten merken; replace ersetzt alle bisherigen. Antwort: der Stand davor, zum Rückgängigmachen."""
    song = known(vid)
    new = [f.model_dump() for f in frets]
    with fret_lock:
        before = read_frets(song)
        kept = [] if replace else [f for f in before if not any(
            f["pitch"] == n["pitch"] and abs(f["time"] - n["time"]) < 0.08 for n in new)]
        write_json(song.path("frets.json"), sorted(kept + new, key=lambda f: f["time"]))
    return before


@app.delete("/api/songs/{vid}/frets")
def forget_strings(vid: str):
    with fret_lock:
        known(vid).path("frets.json").unlink(missing_ok=True)
    return {}


@app.get("/api/songs/{vid}/tab")
def get_tab(vid: str, tuning: str = "28,33,38,43", shift: int = 0, by: By = 0,
            staff: Literal["tabs", "score", "both"] = "tabs", detail: Detail = 2,
            position: Annotated[int, Query(ge=0, le=MAX_FRET)] = 0, open: Literal["prefer", "neutral", "avoid"] = "prefer",
            reach: Annotated[int, Query(ge=3, le=5)] = 4,
            scale: bool = False, finger: Annotated[int, Query(ge=0, le=4)] = 0, root: Annotated[int, Query(ge=0, le=5)] = 0,
            tonic: Annotated[int | None, Query(ge=0, le=11)] = None,
            mode: Literal["major", "minor", "dorian", "mixolydian", "phrygian", "lydian"] | None = None, degrees: bool = False):
    """scale: nach dem Tonleiter-Pattern greifen, Grundton mit finger auf Saite root (0 = automatisch).
    tonic (in der Originaltonart) und mode überstimmen die erkannte Tonart."""
    song = known(vid)
    try:
        open_strings = parse_tuning(tuning)
    except ValueError:
        raise HTTPException(400, "Ungültige Stimmung")
    if not is_ready(song):
        raise HTTPException(409, "Noch nicht fertig")
    beats = song.read("beats.json")
    try:
        notes = [{**n, "pitch": n["pitch"] + by} for n in notes_for(song, detail)]
        score = quantize(notes, beats["beats"], beats["downbeats"], shift)
    except RuntimeError as e:
        raise HTTPException(422, str(e))
    found = key.of_song(song, [replace(n, pitch=n.pitch - by) for n in score.notes], {b.start for b in score.bars})
    base = ((found["tonic"] if tonic is None else tonic) + by) % 12
    mode = mode or found["mode"]
    homes = pattern(base, key.MODES[mode][1], open_strings, finger, root if root <= len(open_strings) else 0) if scale else ()
    frets = assign([n.pitch for n in score.notes], open_strings, Style(position, open, reach, homes))
    chosen = read_frets(song)
    own = by_hand(frets, score.notes, open_strings, chosen, by)
    bar_of = np.searchsorted([b.start for b in score.bars], [n.start for n in score.notes], "right") - 1
    return {"tex": render(score, song.meta.get("title", vid), open_strings, staff, frets=frets, signature=key.signature(base, mode),
                          texts=[key.degree(n.pitch, base) for n in score.notes] if degrees else None), "bpm": score.bpm,
            "chosen": len(chosen), "key": found,
            "notes": [{"time": n.time, "pitch": n.pitch - by, "string": f[0], "own": o, "strings": strings_for(n.pitch, open_strings),
                       "bar": int(b), "at": n.start - score.bars[b].start}
                      for n, f, o, b in zip(score.notes, frets, own, bar_of)],
            "bars": [{"time": b.time, "beats": b.beats} for b in score.bars]}


@app.get("/api/songs/{vid}/transpose")
def transpose_status(vid: str, by: By):
    return transposer.status(known(vid), by)


@app.post("/api/songs/{vid}/transpose")
def start_transpose(vid: str, by: By):
    song = known(vid)
    if describe(song)["status"] in {"queued", "running"} or not is_ready(song):
        raise HTTPException(409, "Erst die Analyse abwarten, dann transponieren.")
    return transposer.start(song, by)


@app.get("/api/songs/{vid}/bass.mid")
def midi(vid: str, by: By = 0, detail: Detail = 2):
    song = known(vid)
    if not song.path("notes.json").exists():
        raise HTTPException(404, "Noch nicht fertig")
    out = io.BytesIO()
    to_midi(notes_for(song, detail), by).write(out)
    name = f"{song.meta.get('title', vid)} - Bass{f' ({by:+d})' if by else ''}.mid".replace("/", "-")
    return Response(out.getvalue(), media_type="audio/midi",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@app.get("/media/{vid}/cover.jpg")
def cover(vid: str):
    """Bild zu einer eigenen Datei; solange es fehlt, das Logo."""
    path = known(vid).path("cover.jpg")
    return FileResponse(path if path.exists() else local.ICON, headers={"Cache-Control": "no-cache"})


@app.get("/media/{vid}/{name}.mp4")
def media(vid: str, name: Literal["play", "stems"], by: By = 0):
    path = transpose.file(known(vid), by, name)
    if not path.exists():
        raise HTTPException(404, "Noch nicht fertig")
    return FileResponse(path, media_type="video/mp4")


def at_home(request: Request) -> bool:
    """Nur am Rechner selbst anbieten, nicht am Handy: die Verknüpfung landet auf dem Desktop des Servers."""
    return request.client.host in {"127.0.0.1", "::1"} and shortcut.possible()


@app.get("/api/shortcut")
def shortcut_status(request: Request):
    return {"possible": at_home(request)}


@app.post("/api/shortcut")
def create_shortcut(request: Request):
    if not at_home(request):
        raise HTTPException(403, "Das geht nur in Windows, direkt am Rechner.")
    try:
        shortcut.create()
    except (OSError, subprocess.SubprocessError) as e:
        raise HTTPException(500, f"Verknüpfung nicht angelegt: {e}")
    return {"ok": True}


@app.get("/api/update")
def update_status():
    return update.status()


@app.put("/api/restart")
def restart():
    if worker.busy() or transposer.busy():
        raise HTTPException(409, "Es wird noch gerechnet. Danach neu starten.")
    if error := update.check():
        raise HTTPException(500, f"Neustart abgebrochen, der neue Code startet nicht: {error}")
    if worker.busy() or transposer.busy():   # während der Prüfung dazugekommen
        raise HTTPException(409, "Es wird noch gerechnet. Danach neu starten.")
    update.restart()
    return {"boot": update.BOOT}


class Web(StaticFiles):
    """Browser soll immer nachfragen, sonst läuft nach Änderungen alter Code weiter."""
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/", Web(directory=WEB, html=True))
