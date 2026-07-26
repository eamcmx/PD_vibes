"""
Album build script.

    python3 album.py            # render and encode everything
    python3 album.py focus      # just the tracks whose slug matches

Ambient tracks use a phi-scaled or harmonic partial stack. The cueing tracks
(05-09) add a percussive pulse and are the only ones with a clinical rationale
behind them -- see the README.
"""

import math
import os
import subprocess
import sys

import engine
from engine import PHI

HERE = os.path.dirname(os.path.abspath(__file__))
ALBUM = "Golden"


def golden_times(dur, floor=20.0):
    """Recursive golden divisions of the timeline, ascending."""
    out, t = [], dur
    while t > floor:
        t /= PHI
        out.append(t)
    return sorted(out)


def bells_at(times, ratios, amp, dec, start_pan=-0.55):
    out = []
    for i, bt in enumerate(times):
        out.append(dict(t=float(bt), ratio=ratios[i % len(ratios)], amp=amp,
                        dec=dec, pan=start_pan if i % 2 == 0 else -start_pan))
    return out


PHI_BELLS = [PHI ** 3, PHI ** 4, PHI ** 5]
HARM_BELLS = [4.0, 5.0, 6.0]

TRACKS = [
    # ---------------------------------------------------------------- ambient
    dict(
        slug="02-restorative", title="Restorative", dur=900.0, root=98.0,
        note="Warm. Integer-harmonic stack rather than phi -- deliberately "
             "consonant and resolved, the opposite of Golden's shimmer.",
        arc="peak", breath=dict(c0=12.0, depth=0.16), air=0.020, seed=2718,
        partials=[
            (0.5, 0.30, 0.0, 0.0, 0.0, 0.0),
            (1.0, 0.26, 0.0, 0.0, 0.0060, 0.18),
            (1.5, 0.15, 40.0, 0.0071, 0.0083, 0.22),
            (2.0, 0.12, 90.0, 0.0052, 0.0101, 0.25),
            (2.5, 0.070, 180.0, 0.0039, 0.0127, 0.30),
            (3.0, 0.055, 300.0, 0.0031, 0.0148, 0.32),
            (4.0, 0.030, 480.0, 0.0024, 0.0171, 0.38),
        ],
        bells=bells_at(golden_times(900.0), HARM_BELLS, 0.10, 12.0),
    ),
    dict(
        slug="03-focus", title="Focus", dur=1500.0, root=110.0,
        note="Deliberately uneventful. No bells, no dynamic peak, shallow "
             "breath -- anything that moves is something to notice, and "
             "noticing is the thing you're trying not to do.",
        arc="plateau", arc_kw=dict(rise=0.06, fall=0.07, floor=0.72),
        breath=dict(c0=14.0, depth=0.05), air=0.014, seed=3141,
        partials=[
            (0.5, 0.22, 0.0, 0.0, 0.0, 0.0),
            (1.0, 0.24, 0.0, 0.0, 0.0041, 0.10),
            (1.5, 0.13, 30.0, 0.0033, 0.0052, 0.12),
            (2.0, 0.11, 60.0, 0.0027, 0.0064, 0.14),
            (3.0, 0.050, 120.0, 0.0021, 0.0077, 0.15),
            (4.0, 0.028, 200.0, 0.0017, 0.0089, 0.16),
            (PHI, 0.030, 300.0, 0.0014, 0.0096, 0.20),
            (PHI ** 2, 0.022, 500.0, 0.0011, 0.0108, 0.22),
        ],
        bells=[],
    ),
    dict(
        slug="04-descent", title="Descent", dur=1800.0, root=82.41,
        note="For sleep. Falls away continuously from the eight-minute mark "
             "with no peak to wake you, and the breath cycle stretches from "
             "10s to 17s across the track -- roughly 6 breaths/min down to 3.5.",
        arc="descend", arc_kw=dict(rise=0.08),
        breath=dict(c0=10.0, c1=17.0, depth=0.14), air=0.010, seed=1414,
        partials=[
            (0.5, 0.34, 0.0, 0.0, 0.0, 0.0),
            (1.0, 0.28, 0.0, 0.0, 0.0043, 0.14),
            (1.5, 0.12, 60.0, 0.0038, 0.0056, 0.18),
            (2.0, 0.090, 150.0, 0.0029, 0.0068, 0.20),
            (2.5, 0.040, 400.0, 0.0022, 0.0081, 0.24),
            (3.0, 0.030, 700.0, 0.0018, 0.0093, 0.26),
        ],
        bells=bells_at([40, 90, 160, 260], HARM_BELLS, 0.055, 16.0),
        rms_target=-22.0,
    ),
    # ----------------------------------------------------------------- cueing
]

