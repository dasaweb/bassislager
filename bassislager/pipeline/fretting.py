"""Schritt 5b: jeder Note Saite und Bund zuordnen (dynamische Programmierung)."""

from dataclasses import dataclass

# Leersaiten als MIDI-Töne, Saite 1 = höchste, wie in alphaTab
TUNINGS = {4: [43, 38, 33, 28], 5: [43, 38, 33, 28, 23]}
MAX_FRET = 20
OPEN_COST = {"prefer": 0.0, "neutral": 0.5, "avoid": 4.0}


@dataclass(frozen=True)
class Style:
    """Wie gegriffen werden soll."""
    position: int = 0      # Lieblingslage: Bund des Zeigefingers, 0 = so tief wie möglich
    open: str = "prefer"   # Leersaiten: prefer, neutral, avoid
    reach: int = 4         # so viele Bünde deckt die Hand ohne Lagenwechsel ab
    homes: tuple[int, ...] = ()   # Lagen eines Tonleiter-Patterns, siehe pattern(); geht vor position


def pattern(tonic: int, minor: bool, tuning: list[int], finger: int = 0, string: int = 0) -> tuple[int, ...]:
    """Lagen, in denen der Grundton unter dem gewählten Finger liegt (1 = Zeige- bis 4 = kleiner Finger).

    finger 0 = üblich: Dur mit dem Mittelfinger, Moll mit dem Zeigefinger. string 0 = Grundton auf jeder Saite."""
    finger = finger or (1 if minor else 2)
    homes = set()
    for s, open_pitch in enumerate(tuning, 1):
        if string and s != string:
            continue
        first = (tonic - open_pitch) % 12
        for fret in (first, first + 12):
            home = fret - finger + 1
            if 1 <= home <= MAX_FRET - 3:
                homes.add(home)
            elif fret == 0:
                homes.add(1)       # Grundton ist die Leersaite
    return tuple(sorted(homes))


LOWER, HIGHER = 7, 4   # so viele Halbtöne darf eine Saite von der Standardstimmung abweichen


def parse_tuning(text: str) -> list[int]:
    """„28,33,38,43“ (tiefste Saite zuerst) -> Stimmung; ValueError, wenn sie unsinnig ist."""
    tuning = [int(x) for x in text.split(",")][::-1]
    standard = TUNINGS.get(len(tuning))
    if not standard or any(not -LOWER <= p - s <= HIGHER for p, s in zip(tuning, standard)):
        raise ValueError("Ungültige Stimmung")
    return tuning


def fold(pitch: int, tuning: list[int]) -> int:
    """Töne außerhalb des Griffbretts in die nächste spielbare Oktave holen."""
    while pitch < min(tuning):
        pitch += 12
    while pitch > max(tuning) + MAX_FRET:
        pitch -= 12
    return pitch


def strings_for(pitch: int, tuning: list[int]) -> list[int]:
    """Alle Saiten, auf denen der Ton spielbar ist, höchste zuerst."""
    pitch = fold(pitch, tuning)
    return [s for s, open_pitch in enumerate(tuning, 1) if 0 <= pitch - open_pitch <= MAX_FRET]


def by_hand(frets: list[tuple[int, int]], notes, tuning: list[int], chosen: list[dict], by: int = 0) -> list[bool]:
    """Von Hand gewählte Saiten in frets eintragen; True je Note, bei der das der Fall ist.

    Wiedererkannt wird eine Note an Zeitpunkt und Originalton, damit die Wahl Transponieren,
    andere Notenmengen und verschobene Taktstriche übersteht."""
    own = [False] * len(notes)
    for c in chosen:
        near = [(abs(n.time - c["time"]), i) for i, n in enumerate(notes)
                if n.pitch - by == c["pitch"] and abs(n.time - c["time"]) < 0.08]
        if near and c["string"] in strings_for(notes[min(near)[1]].pitch, tuning):
            i = min(near)[1]
            frets[i] = (c["string"], fold(notes[i].pitch, tuning) - tuning[c["string"] - 1])
            own[i] = True
    return own


def assign(pitches: list[int], tuning: list[int] = TUNINGS[4], style: Style = Style()) -> list[tuple[int, int]]:
    """Liste von (Saite, Bund). Zustand = (Saite, Bund, Lage der Hand)."""
    if not pitches:
        return []
    layers: list[dict] = []
    for pitch in pitches:
        pitch = fold(pitch, tuning)
        prev = layers[-1] if layers else {(0, 0, 1): (0.0, None)}
        layer: dict = {}
        for s, open_pitch in enumerate(tuning, 1):
            fret = pitch - open_pitch
            if not 0 <= fret <= MAX_FRET:
                continue
            for state, (cost, _) in prev.items():
                old_string, _, old_pos = state
                positions = [old_pos] if fret == 0 else range(max(1, fret - style.reach + 1), fret + 1)
                for pos in positions:
                    if style.homes:
                        away = min(abs(pos - home) + 0.05 * home for home in style.homes)
                        c = cost + 0.5 * away + (2.0 if fret == 0 and pos > 2 else 0.0)
                    elif style.position:
                        c = cost + 0.25 * abs(pos - style.position)
                    else:
                        c = cost + 0.05 * fret + 0.08 * pos
                    if fret == 0:
                        c += OPEN_COST[style.open]
                    c += 0.0 if pos == old_pos else 0.8 + 0.3 * abs(pos - old_pos)
                    if old_string:
                        c += 0.25 * abs(s - old_string)
                    key = (s, fret, pos)
                    if key not in layer or c < layer[key][0]:
                        layer[key] = (c, state)
        layers.append(layer)
    state = min(layers[-1], key=lambda k: layers[-1][k][0])
    out = []
    for layer in reversed(layers):
        out.append(state[:2])
        state = layer[state][1]
    return out[::-1]
