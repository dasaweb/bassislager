"""Beim Start nach einer neuen Version auf GitHub sehen und sie auf Wunsch einspielen.

Läuft vor dem Paketabgleich aus start.sh und start.bat, darum nur Standardbibliothek.
Rückgabe UPDATED heißt: Dateien sind neu, das Startskript soll sich selbst neu starten."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/dasaweb/bassislager"
LATEST = "https://api.github.com/repos/dasaweb/bassislager/releases/latest"
UPDATED = 43
WAIT = 10       # Sekunden Bedenkzeit, dann startet die vorhandene Version
KEEP = {"data", ".venv", "tools", "vendor-models", "hoerproben", ".git", ".update"}   # nie anfassen


class Failed(Exception):
    """Mit einer Meldung, die so im Fenster stehen darf."""


def number(text: str) -> tuple[int, ...]:
    """„v0.2.0“ -> (0, 2, 0); alles andere ist keine Version."""
    if not re.fullmatch(r"v?\d+(\.\d+){1,3}", text):
        raise Failed(f"Unbekannte Versionsangabe: {text[:40]!r}")
    return tuple(map(int, text.lstrip("v").split(".")))


def version(folder: Path) -> str:
    return tomllib.loads((folder / "pyproject.toml").read_text("utf-8"))["project"]["version"]


def fetch(url: str, timeout: float):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "bassislager"}), timeout=timeout)


def latest() -> dict | None:
    """Neueste veröffentlichte Version, falls sie neuer ist als diese hier."""
    try:
        with fetch(LATEST, 4) as r:
            release = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:   # noch nichts veröffentlicht
            return None
        raise
    return release if number(release["tag_name"]) > number(version(ROOT)) else None


def notes(release: dict, most: int = 12) -> list[str]:
    """Beschreibung fürs Fenster, ohne Steuerzeichen."""
    text = "".join(c for c in release.get("body") or "" if c == "\n" or c.isprintable())
    lines = [line[:110] for line in text.split("\n") if line.strip()]
    return lines[:most] + (["…"] if len(lines) > most else [])


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, errors="replace", timeout=120,
                          stdin=subprocess.DEVNULL, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if done.returncode:
        raise Failed((done.stderr.strip().splitlines() or ["git ist fehlgeschlagen"])[-1])
    return done.stdout.strip()


def obstacle() -> str | None:
    """Warum sich ein mit git geholter Ordner nicht aktualisieren lässt."""
    if not shutil.which("git"):
        return "git wurde nicht gefunden"
    if git("status", "--porcelain"):
        return "im Ordner sind eigene Änderungen"
    if git("branch", "--show-current") != "main":
        return "es ist nicht der Branch main ausgecheckt"
    return None


def by_git(tag: str) -> None:
    git("fetch", "--quiet", REPO + ".git", f"refs/tags/{tag}")
    git("merge", "--quiet", "--ff-only", "FETCH_HEAD")   # scheitert bei eigenen Commits, ohne etwas zu ändern


def by_zip(tag: str) -> None:
    """Neue Dateien erst vollständig laden und prüfen, dann austauschen. Bei einem Fehler kommt der alte Stand zurück."""
    work = ROOT / ".update"
    shutil.rmtree(work, ignore_errors=True)
    new, old = work / "neu", work / "vorher"   # „vorher“ bleibt bis zum nächsten Update liegen
    new.mkdir(parents=True)
    with fetch(f"{REPO}/archive/refs/tags/{tag}.zip", 30) as r, open(work / "neu.zip", "wb") as f:
        shutil.copyfileobj(r, f)
    with zipfile.ZipFile(work / "neu.zip") as z:
        for item in z.infolist():
            path = Path(z.extract(item, new))
            if os.name == "posix" and path.is_file() and item.external_attr >> 16 & 0o100:
                path.chmod(0o755)
    (work / "neu.zip").unlink()
    tops = list(new.iterdir())
    if len(tops) != 1 or not (tops[0] / "start.bat").is_file() or number(version(tops[0])) != number(tag):
        raise Failed("Das geladene Paket ist unvollständig")
    names = [p.relative_to(tops[0]) for p in sorted(tops[0].rglob("*")) if p.is_file()]
    names = [n for n in names if n.parts[0] not in KEEP]
    changed: list[Path] = []
    try:
        for name in names:
            target, saved = ROOT / name, old / name
            if target.exists():
                if target.read_bytes() == (tops[0] / name).read_bytes():
                    continue
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, saved)
            target.parent.mkdir(parents=True, exist_ok=True)
            changed.append(name)
            os.replace(tops[0] / name, target)
    except OSError:
        for name in changed:
            if (old / name).exists():
                shutil.copy2(old / name, ROOT / name)
            else:
                (ROOT / name).unlink(missing_ok=True)
        raise
    shutil.rmtree(new, ignore_errors=True)


def key(seconds: float) -> str:
    """Ein Tastendruck, leer nach Ablauf der Zeit."""
    end = time.monotonic() + seconds
    if os.name == "nt":
        import msvcrt
        while msvcrt.kbhit():   # frühere Tastendrücke zählen nicht
            msvcrt.getwch()
        while time.monotonic() < end:
            if msvcrt.kbhit():
                return msvcrt.getwch().lower()
            time.sleep(0.05)
        return ""
    import select
    import termios
    import tty
    before = termios.tcgetattr(sys.stdin)
    try:
        tty.setcbreak(sys.stdin, termios.TCSAFLUSH)
        return os.read(sys.stdin.fileno(), 1).decode(errors="replace").lower() if select.select([sys.stdin], [], [], seconds)[0] else ""
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, before)


def agreed() -> bool:
    print(f"Jetzt aktualisieren? J = ja, N = nein (ohne Antwort geht es in {WAIT} Sekunden normal weiter) ", end="", flush=True)
    end = time.monotonic() + WAIT
    while (left := end - time.monotonic()) > 0:
        if (answer := key(left)) in {"j", "y", "n"}:
            print(answer.upper())
            return answer != "n"
    print()
    return False


def main() -> int:
    if any(ROOT.glob("keine-updates*")):
        return 0
    try:
        release = latest()
    except Exception:   # offline, GitHub gestört, Antwort unlesbar: nie den Start verhindern
        print("Nach Updates konnte gerade nicht gesehen werden.")
        return 0
    if not release:
        return 0
    try:
        tag, cloned = release["tag_name"], (ROOT / ".git").exists()
        print(f"\nNeue Version {tag} verfügbar (installiert: {version(ROOT)})")
        for line in notes(release):
            print("  " + line)
        if cloned and (why := obstacle()):
            print(f"Nicht automatisch aktualisierbar: {why}. Von Hand: git pull\n")
            return 0
        if not sys.stdin.isatty():
            print(f"Zum Aktualisieren im Fenster starten oder hier laden: {REPO}/releases\n")
            return 0
        if not agreed():
            return 0
        print("Wird aktualisiert ...")
        (by_git if cloned else by_zip)(tag)
    except Exception as e:
        print(f"Das Update hat nicht geklappt: {e}\nEs startet die vorhandene Version.\n")
        return 0
    print(f"Version {tag} ist eingespielt.\n")
    return UPDATED


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
