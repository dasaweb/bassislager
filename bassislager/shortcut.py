"""Verknüpfung zu start.bat auf den Windows-Desktop legen, auch wenn der Server in WSL läuft."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def possible() -> bool:
    """Unter /mnt/... läge die Linux-Umgebung in einem Windows-Ordner; damit kommt start.bat nicht zurecht."""
    wsl = "WSL_DISTRO_NAME" in os.environ and not ROOT.is_relative_to("/mnt")
    return (sys.platform == "win32" or wsl) and shutil.which("powershell.exe") is not None


def create() -> None:
    script = str(ROOT / "windows" / "shortcut.ps1")
    if sys.platform != "win32":
        script = subprocess.run(["wslpath", "-w", script], capture_output=True, text=True, check=True).stdout.strip()
    done = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=30)
    if done.returncode:
        raise OSError((done.stdout or done.stderr).strip() or "unbekannter Fehler")
