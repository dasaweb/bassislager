import random
import re

import numpy as np
import pytest
import soundfile as sf

from bassislager import cache, hardware, jobs
from bassislager.pipeline.alphatex import render
from bassislager.pipeline.fretting import TUNINGS, assign, fold, parse_tuning
from bassislager.pipeline.quantize import TPB, bar_phases, quantize

VID = "Zi_XLOBDo_Y"


@pytest.mark.parametrize("link", [
    VID, f"https://www.youtube.com/watch?v={VID}", f"youtube.com/watch?v={VID}&t=30s",
    f"https://youtu.be/{VID}?t=5", f"https://m.youtube.com/watch?list=x&v={VID}",
    f"https://www.youtube.com/shorts/{VID}", f"https://www.youtube.com/embed/{VID}",
    f"https://music.youtube.com/watch?v={VID}"])
def test_video_id(link):
    assert cache.video_id(link) == VID


@pytest.mark.parametrize("link", ["", "abc", "https://evil.com/watch?v=" + VID, "../../etc/pw",
                                  "https://youtube.com/watch?v=../../../x"])
def test_bad_links(link):
    with pytest.raises(ValueError):
        cache.video_id(link)


BEAT = 0.5
BEATS = [i * BEAT for i in range(1, 33)]
DOWNS = BEATS[::4]


def raw(items, late=0.0):
    """items: (Einsatz in Beats, Dauer in Beats, Tonhöhe)"""
    return [{"start": BEATS[0] + a * BEAT + late, "end": BEATS[0] + (a + d) * BEAT + late, "pitch": p, "vel": 0.6}
            for a, d, p in items]


def test_eighths_with_constant_latency():
    riff = [42, 37, 40, 42, 40, 37, 35, 37]
    s = quantize(raw([(i / 2, 0.45, p) for i, p in enumerate(riff * 4)], late=0.03), BEATS, DOWNS)
    assert [n.pitch for n in s.notes] == riff * 4
    assert [n.start for n in s.notes] == [i * 6 for i in range(32)]


def test_sixteenths_kept():
    s = quantize(raw([(i / 4, 0.2, 30 + i % 5) for i in range(32)]), BEATS, DOWNS)
    assert [n.start for n in s.notes] == [i * 3 for i in range(32)]


def test_triplets():
    s = quantize(raw([(0, .9, 30), (1, .9, 30)] + [(2 + i / 3, 0.3, 33 + i % 3) for i in range(6)]), BEATS, DOWNS)
    assert s.triplets == {2, 3}
    assert "{tu 3}" in render(s, "x")


def test_octave_ghost_removed():
    notes = raw([(i, 0.9, 40) for i in range(8)]) + [
        {**n, "pitch": 52, "vel": 0.3} for n in raw([(i, 0.5, 40) for i in range(8)])]
    assert [n.pitch for n in quantize(notes, BEATS, DOWNS).notes] == [40] * 8


def test_tie_over_barline():
    tex = render(quantize(raw([(3, 2, 33)]), BEATS, DOWNS), "x")
    body = tex.split("\\instrument 33\n")[1]
    assert "0.3.4 |\n-.3.4" in body


def test_false_downbeat_does_not_shift_bars():
    downs = set(range(0, 40, 4)) - {20} | {22}
    assert bar_phases(40, downs, 4) == [k % 4 for k in range(40)]


def test_shift_moves_barline():
    notes = raw([(i, 0.9, 33) for i in range(16)])
    assert quantize(notes, BEATS, DOWNS, 1).bars[0].beats == 1
    assert quantize(notes, BEATS, DOWNS, 4).bars[0].beats == 4


def bar_lengths(tex):
    body = tex.split("\\instrument 33\n")[1].split("\n.\n")[0]
    for line in body.split(" |\n"):
        total = 0.0
        for value, effects in re.findall(r"(?:r|[\d-]+\.\d)\.(\d+)((?: \{[^}]*\})*)", line):
            total += 4 / int(value) * (1.5 if "{d}" in effects else 1) * (2 / 3 if "tu 3" in effects else 1)
        yield total


def test_random_input_fills_bars_and_is_playable():
    rng = random.Random(1)
    for _ in range(60):
        t, items = 0.0, []
        while t < 26:
            d = rng.choice([.1, .25, .33, .5, 1, 2.5])
            items.append((t, d * rng.uniform(.5, 1.3), rng.randint(23, 64)))
            t += d
        s = quantize(raw(items, rng.uniform(-.02, .04)), BEATS, DOWNS, rng.randint(0, 3))
        assert all(a.end <= b.start for a, b in zip(s.notes, s.notes[1:]))
        assert all(n.end > n.start for n in s.notes)
        for strings in (4, 5):
            assert list(bar_lengths(render(s, "x", TUNINGS[strings]))) == pytest.approx([b.beats for b in s.bars])


