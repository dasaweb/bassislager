"""Erkennen, ob sich der Code geändert hat, und den Server auf Knopfdruck neu starten."""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def stamp(folder: str, pattern: str) -> str:
    files = sorted((ROOT / folder).rglob(pattern))
    return f"{len(files)}-{max(p.stat().st_mtime_ns for p in files)}"


STARTED = stamp("bassislager", "*.py")
BOOT = str(time.time_ns())   # kennzeichnet diesen Serverlauf


def status() -> dict:
    """restart: Python-Code ist neuer als der laufende Server. web: Stand der Oberfläche."""
    return {"restart": stamp("bassislager", "*.py") != STARTED, "web": stamp("web", "*.*"), "boot": BOOT}


def check() -> str | None:
    """Neuen Code in einem eigenen Prozess laden; Fehlermeldung, falls er nicht startet."""
    test = subprocess.run([sys.executable, "-c", "import bassislager.app"], cwd=ROOT, capture_output=True, text=True)
    return None if test.returncode == 0 else (test.stderr.strip().splitlines() or ["unbekannter Fehler"])[-1]


def restart() -> None:
    """Prozess durch sich selbst ersetzen (gleiches Terminal, gleiche Optionen), sobald die Antwort raus ist."""
    def swap():
        time.sleep(0.3)
        if "BASSISLAGER_LOOP" in os.environ:   # start.bat startet neu; Windows kann Prozesse nicht ersetzen
            os._exit(42)
        os.execv(sys.executable, [sys.executable, "-m", "bassislager", *(a for a in sys.argv[1:] if a != "--open")])
    threading.Thread(target=swap, daemon=True).start()
