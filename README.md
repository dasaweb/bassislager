<img src="web/icon.svg" alt="Logo: ein Zelt vor Bergen aus Basssaiten" width="140">

# Bassislager

YouTube-Link einfügen oder eigene Datei öffnen → Bass herauslösen → Tabs → mitspielen.
Fertige Songs liegen in `data/` und öffnen sofort. Alles läuft auf dem eigenen Rechner.

![Player mit Video, Reglern und laufenden Tabs, zwei Marker setzen einen Loop über drei Takte](docs/player.png)

<details>
<summary>Mehr Bilder: Dunkelmodus, Handy, Startseite</summary>

![Player im Dunkelmodus](docs/dunkel.png)

<img src="docs/handy.png" alt="Player am Handy" width="300">

![Startseite mit den Verarbeitungsschritten und dem Hinweis zur Grafikkarte](docs/start.png)

</details>

## Start unter Windows

1. Auf GitHub „Code → Download ZIP“ wählen und das ZIP **entpacken**.
2. **`start.bat`** doppelklicken. Warnt Windows vor einer unbekannten App: „Weitere Informationen → Trotzdem ausführen“.

Beim ersten Mal lädt das Skript Python, alle Pakete, ffmpeg und Deno. Dafür sollten etwa 6 GB frei sein.
Danach öffnet sich der Browser. Beim ersten Song kommen noch die Modelle dazu.
Unter der Songliste legt „Verknüpfung auf den Desktop legen“ ein Symbol zum Starten an. Das kannst du in jeden Ordner verschieben.
Hast du den Bassislager-Ordner verschoben, die Verknüpfung dort neu anlegen.
Alles landet im Ordner selbst, bis auf Python, den Paket-Cache von uv und die Modelle, die im Benutzerordner liegen.