def test_parse_tuning():
    assert parse_tuning("26,33,38,43") == [43, 38, 33, 26]
    for bad in ("", "a,b", "28,33,38", "10,33,38,43", "28,33,38,43,48"):
        with pytest.raises(ValueError):
            parse_tuning(bad)


def test_drop_d():
    assert assign([26, 28, 33], [43, 38, 33, 26]) == [(4, 0), (4, 2), (3, 0)]
    assert "\\tuning (G2 D2 A1 D1)" in render(quantize(raw([(0, 1, 26)]), BEATS, DOWNS), "x", [43, 38, 33, 26])


@pytest.mark.parametrize("tuning", [*TUNINGS.values(), [43, 38, 33, 26], [41, 36, 31, 24], [38, 33, 28, 23],
                                    [47, 31, 37, 21], [36, 42, 26, 32, 16]])
def test_fretting_plays_right_pitch(tuning):
    pitches = list(range(23, 68))
    for p, (s, f) in zip(pitches, assign(pitches, tuning)):
        assert tuning[s - 1] + f == fold(p, tuning) and 0 <= f <= 20 and (p - fold(p, tuning)) % 12 == 0


def test_fretting_stays_in_position():
    frets = [f for _, f in assign([42, 37, 40, 42, 40, 37, 35, 37] * 2)]
    assert max(frets) - min(frets) <= 3


def test_cache_runs_only_stale_stages(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "DATA", tmp_path)
    ran = []
    fake = [(n, l, (lambda song, report, n=n: ran.append(n)), v, d) for n, l, _, v, d in jobs.STAGES]
    monkeypatch.setattr(jobs, "STAGES", fake)
    monkeypatch.setenv("BASSISLAGER_SEPARATOR", "htdemucs")
    song = cache.Song(VID)
    jobs.process(song)
    assert ran == ["download", "separate", "beats", "transcribe", "mux"]
    ran.clear(); jobs.process(song)
    assert ran == []
    song.update(separator="htdemucs_ft")
    assert jobs.is_ready(song)
    jobs.process(song)
    assert ran == ["separate", "transcribe", "mux"]


def test_interrupted_job_resumes(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "DATA", tmp_path)
    ran, fail = [], [True]

    def step(name):
        def run(song, report):
            if name == "beats" and fail[0]:
                raise RuntimeError("kaputt")
            ran.append(name)
        return run
    monkeypatch.setattr(jobs, "STAGES", [(n, l, step(n), v, d) for n, l, _, v, d in jobs.STAGES])
    song = cache.Song(VID)
    with pytest.raises(RuntimeError):
        jobs.process(song)
    assert not jobs.is_ready(song)
    fail[0] = False
    jobs.process(song)
    assert ran == ["download", "separate", "beats", "transcribe", "mux"]


