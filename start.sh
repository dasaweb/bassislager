#!/usr/bin/env bash
# Bassislager unter Linux oder WSL starten. Beim ersten Mal lädt uv alle Pakete.
# Weitere Angaben werden durchgereicht, z. B.:  ./start.sh --host 127.0.0.1
set -e
cd "$(dirname "$(readlink -f "$0")")"
export PATH="$HOME/.local/bin:$HOME/.deno/bin:$PATH"

for tool in uv ffmpeg; do
    if ! command -v "$tool" >/dev/null; then
        echo "Es fehlt: $tool. Wie man es installiert, steht in der README." >&2
        exit 1
    fi
done

# In WSL den Browser von Windows öffnen
if [ -n "$WSL_DISTRO_NAME" ] && [ -z "$BROWSER" ] && command -v powershell.exe >/dev/null; then
    export BROWSER='powershell.exe -NoProfile Start-Process %s'
fi

# Neue Version? Danach dieses Skript von vorn, es kann sich selbst geändert haben
if [ -x .venv/bin/python ] && [ -z "$BASSISLAGER_UPDATED" ]; then
    code=0
    .venv/bin/python -m bassislager.upgrade || code=$?
    [ "$code" = 130 ] && exit 130
    if [ "$code" = 43 ]; then
        BASSISLAGER_UPDATED=1 exec bash ./start.sh "$@"
    fi
fi

[ -d .venv ] || echo "Pakete werden geladen, das sind mehrere Gigabyte."
echo "Bassislager startet. Beenden mit Strg+C."
exec uv run --frozen python -m bassislager --open "$@"
