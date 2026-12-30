import argparse
import socket
import threading
import time
import webbrowser

import uvicorn

from . import hardware

parser = argparse.ArgumentParser(prog="bassislager")
parser.add_argument("--host", default="0.0.0.0", help="127.0.0.1 = nur dieser Rechner")
parser.add_argument("--port", type=int, default=8321)
parser.add_argument("--open", action="store_true", help="Browser öffnen, sobald der Server läuft")
args = parser.parse_args()


def show():
    for _ in range(600):
        try:
            socket.create_connection(("127.0.0.1", args.port), 1).close()
            return webbrowser.open(f"http://localhost:{args.port}")
        except OSError:
            time.sleep(0.2)


if args.open:
    threading.Thread(target=show, daemon=True).start()
threading.Thread(target=hardware.card, daemon=True).start()   # prüfen, während die Pakete laden
from .pipeline import separate   # noqa: E402  (lädt torch, das dauert)

print(f"\n{hardware.summary(separate.MODELS, separate.default())}\n", flush=True)
uvicorn.run("bassislager.app:app", host=args.host, port=args.port)
