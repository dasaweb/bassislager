"""Schritt 5c: Score -> alphaTex, inklusive eines Sync-Punkts pro Takt."""

from .fretting import TUNINGS, Style, assign
from .quantize import TPB, Score

STRAIGHT = {3: "16", 6: "8", 9: "8 {d}", 12: "4"}
TRIPLET = {4: "8 {tu 3}", 8: "4 {tu 3}", 12: "4"}
WHOLE = {4: "1", 3: "2 {d}", 2: "2", 1: "4"}
NOTES = "C Db D Eb E F Gb G Ab A Bb B".split()


STAFFS = {"tabs": "tabs", "score": "score", "both": "score tabs"}

def pieces(start: int, end: int, bar_start: int, bar_end: int, triplets: set[int]) -> list[tuple[int, str]]:
    """Abschnitt in notierbare Dauern zerlegen: ganze Beats zusammenfassen, sonst am Beat trennen."""
    out = []
    t = start
    while t < end:
        if t % TPB == 0 and end - t >= TPB:
            n = min(4, (end - t) // TPB)
            out.append((n * TPB, WHOLE[n]))
            t += n * TPB
            continue
        stop = min(end, (t // TPB + 1) * TPB)
        table = TRIPLET if t // TPB in triplets else STRAIGHT
        out.append((stop - t, table[stop - t]))
        t = stop
    return out


def render(score: Score, title: str, tuning: list[int] = TUNINGS[4], staff: str = "tabs",
           style: Style = Style(), frets: list[tuple[int, int]] | None = None,
           signature: int = 0, texts: list[str] | None = None) -> str:
    """signature: Tonklasse der Durtonart mit den Vorzeichen; texts: Beschriftung je Note, z. B. Tonstufen."""
    frets = frets or assign([n.pitch for n in score.notes], tuning, style)
    lines = []
    i = 0
    beats = None
    for bar in score.bars:
        end = bar.start + bar.beats * TPB
        out = []
        if bar.beats != beats:
            beats = bar.beats
            out.append(f"\\ts {beats} 4")
        t = bar.start
        while t < end:
            while i < len(score.notes) and score.notes[i].end <= t:
                i += 1
            note = score.notes[i] if i < len(score.notes) else None
            if note is None or note.start >= end:
                stop, kind = end, "rest"
            elif note.start > t:
                stop, kind = note.start, "rest"
            else:
                stop, kind = min(end, note.end), "note"
            for k, (_, dur) in enumerate(pieces(t, stop, bar.start, end, score.triplets)):
                value, _, effect = dur.partition(" ")
                if kind == "rest":
                    text = f"r.{value}"
                else:
                    string, fret = frets[i]
                    head = str(fret) if t == note.start and k == 0 else "-"
                    text = f"{head}.{string}.{value}"
                    if texts and head != "-":
                        effect = f'{{{effect.strip("{}")} txt "{texts[i]}"}}'
                out.append(text + (" " + effect if effect else ""))
            t = stop
        lines.append(" ".join(out))
    safe = title.replace("\\", "").replace('"', "'")
    head = (f'\\title "{safe}"\n\\tempo {score.bpm}\n.\n\\track "Bass"\n\\staff {{{STAFFS[staff]}}}\n'
            f"\\tuning ({' '.join(f'{NOTES[p % 12]}{p // 12 - 1}' for p in tuning)})\n\\instrument 33\n"
            "\\displaytranspose 12\n")   # Bass wird eine Oktave höher notiert, als er klingt
    sync = "".join(f"\n\\sync {i} 0 {round(b.time * 1000)}" for i, b in enumerate(score.bars))
    if staff != "tabs":
        lines[0] = f"\\clef F4 \\ks {NOTES[signature]} " + lines[0]
    return head + " |\n".join(lines) + "\n." + sync + "\n"
