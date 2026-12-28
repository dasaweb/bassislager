"""Welche Grafikkarte rechnet, und was das für Dauer und Modellwahl heißt."""
import subprocess
import sys
from functools import lru_cache
from typing import NamedTuple

MIN_BYTES = 2.9e9   # so viel braucht Demucs mindestens (Karten mit „3 GB“ melden etwas weniger)
# Wirklich rechnen lassen: sehr alte Karten erkennt torch zwar, kann sie aber nicht mehr nutzen.
PROBE = ("import torch; torch.ones(8, device='cuda').sum().item(); p = torch.cuda.get_device_properties(0); "
         "print(p.total_memory, p.name)")


class Card(NamedTuple):
    usable: bool
    name: str = ""
    size: int = 0


def _output(*command) -> str:
    try:
        done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=90)
        return done.stdout.strip() if done.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


@lru_cache(maxsize=1)
def card() -> Card:
    """In einem eigenen Prozess geprüft, damit der wartende Server die Karte nicht belegt."""
    size, _, name = _output(sys.executable, "-c", PROBE).rpartition("\n")[2].partition(" ")
    if size.isdigit():
        return Card(int(size) >= MIN_BYTES, name, int(size))
    return Card(False, _output("nvidia-smi", "--query-gpu=name", "--format=csv,noheader").partition("\n")[0])


def verdict() -> str:
    """Rechnet die Karte, und wenn nicht, warum?"""
    found = card()
    size = f"{found.size / 2 ** 30:.0f} GB"
    if found.usable:
        return f"Grafikkarte: {found.name} ({size}) wird verwendet."
    if found.size:
        return f"Grafikkarte: {found.name} hat mit {size} zu wenig Speicher (nötig: 3 GB). Es rechnet der Prozessor."
    if found.name:
        return (f"Grafikkarte: {found.name} gefunden, aber nicht nutzbar. Es rechnet der Prozessor. "
                "Vielleicht hilft ein neuer NVIDIA-Treiber. Sehr alte Karten werden nicht mehr unterstützt.")
    return "Grafikkarte: keine von NVIDIA gefunden. Es rechnet der Prozessor, das geht auch, dauert aber länger."


def measured() -> str:
    where = "einer GTX 1650" if card().usable else "einem Laptop mit 6 Kernen (i7-10710U)"
    return f"Gemessen auf {where}, je nach Rechner geht es schneller oder langsamer."


def summary(models: dict, default: str) -> str:
    """Hinweis fürs Startfenster: Karte, erwartete Dauer, Modelle."""
    lines = [verdict().replace("Prozessor. ", "Prozessor.\n"), "",
             "Modelle zum Trennen und erwartete Dauer für einen Song von 4 Minuten:"]
    for name, model in models.items():
        lines.append(f"  {model.label + ':':<20}ca. {model.minutes(card().usable):>2} Min.   {model.note}"
                     + ("   [voreingestellt]" if name == default else ""))
    lines += [measured(), "Das Modell lässt sich je Song unter „Schritte“ wechseln. Fertige Songs öffnen sofort."]
    return "\n".join(lines)
