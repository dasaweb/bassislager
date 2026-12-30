"""Ein Hintergrund-Worker, der fehlende oder veraltete Schritte der Reihe nach rechnet."""
import queue
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from .cache import IN_USE, Song
from .pipeline import beats, download, mux, separate, transcribe, transpose

# Name, Anzeige, Funktion, Version (bei Änderungen am Schritt erhöhen), Eingaben
STAGES = [
    ("download", "Song laden", download.run, 1, []),
    ("separate", "Instrumente trennen", separate.run, 2, ["download"]),
    ("beats", "Takt erkennen", beats.run, 1, ["download"]),
    ("transcribe", "Noten erkennen", transcribe.run, 2, ["separate"]),
    ("mux", "Player-Datei bauen", mux.run, 2, ["separate"]),
]


def stamps(song: Song) -> dict[str, str]:
    """Sollzustand: Version je Schritt, verkettet mit denen seiner Eingaben."""
    choice = {"separate": f":{separate.model_for(song)}",
              "transcribe": ":mono" if transcribe.method_for(song) == "mono" else ""}   # ohne Zusatz: mehrstimmig
    out: dict[str, str] = {}
    for name, _, _, version, deps in STAGES:
        own = f"{name}:{version}" + choice.get(name, "")
        out[name] = "|".join([own, *(out[d] for d in deps)])
    return out


def pending(song: Song) -> list[str]:
    done, want = song.meta["stages"], stamps(song)
    return [name for name, *_ in STAGES if done.get(name) != want[name]]


def affected(start: str) -> list[str]:
    """Der Schritt selbst und alle, die direkt oder indirekt von ihm abhängen."""
    out = [start]
    for name, _, _, _, deps in STAGES:
        if set(deps) & set(out):
            out.append(name)
    return out


def is_ready(song: Song) -> bool:
    """Abspielbar, auch wenn inzwischen ein neueres Modell verfügbar wäre."""
    return all(name in song.meta["stages"] for name, *_ in STAGES)


def process(song: Song, progress=lambda name, status, fraction=None, detail="": None) -> None:
    want, todo = stamps(song), pending(song)
    for name, _, run, *_ in STAGES:
        if name in todo:
            progress(name, "running")
            run(song, lambda fraction, detail="", name=name: progress(name, "running", fraction, detail))
            song.mark(name, want[name])
            progress(name, "done", 1.0)


class Transposer:
    """Rechnet Tonarten der Reihe nach, unabhängig von den Analysen."""
    def __init__(self):
        self.pool = ThreadPoolExecutor(1)
        self.jobs: dict[tuple[str, int], dict] = {}
        self.lock = threading.Lock()

    def busy(self) -> bool:
        return any(job["status"] == "running" for job in list(self.jobs.values()))

    def status(self, song: Song, by: int) -> dict:
        job = self.jobs.get((song.id, by))
        if job and job["status"] == "running":
            return dict(job)
        return {"status": "ready"} if transpose.is_done(song, by) else job or {"status": "missing"}

    def start(self, song: Song, by: int) -> dict:
        with self.lock:
            now = self.status(song, by)
            if now["status"] not in {"ready", "running"}:
                now = self.jobs[song.id, by] = {"status": "running"}
                self.pool.submit(self._run, song, by, now)
            return now

    def _run(self, song: Song, by: int, job: dict) -> None:
        began = time.monotonic()

        def report(fraction):   # left: Restsekunden nach dem bisherigen Tempo
            used = time.monotonic() - began
            job.update(fraction=round(fraction, 3), left=round(used * (1 - fraction) / fraction) if fraction else None)
        try:
            transpose.run(song, by, report)
            self.jobs.pop((song.id, by), None)
        except Exception as e:
            traceback.print_exc()
            job.update(status="error", error=IN_USE if isinstance(e, PermissionError) else str(e)[:300] or type(e).__name__)


class Worker:
    def __init__(self):
        self.queue: queue.Queue[str] = queue.Queue()
        self.state: dict[str, dict] = {}
        self.lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()

    def submit(self, song: Song, start: str | None = None, model: str | None = None,
               method: str | None = None) -> None:
        """Offene Schritte rechnen; mit start auch diesen und alle davon abhängigen neu."""
        with self.lock:
            if self.state.get(song.id, {}).get("status") in {"queued", "running"}:
                return
            chosen = model or separate.model_for(song)
            song.update(separator=chosen if chosen in separate.MODELS else separate.default(),
                        method=method or transcribe.method_for(song))
            if start:   # nur als veraltet markieren: scheitert der Lauf, bleibt der Song abspielbar
                done = song.meta["stages"]
                song.update(stages={**done, **{n: "neu berechnen" for n in affected(start) if n in done}})
            self.state[song.id] = {"status": "queued"}
            self.queue.put(song.id)

    def busy(self) -> bool:
        return any(job["status"] in {"queued", "running"} for job in list(self.state.values()))

    def delete(self, song: Song) -> bool:
        """Song samt Warteschlangenplatz löschen; False, solange er gerade gerechnet wird."""
        with self.lock:
            if self.state.get(song.id, {}).get("status") == "running":
                return False
            song.delete()
            self.state.pop(song.id, None)
            return True

    def _loop(self) -> None:
        while True:
            song = Song(self.queue.get())
            with self.lock:
                if self.state.get(song.id, {}).get("status") != "queued":
                    continue   # inzwischen gelöscht
                self.state[song.id] = {"status": "running"}
            try:
                process(song, self._tracker(song))
                self.state.pop(song.id, None)
            except Exception as e:
                traceback.print_exc()
                message = IN_USE if isinstance(e, PermissionError) else str(e).removeprefix("ERROR: ").split("\n")[0][:300]
                steps = self.state.get(song.id, {}).get("steps", {})
                for step in steps.values():
                    if step["status"] == "running":
                        step["status"] = "error"
                self.state[song.id] = {"status": "error", "error": message or type(e).__name__, "steps": steps}

    def _tracker(self, song: Song):
        """Fortschritt je Schritt für die Oberfläche mitschreiben."""
        todo = pending(song)
        steps = {name: {"status": "waiting"} if name in todo else {"status": "cached"} for name, *_ in STAGES}
        self.state[song.id] = {"status": "running", "steps": steps}
        began: dict[str, float] = {}

        def progress(name, status, fraction=None, detail=""):
            now = time.monotonic()
            began.setdefault(name, now)
            if fraction is not None:   # nie rückwärts laufen
                fraction = round(max(fraction, steps[name].get("fraction") or 0), 4)
            steps[name] = {"status": status, "fraction": fraction, "detail": detail,
                           "began": began[name], "seconds": round(now - began[name], 1)}
        return progress
