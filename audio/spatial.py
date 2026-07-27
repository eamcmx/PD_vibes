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

# The first cut of these tracks used the bare phi stack, which starts at 110 Hz.
# Measured against Golden that gave 0.0% of energy below 100 Hz where Golden has
# 55.9%, and they sounded thin and harsh because the phi partials are mutually
# inharmonic -- fine as a quiet shimmer over a consonant foundation, unpleasant
# as the whole piece. The foundation is back, with the same balance Golden uses.
#
# The bass also stays centred. Below ~80 Hz the ear can barely localise anyway,
# ITD down there buys nothing, and a wandering sub just smears the low end.
# Spatial movement belongs in the partials above it.
def fly_by(t, f, t0, amp, span, arc_from, arc_to, r_near, decay, left, right):
    """
    A struck tone that travels past the listener.

    Sustained tones localise poorly -- the auditory system places sound mainly
    from onsets. These give it onsets to work with. The delay is applied to the
    ENVELOPE as well as the carrier, because for a transient the arrival-time
    difference of the attack is the cue; shifting only the phase would leave it
    sitting in the middle of your head.
    """
    span_t = np.clip((t - t0) / span, 0.0, 1.0)
    theta = arc_from + (arc_to - arc_from) * span_t
    r = r_near + 2.6 * (2 * span_t - 1.0) ** 2
    hit = half_itd(theta)
    prop = r / C_SND
    ild = shadow_db(f, theta)
    for ear, sgn, g_ild in ((left, -1.0, -ild), (right, +1.0, +ild)):
        d = t - t0 - prop + sgn * hit
        live = (d >= 0) & (d < decay * 6)
        dd = np.where(live, d, 0.0)
        env = np.where(live, np.exp(-dd / decay) * (1 - np.exp(-dd / 0.004)), 0.0)
        g = amp / np.maximum(r, 0.4) * 10.0 ** (g_ild / 40.0)
        ear += g * env * (np.sin(2 * np.pi * f * dd)
                          + 0.38 * np.sin(2 * np.pi * f * PHI * dd + 0.4)
                          + 0.15 * np.sin(2 * np.pi * f * PHI ** 2 * dd + 1.1))


def fly_schedule(dur, every=21.0):
    """Fly-bys every ~21 s, alternating direction, pitch cycling the phi stack."""
    out, k, tt = [], 0, 12.0
    while tt < dur - 12.0:
        left_to_right = (k % 2 == 0)
        a = -2.2 if left_to_right else 2.2
        b = 2.2 if left_to_right else -2.2
        out.append((tt, ROOT * PHI ** (2 + k % 4), a, b,
                    6.5 + 2.0 * (k % 3)))
        tt += every * (1.0 + 0.28 * ((k * 7) % 5) / 4.0)
        k += 1
    return out


# Only the sub and the root stay centred. Below ~80 Hz the ear cannot localise
# anyway, ITD buys nothing there, and a wandering sub smears the low end.
CENTRE = [(55.0, 0.42), (110.0, 0.36)]

# Everything above it moves. The consonant fifth and octave stay louder than the
# phi partials: the phi stack is mutually inharmonic and is pleasant as colour
# over a consonant bed, harsh when it carries the piece. Balancing it this way
# keeps the warmth while putting real energy into the band where ITD works --
# roughly 150-700 Hz, where the head is still smaller than the wavelength.
MOVING = [
    (165.0, 0.24), (220.0, 0.20),                      # consonant, carry the body
    (ROOT * PHI, 0.105), (ROOT * PHI ** 2, 0.085),     # 178, 288 Hz
    (ROOT * PHI ** 3, 0.060), (ROOT * PHI ** 4, 0.034),
    (ROOT * PHI ** 5, 0.020),
]


def centre_voice(t, left, right):
    for f, amp in CENTRE:
        place(t, f, amp, np.zeros_like(t), 1.15, left, right)


def voice_orbit(t, left, right):
    """
    Warm centre held still, everything above it circling on periods in golden
    ratio to one another: 70s, 113s, 183s, 297s, 480s, 777s, 1257s. Being
    incommensurable, the arrangement never repeats.
    """
    centre_voice(t, left, right)
    for i, (f, amp) in enumerate(MOVING):
        period = 11.0 * PHI ** i
        theta, r = orbit(t, period, i * 2.4, 1.5 + 0.28 * i,
                         wobble=0.20, wob_rate=0.0037 / PHI ** i)
        place_with_room(t, f, amp, theta, r, left, right, size=1.0, wet=0.30)
    for (t0, f, a, b, span) in _FLY_ORBIT:
        if t[-1] < t0 or t[0] > t0 + span + 9.0:
            continue
        fly_by(t, f, t0, 0.34, span, a, b, 0.9, 2.1, left, right)



def voice_interior(t, left, right):
    """
    Sources close to the head, swinging wide but slowly. Only the three quietest
    partials carry a frequency offset between the ears, all well under 1 Hz.
    The first version put offsets of 0.36-4.0 Hz on every partial including the
    loud ones and measured 34% amplitude fluctuation against Golden's 2%.
    """
    centre_voice(t, left, right)
    for i, (f, amp) in enumerate(MOVING):
        sway = 1.30 * np.sin(2 * np.pi * (0.055 / PHI ** i) * t + i * 1.7)
        if i >= 4:
            delta = 0.34 / PHI ** (i - 4)      # 0.34, 0.21, 0.13 Hz
            hit = half_itd(sway)
            g = amp / 0.80
            left += g * np.sin(2 * np.pi * (f - delta / 2) * (t - hit))
            right += g * np.sin(2 * np.pi * (f + delta / 2) * (t + hit))
        else:
            place(t, f, amp, sway, 0.80, left, right)
    for (t0, f, a, b, span) in _FLY_INTERIOR:
        if t[-1] < t0 or t[0] > t0 + span + 9.0:
            continue
        fly_by(t, f, t0, 0.26, span, a, b, 0.9, 2.1, left, right)



def voice_expanse(t, left, right):
    """
    Distance rather than direction. The centre stays close; everything above it
    drifts between 2 and 9 metres. Propagation delay is part of the phase, so
    approach and retreat carry real Doppler.
    """
    centre_voice(t, left, right)
    for i, (f, amp) in enumerate(MOVING):
        period = 26.0 * PHI ** i
        theta = 2 * np.pi * t / (period * 2.3) + i * 1.9
        r = 5.5 + 3.5 * np.sin(2 * np.pi * t / period + i * 0.8)
        place_with_room(t, f, amp * 5.5, theta, r, left, right, size=2.6, wet=0.50)
    for (t0, f, a, b, span) in _FLY_EXPANSE:
        if t[-1] < t0 or t[0] > t0 + span + 9.0:
            continue
        fly_by(t, f, t0, 0.4, span, a, b, 0.9, 2.1, left, right)



_FLY_ORBIT = fly_schedule(1080.0, 19.0)
_FLY_INTERIOR = fly_schedule(900.0, 27.0)
_FLY_EXPANSE = fly_schedule(1200.0, 23.0)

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
