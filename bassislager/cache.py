"""Cache: ein Ordner pro Song, meta.json merkt sich Version/Modell je Schritt."""
import json
import os
import re
import shutil
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

DATA = Path(os.environ.get("BASSISLAGER_DATA", Path(__file__).resolve().parent.parent / "data"))
ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")          # YouTube
FILE_RE = re.compile(r"^file-[0-9a-f]{16}$")        # eigene Datei: Anfang ihrer Prüfsumme
YT_HOSTS = {"youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com"}


def video_id(link: str) -> str:
    """Video-ID aus beliebigem YouTube-Link (oder der ID selbst); ValueError sonst."""
    link = link.strip()
    if ID_RE.match(link):
        return link
    url = urlparse(link if "://" in link else "https://" + link)
    host = (url.hostname or "").removeprefix("www.")
    parts = [p for p in url.path.split("/") if p]
    candidate = ""
    if host == "youtu.be" and parts:
        candidate = parts[0]
    elif host in YT_HOSTS:
        if parts[:1] == ["watch"]:
            candidate = parse_qs(url.query).get("v", [""])[0]
        elif len(parts) >= 2 and parts[0] in {"embed", "shorts", "live", "v"}:
            candidate = parts[1]
    if not ID_RE.match(candidate):
        raise ValueError("Das ist kein gültiger YouTube-Link.")
    return candidate


IN_USE = "Windows sperrt noch eine Datei dieses Songs. Bitte den Player überall schließen und nochmal versuchen."


def patient(action):
    """Unter Windows sperrt jeder Lesezugriff eine Datei kurz; dann gleich nochmal versuchen."""
    for _ in range(50):
        try:
            return action()
        except PermissionError:
            time.sleep(0.02)
    return action()


def read_json(path: Path):
    return json.loads(patient(lambda: path.read_text(encoding="utf-8")))


def write_json(path: Path, value) -> None:
    """Atomar schreiben, damit ein Abbruch nie halbe Dateien hinterlässt."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    patient(lambda: tmp.replace(path))


class Song:
    def __init__(self, vid: str):
        self.local = bool(FILE_RE.match(vid))
        if not self.local and not ID_RE.match(vid):
            raise ValueError("Ungültige Video-ID")
        self.id = vid
        self.dir = DATA / vid

    def path(self, name: str) -> Path:
        return self.dir / name

    @property
    def meta(self) -> dict:
        p = self.path("meta.json")
        return read_json(p) if p.exists() else {"id": self.id, "stages": {}}

    def update(self, **values) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        write_json(self.path("meta.json"), {**self.meta, **values})

    def mark(self, stage: str, stamp) -> None:
        self.update(stages={**self.meta["stages"], stage: stamp})

    def delete(self) -> None:
        """Alles zu diesem Song entfernen; erst umbenennen, damit nie ein halber Eintrag sichtbar ist."""
        trash = self.dir.with_name(f"{self.id}.deleted")
        shutil.rmtree(trash, ignore_errors=True)   # Rest eines abgebrochenen Löschens
        patient(lambda: self.dir.rename(trash))
        shutil.rmtree(trash)

    def read(self, name: str):
        return read_json(self.path(name))


def songs() -> list[Song]:
    if not DATA.exists():
        return []
    return [Song(p.name) for p in DATA.iterdir() if (ID_RE.match(p.name) or FILE_RE.match(p.name)) and (p / "meta.json").exists()]


def read_order() -> list[str]:
    """Von Hand festgelegte Reihenfolge der Songliste (Video-IDs)."""
    path = DATA / "order.json"
    return read_json(path) if path.exists() else []


def write_order(ids: list[str]) -> None:
    present = {s.id for s in songs()}
    write_json(DATA / "order.json", [i for i in dict.fromkeys(ids) if i in present])


def ordered() -> list[Song]:
    """Neue Songs zuerst (jüngste oben), danach die festgelegte Reihenfolge."""
    place = {vid: i for i, vid in enumerate(read_order())}
    return sorted(songs(), key=lambda s: (place.get(s.id, -1), -s.path("meta.json").stat().st_mtime))
