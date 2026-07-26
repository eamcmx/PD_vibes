"""
Binaural spatial engine.

The existing tracks are near-mono: measured interaural correlation 0.98-1.00.
They were built with constant-power amplitude panning, which is the wrong cue
for this material. Below roughly 700 Hz the head is smaller than the
wavelength, so level differences between the ears are tiny and localisation is
carried almost entirely by INTERAURAL TIME DIFFERENCE -- the sub-millisecond
gap between a wavefront reaching one ear and the other. This album lives below
500 Hz. Panning it by level is inaudible by construction.

So sources here are placed, not panned:

  ITD          Woodworth's formula, tau = (a/c)(theta + sin theta), a = 8.75 cm,
               c = 343 m/s. Maximum around 0.66 ms at 90 degrees.
  Head shadow  Frequency-dependent level difference, small at low frequency and
               growing above ~1 kHz. Physically it is the weaker cue here; it is
               included because leaving it out makes high partials feel detached.
  Distance     1/r loss plus propagation delay r/c.
  Doppler      Free. Phase is 2*pi*f*(t - tau(t)); when tau varies with time
               that IS Doppler, at exactly the right amount.
  Reflections  Discrete early taps at Fibonacci milliseconds, each mirrored to
               its own azimuth, so each arrives with its own ITD.

The trick that makes all of this cheap: for a sinusoid, a delay is just a phase
offset. No delay lines, no interpolation, no filter state, and phase stays
continuous across chunk boundaries because everything is a function of absolute
time.

TRADE-OFF, stated plainly: genuine ITD width and perfect mono compatibility are
in tension. Summing these to mono partially cancels, by design -- that is what
having real interaural phase information means. These are headphone tracks.
Tracks 01-10 remain mono-safe and unchanged.
"""

import math
import os
import subprocess
import wave

import numpy as np

import engine
from engine import PHI, SR, arc_peak, arc_plateau, breath

HERE = os.path.dirname(os.path.abspath(__file__))

HEAD_R = 0.0875          # m, average head radius
C_SND = 343.0            # m/s
CHUNK = 5.0


# ------------------------------------------------------------------ geometry

def half_itd(theta):
    """
    Half the interaural time difference for a source at azimuth theta
    (0 = ahead, +ve = to the right), in seconds. Positive means the LEFT ear
    hears it later.

    arcsin(sin(theta)) folds the angle so the formula stays valid all the way
    round the circle: ITD peaks at +-90 degrees and falls back toward zero
    behind the listener, which is what actually happens.
    """
    s = np.sin(theta)
    return (HEAD_R / (2.0 * C_SND)) * (np.arcsin(s) + s)


def shadow_db(f, theta):
    """
    Interaural level difference in dB, positive meaning the right ear is louder.
    Negligible in the bass, substantial in the treble -- which is precisely why
    ITD has to do the work on this album.
    """
    a = 16.0 * f * f / (f * f + 1400.0 ** 2)
    return a * np.sin(theta)


def place(t, f, amp, theta, r, left, right):
    """Render one sinusoidal point source into the ear buffers."""
    hit = half_itd(theta)
    prop = r / C_SND
    ild = shadow_db(f, theta)
    dist = 1.0 / np.maximum(r, 0.40)
    gl = amp * dist * 10.0 ** (-ild / 40.0)
    gr = amp * dist * 10.0 ** (+ild / 40.0)
    left += gl * np.sin(2 * np.pi * f * (t - prop - hit))
    right += gr * np.sin(2 * np.pi * f * (t - prop + hit))


# Early reflections at Fibonacci milliseconds. Each is mirrored to its own
# azimuth so it arrives with a different ITD from the direct sound, which is
# what makes a space feel like a space rather than an echo.
REFLECTIONS = [
    (0.013, 0.42, +2.30), (0.021, 0.34, -1.85), (0.034, 0.27, +1.20),
    (0.055, 0.21, -2.70), (0.089, 0.15, +0.65), (0.144, 0.10, -0.95),
]


def place_with_room(t, f, amp, theta, r, left, right, size=1.0, wet=1.0):
    place(t, f, amp, theta, r, left, right)
    for delay, gain, refl_theta in REFLECTIONS:
        d = delay * size
        place(t - d, f, amp * gain * wet, theta * 0.35 + refl_theta,
              r + d * C_SND * 0.5, left, right)