Ob deine Grafikkarte genutzt wird und wie lange ein Song etwa dauert, steht beim Start im Fenster (siehe [Trennmodelle](#trennmodelle)).
Erreichbar ist Bassislager so nur auf diesem Rechner. Fürs Handy im WLAN: `start.bat --host 0.0.0.0`.

Getestet unter Windows 11 mit NVIDIA-Karte. Hakt es, bitte ein Issue mit der Meldung aus dem Fenster öffnen.

## Start unter Windows mit WSL

1. Falls WSL noch fehlt: PowerShell **als Administrator** öffnen, `wsl --install` eingeben und Windows neu starten.
2. Im Ubuntu-Fenster einmalig einrichten:
   ```bash
   sudo apt update && sudo apt install -y git ffmpeg curl unzip
   curl -LsSf https://astral.sh/uv/install.sh | sh        # uv: Python und Pakete
   curl -fsSL https://deno.land/install.sh | sh           # Deno: für YouTube
   ```
   Danach das Fenster schließen und neu öffnen, damit beide gefunden werden.
3. Bassislager holen und starten:
   ```bash
   git clone https://github.com/dasaweb/bassislager.git ~/bassislager
   cd ~/bassislager
   ./start.sh
   ```
   Der erste Start lädt mehrere Gigabyte. Danach öffnet sich der Browser in Windows, sonst <http://localhost:8321> aufrufen. Beenden mit `Strg+C`.

Beim nächsten Mal reicht `~/bassislager/start.sh`. Oder ohne Ubuntu-Fenster: im Windows-Explorer
`\\wsl.localhost\Ubuntu\home\<Name>\bassislager` öffnen und `start.bat` doppelklicken. Noch bequemer:
in der Oberfläche unter der Songliste „Verknüpfung auf den Desktop legen“ wählen.

- Eine NVIDIA-Karte funktioniert auch in WSL. Dafür genügt der normale Treiber in Windows, in Ubuntu keinen eigenen installieren.
- Den Ordner in Ubuntu lassen (`~/…`), nicht unter `/mnt/c/…`: dort sind Dateizugriffe deutlich langsamer.
- Fürs Handy braucht WSL eine Freigabe, siehe [Handy im WLAN](#handy-im-wlan).

## Start unter Linux

```bash
./start.sh     # http://localhost:8321
```

Braucht [uv](https://docs.astral.sh/uv/), `ffmpeg` und Node ≥ 22 oder Deno (für YouTube; Node wird unter `~/.nvm` automatisch gefunden,
sonst `BASSISLAGER_NODE` setzen). Ohne weitere Angabe ist die App im ganzen WLAN erreichbar, `--host 127.0.0.1` sperrt das.

## Updates

Beim Start sehen `start.bat` und `start.sh` auf GitHub nach, ob es eine neue Version gibt, und fragen, ob sie eingespielt werden soll.
Songs und eigene Griffe bleiben erhalten. Ohne Internet startet Bassislager einfach so.

- Als ZIP geladen: Eigene Änderungen am Programm werden überschrieben, der vorige Stand liegt bis zum nächsten Update in `.update/vorher`.
- Mit `git` geholt: Aktualisiert wird nur auf dem Branch `main` ohne eigene Änderungen.
- Abschalten: eine leere Datei `keine-updates.txt` neben `start.bat` legen. Dann wird GitHub beim Start nicht gefragt.

Hat sich der Code geändert, erscheint in der Oberfläche „Neue Version vorhanden“. „Aktualisieren“ lädt die Seite neu
und startet, falls nötig, auch den Server neu (nicht während einer Analyse).

## Bedienung

- **Datei öffnen**: eigene Ton- oder Videodatei statt YouTube (MP3, WAV, FLAC, M4A, OGG, MP4 …, höchstens 20 Minuten und 1 GB).
  Oder die Datei auf die Startseite ziehen, auch mehrere auf einmal. Reine Tondateien bekommen ihr Coverbild als Standbild.
- **Bass / Rest**: Lautstärke der beiden Spuren. Bass auf 0 = selbst spielen.
- **Rest einzeln**: schaltet die Instrumentenregler frei und teilt den Rest in Schlagzeug, Gesang und Übrige (Gitarre, Tasten, Bläser …) mit eigenen Reglern.
  Ältere Songs brauchen dafür einmal „Neu analysieren“.
- **PDF · MIDI · YouTube ↗** (oben rechts): Tabs oder Noten über den Druckdialog als PDF speichern, Bassnoten als MIDI laden, Originalvideo öffnen.
- **Klick in die Tabs**: spielt ab dieser Note. Über mehrere Takte ziehen: diesen Bereich loopen.
- **Loop**: Taste `1` setzt den Anfang, `2` das Ende auf den aktuellen Takt; mit beiden Markern läuft der Loop.
  Gesetzte Marker sind an den Knöpfen orange, nochmal drücken löscht den jeweiligen.
  `L` schaltet ihn aus und ein, `0` löscht die Marker. Sie werden pro Song im Browser gemerkt.
  Ein Klick außerhalb des Loops schaltet ihn aus.
- **Zeitleiste** unter dem Video: ziehen oder klicken, um zu springen.
- **Transponieren − / +**: rechnet Bass und übrige Instrumente um Halbtöne höher oder tiefer, das Schlagzeug bleibt; die Tabs
  ziehen mit. Die letzten drei Tonarten je Song bleiben gespeichert. 
- **Notenerkennung** („Schritte → Noten erkennen“): „Einstimmig“ sucht immer nur einen Ton und trifft Rhythmus und Oktave meist besser.
  „Mehrstimmig“ (Basic Pitch) erkennt auch Doppelgriffe, dafür mehr falsche Töne. Ältere Songs behalten ihre Noten, bis du dort „Ab hier neu“ wählst.
- **Notenmenge** (Box Notenblatt): weniger lässt Geisternoten, Nachklang und Obertöne weg, „alles“ zeigt jeden erkannten Ton.
- **Bass angleichen** (Box Lautstärke, normal an): hebt leise Stellen im Bass an.
- **Fingersatz**: Lage, Leersaiten und Griffweite, gilt für alle Songs.
- **Tonart**: Grundton und Tonleiter werden aus Begleitung und Bass geschätzt und lassen sich je Song überstimmen.
  „Tonstufen“ schreibt 1, b3, 5 … an die Noten. Lage „Tonart-Pattern“ greift relativ zum Grundton:
  Dur üblicherweise mit dem Mittelfinger auf der 1, Moll mit dem Zeigefinger; Finger und Saite sind wählbar.
- **Griffe von Hand** (Knopf in der Box Fingersatz oder Taste `S`): Klick auf eine Note setzt sie auf die nächsttiefere Saite,
  nach der tiefsten wieder auf die höchste. Mit der Tastatur: `←` `→` von Note zu Note, `↑` `↓` wechselt die Saite.
  Mit gedrücktem `A` (auch beim Klicken) wandern alle Noten mit, die auf derselben Saite und demselben Bund liegen. Kommt der Takt ähnlich noch öfter vor, bietet „Überall so greifen“ an, ihn zu übertragen.
  „Zurücksetzen“ verwirft nach Rückfrage alle eigenen Griffe des Songs. Wird pro Song auf dem Server gespeichert (`data/<id>/frets.json`), gilt also auch am Handy.
- **Tabs / Noten / Beides**: Noten im Bassschlüssel, wie üblich eine Oktave höher notiert als sie klingen. Die Vorzeichen
  sind aus den Bassnoten geschätzt.
- **Stimmung**: Vorlagen (Drop D, ½ Ton tiefer, BEAD …) oder jede Saite einzeln einstellen. Die Bünde werden passend
  neu berechnet. Wird pro Song gemerkt.
- **Taktstriche verschieben ← / →**: verschiebt die Taktstriche um einen Beat, falls die Eins falsch erkannt wurde.
  Die Zahl dazwischen zeigt die Verschiebung, ein Klick darauf setzt sie zurück.
- **Mond / Sonne** oben rechts schaltet die Ansicht um; ohne eigene Wahl gilt die Systemeinstellung.
- **Regler-Symbol** neben der Zeitleiste (Taste `O`): Optionen ein- und ausblenden. Das Symbol daneben legt sie
  neben oder unter das Video (ab 1100 px Fensterbreite).
- **Klick aufs Video** startet und pausiert, **Doppelklick** schaltet Vollbild ein und aus.
- Leertaste startet und pausiert. Pfeiltasten links/rechts springen von Takt zu Takt; im Loop bleiben sie im Loop.
- **Reihenfolge**: am Griff ⠿ links ziehen (oder Pfeiltasten). Gilt für alle Geräte, neue Songs kommen nach oben.
- **Schritte** in der Songliste zeigt die fünf Verarbeitungsschritte. „Ab hier neu“ rechnet den gewählten Schritt und
  alle davon abhängigen neu, der Rest kommt aus dem Cache.
- **Löschen** in der Songliste entfernt das Video mit allen berechneten Dateien (nicht während der Analyse).

Die Tabs sind ein Entwurf: Slap, Ghost Notes, Slides und verzerrter Bass werden nur grob erkannt.

## Handy im WLAN

Läuft Bassislager in WSL, ist es von außen zunächst nicht erreichbar. In Windows:

1. `C:\Users\<Name>\.wslconfig` anlegen oder ergänzen:
   ```ini
   [wsl2]
   networkingMode=mirrored
   ```
2. PowerShell **als Administrator**:
   ```powershell
   New-NetFirewallHyperVRule -Name Bassislager -DisplayName Bassislager -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts 8321
   wsl --shutdown
   ```
   `wsl --shutdown` beendet alles, was gerade in WSL läuft.
3. Bassislager starten und am Handy `http://<WLAN-IP des Laptops>:8321` öffnen (IP: `ipconfig`).

Die App hat kein Login. Nur im eigenen Netz betreiben.

## Trennmodelle

Unter „Schritte → Instrumente trennen“ lässt sich je Song das Modell wählen; „Ab hier neu“ rechnet damit neu.
Das „?“ daneben zeigt, ob die Grafikkarte genutzt wird und wie lange es etwa dauert.

Eine NVIDIA-Karte ab 3 GB wird automatisch genutzt, sonst rechnet der Prozessor. Dauer für einen Song von 4 Minuten, einmalig:

| Modell | mit Grafikkarte (GTX 1650) | ohne (Laptop, i7 mit 6 Kernen) |
|---|---|---|
| **Demucs, gründlich** (`htdemucs_ft`): beste Bassspur | ca. 2 Min., voreingestellt | ca. 15 Min. |
| **Demucs, schnell** (`htdemucs`) | ca. 1 Min. | ca. 4 Min., voreingestellt |

## Aufbau

`bassislager/jobs.py` listet die Schritte. Wer einen Schritt ändert, erhöht dort seine Version; dann
rechnet der Cache nur ihn und die davon abhängigen Schritte neu. Quantisierung und Fingersatz
(`quantize.py`, `fretting.py`, `alphatex.py`) laufen bei jedem Öffnen und werden nicht gecacht.

Tests: `uv run pytest`

## Rechtliches

Bassislager steht unter der [GPL-3.0](LICENSE). Es kommt ohne jede Gewähr.

- Mitgeliefert: [alphaTab](https://alphatab.net) (MPL-2.0) und die Notenschrift Bravura (SIL OFL), Lizenztexte in `web/vendor/alphatab/`.
- Die Pakete werden bei der Installation geladen und haben eigene Lizenzen, unter anderem Demucs (MIT), Basic Pitch (Apache-2.0),
  beat-this (MIT) und pedalboard (GPL-3.0).
- Die Modelldaten von Demucs werden beim ersten Song geladen. Ob sie kommerziell genutzt werden dürfen, ist
  [ungeklärt](https://huggingface.co/adefossez/HTDemucs/discussions/1).
- Videos herunterzuladen widerspricht den Nutzungsbedingungen von YouTube. Wer das Tool nutzt, ist selbst dafür verantwortlich, welche Musik
  verarbeitet wird. Gedacht ist es zum privaten Üben.
