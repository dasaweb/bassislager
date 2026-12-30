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

[ -d .venv ] || echo "Pakete werden geladen, das sind mehrere Gigabyte."
echo "Bassislager startet. Beenden mit Strg+C."
exec uv run python -m bassislager --open "$@"