def orbit(t, period, phase0, radius, wobble=0.0, wob_rate=0.0):
    """Azimuth and distance of a source circling the listener."""
    theta = 2 * np.pi * t / period + phase0
    r = radius * (1.0 + wobble * np.sin(2 * np.pi * wob_rate * t + phase0))
    return theta, r


# --------------------------------------------------------------------- noise

def diffuse_air(t, rng, state, amp):
    """
    A diffuse field is coherent between the ears at low frequency and
    incoherent at high frequency. Approximated by sharing the low band between
    ears and keeping the high band independent -- which is both physically
    right and the reason it feels enveloping rather than merely wide.
    """
    n = t.size
    kern_lo, kern_hi = state["lo"], state["hi"]
    common = rng.standard_normal(n + len(kern_lo) - 1)
    common[:len(kern_lo) - 1] = state["tail_c"]
    lo = np.convolve(common, kern_lo, mode="valid")
    state["tail_c"] = common[-(len(kern_lo) - 1):]

    out = []
    for side in ("l", "r"):
        w = rng.standard_normal(n + len(kern_hi) - 1)
        w[:len(kern_hi) - 1] = state["tail_" + side]
        hi = np.convolve(w, kern_hi, mode="valid")
        state["tail_" + side] = w[-(len(kern_hi) - 1):]
        out.append(amp * (lo * 1.0 + hi * 0.55))
    return out[0], out[1]


def _lp(fc, taps=257):
    n = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(2 * fc / SR * n) * np.hamming(taps)
    return h / h.sum()


def air_state():
    lo = _lp(220.0)
    hi = _lp(6000.0) - _lp(600.0)          # band-pass, the incoherent part
    return dict(lo=lo, hi=hi,
                tail_c=np.zeros(len(lo) - 1),
                tail_l=np.zeros(len(hi) - 1),
                tail_r=np.zeros(len(hi) - 1))


# -------------------------------------------------------------------- render

def render(spec):
    dur = spec["dur"]
    total = int(dur * SR)
    step = int(CHUNK * SR)
    rng = np.random.default_rng(spec.get("seed", 1618))
    state = air_state()
    wav = os.path.join(HERE, spec["slug"] + ".wav")
    raw = wav + ".f32"

    peak, sq, sqn = 0.0, 0.0, 0
    mid_lo, mid_hi = 0.20 * total, 0.80 * total

    with open(raw, "wb") as fh:
        pos = 0
        while pos < total:
            m = min(step, total - pos)
            t = np.arange(pos, pos + m, dtype=np.float64) / SR
            left = np.zeros(m)
            right = np.zeros(m)

            spec["voice"](t, left, right)

            env = spec["arc"](t, dur)
            if spec.get("breath"):
                env = env * breath(t, dur, **spec["breath"])
            left *= env
            right *= env

            if spec.get("air", 0) > 0:
                al, ar = diffuse_air(t, rng, state, spec["air"] * env)
                left += al
                right += ar

            frame = np.empty(m * 2)
            frame[0::2] = left
            frame[1::2] = right
            peak = max(peak, float(np.abs(frame).max()))
            if pos + m > mid_lo and pos < mid_hi:
                sq += float((frame ** 2).sum())
                sqn += frame.size
            fh.write(frame.astype(np.float32).tobytes())
            pos += m

    rms = math.sqrt(sq / max(sqn, 1))
    gain = min((10 ** (spec.get("rms_target", -20.0) / 20)) / rms,
               (10 ** (-1.0 / 20)) / peak)

    with open(raw, "rb") as fh, wave.open(wav, "wb") as wv:
        wv.setnchannels(2)
        wv.setsampwidth(2)
        wv.setframerate(SR)
        while True:
            buf = fh.read(step * 2 * 4)
            if not buf:
                break
            a = np.frombuffer(buf, dtype=np.float32).astype(np.float64) * gain
            a = np.tanh(a * 1.02) * 0.995
            wv.writeframes((a * 32767.0).astype("<i2").tobytes())
    os.remove(raw)

    import imageio_ffmpeg
    mp3 = os.path.join(HERE, spec["slug"] + ".mp3")
    subprocess.run([
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", wav,
        "-codec:a", "libmp3lame", "-q:a", "3",
        "-metadata", f"title={spec['title']}", "-metadata", "album=Golden",
        "-metadata", "artist=phi = 1.6180339887",
        "-metadata", f"track={spec['track']}", "-metadata", "genre=Ambient",
        "-metadata", f"comment={spec['note']}", mp3], check=True)
    os.remove(wav)
    print(f"  {spec['slug']:18} {dur/60:5.1f} min  "
          f"{os.path.getsize(mp3)/1e6:5.1f} MB  rms {20*math.log10(rms):6.1f} dB")