@pytest.mark.parametrize("method", ["mono", "poly"])
def test_synthetic_bassline(tmp_path, method):
    """Bekannte Linie als Audio durch beide Notenerkennungen und Quantisierung schicken."""
    import soundfile as sf
    from bassislager.pipeline import mono, transcribe
    riff, sr = [42, 37, 40, 42, 40, 37, 35, 37, 33, 33, 45, 33, 38, 38, 31, 28] * 2, 44100
    audio = np.zeros(int(sr * 18))
    for i, p in enumerate(riff):
        t = np.arange(int(sr * 0.23)) / sr
        f = 440 * 2 ** ((p - 69) / 12)
        tone = sum(np.sin(2 * np.pi * f * h * t) / h ** 1.3 for h in range(1, 7))
        env = np.minimum(1, t / 0.004) * np.exp(-t * 5) * np.minimum(1, (0.23 - t) / 0.01)
        a = int(sr * (BEATS[0] + i * BEAT / 2))
        audio[a:a + len(t)] += 0.25 * tone * env
    sf.write(tmp_path / "b.wav", audio, sr)
    notes = mono.notes_from_audio(tmp_path / "b.wav", 29, 400) if method == "mono" else transcribe.notes_from_audio(tmp_path / "b.wav")
    got = {(n.start, n.pitch) for n in quantize(notes, BEATS, DOWNS).notes}
    want = {(i * TPB // 2, p) for i, p in enumerate(riff)}
    hit = len(got & want)
    assert hit / len(want) >= 0.9 and hit / len(got) >= 0.9, (len(got), hit, len(want), sorted(got ^ want))


def test_weak_attacks_are_joined():
    from bassislager.pipeline.cleanup import select_hits
    notes = [{"start": i / 2, "end": i / 2 + 0.5, "pitch": p, "vel": 1, "hit": h} for i, (p, h) in enumerate([(33, 0.9), (33, 0.25), (35, 0.25)])]
    assert select_hits(notes, 2) == notes
    assert [(n["pitch"], n["end"]) for n in select_hits(notes, 1)] == [(33, 1.0)]


def test_note_method_is_kept_and_chosen(tmp_path, monkeypatch):
    from bassislager.pipeline.transcribe import method_for
    monkeypatch.setattr(cache, "DATA", tmp_path)
    song = cache.Song(VID)
    song.update(separator="htdemucs")
    assert method_for(song) == "mono"                       # neuer Song
    song.update(stages={"transcribe": "transcribe:2|x"})
    assert method_for(song) == "poly" and jobs.stamps(song)["transcribe"].startswith("transcribe:2|")   # alte Songs bleiben gültig
    song.update(method="mono")
    assert "transcribe" in jobs.pending(song) and jobs.stamps(song)["transcribe"].startswith("transcribe:2:mono|")


def test_bleed_is_dropped():
    from bassislager.pipeline.transcribe import drop_bleed
    audio = np.concatenate([np.full(1000, 0.0005), np.full(9000, 0.2)])
    notes = [{"start": i / 10, "end": i / 10 + 0.1, "pitch": 40, "vel": 0.5} for i in range(10)]
    assert drop_bleed(notes, audio, 10000)[0]["start"] == 0.1


def test_progress_is_reported_per_step(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "DATA", tmp_path)

    def step(song, report):
        report(0.5, "halb")
        report(0.2, "zurück")
    monkeypatch.setattr(jobs, "STAGES", [(n, l, step, v, d) for n, l, _, v, d in jobs.STAGES])
    song = cache.Song(VID)
    song.update()
    song.mark("download", jobs.stamps(song)["download"])
    worker = jobs.Worker()
    track, seen = worker._tracker(song), []

    def spy(name, *a, **k):
        track(name, *a, **k)
        seen.append((name, worker.state[VID]["steps"][name]["status"], worker.state[VID]["steps"][name]["fraction"]))
    jobs.process(song, spy)
    assert worker.state[VID]["steps"]["download"]["status"] == "cached"
    assert [x[1:] for x in seen if x[0] == "beats"] == [("running", None), ("running", 0.5), ("running", 0.5), ("done", 1.0)]


def test_delete_song(tmp_path, monkeypatch):
    import threading
    monkeypatch.setattr(cache, "DATA", tmp_path)
    started, go, ran = threading.Event(), threading.Event(), []

    def fake(song, progress):
        ran.append(song.id)
        started.set()
        assert go.wait(5)

    monkeypatch.setattr(jobs, "process", fake)
    worker = jobs.Worker()
    a, b, c = (cache.Song(x * 11) for x in "abc")
    worker.submit(a)
    assert started.wait(5)
    worker.submit(b)
    worker.submit(c)
    assert not worker.delete(a) and a.dir.exists()      # läuft gerade
    assert worker.delete(b) and not b.dir.exists()      # wartet noch
    go.set()
    for _ in range(500):
        if not worker.state:
            break
        threading.Event().wait(0.01)
    assert ran == [a.id, c.id]                          # b wurde übersprungen
    assert worker.delete(a)
    assert [s.id for s in cache.songs()] == [c.id]
    assert [p.name for p in tmp_path.iterdir()] == [c.id]


def test_instruments_sum_to_rest():
    from bassislager.pipeline.separate import instruments
    rng = np.random.default_rng(1)
    rest = rng.normal(size=(100, 2))
    quiet = {"vocals": rng.normal(size=(100, 2)) * 0.1, "sitar": rng.normal(size=(100, 2)) * 1e-4}
    assert list(instruments(rest, quiet)) == ["vocals", "other"]            # Stilles fällt weg
    many = quiet | {n: rng.normal(size=(100, 2)) * g for g, n in enumerate("abcdefgh", 1)}
    assert list(instruments(rest, many)) == ["vocals", "e", "f", "g", "h", "other"]   # Gitarre hat Vorrang
    stems = {n: rng.normal(size=(100, 2)) * g for g, n in enumerate("abcdefgh", 1)} | {"bass": rest, "other": rest}
    parts = instruments(rest, stems)
    assert list(parts) == ["d", "e", "f", "g", "h", "other"]      # die leisesten wandern in „other“
    assert np.allclose(sum(parts.values()), rest)


@pytest.mark.parametrize("count", [3, 6])
def test_mux_keeps_instruments_apart(tmp_path, monkeypatch, count):
    import subprocess
    import soundfile as sf
    from bassislager.pipeline import mux
    monkeypatch.setattr(cache, "DATA", tmp_path)
    song, sr = cache.Song(VID), 44100
    names = [f"i{k}" for k in range(count)]
    song.update(source="source.mkv", vcodec="avc1", duration=2, stems=names)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=2:s=64x64", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(song.path("source.mkv"))], check=True)
    freqs = [300 * (k + 1) for k in range(count + 1)]
    files = ["bass.wav", *(f"stem_{n}.flac" for n in names)]
    for f, file in zip(freqs, files):
        tone = 0.3 * np.sin(2 * np.pi * f * np.arange(2 * sr) / sr)
        sf.write(song.path(file), np.column_stack([tone, tone]), sr)
    sf.write(song.path("rest.wav"), np.zeros((2 * sr, 2)), sr)
    mux.run(song)
    out = tmp_path / "out.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(song.path("stems.mp4")), "-vn", "-c:a", "pcm_f32le", str(out)], check=True)
    data, _ = sf.read(out)
    for f, channel in zip(freqs, [0, *(i["channel"] for i in song.meta["instruments"])]):
        spectrum = np.abs(np.fft.rfft(data[sr // 2:sr // 2 + sr, channel]))
        assert np.argmax(spectrum) == f
        assert max(spectrum[g] for g in freqs if g != f) < spectrum[f] / 100


@pytest.mark.parametrize("start, expected", [
    ("download", ["download", "separate", "beats", "transcribe", "mux"]),
    ("separate", ["separate", "transcribe", "mux"]),
    ("beats", ["beats"]), ("transcribe", ["transcribe"]), ("mux", ["mux"])])
def test_restart_runs_step_and_dependents(tmp_path, monkeypatch, start, expected):
    monkeypatch.setattr(cache, "DATA", tmp_path)
    ran = []
    monkeypatch.setattr(jobs, "STAGES", [(n, l, (lambda s, r, n=n: ran.append(n)), v, d) for n, l, _, v, d in jobs.STAGES])
    monkeypatch.setattr(jobs.Worker, "_loop", lambda self: None)
    song = cache.Song(VID)
    jobs.process(song)
    ran.clear()
    jobs.Worker().submit(song, start)
    assert jobs.is_ready(song) and jobs.pending(song) == expected
    jobs.process(song)
    assert ran == expected and not jobs.pending(song)


def test_transpose(tmp_path, monkeypatch):
    import subprocess
    import soundfile as sf
    from bassislager.pipeline import mux, transpose
    monkeypatch.setattr(cache, "DATA", tmp_path)
    monkeypatch.setattr(transpose, "KEEP", 1)
    song, sr = cache.Song(VID), 44100
    song.update(source="source.mkv", vcodec="avc1", duration=3, stems=["drums", "other"])
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=3:s=64x64", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(song.path("source.mkv"))], check=True)
    tone = lambda f: np.repeat(0.2 * np.sin(2 * np.pi * f * np.arange(3 * sr) / sr)[:, None], 2, axis=1)
    for name, data in {"bass.wav": tone(200), "stem_drums.flac": tone(500), "stem_other.flac": tone(300),
                       "rest.wav": tone(500) + tone(300)}.items():
        sf.write(song.path(name), data, sr)
    mux.run(song)

    def peaks(name, by):
        out = tmp_path / "out.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(transpose.file(song, by, name)), "-vn", str(out)], check=True)
        spectrum = np.abs(np.fft.rfft(sf.read(out)[0][sr:2 * sr], axis=0))
        return [set(np.flatnonzero(s > s.max() / 2).tolist()) for s in spectrum.T]
    seen = []
    transpose.run(song, 12, seen.append)
    assert seen == sorted(seen) and seen[0] > 0 and seen[-1] > 0.95
    assert transpose.is_done(song, 12) and not transpose.is_done(song, 1)
    assert peaks("stems", 12)[:3] == [{400}, {500}, {600}]
    assert peaks("play", 12) == [{400}, {500, 600}]
    transpose.run(song, -12)
    assert peaks("play", -12)[0] == {100} and not transpose.file(song, 12, "stems").exists()   # nur KEEP aufheben
    mux.run(song)
    assert not transpose.is_done(song, -12)


@pytest.mark.parametrize("seconds", [9.98, 10.02, 35])
def test_shift_stays_in_time(seconds):
    from bassislager.pipeline.transpose import shift
    sr = 44100
    t = np.arange(int(seconds * sr)) / sr
    data = (0.3 * np.sin(2 * np.pi * 110 * t) * (t % 0.5 < 0.25)).astype(np.float32)   # Ton alle 0,5 s
    out = shift(data, sr, 1, bass=True)
    assert len(out) == len(data)
    level = np.sqrt(np.convolve(out ** 2, np.ones(882) / 882, "same"))
    for k in range(1, int(seconds / 0.5) - 1):
        begin = int((k * 0.5 - 0.1) * sr)
        onset = begin + np.argmax(level[begin:begin + sr // 4] > 0.1)
        assert abs(onset / sr - k * 0.5) < 0.025


@pytest.mark.parametrize("by", [-12, -5, 1, 7, 12])
def test_shift_keeps_level(by):
    from bassislager.pipeline.transpose import shift
    sr = 44100
    for freq in (55, 300, 1000):
        data = (0.2 * np.sin(2 * np.pi * freq * np.arange(12 * sr) / sr)).astype(np.float32)
        out = shift(data, sr, by, bass=freq < 200)
        assert np.sqrt(np.mean(out[sr:-sr] ** 2)) == pytest.approx(0.2 / 2 ** .5, rel=0.05)
        spectrum = np.abs(np.fft.rfft(out[sr:9 * sr] * np.hanning(8 * sr)))
        assert np.argmax(spectrum) / 8 == pytest.approx(freq * 2 ** (by / 12), abs=0.3)


def test_order(tmp_path, monkeypatch):
    import os
    monkeypatch.setattr(cache, "DATA", tmp_path)
    a, b, c, d = (x * 11 for x in "abcd")
    for age, vid in enumerate([a, b, c]):
        cache.Song(vid).update()
        os.utime(cache.Song(vid).path("meta.json"), (1000 - age, 1000 - age))
    assert [s.id for s in cache.ordered()] == [a, b, c]
    cache.write_order([c, "unbekannt", a, c, b])
    assert [s.id for s in cache.ordered()] == [c, a, b]
    cache.Song(d).update()
    assert [s.id for s in cache.ordered()] == [d, c, a, b]


def test_key_estimate():
    from bassislager.pipeline import key
    from bassislager.pipeline.quantize import Note
    def heard(steps, tonic, root=3.0):
        w = np.zeros(12)
        for s in steps:
            w[(tonic + s) % 12] += root if s == 0 else 2.0 if s == 7 else 1.0
        return w
    scales = {"major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10), "dorian": (0, 2, 3, 5, 7, 9, 10),
              "mixolydian": (0, 2, 4, 5, 7, 9, 10)}
    for mode, steps in scales.items():
        for tonic in (0, 6, 11):
            assert key.estimate(heard(steps, tonic), heard(steps, tonic)) == {"tonic": tonic, "mode": mode}
    assert key.bass_weights([Note(0, 6, 40), Note(6, 12, 45)], {0})[[4, 9]].tolist() == [12, 6]
    assert key.degree(43, 4) == "b3" and key.signature(9, "minor") == 0 and key.signature(2, "dorian") == 0
    sr = 11025
    t = np.arange(4 * sr) / sr
    assert np.argmax(key.chroma(np.sin(2 * np.pi * 220 * t), sr)) == 9


def test_scale_patterns():
    from bassislager.pipeline.fretting import Style, pattern
    major, minor = [0, 2, 4, 5, 7, 9, 11, 12], [0, 2, 3, 5, 7, 8, 10, 12]
    def play(root, steps, **kw):
        homes = pattern(root % 12, steps is minor, TUNINGS[4], **kw)
        return assign([root + s for s in steps], style=Style(open="avoid", homes=homes))
    # G-Dur, Mittelfinger auf Bund 3 der E-Saite: das Standard-Pattern über drei Saiten
    assert play(31, major) == [(4, 3), (4, 5), (3, 2), (3, 3), (3, 5), (2, 2), (2, 4), (2, 5)]
    # A-Moll, Zeigefinger auf Bund 5 der E-Saite
    assert play(33, minor, string=4) == [(4, 5), (4, 7), (4, 8), (3, 5), (3, 7), (3, 8), (2, 5), (2, 7)]
    # C-Dur mit dem kleinen Finger auf der E-Saite: alles in den vier Bünden darunter
    assert play(36, major, finger=4, string=4)[0] == (4, 8)
    assert max(f for _, f in play(36, major, finger=4, string=4)) <= 8
    assert pattern(4, False, TUNINGS[4])[0] == 1         # E-Dur: Leersaite ist der Grundton



def test_ringing_note_is_not_a_new_attack():
    from bassislager.pipeline.cleanup import rises, select
    sr = 4410
    t = np.arange(3 * sr) / sr
    audio = 0.3 * np.sin(2 * np.pi * 55 * t) * np.where(t < 2, np.exp(-t), np.exp(2 - t))   # Anschläge bei 0 und 2 s
    notes = [{"start": a, "end": a + 0.6, "pitch": 33, "vel": 0.6} for a in (0.0, 0.62, 1.24, 2.0)]
    rise = rises(notes, audio, sr)
    assert [n["start"] for n in select(notes, rise, 2)] == [0.0, 2.0]
    assert select(notes, rise, 2)[0]["end"] == pytest.approx(1.84)      # klingt weiter
    assert select(notes, rise, 3) == notes


def test_fretting_style():
    from bassislager.pipeline.fretting import Style
    line = [33, 36, 38, 40, 43, 40, 38, 36] * 2
    assert any(f == 0 for _, f in assign(line))
    assert all(f > 0 for _, f in assign(line, style=Style(open="avoid")))
    high = [f for _, f in assign(line, style=Style(position=5, open="avoid"))]
    assert min(high) >= 4 and max(high) <= 9
    assert assign([28], style=Style(position=12, open="avoid")) == [(4, 0)]   # geht nur leer
    for reach in (3, 4, 5):
        for p, (s, f) in zip(line, assign(line, style=Style(7, "avoid", reach))):
            assert TUNINGS[4][s - 1] + f == p


def test_model_choice(tmp_path, monkeypatch):
    from bassislager.pipeline import separate
    monkeypatch.setattr(cache, "DATA", tmp_path)
    monkeypatch.delenv("BASSISLAGER_SEPARATOR", raising=False)
    monkeypatch.setattr(jobs.Worker, "_loop", lambda self: None)
    monkeypatch.setattr(jobs, "STAGES", [(n, l, lambda s, r: None, v, d) for n, l, _, v, d in jobs.STAGES])
    song = cache.Song(VID)
    monkeypatch.setattr(hardware, "card", lambda: hardware.Card(False))
    assert separate.model_for(song) == "htdemucs" and separate.device() == "cpu"   # ohne Karte das schnelle
    monkeypatch.setattr(hardware, "card", lambda: hardware.Card(True, "Karte", 4 << 30))
    assert separate.model_for(song) == "htdemucs_ft" and separate.device() == "cuda"
    song.update(stages={"separate": "separate:2:htdemucs|download:1"})
    assert separate.model_for(song) == "htdemucs"          # alte Songs gelten nicht als veraltet
    jobs.process(song)
    jobs.Worker().submit(song, "beats")
    assert separate.model_for(song) == "htdemucs" and jobs.pending(song) == ["beats"]
    jobs.Worker().submit(song, "separate", "htdemucs_ft")
    jobs.process(song)
    assert "htdemucs_ft" in song.meta["stages"]["mux"] and not jobs.pending(song)


def test_strings_chosen_by_hand():
    from bassislager.pipeline.fretting import by_hand, strings_for
    from bassislager.pipeline.quantize import Note
    assert strings_for(45, TUNINGS[4]) == [1, 2, 3, 4] and strings_for(28, TUNINGS[4]) == [4]
    notes = [Note(0, 3, 45, 1.0), Note(3, 6, 45, 1.2), Note(6, 9, 28, 1.4)]
    frets = assign([n.pitch for n in notes])
    chosen = [{"time": 1.21, "pitch": 45, "string": 3}, {"time": 1.4, "pitch": 28, "string": 1}, {"time": 9, "pitch": 45, "string": 4}]
    before = list(frets)
    assert by_hand(frets, notes, TUNINGS[4], chosen) == [False, True, False]   # nur spielbar und wiedererkannt
    assert frets == [before[0], (3, 12), before[2]]
    up = [Note(0, 3, 47, 1.2)]                                                 # transponiert: gleiche Saite, anderer Bund
    frets = assign([47])
    assert by_hand(frets, up, TUNINGS[4], chosen, by=2) == [True] and frets == [(3, 14)]


def test_frets_are_stored_and_undone(tmp_path, monkeypatch):
    from bassislager import app
    monkeypatch.setattr(cache, "DATA", tmp_path)
    song = cache.Song(VID)
    song.update()
    one, two = app.Fret(time=1, pitch=45, string=2), app.Fret(time=2, pitch=45, string=3)
    assert app.choose_strings(VID, [one, two]) == []
    before = app.choose_strings(VID, [app.Fret(time=1.05, pitch=45, string=4)])
    assert [f["string"] for f in before] == [2, 3]
    assert [f["string"] for f in app.read_frets(song)] == [4, 3]      # gleiche Note ersetzt, andere bleibt
    app.choose_strings(VID, [app.Fret(**f) for f in before], replace=True)
    assert app.read_frets(song) == before


def test_score_notation():
    s = quantize(raw([(i, 1, 33 + p) for i, p in enumerate([0, 4, 7, 5])]), BEATS, DOWNS)
    tex = render(s, "x", staff="both", signature=9)
    assert "\\staff {score tabs}" in tex and "\\clef F4 \\ks A" in tex
    assert "\\ks" not in render(s, "x")
    assert render(s, "x", texts=["1", "3", "5", "4"]).count('txt "') == 4


def test_local_files(tmp_path, monkeypatch):
    import subprocess
    from fastapi.testclient import TestClient
    from bassislager import app
    from bassislager.pipeline import download, separate
    monkeypatch.setattr(cache, "DATA", tmp_path / "data")
    monkeypatch.setattr(app.worker, "submit", lambda song, *a: song.update(separator=separate.default()))
    web = TestClient(app.app)

    def make(name, *args):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(tmp_path / name)], check=True)
        return (tmp_path / name).read_bytes()
    tone = ["-f", "lavfi", "-i", "sine=110:duration=3"]
    picture = ["-f", "lavfi", "-i", "testsrc=size=321x241:rate=10:duration=3"]
    wav = make("a.wav", *tone)
    make("cover.jpg", *picture, "-frames:v", "1", "-pix_fmt", "yuvj444p")
    mp3 = make("b.mp3", *tone, "-i", str(tmp_path / "cover.jpg"), "-map", "0:a", "-map", "1:v", "-c:v", "copy",
               "-disposition:v", "attached_pic", "-id3v2_version", "3", "-metadata", "title=Öl", "-metadata", "artist=Die Bässe")
    avi = make("c.avi", *tone, *picture, "-c:v", "mpeg4", "-c:a", "mp3")
    mp4 = make("d.mp4", *tone, "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac")
    wanted = {"../x/Mein Lied.wav": (wav, "Mein Lied", "source.mkv"), "b.mp3": (mp3, "Die Bässe - Öl", "source.mkv"),
              "c.avi": (avi, "c", "source.mkv"), "d.mp4": (mp4, "d", "original.mp4")}
    for name, (data, title, source) in wanted.items():
        got = web.post("/api/files", params={"name": name}, content=data).json()
        assert (got["title"], got["url"], got["status"]) == (title, None, "interrupted")
        assert web.post("/api/files", params={"name": "andersrum.wav"}, content=data).json()["title"] == title   # schon da
        song = cache.Song(got["id"])
        download.run(song)
        meta = song.meta
        assert meta["source"] == source and meta["duration"] == 3
        info = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,pix_fmt", "-of", "csv=p=0",
             str(song.path(source))], capture_output=True, text=True).stdout.strip()
        assert info == "h264,yuv420p"
        assert abs(sf.info(song.path("mix.wav")).duration - 3) < 0.1 and sf.info(song.path("mix.wav")).samplerate == 44100
        assert web.get(f"/media/{song.id}/cover.jpg").content == song.path("cover.jpg").read_bytes()
    assert len(web.get("/api/songs").json()["songs"]) == 4
    bad = web.post("/api/files", params={"name": "x.mp3"}, content=b"kein Ton")
    assert bad.status_code == 400 and "Tonspur" in bad.json()["detail"]
    monkeypatch.setattr(app, "MAX_BYTES", 100)
    assert web.post("/api/files", params={"name": "a.wav"}, content=wav).status_code == 413
    assert not list((tmp_path / "data").glob(".upload-*"))


def test_shortcut_only_on_this_computer(monkeypatch):
    from fastapi.testclient import TestClient
    from bassislager import app
    made = []
    monkeypatch.setattr(app.shortcut, "possible", lambda: True)
    monkeypatch.setattr(app.shortcut, "create", lambda: made.append(1))
    phone, here = TestClient(app.app, client=("192.168.1.5", 1)), TestClient(app.app, client=("127.0.0.1", 1))
    assert phone.get("/api/shortcut").json() == {"possible": False} and phone.post("/api/shortcut").status_code == 403 and not made
    assert here.get("/api/shortcut").json() == {"possible": True} and here.post("/api/shortcut").status_code == 200 and made

    def fail():
        raise OSError("kein Desktop")
    monkeypatch.setattr(app.shortcut, "create", fail)
    got = here.post("/api/shortcut")
    assert got.status_code == 500 and "kein Desktop" in got.json()["detail"]


def test_delete_while_file_is_open(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from bassislager import app
    monkeypatch.setattr(cache, "DATA", tmp_path)
    monkeypatch.setattr(cache.time, "sleep", lambda s: None)
    cache.Song(VID).update(title="x")
    rename = cache.Path.rename

    def locked(self, target):
        raise PermissionError("[WinError 5]")
    monkeypatch.setattr(cache.Path, "rename", locked)
    got = TestClient(app.app).delete(f"/api/songs/{VID}")
    assert got.status_code == 409 and got.json()["detail"] == cache.IN_USE and cache.Song(VID).meta["title"] == "x"
    monkeypatch.setattr(cache.Path, "rename", rename)
    assert TestClient(app.app).delete(f"/api/songs/{VID}").status_code == 200 and not cache.songs()


@pytest.mark.parametrize("probe, smi, usable, expected", [
    ("4294705152 NVIDIA GeForce GTX 1650", "", True, "GTX 1650 (4 GB) wird verwendet"),
    ("2147483648 NVIDIA GeForce GTX 1050", "", False, "zu wenig Speicher"),
    ("", "NVIDIA GeForce GTX 780", False, "gefunden, aber nicht nutzbar"),
    ("", "", False, "keine von NVIDIA gefunden")])
def test_hardware_hint(monkeypatch, probe, smi, usable, expected):
    from bassislager.pipeline import separate
    monkeypatch.delenv("BASSISLAGER_SEPARATOR", raising=False)
    monkeypatch.setattr(hardware, "_output", lambda *c: smi if c[0] == "nvidia-smi" else probe)
    hardware.card.cache_clear()
    try:
        text = hardware.summary(separate.MODELS, separate.default())
        assert hardware.card().usable is usable and expected in text
        chosen = next(line for line in text.splitlines() if "[voreingestellt]" in line)
        assert ("gründlich" if usable else "schnell") in chosen
    finally:
        hardware.card.cache_clear()


@pytest.fixture
def release(tmp_path, monkeypatch):
    """Installierte Version 0.1.0 und ein Paket v0.2.0 zum Laden, beides nur auf der Platte."""
    import zipfile
    from bassislager import upgrade
    root = tmp_path / "app"
    (root / "data").mkdir(parents=True)
    for name, text in {"pyproject.toml": '[project]\nversion = "0.1.0"', "start.bat": "alt", "same.txt": "x", "data/song": "meins"}.items():
        (root / name).write_text(text)
    pack = tmp_path / "archive/refs/tags/v0.2.0.zip"
    pack.parent.mkdir(parents=True)
    with zipfile.ZipFile(pack, "w") as z:
        for name, text in {"pyproject.toml": '[project]\nversion = "0.2.0"', "start.bat": "neu", "same.txt": "x",
                           "web/new.js": "neu", "data/song": "fremd"}.items():
            z.writestr(f"bassislager-0.2.0/{name}", text)
    (tmp_path / "latest").write_text('{"tag_name": "v0.2.0", "body": "Neu:\\n\\u001b[31mrot"}')
    monkeypatch.setattr(upgrade, "ROOT", root)
    monkeypatch.setattr(upgrade, "REPO", tmp_path.as_uri())
    monkeypatch.setattr(upgrade, "LATEST", (tmp_path / "latest").as_uri())
    monkeypatch.setattr(upgrade.sys, "stdin", type("Tty", (), {"isatty": lambda self: True})())
    monkeypatch.setattr(upgrade, "agreed", lambda: True)
    return upgrade, root


def test_update_from_zip(release, monkeypatch, capsys):
    upgrade, root = release
    monkeypatch.setattr(upgrade, "agreed", lambda: False)
    assert upgrade.main() == 0 and (root / "start.bat").read_text() == "alt"
    assert "\x1b" not in capsys.readouterr().out
    monkeypatch.setattr(upgrade, "agreed", lambda: True)
    assert upgrade.main() == upgrade.UPDATED
    assert (root / "start.bat").read_text() == "neu" and (root / "web/new.js").exists()
    assert (root / "data/song").read_text() == "meins"
    assert (root / ".update/vorher/start.bat").read_text() == "alt" and not (root / ".update/vorher/same.txt").exists()
    assert upgrade.main() == 0                               # jetzt aktuell


def test_failed_update_keeps_the_old_version(release, monkeypatch):
    upgrade, root = release
    replace = upgrade.os.replace

    def broken(a, b):
        if b.name == "new.js":
            raise PermissionError("gesperrt")
        replace(a, b)
    monkeypatch.setattr(upgrade.os, "replace", broken)
    assert upgrade.main() == 0 and upgrade.version(root) == "0.1.0" and (root / "start.bat").read_text() == "alt"
    monkeypatch.setattr(upgrade, "LATEST", (root / "gibtsnicht").as_uri())
    assert upgrade.main() == 0                               # offline
    (root / "keine-updates.txt").touch()
    monkeypatch.setattr(upgrade, "latest", lambda: 1 / 0)
    assert upgrade.main() == 0


def test_update_with_git(release, tmp_path):
    import subprocess
    upgrade, root = release

    def git(*args, at=root):
        subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.org", *args], cwd=at, check=True, capture_output=True)
    git("init", "-b", "main")
    git("add", ".")
    git("commit", "-m", "alt")
    origin = tmp_path.parent / f"{tmp_path.name}.git"        # REPO + ".git"
    git("clone", str(root), str(origin))
    (origin / "pyproject.toml").write_text('[project]\nversion = "0.2.0"')
    git("commit", "-am", "neu", at=origin)
    git("tag", "v0.2.0", at=origin)
    (root / "start.bat").write_text("eigene Änderung")
    assert upgrade.main() == 0 and upgrade.version(root) == "0.1.0"
    git("checkout", "start.bat")
    assert upgrade.main() == upgrade.UPDATED and upgrade.version(root) == "0.2.0"
