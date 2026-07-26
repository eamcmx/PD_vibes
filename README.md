# Golden

Ten synthesised ambient and rhythmic-cueing tracks, 2h 10m, plus the Android player
that ships them. Everything here is generated from source — no samples, no recordings.

**[Download the app →](https://github.com/eamcmx/golden-album/releases/latest)**
(`Golden.apk`, Android 8.0+, all tracks built in)

| # | Track | Length | For |
|---|---|---|---|
| 01 | Golden | 12:00 | Relaxing |
| 02 | Restorative | 15:00 | Warm, enveloping |
| 03 | Focus | 25:00 | Concentration |
| 04 | Descent | 30:00 | Sleep |
| 05 | Cadence 100 | 10:00 | Walking · 100 steps/min |
| 06 | Cadence 110 | 10:00 | Walking · 110 steps/min |
| 07 | Cadence 120 | 10:00 | Walking · 120 steps/min |
| 08 | Unfreeze | 3:00 | Short, strong cue |
| 09 | Motion | 15:00 | Exercise · 128 bpm |
| 10 | Womb | 21:00 | Intrauterine soundscape |

## The idea

φ = 1.6180339887 drives the structure of the ambient tracks, not just their marketing:

| Element | Derivation |
|---|---|
| Partial stack | Partials at root·φⁿ — for 110 Hz: 178.0, 288.0, 466.0, 754.0, 1219.9 |
| Dynamic arc | Peak at the golden section of the duration |
| Bell entries | Recursive golden divisions of the timeline, plus Fibonacci seconds |
| Breath cycle | Inhale:exhale = 1:φ |

φ-spaced partials never lock into a repeating beat pattern — φ is the most irrational
number — which is what produces the non-resolving shimmer. Track 02 inverts this with an
integer-harmonic stack, so it sounds resolved where 01 sounds suspended. Track 04
stretches its breath cycle from 10s to 17s across the half hour.

### What is and isn't claimed

Tracks 01–04 and 10 are music. The names describe intended mood, not physiological
effect. φ-derived partials sound the way they sound; they do not treat anything.

Tracks 05–09 are **rhythmic auditory cueing** tracks, and that has a genuine evidence
base — walking to a steady external beat improves stride length and gait speed, and is
used clinically in gait rehabilitation. That is why those five exist and why their
timing is verified to the millisecond rather than eyeballed.

The one element in the ambient tracks with a real mechanism is the breath cycle: a slow
breath with the exhale longer than the inhale engages the parasympathetic response.

Nothing here is medical advice.

### Track 10 — Womb

Built to the measured acoustics rather than an aesthetic guess. The intrauterine
environment is dominated by low-frequency noise below 100 Hz at 60–85 dB; content above
100 Hz sits below 60 dB, and everything above 500 Hz is attenuated by 40–50 dB by the
impedance mismatch between air and amniotic fluid. `WOMB_FILTER` is built to that
response, and the render measures 93.9% of its energy below 100 Hz and −52 dB above
500 Hz.

Three anchors, each physiological first and golden second:

- **Heart timing.** Published cardiology reports diastole/systole ≈ 1.61 and
  R-R/diastole ≈ 1.618 in healthy hearts — algebraically the same statement. Setting
  systole = RR/φ² yields ~330 ms at ~70 bpm, the real measured value. Verified in the
  render to 0.035%. (The finding is contested; some groups have not replicated it.)
- **Breathing** at HR/φ³ → 15.6–17.5 breaths/min, inside the normal adult range.
- **The partial stack.** Rooted at 55 Hz, a φ-scaled stack lands on 55, 89, 144, 233,
  377, 610 Hz — consecutive Fibonacci numbers, since Fibonacci ratios converge on φ.
  Those frequencies sit precisely in the band the uterus transmits best.

The maternal heart slows from 74 to 66 bpm across 1471 beats, holding the golden
proportion throughout.

## Building the audio

```bash
pip install numpy imageio-ffmpeg
cd audio
python3 album.py       # tracks 02-09, ~5 min
python3 womb.py        # track 10
python3 verify.py      # QA every mp3
```

`verify.py` checks duration, clipping, peak and RMS, mono correlation, level stability,
and — for the cueing tracks — what fraction of expected beats actually land and how far
off the grid they are. All ten pass. It measures the beat against the grid it *should*
be on rather than inferring tempo from onset intervals: the accent's low thump trips the
onset detector twice, which makes interval statistics report jitter that isn't there.

### Two rules the engine enforces

Both were bugs first.

1. **Stereo width comes from amplitude panning only** — never from detuning left against
   right. That phase-cancels when a phone speaker sums to mono; an early render lost
   20 dB in places.
2. **A detune pair must be unequal in amplitude.** Two equal oscillators sum to
   `2·cos(πdt)·sin(2πft)`, a tremolo that nulls to silence every `1/d` seconds.

## The Android app

Kotlin, classic Views, Media3 ExoPlayer behind a `MediaSessionService`. The audio is
copied from `audio/` into `assets/` by a Gradle task at build time, so the APK is
self-contained — no network, no file management, no permissions beyond the media
notification.

Controls are deliberately oversized: every control at least 72dp, transport buttons
84dp, list rows 88dp, and nothing behind a swipe, long-press or precise drag. There are
±30s buttons so seeking never requires hitting a thin slider.

- Tapping a cueing track arms repeat-one automatically — a walking cue that stops partway
  is worse than no cue.
- The sleep timer lives in the service, so closing the app doesn't cancel it. Playback
  survives the screen going off and the app being swiped away.

Builds run in GitHub Actions and publish `Golden.apk` to a release. The workflow fails if
fewer than 10 tracks are present, and again if fewer than 10 are actually packed into the
APK. Builds are debug-signed — fine for sideloading, but an upgrade may need the old
version uninstalled first.