# -------------------------------------------------------------------- tracks

ROOT = 110.0
STACK = [ROOT * PHI ** k for k in range(6)]      # 110 .. 1220 Hz


def voice_orbit(t, left, right):
    """
    Each partial circles the head on its own orbit, with periods in golden
    ratio to one another: 90s, 146s, 236s, 382s, 618s, 1000s. Because those
    are incommensurable, the spatial arrangement never repeats -- the same
    reason the phi partial stack never settles into a beat pattern, applied
    to position instead of frequency.
    """
    for i, f in enumerate(STACK):
        period = 90.0 * PHI ** i
        theta, r = orbit(t, period, i * 2.4, 1.6 + 0.45 * i,
                         wobble=0.30, wob_rate=0.0037 / PHI ** i)
        amp = 0.34 / (1.0 + 0.55 * i)
        place_with_room(t, f, amp, theta, r, left, right, size=1.0, wet=0.75)


def voice_interior(t, left, right):
    """
    Sources held very close to the head, barely moving, each ear given a
    slightly different frequency. The small offset is heard as a slow beat that
    appears to sit inside the skull rather than in front of you -- a
    perceptual, spatial effect. No claim is made about brainwaves.

    Offsets are phi-scaled: 4.00, 2.47, 1.53, 0.94, 0.58, 0.36 Hz.
    """
    for i, f in enumerate(STACK):
        delta = 4.0 / PHI ** i
        amp = 0.30 / (1.0 + 0.6 * i)
        sway = 0.55 * np.sin(2 * np.pi * (0.0041 / PHI ** i) * t + i)
        hit = half_itd(sway)
        near = 0.34 + 0.05 * i
        g = amp / near
        left += g * np.sin(2 * np.pi * (f - delta / 2) * (t - hit))
        right += g * np.sin(2 * np.pi * (f + delta / 2) * (t + hit))


def voice_expanse(t, left, right):
    """
    Distance rather than direction. Sources drift from close to far and back
    across minutes; because propagation delay r/c is part of the phase, the
    approach and retreat carry real Doppler at exactly the right magnitude.
    A larger room scales the reflection pattern out with them.
    """
    for i, f in enumerate(STACK):
        period = 210.0 * PHI ** i
        theta = 2 * np.pi * t / (period * 2.7) + i * 1.9
        r = 5.5 + 4.4 * np.sin(2 * np.pi * t / period + i * 0.8)
        amp = 1.35 / (1.0 + 0.5 * i)
        place_with_room(t, f, amp, theta, r, left, right, size=2.6, wet=1.0)


TRACKS = [
    dict(slug="11-orbit", title="Orbit", track=11, dur=1080.0, seed=1123,
         voice=voice_orbit, air=0.016,
         arc=lambda t, d: arc_peak(t, d), breath=dict(c0=12.0, depth=0.12),
         note="Binaural. Headphones. Each partial orbits the head on a period "
              "in golden ratio to the others -- 90s to 1000s -- so the spatial "
              "arrangement never repeats. ITD by Woodworth's formula, early "
              "reflections at Fibonacci milliseconds."),
    dict(slug="12-interior", title="Interior", track=12, dur=900.0, seed=1597,
         voice=voice_interior, air=0.010,
         arc=lambda t, d: arc_plateau(t, d, rise=0.07, fall=0.13, floor=0.78),
         breath=dict(c0=13.0, depth=0.10),
         note="Binaural. Headphones. Sources held close to the head with a "
              "phi-scaled frequency offset between the ears, heard as a slow "
              "beat inside the skull. A perceptual effect, nothing more."),
    dict(slug="13-expanse", title="Expanse", track=13, dur=1200.0, seed=2584,
         voice=voice_expanse, air=0.020,
         arc=lambda t, d: arc_peak(t, d, floor=0.24, drop=0.38),
         breath=dict(c0=15.0, depth=0.14),
         note="Binaural. Headphones. Sources drift between 1 and 10 metres; "
              "propagation delay is part of the phase, so approach and retreat "
              "carry real Doppler. Reflection pattern scaled to a large room."),
]


def main():
    import sys
    want = sys.argv[1:]
    todo = [s for s in TRACKS if not want or any(w in s["slug"] for w in want)]
    print(f"rendering {len(todo)} spatial track(s)")
    for s in todo:
        render(s)


if __name__ == "__main__":
    main()