_CUE_BED = [
    (0.5, 0.16, 0.0, 0.0, 0.0, 0.0),
    (1.0, 0.15, 0.0, 0.0, 0.0051, 0.14),
    (1.5, 0.090, 20.0, 0.0044, 0.0066, 0.16),
    (2.0, 0.060, 60.0, 0.0035, 0.0079, 0.18),
    (3.0, 0.025, 120.0, 0.0028, 0.0091, 0.20),
]

for _bpm in (100, 110, 120):
    TRACKS.append(dict(
        slug=f"{5 + (_bpm - 100) // 10:02d}-cadence-{_bpm}",
        title=f"Cadence {_bpm}", dur=600.0, root=98.0,
        note=f"Gait cueing at {_bpm} steps per minute. One click per step, "
             f"accent on every second step so you can hear the full stride. "
             f"The beat sits on a flat envelope -- it never fades with the bed.",
        arc="flat", arc_kw=dict(rise=8.0, fall=10.0),
        breath={}, air=0.012, seed=1000 + _bpm,
        partials=_CUE_BED,
        bells=[],
        pulse=dict(bpm=_bpm, amp=0.42, accent_every=2, click_f=880.0,
                   decay=0.075, thump=True, rise=4.0, fall=8.0),
    ))

TRACKS.append(dict(
    slug="08-unfreeze", title="Unfreeze", dur=180.0, root=98.0,
    note="For a freezing episode. Starts almost immediately, minimal bed, "
         "harder and brighter click. Three minutes because you only need it "
         "until you're moving again.",
    arc="flat", arc_kw=dict(rise=1.5, fall=4.0),
    breath={}, air=0.006, seed=808,
    partials=[
        (1.0, 0.10, 0.0, 0.0, 0.0, 0.0),
        (1.5, 0.060, 0.0, 0.0060, 0.0, 0.0),
    ],
    bells=[],
    pulse=dict(bpm=110, amp=0.55, accent_every=2, click_f=1050.0,
               decay=0.060, thump=True, rise=1.0, fall=3.0),
))

TRACKS.append(dict(
    slug="09-motion", title="Motion", dur=900.0, root=110.0,
    note="Exercise tempo, 128 bpm, accented every fourth beat. For the part "
         "of this with the strongest evidence behind it, which is moving "
         "vigorously and often.",
    arc="flat", arc_kw=dict(rise=10.0, fall=12.0),
    breath={}, air=0.010, seed=1281,
    # Bed deliberately quieter than the other cue tracks: with an accent only
    # every fourth beat, the three unaccented ones have to cut through on
    # their own or the cue degrades to one usable beat per bar.
    partials=[
        (0.5, 0.14, 0.0, 0.0, 0.0, 0.0),
        (1.0, 0.13, 0.0, 0.0, 0.0057, 0.14),
        (1.5, 0.080, 15.0, 0.0048, 0.0071, 0.16),
        (2.0, 0.060, 40.0, 0.0039, 0.0084, 0.18),
        (2.5, 0.038, 120.0, 0.0031, 0.0097, 0.22),
        (3.0, 0.026, 240.0, 0.0025, 0.0110, 0.24),
    ],
    bells=[],
    pulse=dict(bpm=128, amp=0.50, accent_every=4, click_f=800.0,
               decay=0.070, thump=True, rise=6.0, fall=10.0),
))


def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def build(spec, ff):
    wav = os.path.join(HERE, spec["slug"] + ".wav")
    mp3 = os.path.join(HERE, spec["slug"] + ".mp3")
    info = engine.render(spec, wav)
    track_no = int(spec["slug"].split("-")[0])
    subprocess.run([
        ff, "-y", "-loglevel", "error", "-i", wav,
        "-codec:a", "libmp3lame", "-q:a", "3",
        "-metadata", f"title={spec['title']}",
        "-metadata", f"album={ALBUM}",
        "-metadata", "artist=phi = 1.6180339887",
        "-metadata", f"track={track_no}",
        "-metadata", "genre=Ambient",
        "-metadata", f"comment={spec['note']}",
        mp3,
    ], check=True)
    os.remove(wav)
    size = os.path.getsize(mp3) / 1e6
    print(f"  {spec['slug']:22} {spec['dur']/60:5.1f} min  {size:5.1f} MB  "
          f"rms {info['rms_db']:6.1f} dB  gain x{info['gain']:.2f} "
          f"({info['limited_by']}-limited)")


def main():
    want = sys.argv[1:]
    ff = ffmpeg()
    todo = [s for s in TRACKS if not want or any(w in s["slug"] for w in want)]
    print(f"building {len(todo)} track(s)")
    for spec in todo:
        build(spec, ff)


if __name__ == "__main__":
    main()
